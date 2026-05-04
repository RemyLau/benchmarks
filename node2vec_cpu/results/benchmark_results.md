# Node2Vec Benchmark Results

| Dataset | Implementation | Workers | Repeats | Status | Mean total (s) | Total stdev (s) | Mean peak RSS | Largest phase |
|---|---|---:|---:|---|---:|---:|---:|---|
| karate | eliorc_node2vec | 1 | 7 | ok | 0.560 | 0.004 | 116.16 MB | transition_and_walk_generation (0.032s) |
| karate | eliorc_node2vec | 8 | 7 | ok | 1.685 | 0.044 | 1.07 GB | transition_and_walk_generation (0.993s) |
| karate | fastnode2vec | 1 | 7 | ok | 1.099 | 0.003 | 239.39 MB | embedding_training (0.574s) |
| karate | fastnode2vec | 8 | 7 | ok | 1.121 | 0.032 | 239.68 MB | embedding_training (0.557s) |
| karate | node2vec_c | 1 | 7 | ok | 0.073 | 0.003 | 7.42 MB | native_execution (0.009s) |
| karate | node2vec_c | 8 | 7 | ok | 0.063 | 0.002 | 7.48 MB | native_execution (0.024s) |
| karate | pecanpy | 1 | 7 | ok | 6.285 | 0.021 | 327.87 MB | transition_precompute (2.940s) |
| karate | pecanpy | 8 | 7 | ok | 6.218 | 0.029 | 328.79 MB | transition_precompute (2.884s) |
| string_human_ppi | eliorc_node2vec | 1 | 2 | oom | 1497.353 | 8.062 | 15.84 GB | oom |
| string_human_ppi | eliorc_node2vec | 8 | 2 | oom | 1400.874 | 27.196 | 15.31 GB | oom |
| string_human_ppi | fastnode2vec | 1 | 2 | ok | 12.513 | 0.185 | 1.84 GB | embedding_training (9.036s) |
| string_human_ppi | fastnode2vec | 8 | 2 | ok | 6.282 | 0.146 | 1.84 GB | embedding_training (2.686s) |
| string_human_ppi | node2vec_c | 1 | 2 | failed | 7.102 | 0.160 | 1.90 GB | failed |
| string_human_ppi | node2vec_c | 8 | 2 | failed | 6.931 | 0.090 | 1.89 GB | failed |
| string_human_ppi | pecanpy | 1 | 2 | ok | 293.345 | 2.545 | 887.26 MB | walk_generation (210.510s) |
| string_human_ppi | pecanpy | 8 | 2 | ok | 61.834 | 0.103 | 890.38 MB | walk_generation (37.070s) |

## Plots

### karate

![karate runtime vs memory](./karate_runtime_vs_memory.png)

### string_human_ppi

![string_human_ppi runtime vs memory](./string_human_ppi_runtime_vs_memory.png)
