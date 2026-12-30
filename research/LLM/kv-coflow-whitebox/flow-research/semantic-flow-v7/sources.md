# 批次复核、实验约束与源码定位

## 一　两笔请求是否只剩一个结果

一次提交、多个搬运条目、底层可单独派发的工作、业务请求完成是四个计数。下表针对逐层直传，固定每个请求产生两个地址项。除指定例外，均为末层且对应请求已满足分块完成条件。

| 测试输入 | 每次同步写的地址项数 | 在原函数里观测到的先后关系 |
|---|---|---|
| 只有 A | 2 | 写返回，回调 A |
| A、B 同任务同会话 | 4 | 合批写返回，再回调 A 和 B |
| A、B 同任务不同会话 | 2、2 | A 写返回，B 写返回，再回调 A、B |
| B 对应的会话先写 | 2、2 | B 写返回，A 写返回，再回调 B、A |
| A、B 分为两个任务 | 2、2 | A 写返回，回调 A。再写 B 并回调 B |
| 同批，但尚未到末层 | 4 | 写返回，本轮没有请求完成回调 |
| 同批，只有 B 结束分块 | 4 | 整批返回后只回调 B |
| 合并会话返回失败 | 4 | 该会话的 A、B 均走失败回调 |

**复核方法**　运行固定版本的 `KVCacheSendingLayerThread._handle_request` 和 `_transfer_kv_cache` 函数体。采用单个层名、无量化、等头数分支。测试替身提供地址列表、设备事件、传输返回值和回调记录，不加载 NPU、完整推理服务、C++ 引擎或网络。调用次数和回调顺序来自执行结果，D 端的完成处理来自源码阅读。

附带的 `复核合批.py` 使用 Python 3.10 以上版本与已发布的 R1 原包。运行 `python 复核合批.py source-review-r1.zip`，先检查压缩包摘要，再执行原包中三个指定的 Python 函数。输出为 8 组直传用例与 4 组 Store 分批结果。没有网络链接也可在已有原包的环境中运行。

### Store 的批次边界

固定 8 个有效键，每键一段 1 MiB。直接执行 `_range_transfer_batches`。键数上限决定分多少批，字节上限作用于行内片段。

| 每批键数上限 | 片段字节上限 | 返回批数 | 总片段数 |
|---|---|---|---|
| 不限 | 不限 | 1 | 8 |
| 2 | 不限 | 4 | 8 |
| 不限 | 256 KiB | 1 | 32 |
| 2 | 256 KiB | 4 | 32 |

保存可能把多个请求的相同键去重。请求列表与键行不能直接按位置配对。读取相同对象到不同本地目的地址时仍可保留多行。范围写等待传输操作返回后，另有组末发布条件。范围读还要等待消费方的层事件和异常检查。只拆批无法自动改变这些完成条件。

## 二　讨论时先核对的业务分支

| 入口 | 核对重点 |
|---|---|
| `MultiConnector` | 核对实际注册到 `AscendMultiConnector` 的子连接器和调用顺序。它负责组织钩子，不提供本文提出的跨业务调度。 |
| `MooncakeLayerwiseConnector` | 本方案 F1 主路径。设备事件之后按会话执行写入。检查末层与 `chunk_finish`、请求成功或失败、来源计数和共享缓冲槽位的生命周期。 |
| 上游 `MooncakeConnector` | 可以先处理已就绪的一组请求，分波调用发送逻辑。不能用名称判定所有请求只有一次写。 |
| Ascend `MooncakeConnectorV1` | 核对提交端与拉取分支，普通同步读由读端发起。 |
| Ascend `MooncakeConnectorV2` 或 `MooncakePullConnector` | 查看其实际注册模块和对端 rank 聚合。不要套用逐层推送的完成时点。 |
| `AscendStoreConnector` / `MooncakeConnectorStoreV1` | 两个注册名指向同一个类。使用 Mooncake 后端且走逐层范围分支时才应用本文 F2、F3 的判断。 |
| `AscendDirectTransport` | 传输适配器。它接收传输工作，与上层连接器的业务选择处在不同层。 |

### B 如何从先传变成先用

1. 记录层任务代号、请求代号、会话代号、地址项起止位置、原键行和重试代次。混合服务类别或完成条件不同的请求在展平前分开。保护原有设备事件和缓冲引用。
2. 若要独立通知，按请求跟踪本端必需地址项和失败状态。以请求、分块、层组与来源为单位保证通知幂等。先跟原逻辑做影子比对，未确认安全时不提前通知。
3. 保留 D 端按来源收齐的计数与多 Worker 汇总条件。D 端上报 `finished_recving` 只是解除远端等待的必要环节。同步完成的多个 ID 是集合，不能根据回调先后承诺先获得计算资源。
4. B 能通知时，A 仍可能使用共用的发送缓冲区。只有父任务依赖全部解除才能释放共享槽。超时且底层是否排空不明时，不释放仍可能被访问的资源。
5. 如果现场存在共同计算屏障，不安全或无法独立释放，则保留原屏障，改测整组完成时间和有效吞吐，禁止只按 B 到达打分。

## 三　实验执行细则

### 脱离模型的两端直压

- 先运行 `transfer_engine_ascend_direct_perf` 作跨机设备基线。示例默认按档加大块长，批内隔块传输。单块试验可以从 `batch_size=1` 和 `block_iteration=1` 起步。持续竞争需要定长循环、独立任务源和不重叠的缓冲。
- 普通 `store_kv_bench.py` 可作对象操作对照，默认使用 TCP。另写逐层驱动调用 `batch_put_session_start`、`batch_put_from_multi_buffer_ranges`，失败键按 `batch_put_session_revoke` 撤销，组末对有效键调用 `batch_put_session_end`。
- 预置已发布读集，分别调用 `batch_get_session_start`、`batch_get_into_multi_buffer_ranges`、`batch_get_session_end`。核对实际内存副本、远端访问、租约与数据内容。只命中本地时另列。
- 单路先得每层独立完成时间 t1 和 t2。以两者中位数之和为参照，层间隔可取其 2 倍、1 倍、0.5 倍。固定时间轨迹，逐档提高输入。检查真实出口进度、后台积压、总吞吐平台，避免只用调用重叠判断饱和。

### E02 至 E05 的控制变量

| 实验 | 先固定什么 | 改变什么与停止条件 |
|---|---|---|
| E02 | 同一层、会话、字节、就绪轨迹和消费要求 | 第一步只拆独立调用，仍等原回调。第二步验证按请求通知。发生漏项、提前释放、重复回调即停止。 |
| E03 | 同一物理方向、连接数、线程数、批量和窗口 | 先测 1 个在途批，再测 2 或 4 个。分别观察静态偏好、语义决策、后台保护。跨进程仅可比较各自的发送限额。 |
| E04 | 非零期限、同一 TENT 实例、两个独立 owner | 确认实际命中队列，限制派发窗口并保持总准入额度充足。对比 FIFO 与期限排序。另测关闭队列、关闭合并及相邻地址反例。 |
| E05 | 相同路径和连接数，固定软件顺序 | 配置相同等级后先确认两路都能前进，再换服务类别并反转绑定。交换的是业务与类别的关系，保持业务地址、注册和实际对端不变。 |

**建议起点**　每路每轮 4 层、每层 8 个 1 MiB 数据块、每批 2 个块，合计 32 MiB。Store 每键完整对象为 4 MiB。单批超上限时只在合法边界切分，禁止静默丢弃。在途字节上限先取单批字节乘窗口批数，双批窗口另测只允许一批后台占用。单批窗口不永久预留，以免后台永远不能发。

**时限与计分**　合成期限可先取 F1 独立耗时的 1.5 倍、F2 的 4 倍，再对调系数并核对实际先后。后台保护上限先取 4 × t2。期限换算为本地单调时钟绝对值，所有必需批共享同组期限。错标对照仅改调度器看到的标签，按原始依赖评分。

**证据范围**　分别记录就绪、入队、准入、调用、完成、通知、可调度和实际计算时刻。只用同一时钟相减。不同机器用任务代号关联，不直接比较各自单调时钟的绝对值。不同服务类别同样快时，先排除没有拥塞、路径变化、同一队列及上层统一通知。端到端改善不自动等于交换机优先调度生效。

### 单实例和独立实例的复用边界

| 条件 | 传统 TE | TENT |
|---|---|---|
| 一个 Worker、同一引擎 | 提交前的调度器从可发批次里选。 | 两路都进入同一有效队列时，按 owner 排序。先关闭合并和预测放弃。 |
| 一个 Worker、两套引擎 | 共用进程内额度。 | 两个引擎各有队列。动态份额需要上层协调，严格先后需要共同仲裁。 |
| 不同进程 | 各自限额或另做进程间协调。 | 同样受进程与实例边界约束。不能根据两个活跃 QP 推断引擎归属。 |

**TENT 调度单元。** owner 是引擎完成预处理后可独立派发的一份工作。一批内的两个地址条目可形成两个 owner，也可能合并。Store 还会受副本和片段展开影响。两条路线按未完成的有效字节设共同上限，另记业务批、TE 条目、owner 和真正派发的字节数。单个 owner 长度须在派发字节窗口内。

**排序验证。** 让 A1 占住唯一的派发槽，另把 A2 和 B1 登记到同一 TENT 实例，期限满足 B1 早于 A2。总准入上限容纳三者。对照关、开期限排序。只提交一笔并同步等它结束的驱动无法构成这个对照。修改已复制进队列的期限或在队内强制后台服务，需单独实现，不能靠修改 Worker 的标签完成。

**网络映射。** 按“实际对端、已核服务类别”选择预建资源，核对注册内存、连接独立性、重试与断开后的类别一致性。兼容共享或独立 TE 时，先确认实际使用的引擎。两侧同类双连接为基线，保持实例数、负载、对端、方向与物理出口不变，只切换类别绑定。权重实验单独做，保持分类不变，只调整发送端网卡已有类别的 ETS 权重。若通信库复用了同一客户端或两类仍落在同一队列，退回软件调度并记录阻断位置。

## 四　固定源码与定位

用 [R1 原包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip) 核对 58 个源文件、82 个定位点和 161 处行号引用（其中一段在两个主题复用）。源文件与固定提交的 Git 文件摘要和原始压缩包逐字节核对。业务调度器、提前通知、跨类别选连接均为拟议设计。未在真实 NPU 上运行 C++ 引擎和网络测试。
    
| 项目 | 版本 | 固定提交 |
|---|---|---|
| vllm-project/vllm | v0.30.0 | [ced6857afa0e](https://github.com/vllm-project/vllm/tree/ced6857afa0ea7b2e3f0846a62e1394e90f15607) |
| vllm-project/vllm-ascend | v0.30.0 | [c09d3e20b9c4](https://github.com/vllm-project/vllm-ascend/tree/c09d3e20b9c45c80b34ae3781440d90904a44023) |
| kvcache-ai/Mooncake | v0.3.13 | [e5598b0992cc](https://github.com/kvcache-ai/Mooncake/tree/e5598b0992cc258b06d22f24d875480e8931a28e) |
| hicann/hixl | v9.1.0 参考 | [c12f9a56ab66](https://github.com/hicann/hixl/tree/c12f9a56ab66299f62adb7f1f3f34d92e725e856) |
| hicann/hcomm | v9.1.0 参考 | [4ca1db912ce0](https://github.com/hicann/hcomm/tree/4ca1db912ce02a5f5075849a3fa3faaf731bdd60) |

原包 SHA256 为 `0bba5575c609e9699a872aa04ea69b33b3441e1524cef7e41fccc6a9ff03806a`。Mooncake 归档名沿用 rc1，固定版 v0.3.13 与 v0.3.13-rc1 的核验提交一致。下层通信库版本以实际加载结果为准。

### 请求聚合和 D 端等待

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S37**　Ascend `kv_transfer/__init__.py` | [39–47](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/__init__.py#L39-L47) · [55–65](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/__init__.py#L55-L65) · [73–89](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/__init__.py#L73-L89) | 普通、V1、V2、逐层和 Store 要看注册名及模块。两个 Store 注册名指向 AscendStoreConnector。 |
| **S38**　Ascend `mooncake_layerwise_connector.py` | [133–162](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L133-L162) · [2000–2040](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L2000-L2040) | 当前层组筛选请求并构造包含多个请求的 SendTask，再交给发送队列。 |
| **S39**　Ascend `mooncake_layerwise_connector.py` | [1154–1163](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L1154-L1163) · [2127–2157](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L2127-L2157) | 分块完成条件与按请求发送完成信号。成功与失败分开处理。 |
| **S40**　Ascend `mooncake_layerwise_connector.py` | [639–651](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L639-L651) · [682–688](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L682-L688) · [1573–1602](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L1573-L1602) · [2183–2185](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L2183-L2185) | D 端按请求去重和计数，映射到本地请求后上报。该实现的层加载等待方法为空。 |
| **S41**　vLLM `multi_connector.py` | [339–357](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/v1/multi_connector.py#L339-L357) | MultiConnector 合并各子连接器的接收完成集合。额外保存计数属于发送侧。 |
| **S42**　vLLM `utils.py` | [54–90](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/utils.py#L54-L90) · [116–121](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/utils.py#L116-L121) | 多 Worker 汇总时跟踪每个请求的接收完成数。 |
| **S43**　vLLM `scheduler.py` | [854–884](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L854-L884) · [2962–2977](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L2962-L2977) · [3013–3018](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L3013-L3018) | 请求完成后才解除远端等待。能调度和已获得计算资源是两个时刻。 |
| **S44**　vLLM `factory.py` | [224–232](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/factory.py#L224-L232) | 区分上游 vLLM 的普通注册名与 Ascend 插件内的名称。 |
| **S45**　vLLM `mooncake_connector.py` | [1314–1354](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py#L1314-L1354) · [1361–1423](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py#L1361-L1423) · [1676–1679](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py#L1676-L1679) · [1985–1992](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py#L1985-L1992) | 上游普通直传可先处理部分就绪请求，不能一概认定全请求只发一批。 |
| **S46**　Ascend `pull_worker.py` | [1381–1419](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py#L1381-L1419) | 另一种拉取实现可按远端 rank 汇集多个请求，不能套用逐层发送的回调时点。 |
| **S47**　Ascend `kv_transfer.py` | [391–459](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L391-L459) · [461–491](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L461-L491) · [2122–2162](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2122-L2162) | 保存键可能去重。读取保留目的行，并在层级任务结束时设置事件。 |
| **S48**　Ascend `pool_worker.py` | [3126–3179](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3126-L3179) · [3214–3255](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3214-L3255) | 等待当前层和异常检查，写路径还可能需要排空任务。 |

### 逐层直传和 Store 入口

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S01**　Ascend `ascend_multi_connector.py` | [153–165](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/ascend_multi_connector.py#L153-L165) | 连接器按顺序调用保存钩子。不要在钩子中等待另一条通路。 |
| **S02**　Ascend `mooncake_layerwise_connector.py` | [278–323](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L278-L323) · [518–559](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L518-L559) | 逐层直传按会话合并，事件就绪后同步写。末层通知、槽位回调与发送完成分开检查。 |
| **S03**　Ascend `mooncake_connector.py` | [1032–1048](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1032-L1048) | 普通直传此分支执行同步读，发起端与逐层推送不同。 |
| **S04**　Ascend `mooncake_backend.py` | [193–207](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L193-L207) · [262–288](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L262-L288) | Store 初始化可以传入已有引擎，也可以单独建立。记录实际使用的实例。 |
| **S05**　Ascend `pool_worker.py` | [291–294](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L291-L294) · [774–808](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L774-L808) | 每批键数及片段字节上限从扩展配置读取，线程选择受逐层模式和保存角色约束。 |
| **S06**　Ascend `kv_transfer.py` | [737–764](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L737-L764) · [775–799](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L775-L799) | 按键数划分可独立调用的批次，按字节数拆行内片段。 |
| **S07**　Ascend `kv_transfer.py` | [1785–1837](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1785-L1837) · [2077–2119](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2077-L2119) | 范围写入、逐键错误处理与组末提交。读端的另一段代码负责有效键筛选和范围读。 |
| **S08**　Ascend `mooncake_backend.py` | [378–435](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L378-L435) | 核对范围读写、开始、结束和写撤销的 Python 封装。 |
| **S80**　Ascend `utils.py` | [18–42](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/utils/utils.py#L18-L42) | 这个版本的直传入口在初始化附近设置通信资源配置，允许值与原生 TENT 优先级枚举不同。 |
| **S81**　Ascend `mooncake_layerwise_connector.py` | [1244–1250](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L1244-L1250) | 逐层直传的引擎获取入口。结合 S04 核实是否与 Store 使用同一对象。 |
| **S82**　Store `client_service.cpp` | [775–789](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L775-L789) · [1115–1129](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L1115-L1129) | Store 可创建新引擎或接收外部传入的引擎。初始化期间需关注进程级标志。 |

### 普通与 Scatter 提交

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S09**　TE `transfer_engine_py.cpp` | [445–461](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L445-L461) · [599–627](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L599-L627) · [643–675](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L643-L675) | 直传展开地址列表，经普通提交后等待批状态。超时返回不等于已清空底层工作。 |
| **S10**　Store `real_client.cpp` | [5578–5585](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5578-L5585) · [5803–5812](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5803-L5812) · [5851–5890](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5851-L5890) | Store 内存路径的范围传输及会话结束逻辑。结束时封写并等待在途范围完成。 |
| **S11**　Store `client_service.cpp` | [1462–1469](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L1462-L1469) · [4354–4364](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4354-L4364) · [4442–4452](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4442-L4452) | 范围读写提交 Scatter 后等待该操作，完整对象发布另有完成点。 |
| **S12**　Store `transfer_task.cpp` | [1120–1124](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/transfer_task.cpp#L1120-L1124) | Store TransferSubmitter 进入 TE 的范围提交入口。 |
| **S13**　TE `transfer_engine.cpp` | [168–171](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L168-L171) · [1194–1224](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194-L1224) · [1379–1390](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1379-L1390) | 范围展开后，传统路径经 legacy 的 submitScatter，TENT 路径走另一分支。 |
| **S14**　TE `transfer_engine_impl.h` | [128–151](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine_impl.h#L128-L151) | 核对普通提交与范围提交分别转交 MultiTransport。 |
| **S15**　TE `multi_transport.cpp` | [125–151](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L125-L151) · [155–185](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L155-L185) · [199–210](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L199-L210) | 两条传统通路在三参数 submitTransfer 内分派。相同函数不保证相同实例。 |
| **S16**　TE `slice_dispatcher.cpp` | [65–89](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L65-L89) · [131–161](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L131-L161) | 默认分发器按目标段和读写类型分组，另有分发方式。 |

### 两代引擎机制与上游测试

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S49**　TE `transport.h` | [60–75](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/transport.h#L60-L75) · [430–431](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/transport.h#L430-L431) | 传统请求的搬运、重试提示、选路提示和组号。分组 Scatter 取决于后端能力。 |
| **S50**　TE `transfer_engine.cpp` | [21–22](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L21-L22) · [336–337](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L336-L337) · [393–408](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L393-L408) | 双引擎兼容构造分支检查环境变量是否存在。实际路径需核对构建与运行时。 |
| **S51**　TE `ascend_direct_transport.cpp` | [147–162](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L147-L162) · [294–320](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L294-L320) | 传统 Ascend 在这条分支按任务创建切片，再交给分发器。 |
| **S52**　TE `ascend_direct_transport/utils.cpp` | [217–237](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L217-L237) | 默认线程池从共享队首取出任务，不保证同序完成。 |
| **S53**　TE `transfer_executor_base.cpp` | [97–105](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L97-L105) · [135–149](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L135-L149) · [593–615](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L593-L615) | 传统后端同步与异步选择、按目标引擎归组。异步环境变量判存在性。 |
| **S54**　TE `sync_transfer_executor.cpp` | [50–96](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L50-L96) | 传统同步执行器向 ADXL 传一组搬运描述，当次结果驱动切片完成。 |
| **S55**　TE `multi_transport.cpp` | [581–663](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L581-L663) | 传统引擎按段协议、目标地址和可用后端选择传输实现。 |
| **S56**　TENT `pybind.cpp` | [346–382](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/python/pybind.cpp#L346-L382) | TENT 原生 Python 请求可显式填写期限、意图、优先级和策略名。 |
| **S57**　TENT `runtime/transfer_engine_impl.cpp` | [1192–1222](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1192-L1222) · [1316–1376](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1316-L1376) · [1551–1596](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1551-L1596) | 先合并再生成 owner，保存每个原始下标到主任务的归属。选路使用请求字段。 |
| **S58**　TENT `transport_selector.cpp` | [282–293](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp#L282-L293) · [390–453](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp#L390-L453) · [525–553](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp#L525-L553) | 策略名、通用规则和首条命中。链路 TC 和 SL 应核对所选 QP 池。 |
| **S59**　TENT `runtime/transfer_engine_impl.cpp` | [1737–1802](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1737-L1802) · [1805–1828](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1805-L1828) · [1933–1996](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1933-L1996) | 登记多个公开任务与同一 owner 的关系，补充派发窗口和发布终态。 |
| **S60**　TENT `runtime/transfer_engine_impl.cpp` | [2315–2353](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2315-L2353) · [2402–2427](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2402-L2427) · [2460–2488](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2460-L2488) | 单项完成和整批完成分开。派生项不应重复累计字节。 |
| **S61**　TENT `ascend_direct_transport.cpp` | [254–279](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L254-L279) · [335–380](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L335-L380) · [383–454](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L383-L454) | 同一轮下发内按段和方向分组，共用异步请求句柄及结果查询。 |
| **S62**　TENT `admission_queue.cpp` | [29–33](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L29-L33) · [188–211](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L188-L211) · [235–249](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L235-L249) · [278–306](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L278-L306) · [324–339](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L324-L339) | 无期限排后、同期限稳定排序。可选临期提升和预测放弃另有触发条件。 |
| **S63**　TENT `runtime/transfer_engine_impl.cpp` | [347–375](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L347-L375) · [435–464](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L435-L464) · [1753–1767](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1753-L1767) | 默认队列和窗口配置，进度线程及非中转原生 RDMA 的选择性放弃前提。 |
| **S64**　TENT `runtime/transfer_engine_impl.cpp` | [2107–2173](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2107-L2173) · [2176–2221](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2176-L2221) · [2245–2262](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2245-L2262) | 排队与在途取消不同。失败切换受状态、上限及可用替代传输限制。 |
| **S65**　TENT `runtime/transfer_engine_impl.cpp` | [1446–1538](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1446-L1538) · [1570–1579](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1570-L1579) · [2004–2011](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2004-L2011) | 检查中转策略和外部请求队列适用范围，不能借此推断 Ascend 必经主机内存。 |
| **S66**　TENT `runtime/transfer_engine_impl.cpp` | [2622–2704](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2622-L2704) | 可选指标区分队列等待、后端时间与期限利用率，排除派生任务。 |
| **S67**　TENT `progress_worker.cpp` | [70–120](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/progress_worker.cpp#L70-L120) | 进度线程由通知与兜底计时推进，兜底间隔不等于每次固定延迟。 |
| **S68**　TENT `endpoint.cpp` | [726–740](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/rdma/endpoint.cpp#L726-L740) · [891–904](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/rdma/endpoint.cpp#L891-L904) · [943–951](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/rdma/endpoint.cpp#L943-L951) | 原生 RDMA 按池选择 QP，建连时采用池的 TC 和 SL。 |
| **S69**　TENT `admission_queue_test.cpp` | [444–530](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/tests/admission_queue_test.cpp#L444-L530) · [688–737](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/tests/admission_queue_test.cpp#L688-L737) | 上游单测覆盖 EDF、无期限、默认 FIFO、分次入队及放弃资格。此次未执行这些 C++ 单测。 |
| **S70**　TENT `request_merge_test.cpp` | [50–212](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/tests/request_merge_test.cpp#L50-L212) | 上游合并单测可作为扩展异类相邻请求测试的起点。 |
| **S71**　TENT `runtime_queue_dispatch_test.cpp` | [220–392](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/tests/runtime_queue_dispatch_test.cpp#L220-L392) · [502–595](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/tests/runtime_queue_dispatch_test.cpp#L502-L595) | 上游运行时派发单测用于定位派发窗口、完成与取消的可复查场景。 |

### TENT 的上层入口与下层分支

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S26**　TENT `types.h` | [32–35](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L32-L35) · [132–157](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L132-L157) | 原生请求包含意图、优先级、策略名与期限。默认优先级为 HIGH。 |
| **S27**　TE `transfer_engine.cpp` | [642–664](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L642-L664) | 兼容转换没有在这里写入原生请求的业务期限、意图或优先级。 |
| **S28**　TENT `runtime/transfer_engine_impl.cpp` | [347–370](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L347-L370) · [1327–1376](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1327-L1376) · [1753–1757](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1753-L1757) · [2004–2028](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2004-L2028) | 检查合并条件、字节窗口、运行时队列开关与实际入队路径。 |
| **S29**　TENT `admission_queue.cpp` | [188–211](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L188-L211) · [330–336](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L330-L336) | 可选期限排序，在剩余字节窗口不足时可能等在队首。 |
| **S30**　TENT `runtime/transfer_engine_impl.cpp` | [1706–1723](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1706-L1723) · [1918–1924](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1918-L1924) | 命名 QP 池与设备掩码在原生 RDMA 分支传给子批。 |
| **S31**　TENT `ascend_direct_transport.cpp` | [173–207](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L173-L207) · [261–278](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L261-L278) · [345–359](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L345-L359) | TENT 昇腾分支按段和方向分组，单笔 HIXL 描述保留地址和长度。 |
| **S77**　TENT `transfer_engine_impl.h` | [506–524](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/runtime/transfer_engine_impl.h#L506-L524) | 队列、在途计数和进度锁是引擎实现对象的成员。未见跨两个独立对象共用该队列的逻辑。 |
| **S78**　TENT `transfer_engine.cpp` | [24–41](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transfer_engine.cpp#L24-L41) | 原生构造创建各自的引擎实现对象。 |
| **S79**　TENT `runtime/transfer_engine_impl.cpp` | [375–384](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L375-L384) · [1933–1951](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1933-L1951) | 引擎创建本地队列，按该实例剩余批数和字节从本队列选择下一组。 |

### 连接、通道与 QP

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S17**　TE `transfer_executor_base.cpp` | [193–214](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L193-L214) · [246–258](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L246-L258) · [272–284](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L272-L284) | 传统 Ascend Direct 在初始化阶段向 ADXL 传 RDMA 类别、服务等级及资源配置。 |
| **S18**　HIXL `engine_factory.cc` | [32–61](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/engine_factory.cc#L32-L61) | 协议描述、通信资源和 Fabric 选项影响实际选择的实现。 |
| **S19**　HIXL `client_manager.cc` | [66–89](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/client_manager.cc#L66-L89) | 同一管理器按远端引擎复用客户端。多次取用不保证得到独立连接。 |
| **S20**　HIXL `hixl_client.cc` | [146–165](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_client.cc#L146-L165) | 同一客户端同步传输持锁，线程增加不保证同向重叠。 |
| **S21**　HIXL `hixl_cs.h` | [37–50](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/include/cs/hixl_cs.h#L37-L50) · [60–64](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/include/cs/hixl_cs.h#L60-L64) | 端点、TC、SL 在客户端描述，单笔操作仅含两端缓冲区和长度。 |
| **S22**　HIXL `cs/endpoint.cc` | [54–65](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/endpoint.cc#L54-L65) | 通用 qos 与 RoCE 的 TC、SL 分别赋值。 |
| **S23**　HCOMM `channel.cc` | [33–72](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/channel.cc#L33-L72) | Host、AICPU 与特定设备 V2 的通道实现分开核实。 |
| **S24**　HCOMM `aicpu_ts_roce_channel.cc` | [274–283](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L274-L283) | 在非 V2 的 AICPU RoCE 分支读取通道的 TC、SL。 |
| **S25**　HCOMM `rs_drv_rdma.c` | [465–479](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/hccp/rdma_service/rs_drv_rdma.c#L465-L479) · [494–507](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/hccp/rdma_service/rs_drv_rdma.c#L494-L507) | 参考分支在 QP 进入 RTR 时写入 SL 和流量类别，调用底层修改接口。 |

### 通道参数与协议边界

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S72**　HIXL `hixl_cs_client.cc` | [1193–1214](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L1193-L1214) | 发起方把建连参数送往对端，同时写入本端通道描述。 |
| **S73**　HIXL `hixl_cs_server.cc` | [439–455](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_server.cc#L439-L455) | 对端服务依据建连请求构造对应通道。 |
| **S74**　HIXL `hixl_options.cc` | [139–188](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_options.cc#L139-L188) | 参考实现中，RDMA 选项的优先次序及取值检查。 |
| **S75**　HCOMM `tp_mgr.cc` | [704–719](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/common/tp_mgr.cc#L704-L719) | 这里通用 qos 转 DSCP 的条件限定为 UBOE，不能照搬到 RoCE。 |
| **S76**　TENT `transport.h` | [104–115](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/runtime/transport.h#L104-L115) | 已派发传输能否取消取决于后端声明和实现。 |

### 基准程序及对象生命周期

| 编号和源文件 | 固定行号 | 可核实的行为 |
|---|---|---|
| **S32**　TE `transfer_engine_ascend_direct_perf.cpp` | [35–46](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L35-L46) · [130–181](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L130-L181) · [227–263](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L227-L263) · [353–370](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L353-L370) | 两端模式、内存注册和读写。默认单轮批量、隔块传输和逐档放大。 |
| **S33**　Store `store_kv_bench.py` | [30–65](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L30-L65) | Store 通用压测工具默认 TCP，不能代替已验证的跨机逐层范围调用。 |
| **S34**　TE `tent_backend.cpp` | [468–496](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/tent_backend.cpp#L468-L496) | TENT 基准组装请求时传意图与期限。对照时另查实际后端及逐笔优先级。 |
| **S35**　TE `te_backend.cpp` | [388–416](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp#L388-L416) | 普通基准的批量请求构造、提交和状态查询。 |
| **S36**　Store `master_service.cpp` | [4032–4041](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/master_service.cpp#L4032-L4041) | 已有对象或组路由可能触发重复键错误，循环写入应按轮次分代。 |

## 五　设备文档与相关工作

- [昇腾 RDMA TC](https://www.hiascend.com/doc_center/source/zh/canncommercial/850/commlib/hcclug/hcclug_000095.html) 与 [SL](https://www.hiascend.com/doc_center/source/zh/canncommercial/850/commlib/hcclug/hcclug_000096.html) 分别用于核对报文标记和服务等级与流控匹配。实际通道采用何值须取自运行证据。
- [RoCE 测试参数定义](https://www.hiascend.com/doc_center/source/zh/HDK/2610/A2/A2HCCN/hccntoola2_054.html) 区分报文流量字段和发送端的优先级设置。结合[优先级到 TC 映射](https://www.hiascend.com/doc_center/source/zh/HDK/2610/A2/A2HCCN/hccntoola2_026.html)及[发送侧调度说明](https://www.hiascend.com/doc_center/source/zh/HDK/2610/A2/A2HCCN/hccntoola2_151.html)核对实际设备。
- [网卡 PFC 优先级查询](https://www.hiascend.com/doc_center/source/zh/HDK/2610/A2/A2HCCN/hccntoola2_027.html)用于核查网卡的流控配置。仅凭一侧配置无法判断沿途设备的实际服务策略。
- [vLLM-Ascend 请求级优先级参考实现](https://github.com/A-zhudong/vllm-ascend/blob/c0a41dc0c109427c5e02ca9cac367b2077d1833c/vllm_ascend/distributed/kv_transfer/kv_p2p/layerwise_qos.py#L104-L154)提供按类别和会话分批的示例。[对应提交的使用条件](https://github.com/A-zhudong/vllm-ascend/blob/c0a41dc0c109427c5e02ca9cac367b2077d1833c/docs/source/user_guide/feature_guide/request_kv_qos.md#L43-L81)要求 Store 关闭逐层模式。该参考版本不能直接代替本方案的逐层 Store 验证。
