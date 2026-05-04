import argparse
import gzip
import json
import urllib.request
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
GENERATED_DIR = DATA_DIR / "generated"
DATASETS_JSON = DATA_DIR / "datasets.json"

STRING_HUMAN_PPI_URL = "https://stringdb-downloads.org/download/protein.links.v12.0/9606.protein.links.v12.0.txt.gz"


KARATE_EDGES: list[tuple[int, int]] = [
    (1, 2), (1, 3), (1, 4), (1, 5), (1, 6), (1, 7), (1, 8), (1, 9), (1, 11), (1, 12),
    (1, 13), (1, 14), (1, 18), (1, 20), (1, 22), (1, 32), (2, 3), (2, 4), (2, 8), (2, 14),
    (2, 18), (2, 20), (2, 22), (2, 31), (3, 4), (3, 8), (3, 9), (3, 10), (3, 14), (3, 28),
    (3, 29), (3, 33), (4, 8), (4, 13), (4, 14), (5, 7), (5, 11), (6, 7), (6, 11), (6, 17),
    (7, 17), (9, 31), (9, 33), (9, 34), (10, 34), (14, 34), (15, 33), (15, 34), (16, 33),
    (16, 34), (19, 33), (19, 34), (20, 34), (21, 33), (21, 34), (23, 33), (23, 34), (24, 26),
    (24, 28), (24, 30), (24, 33), (24, 34), (25, 26), (25, 28), (25, 32), (26, 32), (27, 30),
    (27, 34), (28, 34), (29, 32), (29, 34), (30, 33), (30, 34), (31, 33), (31, 34), (32, 33),
    (32, 34), (33, 34),
]


def write_edgelist(path: Path, edges: list[tuple[int, int]]) -> None:
    with path.open("w") as handle:
        for src, dst in edges:
            handle.write(f"{src}\t{dst}\n")


def write_csv(path: Path, edges: list[tuple[int, int]]) -> None:
    with path.open("w") as handle:
        handle.write("from,to,weight\n")
        for src, dst in edges:
            handle.write(f"{src},{dst},1.0\n")


def density(num_nodes: int, num_edges: int) -> float:
    if num_nodes < 2:
        return 0.0
    return (2.0 * num_edges) / (num_nodes * (num_nodes - 1))


def normalize_string_edges(raw_gz: Path) -> list[tuple[str, str]]:
    edges: set[tuple[int, int]] = set()
    with gzip.open(raw_gz, "rt") as handle:
        header = True
        for line in handle:
            line = line.strip()
            if not line:
                continue
            if header:
                header = False
                continue
            protein1, protein2, _score = line.split()
            src = protein1
            dst = protein2
            if src == dst:
                continue
            edge = (src, dst) if src < dst else (dst, src)
            edges.add(edge)
    return sorted(edges)


def write_dataset(
    name: str,
    edges: list[tuple[str, str]] | list[tuple[int, int]],
    source: str,
    description: str,
) -> dict:
    dataset_dir = GENERATED_DIR / name
    dataset_dir.mkdir(parents=True, exist_ok=True)

    edg_path = dataset_dir / f"{name}.edg"
    csv_path = dataset_dir / f"{name}.csv"
    write_edgelist(edg_path, edges)
    write_csv(csv_path, edges)

    nodes = sorted({node for edge in edges for node in edge})
    return {
        "name": name,
        "description": description,
        "source": source,
        "graph_kind": "undirected_unweighted",
        "num_nodes": len(nodes),
        "num_edges": len(edges),
        "density": density(len(nodes), len(edges)),
        "paths": {
            "edg": str(edg_path),
            "csv": str(csv_path),
        },
    }


def maybe_download(url: str, target: Path) -> None:
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {url} -> {target}", flush=True)
    urllib.request.urlretrieve(url, target)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)

    if args.force and DATASETS_JSON.exists():
        DATASETS_JSON.unlink()

    string_gz = RAW_DIR / "9606.protein.links.v12.0.txt.gz"
    maybe_download(STRING_HUMAN_PPI_URL, string_gz)

    karate = write_dataset(
        name="karate",
        edges=KARATE_EDGES,
        source="Embedded Zachary karate club edge list",
        description="Small benchmark graph based on Zachary's karate club network.",
    )

    string_human_edges = normalize_string_edges(string_gz)
    string_human = write_dataset(
        name="string_human_ppi",
        edges=string_human_edges,
        source=STRING_HUMAN_PPI_URL,
        description="STRING v12.0 human protein-protein interaction network.",
    )

    DATASETS_JSON.write_text(json.dumps({"datasets": [karate, string_human]}, indent=2) + "\n")
    print(f"Wrote dataset metadata to {DATASETS_JSON}")


if __name__ == "__main__":
    main()
