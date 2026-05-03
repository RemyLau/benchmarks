import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path


def read_spec(path: str) -> dict:
    return json.loads(Path(path).read_text())


def _phase_result(spec: dict, phase_seconds: dict[str, float], rows: int, dim: int) -> dict:
    return {
        "implementation": spec["implementation"]["name"],
        "dataset": spec["dataset"]["name"],
        "workers": spec["workers"],
        "phase_seconds": phase_seconds,
        "embedding_rows": rows,
        "embedding_dim": dim,
        "success": True,
    }


def _read_edgelist(path: str) -> list[tuple[str, str]]:
    edges: list[tuple[str, str]] = []
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            src, dst = line.split("\t")
            edges.append((src, dst))
    return edges


def _write_bcsr(input_edg: str, output_path: str) -> tuple[int, int]:
    adjacency: dict[int, set[int]] = {}
    nodes: set[int] = set()

    with open(input_edg) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            src_str, dst_str = line.split("\t")
            src = int(src_str)
            dst = int(dst_str)
            if src == dst:
                continue
            adjacency.setdefault(src, set()).add(dst)
            adjacency.setdefault(dst, set()).add(src)
            nodes.add(src)
            nodes.add(dst)

    ordered_nodes = sorted(nodes)
    node_to_idx = {node: idx for idx, node in enumerate(ordered_nodes)}
    offsets: list[int] = []
    neighbors: list[int] = []

    for node in ordered_nodes:
        offsets.append(len(neighbors))
        mapped = sorted(node_to_idx[nbr] for nbr in adjacency.get(node, set()))
        neighbors.extend(mapped)

    with open(output_path, "wb") as handle:
        handle.write(b"XGFS")
        handle.write(struct.pack("<q", len(ordered_nodes)))
        handle.write(struct.pack("<q", len(neighbors)))
        handle.write(struct.pack(f"<{len(offsets)}i", *offsets))
        handle.write(struct.pack(f"<{len(neighbors)}i", *neighbors))

    return len(ordered_nodes), len(neighbors) // 2


def run_eliorc(spec: dict) -> dict:
    import networkx as nx
    from node2vec import Node2Vec

    params = spec["params"]
    data_path = spec["dataset"]["paths"]["edg"]

    start = time.perf_counter()
    graph = nx.read_edgelist(data_path, delimiter="\t", nodetype=int, data=False, create_using=nx.Graph())
    graph_load = time.perf_counter() - start

    start = time.perf_counter()
    model = Node2Vec(
        graph,
        dimensions=params["dimensions"],
        walk_length=params["walk_length"],
        num_walks=params["num_walks"],
        p=params["p"],
        q=params["q"],
        workers=spec["workers"],
        quiet=True,
        seed=params["seed"],
    )
    transition_and_walk_generation = time.perf_counter() - start

    start = time.perf_counter()
    word2vec = model.fit(
        window=params["window_size"],
        min_count=1,
        batch_words=4,
        epochs=params["epochs"],
        workers=spec["workers"],
    )
    embedding_training = time.perf_counter() - start

    return _phase_result(
        spec,
        {
            "graph_load": graph_load,
            "transition_and_walk_generation": transition_and_walk_generation,
            "embedding_training": embedding_training,
        },
        rows=len(word2vec.wv),
        dim=word2vec.wv.vector_size,
    )


def run_fastnode2vec(spec: dict) -> dict:
    from fastnode2vec import Graph, Node2Vec

    params = spec["params"]
    edges = _read_edgelist(spec["dataset"]["paths"]["edg"])

    start = time.perf_counter()
    graph = Graph(edges, directed=False, weighted=False, verbose=False, number_of_edges=len(edges))
    graph_load = time.perf_counter() - start

    start = time.perf_counter()
    model = Node2Vec(
        graph,
        dim=params["dimensions"],
        walk_length=params["walk_length"],
        window=params["window_size"],
        p=params["p"],
        q=params["q"],
        workers=spec["workers"],
        seed=params["seed"],
    )
    model.train(epochs=params["epochs"], verbose=False)
    embedding_training = time.perf_counter() - start

    return _phase_result(
        spec,
        {
            "graph_load": graph_load,
            "embedding_training": embedding_training,
        },
        rows=len(model.wv),
        dim=model.wv.vector_size,
    )


def _pecanpy_mode_for_dataset(dataset: dict) -> str:
    if dataset["name"] == "karate":
        return "PreComp"
    return "SparseOTF"


def run_pecanpy(spec: dict) -> dict:
    from gensim.models import Word2Vec
    from pecanpy import pecanpy as pecanpy_module

    params = spec["params"]
    mode_name = _pecanpy_mode_for_dataset(spec["dataset"])
    mode_cls = getattr(pecanpy_module, mode_name)
    graph = mode_cls(
        p=params["p"],
        q=params["q"],
        workers=spec["workers"],
        verbose=False,
        random_state=params["seed"],
    )

    start = time.perf_counter()
    graph.read_edg(spec["dataset"]["paths"]["edg"], weighted=False, directed=False, delimiter="\t")
    graph_load = time.perf_counter() - start

    start = time.perf_counter()
    graph.preprocess_transition_probs()
    transition_precompute = time.perf_counter() - start

    start = time.perf_counter()
    walks = graph.simulate_walks(num_walks=params["num_walks"], walk_length=params["walk_length"])
    walk_generation = time.perf_counter() - start

    start = time.perf_counter()
    model = Word2Vec(
        walks,
        vector_size=params["dimensions"],
        window=params["window_size"],
        sg=1,
        min_count=0,
        workers=spec["workers"],
        epochs=params["epochs"],
        seed=params["seed"],
    )
    embedding_training = time.perf_counter() - start

    return _phase_result(
        spec,
        {
            "graph_load": graph_load,
            "transition_precompute": transition_precompute,
            "walk_generation": walk_generation,
            "embedding_training": embedding_training,
        },
        rows=len(model.wv),
        dim=model.wv.vector_size,
    )


def run_node2vec_c(spec: dict) -> dict:
    impl_root = Path(spec["implementation_root"])
    binary = impl_root / "src" / "node2vec"
    if not binary.exists():
        raise FileNotFoundError(f"Expected native binary at {binary}")

    params = spec["params"]
    output_dir = Path(spec["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    bcsr_path = output_dir / f"{spec['dataset']['name']}.bcsr"
    emb_path = output_dir / f"{spec['dataset']['name']}.emb.bin"

    try:
        start = time.perf_counter()
        num_nodes, _ = _write_bcsr(spec["dataset"]["paths"]["edg"], str(bcsr_path))
        input_conversion = time.perf_counter() - start

        command = [
            str(binary),
            "-input", str(bcsr_path),
            "-output", str(emb_path),
            "-threads", str(spec["workers"]),
            "-dim", str(params["dimensions"]),
            "-nwalks", str(params["num_walks"]),
            "-walklen", str(params["walk_length"]),
            "-window", str(params["window_size"]),
            "-nsamples", str(params["negative_samples"]),
            "-p", str(params["p"]),
            "-q", str(params["q"]),
            "-seed", str(params["seed"]),
            "-verbose", "0",
        ]

        env = os.environ.copy()
        env["OMP_NUM_THREADS"] = str(spec["workers"])

        started = time.perf_counter()
        proc = subprocess.run(command, check=True, capture_output=True, text=True, env=env)
        native_execution = time.perf_counter() - started

        stdout = proc.stdout + "\n" + proc.stderr
        match = re.search(r"Calculations took ([0-9.]+) s to run", stdout)
        reported = float(match.group(1)) if match else native_execution

        return _phase_result(
            spec,
            {
                "input_conversion": input_conversion,
                "native_execution": native_execution,
                "native_reported": reported,
            },
            rows=num_nodes,
            dim=params["dimensions"],
        )
    finally:
        for path in (bcsr_path, emb_path):
            path.unlink(missing_ok=True)
        if output_dir.exists() and not any(output_dir.iterdir()):
            shutil.rmtree(output_dir, ignore_errors=True)


def run_spec(spec: dict) -> dict:
    name = spec["implementation"]["name"]
    if name == "eliorc_node2vec":
        return run_eliorc(spec)
    if name == "fastnode2vec":
        return run_fastnode2vec(spec)
    if name == "pecanpy":
        return run_pecanpy(spec)
    if name == "node2vec_c":
        return run_node2vec_c(spec)
    raise ValueError(f"Unsupported implementation: {name}")


def main(argv: list[str]) -> None:
    spec = read_spec(argv[1])
    print(json.dumps(run_spec(spec)))


if __name__ == "__main__":
    main(sys.argv)
