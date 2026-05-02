| Case | Library | Repeats | Rows | Cols | Mean wall time (s) | Wall stdev (s) | Mean peak RSS | Peak RSS stdev |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| small | gtfparse | 7 | 10000 | 25 | 0.416 | 0.029 | 200.15 MB | 1.71 MB |
| small | polars_bio | 7 | 10000 | 26 | 0.358 | 0.024 | 233.79 MB | 162.67 KB |
| full | gtfparse | 1 | 7750154 | 26 | 53.779 | 0.000 | 20.35 GB | 0.00 B |
| full | polars_bio | 1 | 7750154 | 26 | 20.645 | 0.000 | 6.45 GB | 0.00 B |
