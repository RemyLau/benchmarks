import argparse
import json
import os
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import matplotlib.pyplot as plt
import psutil
from matplotlib.lines import Line2D


ROOT_DIR = Path(__file__).resolve().parent.parent
DATASETS_JSON = ROOT_DIR / "data" / "datasets.json"
RESULTS_DIR = ROOT_DIR / "results"
RUN_OUTPUTS_DIR = RESULTS_DIR / "run_outputs"
MANIFEST_PATH = ROOT_DIR / "implementations.json"
ARTIFACTS_DIR = ROOT_DIR / "artifacts" / "implementations"
ADAPTER_PATH = Path(__file__).resolve().parent / "run_adapter.py"
MEMORY_LIMIT_BYTES = 16 * 1024 * 1024 * 1024

COMMON_PARAMS = {
    "dimensions": 128,
    "walk_length": 80,
    "num_walks": 10,
    "window_size": 10,
    "negative_samples": 5,
    "epochs": 1,
    "p": 1.0,
    "q": 0.5,
    "seed": 42,
}

JIT_WARMUP_IMPLEMENTATIONS = {"pecanpy", "fastnode2vec"}


def parse_workers_set(raw: str) -> list[int]:
    return [int(part) for part in raw.split(",") if part.strip()]


def load_manifest() -> list[dict]:
    return json.loads(MANIFEST_PATH.read_text())


def load_datasets() -> list[dict]:
    payload = json.loads(DATASETS_JSON.read_text())
    return payload["datasets"]


def total_rss_bytes(proc: psutil.Process) -> int:
    total = 0
    processes = [proc]
    try:
        processes.extend(proc.children(recursive=True))
    except psutil.Error:
        pass

    for child in processes:
        try:
            total += child.memory_info().rss
        except psutil.Error:
            continue
    return total


def format_bytes(num_bytes: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{num_bytes:.2f} B"


def summarize(values: list[float]) -> dict:
    if len(values) == 1:
        value = values[0]
        return {"mean": value, "stdev": 0.0, "min": value, "max": value}
    return {
        "mean": statistics.mean(values),
        "stdev": statistics.stdev(values),
        "min": min(values),
        "max": max(values),
    }


def cpu_set_for_workers(workers: int) -> list[int]:
    if workers == 1:
        return [0]
    return list(range(8))


def implementation_paths(spec: dict) -> tuple[Path, Path | None]:
    impl_dir = ARTIFACTS_DIR / spec["name"]
    src_dir = impl_dir / "src"
    if spec["kind"] == "python":
        python_bin = impl_dir / "venv" / "bin" / "python"
        return src_dir, python_bin
    return src_dir, None


def build_run_spec(implementation: dict, dataset: dict, workers: int, repeat: int) -> dict:
    impl_root, python_bin = implementation_paths(implementation)
    output_dir = RUN_OUTPUTS_DIR / implementation["name"] / dataset["name"] / f"workers_{workers}" / f"repeat_{repeat}"
    return {
        "implementation": implementation,
        "implementation_root": str(ARTIFACTS_DIR / implementation["name"]),
        "dataset": dataset,
        "workers": workers,
        "repeat": repeat,
        "params": COMMON_PARAMS,
        "output_dir": str(output_dir),
        "benchmark_root": str(ROOT_DIR),
        "runner_python": str(python_bin) if python_bin else sys.executable,
        "memory_limit_bytes": MEMORY_LIMIT_BYTES,
    }


def preexec_for_affinity(cpu_ids: list[int], memory_limit_bytes: int):
    def _inner() -> None:
        os.sched_setaffinity(0, cpu_ids)
        resource.setrlimit(resource.RLIMIT_AS, (memory_limit_bytes, memory_limit_bytes))
    return _inner


def is_oom_result(returncode: int, peak_rss: int, stdout: str, stderr: str, memory_limit_bytes: int) -> bool:
    combined = (stdout + "\n" + stderr).lower()
    if "memoryerror" in combined or "std::bad_alloc" in combined or "cannot allocate memory" in combined:
        return True
    if peak_rss >= memory_limit_bytes:
        return True
    if returncode < 0 and abs(returncode) == 9:
        return True
    return False


def failure_result(spec: dict, peak_rss: int, wall_clock: float, stdout: str, stderr: str, cpu_ids: list[int]) -> dict:
    return {
        "implementation": spec["implementation"]["name"],
        "dataset": spec["dataset"]["name"],
        "workers": spec["workers"],
        "repeat": spec["repeat"],
        "status": "failed",
        "success": False,
        "phase_seconds": {},
        "wall_clock_seconds": wall_clock,
        "peak_rss_bytes": peak_rss,
        "stdout": stdout,
        "stderr": stderr,
        "cpu_affinity": cpu_ids,
        "embedding_rows": None,
        "embedding_dim": None,
    }


def run_once(spec: dict, poll_seconds: float) -> dict:
    output_dir = Path(spec["output_dir"])
    shutil.rmtree(output_dir, ignore_errors=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        spec_path = Path(handle.name)
        handle.write(json.dumps(spec))

    cpu_ids = cpu_set_for_workers(spec["workers"])
    runner_python = spec["runner_python"]
    command = [runner_python, str(ADAPTER_PATH), str(spec_path)]

    env = os.environ.copy()
    env["OMP_NUM_THREADS"] = str(spec["workers"])
    env["OPENBLAS_NUM_THREADS"] = str(spec["workers"])
    env["MKL_NUM_THREADS"] = str(spec["workers"])
    env["NUMEXPR_NUM_THREADS"] = str(spec["workers"])
    env["VECLIB_MAXIMUM_THREADS"] = str(spec["workers"])
    env["GOTO_NUM_THREADS"] = str(spec["workers"])
    env["PYTHONHASHSEED"] = str(COMMON_PARAMS["seed"])

    started = time.perf_counter()
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=ROOT_DIR,
        preexec_fn=preexec_for_affinity(cpu_ids, spec["memory_limit_bytes"]) if hasattr(os, "sched_setaffinity") else None,
    )
    ps_proc = psutil.Process(proc.pid)
    peak_rss = 0
    killed_for_oom = False

    while proc.poll() is None:
        peak_rss = max(peak_rss, total_rss_bytes(ps_proc))
        if peak_rss > spec["memory_limit_bytes"]:
            killed_for_oom = True
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            break
        time.sleep(poll_seconds)

    peak_rss = max(peak_rss, total_rss_bytes(ps_proc))
    stdout, stderr = proc.communicate()
    wall_clock = time.perf_counter() - started
    spec_path.unlink(missing_ok=True)

    if proc.returncode != 0:
        if killed_for_oom or is_oom_result(proc.returncode, peak_rss, stdout, stderr, spec["memory_limit_bytes"]):
            return {
                "implementation": spec["implementation"]["name"],
                "dataset": spec["dataset"]["name"],
                "workers": spec["workers"],
                "repeat": spec["repeat"],
                "status": "oom",
                "success": False,
                "phase_seconds": {},
                "wall_clock_seconds": wall_clock,
                "peak_rss_bytes": peak_rss,
                "stdout": stdout,
                "stderr": stderr,
                "cpu_affinity": cpu_ids,
                "embedding_rows": None,
                "embedding_dim": None,
            }
        return failure_result(spec, peak_rss, wall_clock, stdout, stderr, cpu_ids)

    result = json.loads(stdout)
    result["status"] = "ok"
    result["wall_clock_seconds"] = wall_clock
    result["peak_rss_bytes"] = peak_rss
    result["stdout"] = stdout
    result["stderr"] = stderr
    result["cpu_affinity"] = cpu_ids
    return result


def maybe_warmup(spec: dict) -> None:
    if spec["implementation"]["name"] not in JIT_WARMUP_IMPLEMENTATIONS:
        return
    if spec["dataset"]["name"] != "karate":
        return
    warmup_spec = dict(spec)
    warmup_spec["output_dir"] = str(Path(spec["output_dir"]).parent / "warmup")
    run_once(warmup_spec, poll_seconds=0.05)


def find_karate_dataset(datasets: list[dict]) -> dict | None:
    for dataset in datasets:
        if dataset["name"] == "karate":
            return dataset
    return None


def build_markdown_table(rows: list[dict]) -> str:
    header = (
        "| Dataset | Implementation | Workers | Repeats | Status | Mean total (s) | "
        "Total stdev (s) | Mean peak RSS | Largest phase |\n"
        "|---|---|---:|---:|---|---:|---:|---:|---|"
    )
    lines = [header]
    for row in rows:
        lines.append(
            "| {dataset} | {implementation} | {workers} | {repeats} | {status} | {total_mean:.3f} | "
            "{total_stdev:.3f} | {rss_mean} | {largest_phase} |".format(
                dataset=row["dataset"],
                implementation=row["implementation"],
                workers=row["workers"],
                repeats=row["repeats"],
                status=row["status"],
                total_mean=row["wall_clock_seconds"]["mean"],
                total_stdev=row["wall_clock_seconds"]["stdev"],
                rss_mean=format_bytes(row["peak_rss_bytes"]["mean"]),
                largest_phase=row["largest_phase"],
            )
        )
    return "\n".join(lines)


def plot_filename(dataset_name: str) -> str:
    return f"{dataset_name}_runtime_vs_memory.png"


def generate_dataset_plot(dataset_name: str, rows: list[dict], output_path: Path) -> None:
    worker_colors = {
        1: "#1f77b4",
        8: "#d95f02",
    }
    implementation_markers = {
        "pecanpy": "o",
        "fastnode2vec": "s",
        "eliorc_node2vec": "^",
        "node2vec_c": "D",
    }

    fig, ax = plt.subplots(figsize=(8, 6))
    for row in rows:
        workers = row["workers"]
        implementation = row["implementation"]
        x_mean = row["peak_rss_bytes"]["mean"] / (1024 * 1024)
        x_err = row["peak_rss_bytes"]["stdev"] / (1024 * 1024)
        y_mean = row["wall_clock_seconds"]["mean"]
        y_err = row["wall_clock_seconds"]["stdev"]
        ax.errorbar(
            x_mean,
            y_mean,
            xerr=x_err,
            yerr=y_err,
            fmt=implementation_markers.get(implementation, "o"),
            color=worker_colors.get(workers, "#444444"),
            ecolor=worker_colors.get(workers, "#444444"),
            elinewidth=1.2,
            capsize=3,
            markersize=8,
            linestyle="none",
            alpha=0.95,
        )
        ax.annotate(
            implementation,
            (x_mean, y_mean),
            textcoords="offset points",
            xytext=(6, 6),
            fontsize=8,
        )

    ax.set_title(f"{dataset_name}: Runtime vs Peak RSS")
    ax.set_xlabel("Peak RSS (MB)")
    ax.set_ylabel("Wall-clock runtime (s)")
    ax.grid(True, alpha=0.25)

    worker_handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=color, markeredgecolor=color, label=f"{workers} core")
        for workers, color in worker_colors.items()
    ]
    implementation_handles = [
        Line2D([0], [0], marker=marker, color="#444444", linestyle="none", label=implementation)
        for implementation, marker in implementation_markers.items()
    ]
    legend_workers = ax.legend(handles=worker_handles, title="Workers", loc="upper left")
    ax.add_artist(legend_workers)
    ax.legend(handles=implementation_handles, title="Implementation", loc="upper right")

    fig.tight_layout()
    fig.savefig(output_path, dpi=200)
    plt.close(fig)


def build_results_markdown(summary_rows: list[dict], datasets: list[str]) -> str:
    parts = [
        "# Node2Vec Benchmark Results",
        "",
        build_markdown_table(summary_rows),
        "",
        "## Plots",
        "",
    ]
    for dataset_name in datasets:
        parts.extend(
            [
                f"### {dataset_name}",
                "",
                f"![{dataset_name} runtime vs memory](./{plot_filename(dataset_name)})",
                "",
            ]
        )
    return "\n".join(parts).rstrip() + "\n"


def largest_phase_name(summary: dict) -> str:
    if not summary["phase_seconds"]:
        return "n/a"
    name, stats = max(summary["phase_seconds"].items(), key=lambda item: item[1]["mean"])
    return f"{name} ({stats['mean']:.3f}s)"


def normalize_summary_rows(summary_rows: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for row in summary_rows:
        updated = dict(row)
        updated.setdefault("status", "ok")
        updated.setdefault("largest_phase", largest_phase_name(updated))
        normalized.append(updated)
    return normalized


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", action="append")
    parser.add_argument("--implementation", action="append")
    parser.add_argument("--workers-set", default="1,8")
    parser.add_argument("--small-repeats", type=int, default=7)
    parser.add_argument("--large-repeats", type=int, default=2)
    parser.add_argument("--poll-seconds", type=float, default=0.05)
    parser.add_argument("--json-out", default=str(RESULTS_DIR / "benchmark_results.json"))
    parser.add_argument("--md-out", default=str(RESULTS_DIR / "benchmark_results.md"))
    parser.add_argument("--skip-missing", action="store_true")
    parser.add_argument("--keep-run-outputs", action="store_true")
    args = parser.parse_args()

    if not DATASETS_JSON.exists():
        raise FileNotFoundError(
            f"Dataset metadata not found at {DATASETS_JSON}. Run scripts/download_inputs.sh first."
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    RUN_OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    implementations = load_manifest()
    datasets = load_datasets()
    workers_set = parse_workers_set(args.workers_set)

    if args.implementation:
        selected = set(args.implementation)
        implementations = [impl for impl in implementations if impl["name"] in selected]

    if args.dataset:
        selected = set(args.dataset)
        datasets = [dataset for dataset in datasets if dataset["name"] in selected]

    runs: list[dict] = []
    warmed_up: set[tuple[str, int]] = set()
    karate_dataset = find_karate_dataset(datasets)

    for dataset in datasets:
        repeats = args.small_repeats if dataset["name"] == "karate" else args.large_repeats
        for implementation in implementations:
            impl_root, python_bin = implementation_paths(implementation)
            missing = not impl_root.exists() or (implementation["kind"] == "python" and not python_bin.exists())
            if missing and args.skip_missing:
                print(f"Skipping missing implementation setup for {implementation['name']}", flush=True)
                continue
            if missing:
                raise FileNotFoundError(
                    f"Implementation {implementation['name']} is not set up under {ARTIFACTS_DIR}. "
                    "Run scripts/setup_implementations.py first."
                )

            for workers in workers_set:
                warmup_key = (implementation["name"], workers)
                if warmup_key not in warmed_up:
                    if karate_dataset is not None:
                        maybe_warmup(build_run_spec(implementation, karate_dataset, workers, 0))
                    warmed_up.add(warmup_key)

                for repeat in range(1, repeats + 1):
                    spec = build_run_spec(implementation, dataset, workers, repeat)
                    result = run_once(spec, poll_seconds=args.poll_seconds)
                    result["repeat"] = repeat
                    runs.append(result)
                    print(
                        f"[{dataset['name']}] {implementation['name']} workers={workers} repeat={repeat}: "
                        f"status={result['status']}, "
                        f"{result['wall_clock_seconds']:.3f}s, peak RSS {format_bytes(result['peak_rss_bytes'])}",
                        flush=True,
                    )

    summaries: list[dict] = []
    summary_rows: list[dict] = []
    grouped_keys = sorted(
        {
            (run["dataset"], run["implementation"], run["workers"])
            for run in runs
        }
    )

    for dataset_name, implementation_name, workers in grouped_keys:
        selected = [
            run for run in runs
            if run["dataset"] == dataset_name and run["implementation"] == implementation_name and run["workers"] == workers
        ]
        successful = [run for run in selected if run["status"] == "ok"]
        if successful:
            phase_names = sorted({name for run in successful for name in run["phase_seconds"].keys()})
            phase_summary = {
                name: summarize([run["phase_seconds"][name] for run in successful if name in run["phase_seconds"]])
                for name in phase_names
            }
            embedding_rows = successful[0]["embedding_rows"]
            embedding_dim = successful[0]["embedding_dim"]
            largest_phase = None
        elif all(run["status"] == "oom" for run in selected):
            phase_summary = {}
            embedding_rows = None
            embedding_dim = None
            largest_phase = "oom"
        else:
            phase_summary = {}
            embedding_rows = None
            embedding_dim = None
            largest_phase = "failed"
        summary = {
            "dataset": dataset_name,
            "implementation": implementation_name,
            "workers": workers,
            "repeats": len(selected),
            "status": (
                "ok"
                if successful
                else "oom"
                if all(run["status"] == "oom" for run in selected)
                else "failed"
            ),
            "embedding_rows": embedding_rows,
            "embedding_dim": embedding_dim,
            "wall_clock_seconds": summarize([run["wall_clock_seconds"] for run in selected]),
            "peak_rss_bytes": summarize([run["peak_rss_bytes"] for run in selected]),
            "phase_seconds": phase_summary,
        }
        summary["largest_phase"] = largest_phase if largest_phase is not None else largest_phase_name(summary)
        summaries.append(summary)
        summary_rows.append(summary)

    output = {
        "params": COMMON_PARAMS,
        "runs": runs,
        "summaries": summaries,
    }
    json_out = Path(args.json_out)
    md_out = Path(args.md_out)
    json_out.write_text(json.dumps(output, indent=2) + "\n")
    dataset_names = sorted({row["dataset"] for row in summary_rows})
    for dataset_name in dataset_names:
        dataset_rows = [row for row in summary_rows if row["dataset"] == dataset_name]
        generate_dataset_plot(dataset_name, dataset_rows, RESULTS_DIR / plot_filename(dataset_name))
    md_out.write_text(build_results_markdown(summary_rows, dataset_names))

    if not args.keep_run_outputs:
        shutil.rmtree(RUN_OUTPUTS_DIR, ignore_errors=True)

    print("\nSummary")
    print(build_markdown_table(summary_rows))


if __name__ == "__main__":
    main()
