# Flow 参考资料与原文下载

建议先看 Mooncake 与 Nuska，再对照 Direct 压测循环 L227–271、TokenSim 和 SimGrid。只有观察到共享资源上的并发进度，再选拥塞控制或整组调度论文。

[下载公开参考资料包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/Flow-references.zip) · [返回方案](README.md) · [Direct 实机基准](benchmark-guide.md)

解压后打开 `index.html`，可离线查看包内文件。无法确认全文再分发范围的文献与网页，可通过原站链接阅读。每项校验值见包内清单。

## 论文

| 原站下载或阅读 | 关注点 | 公开包 |
|---|---|---|
| [Mooncake: Trading More Storage for Less Computation – A KVCache-centric Architecture for Serving LLM Chatbot](https://www.usenix.org/system/files/fast25-qin.pdf) | KV 缓存池架构与请求轨迹，先看图 3 和第 3 节。 | 原站链接 |
| [P/D-Serve: Serving Disaggregated Large Language Model at Scale](https://arxiv.org/pdf/2408.08147) | 整批与逐层传输如何比较，重点看第 3.6 节。 | 已收录 |
| [Nuska: Stage-Aware Communication Scheduling for Disaggregated LLM Serving](https://arxiv.org/pdf/2603.17456v2) | 不同推理阶段如何安排通信，先读第 5–6 节。 | 原站链接 |
| [NetKV: Network-Aware Decode Instance Selection for Disaggregated LLM Inference](https://arxiv.org/pdf/2606.03910v1) | 把网络负载纳入解码实例选择。 | 原站链接 |
| [DualPath: Breaking the Storage Bandwidth Bottleneck in Agentic LLM Inference](https://arxiv.org/pdf/2602.21548) | 缓存存储与主机资源如何影响传输。 | 原站链接 |
| [Congestion Control for Large-Scale RDMA Deployments](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/08/dcqcn-sigcomm15.pdf) | RoCE 拥塞反馈与速率控制，适合包级模型对照。 | 原站链接 |
| [Cost-Efficient Large Language Model Serving for Multi-turn Conversations with CachedAttention](https://www.usenix.org/system/files/atc24-gao-bin-cost.pdf) | 多轮对话的缓存层次与复用。 | 原站链接 |
| [Efficient Coflow Scheduling with Varys](https://www.mosharaf.com/wp-content/uploads/varys-sigcomm14.pdf) | 已知流大小时，如何围绕整组到齐调度。 | 原站链接 |
| [Efficient Coflow Scheduling Without Prior Knowledge](https://www.mosharaf.com/wp-content/uploads/aalo-sigcomm15.pdf) | 没有流大小先验时如何调度。 | 原站链接 |

## 技术文档

| 原站下载或阅读 | 关注点 | 公开包 |
|---|---|---|
| [KVBench](https://docs.nvidia.com/nixl/user-guide/benchmarking-nixl/kv-bench/) | 官方技术文档 | 原站链接 |
| [KVBench Commands and Examples](https://docs.nvidia.com/nixl/user-guide/benchmarking-nixl/kv-bench/using-kv-bench/) | 官方技术文档 | 原站链接 |
| [NIXLBench Usage and Troubleshooting](https://docs.nvidia.com/nixl/user-guide/benchmarking-nixl/nixl-bench/using-nixl-bench/) | 官方技术文档 | 原站链接 |
| [HiCache System Design and Optimization](https://docs.sglang.io/docs/advanced_features/hicache_design) | 官方技术文档 | 原站链接 |
| [Mooncake KVCache Storage Benchmark](https://kvcache-ai.github.io/Mooncake/performance/mooncake/storage-benchmark.html) | 官方技术文档 | 原站链接 |
| [DOCA Core](https://networking-docs.nvidia.com/doca/archive/3-6-1/doca-core) | 官方技术文档 | 原站链接 |
| [The SimGrid models](https://simgrid.org/doc/latest/Models.html) | 官方技术文档 | 原站链接 |
| [C++ Platforms](https://simgrid.org/doc/latest/Platform_cpp.html) | 官方技术文档 | 原站链接 |

## Mooncake

| 原站下载或阅读 | 关注点 | 公开包 |
|---|---|---|
| [Mooncake-FAST25.pdf](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/Mooncake-FAST25.pdf) | FAST25-release/Mooncake-FAST25.pdf | 原站链接 |
| [README.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/README.md) | FAST25-release/README.md | 原站链接 |
| [mooncake_trace.jsonl](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/arxiv-trace/mooncake_trace.jsonl) | FAST25-release/arxiv-trace/mooncake_trace.jsonl | 原站链接 |
| [conversation_trace.jsonl](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/traces/conversation_trace.jsonl) | FAST25-release/traces/conversation_trace.jsonl | 原站链接 |
| [synthetic_trace.jsonl](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/traces/synthetic_trace.jsonl) | FAST25-release/traces/synthetic_trace.jsonl | 原站链接 |
| [toolagent_trace.jsonl](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/traces/toolagent_trace.jsonl) | FAST25-release/traces/toolagent_trace.jsonl | 原站链接 |
| [LICENSE-APACHE](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/LICENSE-APACHE) | LICENSE-APACHE | 已收录 |
| [transfer-engine.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/api-reference/cpp/transfer-engine.md) | docs/source/api-reference/cpp/transfer-engine.md | 已收录 |
| [ascend_direct_transport.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/design/transfer-engine/ascend_direct_transport.md) | docs/source/design/transfer-engine/ascend_direct_transport.md | 已收录 |
| [index.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/design/transfer-engine/index.md) | docs/source/design/transfer-engine/index.md | 原站链接 |
| [storage-benchmark.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/performance/mooncake/storage-benchmark.md) | docs/source/performance/mooncake/storage-benchmark.md | 已收录 |
| [tebench.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/performance/mooncake/tebench.md) | docs/source/performance/mooncake/tebench.md | 已收录 |
| [store_kv_bench.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.md) | mooncake-store/benchmarks/store_kv_bench.md | 已收录 |
| [main.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/main.cpp) | mooncake-transfer-engine/benchmark/main.cpp | 已收录 |
| [te_backend.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp) | mooncake-transfer-engine/benchmark/te_backend.cpp | 已收录 |
| [CMakeLists.txt](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/CMakeLists.txt) | mooncake-transfer-engine/example/CMakeLists.txt | 已收录 |
| [transfer_engine_ascend_direct_perf.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp) | mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp | 已收录 |
| [transfer_engine_ascend_perf.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_perf.cpp) | mooncake-transfer-engine/example/transfer_engine_ascend_perf.cpp | 已收录 |
| [transfer_engine_bench.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_bench.cpp) | mooncake-transfer-engine/example/transfer_engine_bench.cpp | 已收录 |
| [multi_transport.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp) | mooncake-transfer-engine/src/multi_transport.cpp | 已收录 |
| [ascend_direct_transport.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp) | mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp | 已收录 |
| [slice_dispatcher.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp) | mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp | 已收录 |
| [sync_transfer_executor.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp) | mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp | 已收录 |
| [transfer_executor_base.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp) | mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp | 已收录 |

## 开源实现

| 原站下载或阅读 | 关注点 | 公开包 |
|---|---|---|
| [TokenSim · LICENSE](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/LICENSE) | TokenSim/LICENSE | 已收录 |
| [TokenSim · NOTICE](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/NOTICE) | TokenSim/NOTICE | 已收录 |
| [TokenSim · mooncake.py](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/TokenSim/kv_transfer/connectors/mooncake.py) | TokenSim/TokenSim/kv_transfer/connectors/mooncake.py | 已收录 |
| [TokenSim · mooncake_store.py](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/TokenSim/kv_transfer/connectors/mooncake_store.py) | TokenSim/TokenSim/kv_transfer/connectors/mooncake_store.py | 已收录 |
| [TokenSim · transfer_engine.py](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/TokenSim/mooncake/transfer_engine.py) | TokenSim/TokenSim/mooncake/transfer_engine.py | 已收录 |
| [TokenSim · kv-storage.md](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/docs/guides/kv-storage.md) | TokenSim/docs/guides/kv-storage.md | 已收录 |
| [HPCC · LICENSE](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/LICENSE) | HPCC/simulation/LICENSE | 已收录 |
| [HPCC · README.md](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/README.md) | HPCC/simulation/README.md | 已收录 |
| [HPCC · config_doc.txt](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/mix/config_doc.txt) | HPCC/simulation/mix/config_doc.txt | 已收录 |
| [HPCC · third.cc](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/scratch/third.cc) | HPCC/simulation/scratch/third.cc | 已收录 |
| [HPCC · rdma-client-helper.cc](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/src/applications/helper/rdma-client-helper.cc) | HPCC/simulation/src/applications/helper/rdma-client-helper.cc | 原站链接 |
| [HPCC · rdma-client.cc](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/src/applications/model/rdma-client.cc) | HPCC/simulation/src/applications/model/rdma-client.cc | 原站链接 |
| [perftest · COPYING](https://github.com/linux-rdma/perftest/blob/c97c041954c86ff2118506ef8d6c0a9c455326f6/COPYING) | perftest/COPYING | 已收录 |
| [perftest · README](https://github.com/linux-rdma/perftest/blob/c97c041954c86ff2118506ef8d6c0a9c455326f6/README) | perftest/README | 已收录 |
| [perftest · perftest_resources.c](https://github.com/linux-rdma/perftest/blob/c97c041954c86ff2118506ef8d6c0a9c455326f6/src/perftest_resources.c) | perftest/src/perftest_resources.c | 已收录 |
| [CoflowSim · README.md](https://github.com/coflow/coflowsim/blob/b61f209fbd8585d23e515d1ba0eb10694c327aa6/README.md) | CoflowSim/README.md | 原站链接 |
| [CoflowSim · CoflowSim.java](https://github.com/coflow/coflowsim/blob/b61f209fbd8585d23e515d1ba0eb10694c327aa6/src/main/java/coflowsim/CoflowSim.java) | CoflowSim/src/main/java/coflowsim/CoflowSim.java | 原站链接 |
| [CoflowSim · CoflowSimulator.java](https://github.com/coflow/coflowsim/blob/b61f209fbd8585d23e515d1ba0eb10694c327aa6/src/main/java/coflowsim/simulators/CoflowSimulator.java) | CoflowSim/src/main/java/coflowsim/simulators/CoflowSimulator.java | 原站链接 |
| [CoflowSim · CoflowSimulatorDark.java](https://github.com/coflow/coflowsim/blob/b61f209fbd8585d23e515d1ba0eb10694c327aa6/src/main/java/coflowsim/simulators/CoflowSimulatorDark.java) | CoflowSim/src/main/java/coflowsim/simulators/CoflowSimulatorDark.java | 原站链接 |
| [CoflowSim · FlowSimulator.java](https://github.com/coflow/coflowsim/blob/b61f209fbd8585d23e515d1ba0eb10694c327aa6/src/main/java/coflowsim/simulators/FlowSimulator.java) | CoflowSim/src/main/java/coflowsim/simulators/FlowSimulator.java | 原站链接 |
| [CoflowSim · Simulator.java](https://github.com/coflow/coflowsim/blob/b61f209fbd8585d23e515d1ba0eb10694c327aa6/src/main/java/coflowsim/simulators/Simulator.java) | CoflowSim/src/main/java/coflowsim/simulators/Simulator.java | 原站链接 |

论文著作权归各自作者或出版方。P/D-Serve 由 Yibo Jin 等撰写，按 CC BY 4.0 提供，PDF 未经修改。Mooncake 源文件、TokenSim 选用文件、HPCC 仿真代码和 perftest 均保留上游文件及对应许可。示例参数来自公开项目。源码按引用选取，不构成可编译的完整工程。
