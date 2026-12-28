# Mooncake 相关的流量建模与仿真实践

**选型判断**　先分别建模直传、Store 访问和模型执行，再把它们连接到共享资源。公开项目中可直接借用请求分布、批量传输压测方法和离散事件建模思路。没有证据表明某个现成工具在默认设置下就能精确复现指定的昇腾软件与硬件组合。

## 1　源码包中的三套负载能提供什么

Mooncake 的 [FAST’25 论文 §3.1 与图 3](https://www.usenix.org/system/files/fast25-qin.pdf#page=5) 描述一种典型流程。预填充端先从远端 CPU 内存复用前缀，再进行增量计算。逐层传输可以与计算重叠，解码端先在 CPU 内存接收缓存。这个案例支持把前缀读、计算、外送及解码准入拆成独立事件。它不能证明其他连接器也使用相同的落点和屏障。

按 [FAST25-release 官方说明](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release/README.md)，优先用 `traces/` 下的三个文件。以下数字由本次对 Mooncake v0.3.13-rc1 固定源码归档逐行统计得到，输入长度按最近秩法取分位数。

| 请求轨迹 | 请求数 | 相对时间范围，毫秒 | 输入词元 P50 | 输入词元 P95 |
|---|---:|---:|---:|---:|
| conversation_trace.jsonl | 12,031 | 0–3,536,999 | 6,909 | 39,552 |
| toolagent_trace.jsonl | 23,608 | 0–3,536,999 | 6,346 | 26,114 |
| synthetic_trace.jsonl | 3,993 | 0–1,022,025 | 11,587 | 49,009 |

三份轨迹共 39,632 条。每条都包含 `timestamp`、`input_length`、`output_length`、`hash_ids`。前两份来自在线请求采样，第三份由公开数据合成，使用泊松到达。三个文件内均未检出时间戳倒序。可用 Python 3.10+ 和 [trace_audit.py](trace_audit.py) 离线复算，命令为 `python trace_audit.py source-review-r1.zip`。脚本也接受原始的 Mooncake tar.gz，运行前按固定摘要检查版本，仅输出汇总。

**转换为传输事件时必须补充的信息**

- 到达时刻按相对毫秒回放。做压力扫描时可将所有相邻间隔同乘一个系数，保留同一时间窗内的突发结构。压缩后应报告新到达率、积压和排空时间。
- 哈希粒度为 512 个 token。相同标识说明有复用可能，实际命中还要看副本何时发布、是否驻留、是否过期。不能从一个 512-token 哈希恢复 32 个独立的 16-token 哈希。若需模拟 16-token 粒度，应明确采用保守映射或单独合成细粒度数据。
- 数据量优先取同配置实际层缓冲长度之和。缺少实测时用声明的模型结构及布局参数估算，再按传输方向、目标、副本和命中情况拆分。多头、分片、MLA、量化、填充可能改变字节数。
- 请求到达、某层数据就绪、后端提交、传输完成、Store 可读、消费计算恢复是不同事件。轨迹没有给出后五项，也没有 QP、端口、拥塞、锁或真实链路时序。不能把它当作 RDMA 抓包记录。

## 2　公开工程与论文怎样做

| 证据 | 已核实的做法 | 本项目可借鉴的部分 | 不能直接推导的结论 |
|---|---|---|---|
| [Mooncake · FAST’25](https://www.usenix.org/conference/fast25/presentation/qin) | 结合缓存分布、负载与推理时延目标做调度 | 分离命中读取、增量计算、逐层外送及完成依赖 | 论文的端到端结果不能换算成指定设备上的单流吞吐 |
| [SGLang · HiCache 系统设计](https://docs.sglang.io/docs/advanced_features/hicache_design) | 可与 Mooncake TE 的 P/D 部署结合。可分别在预填充和解码端启用缓存，解码输出可回写 L3，支持立即、选择性、驱逐时回写 | 将直传与读写存储作为分别可开的流量来源，给回写增加触发条件和粒度 | 启用回写不代表每生成一个 token 就发出一次网络写，也不证明 vLLM 具有同样行为 |
| [Mooncake Store KV benchmark](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.md#L1-L65) | 支持确定性键、预填对象、写后读校验、读取既有对象与写入新对象，支持普通缓冲和注册缓冲 | 先验正确性，再分离纯读、纯写和混合读写。预填阶段与计量阶段分开 | 工具列出的对象读写接口不能完整覆盖逐层范围写会话和组末提交 |
| [Mooncake KVCache Storage Benchmark](https://kvcache-ai.github.io/Mooncake/performance/mooncake/storage-benchmark.html) | 按访问时间回放请求并按前缀命中构造读写负载 | 重用轨迹解析和时间缩放思路 | 文件或磁盘 I/O 结果不能校准 NPU 到主机 DRAM 的 RDMA 吞吐 |
| [TokenSim 连接器设计](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/docs/guides/kv-storage.md#L76-L145) | 分开模拟 P/D 交接、共享前缀存储与多级存储，区分嵌入式和独立存储节点 | 用统一的传输计划表达源和目的、块、字节、请求与就绪事件。保留每种连接器的逻辑差异 | 不能直接将现成连接器命名对应到特定版本的真实调度队列或锁 |
| [NetKV 预印本 §VI–VII](https://arxiv.org/html/2606.03910v1) | 用 Mooncake 请求轨迹、离散事件和按链路最大最小公平分配研究解码节点选择。流到达或结束时重算共享带宽，按 ECMP 建模路径 | 扩展多个 P、D、机架与路径时可复用事件模型，比较按负载、命中和拥塞路由 | 作者未用真实 GPU 集群验证。每个请求映射为四条流是其 TP=4 的建模选择。只有一个 D 时不能靠切换 D 获得收益 |

## 3　最值得复用的工具与关键限制

### Mooncake tebench 的独立传输基线

固定提交为 `e5598b0992cc258b06d22f24d875480e8931a28e`。本次核对了该版 [tebench 使用说明](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/performance/mooncake/tebench.md) 和对应实现。

1. **地址和并发。** 一个目标端提供存储段，由发起端做读写。扫描块大小、批大小和提交线程数。固定版 [classic 后端 L388–425](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp#L388-L425) 一次构造若干请求并提交，随后轮询到整批完成才返回。因此单线程内多个批次没有独立在途窗口，批内请求仍可能并行。该入口使用 `submitTransfer`，与 Store 范围路径的 `submitScatter` 有差异。
2. **发起节奏。** [main.cpp L78–88、L139–207](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/main.cpp#L78-L207) 显示计量循环里每次 runSingleTransfer 前按配置节流。设置非零间隔时，classic 的 mix 轮次在写和读前分别执行 paceRequest，顺序为先写后读。若要按固定外部到达时间发出多类并行任务，需要独立的事件生成器和队列，否则等待变长时发起速率也会下降。
3. **混合尺寸和指标。** [工作负载与 QoS 选项](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/performance/mooncake/tebench.md#L104-L198) 支持按类别划分线程，`workload_classes_json` 可指定不同块尺寸和批大小。以各类单独运行的吞吐作为混跑隔离度参照，另外记录各类批次的 P99、批次 SLO 达标率和有效吞吐，不能用它们替代推理请求时延。SLO 阈值只负责评价。非默认 intent 或 deadline 的后端检查见 [main.cpp L335–361](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/main.cpp#L335-L361)，不能将 TENT 的调度标签直接归给传统 TE。
4. **昇腾适配。** [classic 后端 L156–193](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp#L156-L193) 的 VRAM 分支受 CUDA 或 SUNRISE 构建条件约束。不能承诺原样运行即可得到昇腾 HBM 到 Host RAM 的同路径结果。应复用评测方法，在目标运行环境单独验证缓冲分配、注册、协议、传输方向与选中后端。

### TokenSim 的传输计划接口

固定提交 `1bdbd99529510497ed9d3078b3d8ae34c2e2d41d` 中，[MooncakeConnector L48–94](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/TokenSim/kv_transfer/connectors/mooncake.py#L48-L94) 把多个请求的块数、请求 ID、源和目的 worker、字节数及拓扑保存在同一份传输计划里。[MooncakeStoreConnector L11–24](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/TokenSim/kv_transfer/connectors/mooncake_store.py#L11-L24) 根据布局选择存储模型。

[TE 局部估时 L25–65](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/TokenSim/mooncake/transfer_engine.py#L25-L65) 使用固定开销和有效带宽估计单次搬运耗时。仅复制该公式会漏掉同时到达的其他传输。若采用此项目，应检查所选连接器是否真正进入共享网络服务，避免既在连接器扣足固定传输时间，又在网络模型重复计算同一段服务时间。

对照限制　TokenSim 示例用 worker ID 判断位置，必须按真实主机重新归类，同机的不同 worker 不应直接算跨机。其 grouped 模式有单节点、PP=1 和单副本等前提。NetKV 的成本函数假设完整 KV 到齐后进入首次 D 计算，逐层协议需重新验证消费条件。论文也有包级对照，不能直接采用其延迟常数。

## 4　对本周方案的输入

- 将 P/D 直传、P 写 Store、P 从 Store 读取、D 写 Store 分成四类可独立启停的传输需求。整批与逐层是直传的两种方式。D 读 Store 是一个独立的扩展选项。
- 分开记录发起方和数据方向。P 读取远端副本时数据返回 P，可能主要使用反向链路。若 D 与 Store 同机，D 的回写优先建模为本机资源需求，是否占用网络取决于实际路由。不要默认四类工作同时挤占同一方向的网卡带宽。
- 支持按层就绪、分批、在途窗口、互斥锁、端口和本机拷贝资源。每次新任务到达、资源释放或传输完成时更新剩余字节，再按可用资源分配速率。保留端点条件和 per-rank 路由，暂不把一个切片等同于一个网卡流。
- 用同一份到达轨迹和缓存初态比较先到先服务、分流公平、加权和优先级策略。先检查零重叠、并发、全双工和本地旁路是否符合预期，再对比关键传输等待、业务完成时间和低优先级尾部受损。只有多个片段确实共享下游到齐门槛时才合成一组。
- 先以单链路解析结果和真实小规模传输观测校准，再扩展多 P 多 D 和独立存储节点。未在目标设备运行前，所有时间均应标为假设或仿真值。

**复核范围**　本次完成了三套原始轨迹统计、固定版本源码和一手文献核对。未执行 tebench、TokenSim、端到端服务或设备压测。源码与文档能说明工具的能力与前提，不能代替被测环境的链路和性能证据。

