# GTF Reader Benchmark

This benchmark compares `gtfparse` and `polars_bio` when reading GTF files, using both wall-clock load time and peak resident memory.

## Layout

- `data/`: Input artifacts and derived metadata.
- `results/`: Saved benchmark outputs.
- `scripts/`: Benchmark and reproduction scripts.

## Files

- `scripts/benchmark_gtf_readers.py`: Benchmark harness. Runs each library in a fresh subprocess and samples peak RSS with `psutil`.
- `scripts/download_inputs.sh`: Downloads `gencode.v49.annotation.gtf.gz`, decompresses it, and derives a 10,000-record small test file.
- `scripts/run_benchmark.sh`: Re-runs the benchmark with the same settings used for the saved results.
- `results/benchmark_results.json`: Raw benchmark output.
- `results/benchmark_results.md`: Compact summary table.
- `data/gencode.v49.annotation.gtf.gz`: Downloaded GENCODE v49 archive.
- `data/gencode.v49.annotation.gtf`: Decompressed full GENCODE v49 annotation used for the final large test.
- `data/gencode.v49.annotation.small.gtf`: 10,000-record subset used for repeated small-file tests.

## Method

- Small-case benchmark: `gencode.v49.annotation.small.gtf` with 7 repeats.
- Full-case benchmark: `gencode.v49.annotation.gtf` with 1 repeat.
- Both libraries were asked to parse the same discovered GTF attribute keys so the comparison reflects equivalent work.
- Peak memory was measured from outside the worker process by sampling subprocess RSS, including child processes.

## Results

| Case | Library | Repeats | Rows | Cols | Mean wall time (s) | Wall stdev (s) | Mean peak RSS | Peak RSS stdev |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| small | gtfparse | 7 | 10000 | 25 | 0.416 | 0.029 | 200.15 MB | 1.71 MB |
| small | polars_bio | 7 | 10000 | 26 | 0.358 | 0.024 | 233.79 MB | 162.67 KB |
| full | gtfparse | 1 | 7750154 | 26 | 53.779 | 0.000 | 20.35 GB | 0.00 B |
| full | polars_bio | 1 | 7750154 | 26 | 20.645 | 0.000 | 6.45 GB | 0.00 B |

## Interpretation

- On the 10,000-record small file, `polars_bio` was about `1.16x` faster than `gtfparse`, but used about `1.17x` more memory.
- On the full GENCODE v49 file, `polars_bio` was about `2.60x` faster and used about `3.15x` less memory.
- The small-case column count differs slightly because `polars_bio` materialized one discovered attribute key as an all-null column, while `gtfparse` did not emit that absent attribute on the subset.
- For the large realistic workload, `polars_bio` was decisively better on both speed and memory in this environment.

## Reproduction

From this directory:

```bash
./scripts/download_inputs.sh
./scripts/run_benchmark.sh
```

Or directly:

```bash
python scripts/benchmark_gtf_readers.py --small-repeats 7 --full-repeats 1
```

## Environment Notes

- Python: `3.12.12`
- Libraries used during the benchmark:
  - `gtfparse==2.6.3`
  - `polars-bio==0.30.0`
