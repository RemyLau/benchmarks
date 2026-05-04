# Node2Vec CPU Benchmark

This benchmark compares several CPU-only `node2vec` implementations on two datasets:

- Karate club as the small benchmark.
- STRING v12.0 human PPI as the larger benchmark.

The benchmark tracks:

- End-to-end wall-clock runtime.
- Phase-level timing where the implementation exposes or can be wrapped with useful phases.
- Peak resident memory for the full process tree.
- Single-core and 8-core execution.

## Implementations

- `krishnanlab/PecanPy`
- `louisabraham/fastnode2vec`
- `eliorc/node2vec`
- `xgfs/node2vec-c`

Implementation pins and setup metadata live in `implementations.json`.

## Layout

- `data/`: Downloaded and normalized benchmark inputs.
- `results/`: Raw benchmark outputs and Markdown summaries.
- `scripts/`: Setup, dataset preparation, benchmark harness, and adapter code.

## Workflow

From this directory:

```bash
python scripts/setup_implementations.py
./scripts/download_inputs.sh
./scripts/run_benchmark.sh
```

Or directly:

```bash
python scripts/benchmark_node2vec.py --workers-set 1,8 --small-repeats 7 --large-repeats 2
```

## Notes

- Install, clone, build, and dataset download time are intentionally excluded from benchmark totals.
- The harness pins worker processes to either CPU `0` or CPUs `0-7`.
- Single-core runs are seeded for determinism where supported. Multi-core runs may still vary slightly for implementations that use concurrent embedding updates.
- `node2vec-c` requires a custom binary CSR input. This benchmark generates that format locally and reports conversion time separately.
- Each benchmark worker is capped at `32 GB` virtual memory. Runs that exceed the cap are killed and marked as `oom`.
