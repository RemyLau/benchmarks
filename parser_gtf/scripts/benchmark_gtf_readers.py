import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RESULTS_DIR = ROOT_DIR / "results"


def parse_attributes_field(field: str) -> list[str]:
    keys: list[str] = []
    for part in field.split(";"):
        part = part.strip()
        if not part:
            continue
        key = part.split(" ", 1)[0].strip()
        if key:
            keys.append(key)
    return keys


def discover_attr_keys(path: Path) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    with path.open() as handle:
        for line in handle:
            if not line or line.startswith("#"):
                continue
            fields = line.rstrip("\n").split("\t")
            if len(fields) < 9:
                continue
            for key in parse_attributes_field(fields[8]):
                if key not in seen:
                    seen.add(key)
                    ordered.append(key)
    return ordered


def worker_read(lib: str, path: str, attr_keys: list[str]) -> dict:
    started = time.perf_counter()
    if lib == "gtfparse":
        import gtfparse

        df = gtfparse.read_gtf(
            path,
            expand_attribute_column=True,
            result_type="polars",
        )
    elif lib == "polars_bio":
        import polars_bio as pb

        df = pb.read_gtf(path, attr_fields=attr_keys)
    else:
        raise ValueError(f"Unsupported library: {lib}")

    elapsed = time.perf_counter() - started
    return {
        "rows": int(df.height),
        "cols": int(df.width),
        "elapsed_seconds": elapsed,
    }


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


def run_once(lib: str, path: Path, attr_keys: list[str], poll_seconds: float) -> dict:
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--lib",
        lib,
        "--path",
        str(path),
        "--attr-keys-json",
        json.dumps(attr_keys),
    ]

    started = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    ps_proc = psutil.Process(proc.pid)
    peak_rss = 0

    while proc.poll() is None:
        peak_rss = max(peak_rss, total_rss_bytes(ps_proc))
        time.sleep(poll_seconds)

    peak_rss = max(peak_rss, total_rss_bytes(ps_proc))
    stdout, stderr = proc.communicate()
    wall_clock = time.perf_counter() - started

    if proc.returncode != 0:
        raise RuntimeError(
            f"{lib} failed on {path} with code {proc.returncode}\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        )

    result = json.loads(stdout)
    result["wall_clock_seconds"] = wall_clock
    result["peak_rss_bytes"] = peak_rss
    result["stderr"] = stderr
    return result


def summarize(values: list[float]) -> dict:
    if len(values) == 1:
        return {
            "mean": values[0],
            "stdev": 0.0,
            "min": values[0],
            "max": values[0],
        }
    return {
        "mean": statistics.mean(values),
        "stdev": statistics.stdev(values),
        "min": min(values),
        "max": max(values),
    }


def format_bytes(num_bytes: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{num_bytes:.2f} B"


def build_markdown_table(rows: list[dict]) -> str:
    header = (
        "| Case | Library | Repeats | Rows | Cols | Mean wall time (s) | "
        "Wall stdev (s) | Mean peak RSS | Peak RSS stdev |\n"
        "|---|---|---:|---:|---:|---:|---:|---:|---:|"
    )
    lines = [header]
    for row in rows:
        lines.append(
            "| {case} | {library} | {repeats} | {rows} | {cols} | {wall_mean:.3f} | "
            "{wall_stdev:.3f} | {rss_mean} | {rss_stdev} |".format(
                case=row["case"],
                library=row["library"],
                repeats=row["repeats"],
                rows=row["rows"],
                cols=row["cols"],
                wall_mean=row["wall_clock_seconds"]["mean"],
                wall_stdev=row["wall_clock_seconds"]["stdev"],
                rss_mean=format_bytes(row["peak_rss_bytes"]["mean"]),
                rss_stdev=format_bytes(row["peak_rss_bytes"]["stdev"]),
            )
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--lib", choices=["gtfparse", "polars_bio"])
    parser.add_argument("--path")
    parser.add_argument("--attr-keys-json")
    parser.add_argument("--small-path", default=str(DATA_DIR / "gencode.v49.annotation.small.gtf"))
    parser.add_argument("--full-path", default=str(DATA_DIR / "gencode.v49.annotation.gtf"))
    parser.add_argument("--small-repeats", type=int, default=7)
    parser.add_argument("--full-repeats", type=int, default=1)
    parser.add_argument("--poll-seconds", type=float, default=0.05)
    parser.add_argument("--attr-cache", default=str(DATA_DIR / "gencode.v49.annotation.attr_keys.json"))
    parser.add_argument("--json-out", default=str(RESULTS_DIR / "benchmark_results.json"))
    parser.add_argument("--md-out", default=str(RESULTS_DIR / "benchmark_results.md"))
    args = parser.parse_args()

    if args.worker:
        result = worker_read(
            lib=args.lib,
            path=args.path,
            attr_keys=json.loads(args.attr_keys_json),
        )
        print(json.dumps(result))
        return

    full_path = Path(args.full_path)
    small_path = Path(args.small_path)
    attr_cache = Path(args.attr_cache)

    if attr_cache.exists():
        attr_keys = json.loads(attr_cache.read_text())
    else:
        attr_keys = discover_attr_keys(full_path)
        attr_cache.write_text(json.dumps(attr_keys, indent=2))

    runs: list[dict] = []
    cases = [
        {"name": "small", "path": small_path, "repeats": args.small_repeats},
        {"name": "full", "path": full_path, "repeats": args.full_repeats},
    ]

    for case in cases:
        for lib in ("gtfparse", "polars_bio"):
            lib_runs = []
            for run_idx in range(case["repeats"]):
                result = run_once(
                    lib=lib,
                    path=case["path"],
                    attr_keys=attr_keys,
                    poll_seconds=args.poll_seconds,
                )
                result["case"] = case["name"]
                result["library"] = lib
                result["run_index"] = run_idx + 1
                lib_runs.append(result)
                runs.append(result)
                print(
                    f"[{case['name']}] {lib} run {run_idx + 1}/{case['repeats']}: "
                    f"{result['wall_clock_seconds']:.3f}s, peak RSS {format_bytes(result['peak_rss_bytes'])}",
                    flush=True,
                )

    summaries: list[dict] = []
    for case_name in ("small", "full"):
        for lib in ("gtfparse", "polars_bio"):
            selected = [r for r in runs if r["case"] == case_name and r["library"] == lib]
            if not selected:
                continue
            summaries.append(
                {
                    "case": case_name,
                    "library": lib,
                    "repeats": len(selected),
                    "rows": selected[0]["rows"],
                    "cols": selected[0]["cols"],
                    "elapsed_seconds": summarize([r["elapsed_seconds"] for r in selected]),
                    "wall_clock_seconds": summarize([r["wall_clock_seconds"] for r in selected]),
                    "peak_rss_bytes": summarize([r["peak_rss_bytes"] for r in selected]),
                }
            )

    output = {
        "attr_keys_count": len(attr_keys),
        "attr_keys": attr_keys,
        "runs": runs,
        "summaries": summaries,
    }
    Path(args.json_out).write_text(json.dumps(output, indent=2))
    Path(args.md_out).write_text(build_markdown_table(summaries) + "\n")

    print("\nSummary")
    print(build_markdown_table(summaries))


if __name__ == "__main__":
    main()
