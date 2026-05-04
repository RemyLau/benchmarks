# Node2Vec Benchmark Results

| Dataset | Implementation | Workers | Repeats | Status | Mean total (s) | Total stdev (s) | Mean peak RSS | Largest phase |
|---|---|---:|---:|---|---:|---:|---:|---|
| ca_hepth | eliorc_node2vec | 1 | 2 | ok | 49.667 | 0.040 | 594.73 MB | embedding_training (37.323s) |
| ca_hepth | eliorc_node2vec | 8 | 2 | ok | 16.311 | 0.401 | 2.20 GB | embedding_training (8.725s) |
| ca_hepth | fastnode2vec | 1 | 2 | ok | 4.689 | 0.000 | 258.37 MB | embedding_training (4.141s) |
| ca_hepth | fastnode2vec | 8 | 2 | ok | 2.018 | 0.005 | 266.05 MB | embedding_training (1.410s) |
| ca_hepth | node2vec_c | 1 | 2 | ok | 17.268 | 0.008 | 34.62 MB | native_execution (17.186s) |
| ca_hepth | node2vec_c | 8 | 2 | ok | 20.876 | 0.099 | 35.79 MB | native_execution (20.786s) |
| ca_hepth | pecanpy | 1 | 2 | ok | 40.736 | 0.507 | 409.54 MB | embedding_training (33.390s) |
| ca_hepth | pecanpy | 8 | 2 | ok | 12.364 | 0.062 | 412.39 MB | embedding_training (7.278s) |
| karate | eliorc_node2vec | 1 | 7 | ok | 0.555 | 0.002 | 117.37 MB | transition_and_walk_generation (0.032s) |
| karate | eliorc_node2vec | 8 | 7 | ok | 1.672 | 0.027 | 1.08 GB | transition_and_walk_generation (0.972s) |
| karate | fastnode2vec | 1 | 7 | ok | 1.098 | 0.005 | 239.48 MB | embedding_training (0.570s) |
| karate | fastnode2vec | 8 | 7 | ok | 1.134 | 0.031 | 239.66 MB | embedding_training (0.566s) |
| karate | node2vec_c | 1 | 7 | ok | 0.071 | 0.003 | 7.39 MB | native_execution (0.010s) |
| karate | node2vec_c | 8 | 7 | ok | 0.060 | 0.002 | 7.43 MB | native_execution (0.022s) |
| karate | pecanpy | 1 | 7 | ok | 6.292 | 0.005 | 327.85 MB | transition_precompute (2.948s) |
| karate | pecanpy | 8 | 7 | ok | 6.226 | 0.045 | 328.84 MB | transition_precompute (2.902s) |
| string_human_ppi | node2vec_c | 1 | 1 | oom | 6.914 | 0.000 | 1.91 GB | oom |
| string_human_ppi | node2vec_c | 8 | 1 | oom | 6.893 | 0.000 | 1.91 GB | oom |

## Plots

### ca_hepth

![ca_hepth runtime vs memory](./ca_hepth_runtime_vs_memory.png)

### karate

![karate runtime vs memory](./karate_runtime_vs_memory.png)

### string_human_ppi

![string_human_ppi runtime vs memory](./string_human_ppi_runtime_vs_memory.png)
