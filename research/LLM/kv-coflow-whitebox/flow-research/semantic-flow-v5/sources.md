# 实施附录与源码依据

对应《逐层 KV 传输调度与 RoCE 优化实验方案》V5。以下把建议新增的接口、实验输入与现有实现分开，供实施和代码复核使用。

## 一　最小可运行实验

先测两端，不加载模型。首轮让远端主机为 Store 提供内存容量，另一端只注册本地缓冲。双方都贡献存储段可作扩展对照，每次须确认真正选中的副本和数据方向。用独立缓冲与键空间隔离直传、写集和已发布读集。

| 工具 | 可直接复用 | 需要补齐 |
|---|---|---|
| `transfer_engine_ascend_direct_perf` | 两端注册、打开段、单批读写。单个连续块可将 `batch_size` 和 `block_iteration` 都设为 1。 | 原示例逐轮放大块长且批内隔块传。补定长循环、两路独立发起与逐批计时，检查实际选中的后端。 |
| `store_kv_bench.py` | 普通对象正确性与吞吐参照。 | 默认 TCP。即使选用零拷贝也要核对协议和内存类型。逐层主实验使用真实范围接口。 |
| Mooncake TE / TENT 基准 | 基准的批量请求构造、提交和状态检查。 | TENT 基准传用途和期限的代码不能证明每笔优先级、入口转换和网卡分类生效。 |
| 拟新增的逐层驱动 | 复用既有 API，直接记录提交前等待和组完成。 | 测试数据按轮次生成，独立事件源重放层就绪和消费需求。与引擎实例、连接数、具体端点和批号关联。 |

### 读写与完成边界

- **写入**　`batch_put_session_start` 按完整对象申请。每层用 `batch_put_from_multi_buffer_ranges` 分批写入，按原键序校验。失败键调用 `batch_put_session_revoke`。在已登记的范围全部完成后对有效键执行 `batch_put_session_end`，核对副本可读。
- **读取**　用预先发布的对象，依次调用 `batch_get_session_start`、`batch_get_into_multi_buffer_ranges`、`batch_get_session_end`。一层所有必需组校验成功才记为可用，不将异常清理触发的事件算作成功。
- **逐层直传**　按会话及服务等级维护独立地址列表，保留描述符下标和请求的对应关系。同步写成功、原有请求完成通知、D 端解除实际等待分别记时。
- **归还与回收**　由提交线程持有额度，完成后按批次代号和尝试号只释放一次。超时未确认排空前隔离缓冲。每轮写入采用唯一键，设置活跃键数上限。回收延迟和失败单独计数。

## 二　调度原型与输入

### 提交前的协作方式

建议将调度逻辑编为测试程序与业务适配层都能调用的模块。下列操作均为拟议设计。

| 操作 | 责任和约束 |
|---|---|
| 登记 | 接收方提前登记任务及就绪条件。每一路提交线程可处理当前批、预登记下一批，不得在模型保存钩子内等待另一连接器。 |
| 申请 | 依赖已满足、目标线程可用且能放入剩余额度，才允许批次被选中。只在共享状态更新时持锁。两路均可发时，先执行后台保护规则，再按期限和就绪顺序排队。 |
| 放行 | 原子扣除批数、总字节和适用的后台字节额度。由原线程获取对应会话和缓冲，锁外发起调用。不可越过的同键依赖先处理。 |
| 完成 | 原位回填结果，处理失败与撤销，唤醒可用线程。持续检查未调度的批次、尚在传输的批次和未发布对象，禁止提前提交会话。 |

建议的最小记录字段为本地任务编号、消费组、层、原始行号或地址项范围、方向、路径代号、字节数、剩余预算、尝试号、就绪时刻、放行时刻、调用起止、结果及业务可用时刻。调用方负责维护完成关系，不把用户原文、内存地址或原始业务键写进实验记录。

### 首轮输入建议

这些数值是可调整的测试起点，须在比较策略前冻结，不能写成现场性能。

| 项目 | 起点或扫描方式 |
|---|---|
| 布局 | 4 层，每路每层 8 个 1 MiB 数据块。Store 每个键对应一个 4 MiB 对象，本层偏移为层索引乘 1 MiB。8 个键每轮占 32 MiB，不含副本、读集和并发轮次。直传另用等量地址项。 |
| 分批 | 每批键数或等长项数取 1、2、4。Store 入口读取 `layerwise_max_transfer_blocks`。`layerwise_max_transfer_bytes` 只改变行内片段，不保证产生额外的可调度调用。 |
| 额度 | 从最多 1 个在途批开始验证排序，再测 2、4 批。主对照每批 2 MiB，窗口总量取单批字节乘窗口批数。后台上限先等于总量，再单独试留出 1 批。窗口为 1 时不留空，防止后台无法发送。 |
| 到达 | 每路先单测一层独立完成时间。以两路单层中位耗时之和为参照，层间隔取其 2 倍、1 倍、0.5 倍，另加一次同一时刻释放。记录实际注入与服务速率，不能用设定速率认定链路饱和。 |
| 时限 | 从单路测量生成固定预算。令两类的单层中位耗时分别为 t1、t2。合成对照可先设 F1 预算 1.5 × t1、F2 预算 4 × t2，另一条轨迹对调系数并核实两者的实际期限先后确实反转。后台最长等待试取 4 × t2。所有批次共用所属组的绝对期限，等待期间不重置。 |
| 正反例 | 在同一到达轨迹上只交换调度器读到的标签，评分用原依赖。另换一条真实消费顺序相反的合成轨迹，对比固定直传优先。没有实际期限时保留缺省值并单列，不伪造业务承诺。 |

### 结果判读

1. 单批窗口用来检验选择顺序。网络竞争另在同时有多笔在途的窗口下验证。两路单跑，再同时发起，检查双方实际进度和共享出口的饱和、队列或时延变化。若只有一条在传，先保留软件结果。
2. 排队时间取本机放行时刻减就绪时刻。关键完成按必需批全部成功计，后台写按会话发布计，D 的计算等待用 D 本机两个事件之差。跨机只传剩余预算，扣除已经消耗的时间，不直接相减两台机器的单调时钟。
3. 每轮用相同事件序列匹配对照。完成时间改善率为（基线 P99 − 策略 P99）÷ 基线 P99。后台增幅和吞吐损失分别以各自基线为分母。若基线为零，报告绝对差值。延迟按成功组统计，所有失败、未排空与超时另以全部到达任务为分母。
4. 对照固定轮次时长和总投放字节，单列排空耗时、窗口末积压以及后半段积压趋势。建议对同策略的重复基线也做配对差值，业务改善须大于基线自身的波动。若样本不足或结果方向不稳定，结论为待复测。

## 三　源码核对

### 优先读的四处代码

1. 逐层直传的 `KVCacheSendingLayerThread._transfer_kv_cache`。先看不同请求如何按会话合并，再找设备就绪后的 `batch_transfer_sync_write`。保留原来的同步调用和完成通知，把选择点放在提交之前。
2. Store 的 `_range_transfer_batches` 和发送、接收线程各自的 `_handle_range_request`。先找 `batch_copy_put` 与 `batch_copy_get`，再确定每一批返回后能否重选。结果必须按原键序写回。
3. 传统 TE 的 `MultiTransport::submitTransfer` 三参数重载。普通请求与范围提交在这里汇合。若移入这一层，需要同时传入两条路径的语义和生命周期信息。独立的 TE 实例仍需共同管理额度。
4. TENT 的 `shouldQueueSubmit`、`refillDispatchWindow` 与 `pickForDispatch`。先查是否入队，再查合并后究竟保留了几个可调度对象。`enable_runtime_queue` 与 `runtime_queue/deadline_aware` 默认关闭。相同任务、相同队列和相同预算下，仅切换期限排序。起步关闭 `merge_requests`，每笔长度不大于派发窗口。

### 固定版本与引用范围

据 [R1 公开源码包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip) 核对 32 个引用文件。比较了原始归档、固定提交的文件摘要与本地源码内容。下表共 67 段定位，单击行号查看固定版本。引用行用于核对已有行为，方案新增的队列、标签、策略与门槛均待实现和实测。

| 组件 | 版本 | 固定提交 |
|---|---|---|
| vllm-project/vllm-ascend | v0.30.0 | [c09d3e20b9c4](https://github.com/vllm-project/vllm-ascend/tree/c09d3e20b9c45c80b34ae3781440d90904a44023) |
| kvcache-ai/Mooncake | v0.3.13 | [e5598b0992cc](https://github.com/kvcache-ai/Mooncake/tree/e5598b0992cc258b06d22f24d875480e8931a28e) |
| hicann/hixl | v9.1.0 参考实现 | [c12f9a56ab66](https://github.com/hicann/hixl/tree/c12f9a56ab66299f62adb7f1f3f34d92e725e856) |
| hicann/hcomm | v9.1.0 参考实现 | [4ca1db912ce0](https://github.com/hicann/hcomm/tree/4ca1db912ce02a5f5075849a3fa3faaf731bdd60) |

原包 SHA256 为 `0bba5575c609e9699a872aa04ea69b33b3441e1524cef7e41fccc6a9ff03806a`。Mooncake 的 v0.3.13 与 v0.3.13-rc1 在核验记录中对应同一提交。现场实际二进制与 HIXL、HCOMM 版本另行核对。

### 业务入口与范围调用

| 源码文件 | 固定行号 | 核对内容 |
|---|---|---|
| `ascend_multi_connector.py` | [153–165](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/ascend_multi_connector.py#L153-L165) | 连接器按顺序调用保存钩子。不要在钩子中等待另一条通路。 |
| `mooncake_layerwise_connector.py` | [278–323](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L278-L323) · [518–559](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L518-L559) | 逐层直传按会话合并，事件就绪后同步写。末层通知、槽位回调与发送完成分开检查。 |
| `mooncake_connector.py` | [1032–1048](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1032-L1048) | 普通直传此分支执行同步读，发起端与逐层推送不同。 |
| `mooncake_backend.py` | [193–207](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L193-L207) · [262–288](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L262-L288) | Store 初始化可以传入已有引擎，也可以单独建立。记录实际使用的实例。 |
| `pool_worker.py` | [291–294](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L291-L294) · [774–808](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L774-L808) | 每批键数及片段字节上限从扩展配置读取，线程选择受逐层模式和保存角色约束。 |
| `kv_transfer.py` | [737–764](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L737-L764) · [775–799](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L775-L799) | 按键数划分可独立调用的批次，按字节数拆行内片段。 |
| `kv_transfer.py` | [1785–1837](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1785-L1837) · [2077–2119](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2077-L2119) | 范围写入、逐键错误处理与组末提交。读端的另一段代码负责有效键筛选和范围读。 |
| `mooncake_backend.py` | [378–435](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L378-L435) | 核对范围读写、开始、结束和写撤销的 Python 封装。 |

### 传统 TE 与 Store 的分派

| 源码文件 | 固定行号 | 核对内容 |
|---|---|---|
| `transfer_engine_py.cpp` | [445–461](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L445-L461) · [599–627](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L599-L627) · [643–675](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L643-L675) | 直传展开地址列表，经普通提交后等待批状态。超时返回不等于已清空底层工作。 |
| `real_client.cpp` | [5578–5585](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5578-L5585) · [5803–5812](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5803-L5812) · [5851–5890](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5851-L5890) | Store 内存路径的范围传输及会话结束逻辑。结束时封写并等待在途范围完成。 |
| `client_service.cpp` | [1462–1469](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L1462-L1469) · [4354–4364](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4354-L4364) · [4442–4452](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4442-L4452) | 范围读写提交 Scatter 后等待该操作，完整对象发布另有完成点。 |
| `transfer_task.cpp` | [1120–1124](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/transfer_task.cpp#L1120-L1124) | Store TransferSubmitter 进入 TE 的范围提交入口。 |
| `src/transfer_engine.cpp` | [168–171](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L168-L171) · [1194–1224](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194-L1224) · [1379–1390](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1379-L1390) | 范围展开后，传统路径经 legacy 的 submitScatter，TENT 路径走另一分支。 |
| `include/transfer_engine_impl.h` | [128–151](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine_impl.h#L128-L151) | 核对普通提交与范围提交分别转交 MultiTransport。 |
| `multi_transport.cpp` | [125–151](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L125-L151) · [155–185](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L155-L185) · [199–210](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L199-L210) | 两条传统通路在三参数 submitTransfer 内分派。相同函数不保证相同实例。 |
| `slice_dispatcher.cpp` | [65–89](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L65-L89) · [131–161](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L131-L161) | 默认分发器按目标段和读写类型分组，另有分发方式。 |

### 客户端、通道与 QP

| 源码文件 | 固定行号 | 核对内容 |
|---|---|---|
| `transfer_executor_base.cpp` | [193–214](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L193-L214) · [246–258](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L246-L258) · [272–284](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L272-L284) | 传统 Ascend Direct 在初始化阶段向 ADXL 传 RDMA 类别、服务等级及资源配置。 |
| `engine_factory.cc` | [32–61](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/engine_factory.cc#L32-L61) | 协议描述、通信资源和 Fabric 选项影响实际选择的实现。 |
| `client_manager.cc` | [66–89](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/client_manager.cc#L66-L89) | 同一管理器按远端引擎复用客户端。多次取用不保证得到独立连接。 |
| `hixl_client.cc` | [146–165](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_client.cc#L146-L165) | 同一客户端同步传输持锁，线程增加不保证同向重叠。 |
| `hixl_cs.h` | [37–50](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/include/cs/hixl_cs.h#L37-L50) · [60–64](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/include/cs/hixl_cs.h#L60-L64) | 端点、TC、SL 在客户端描述，单笔操作仅含两端缓冲区和长度。 |
| `cs/endpoint.cc` | [54–65](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/endpoint.cc#L54-L65) | 通用 qos 与 RoCE 的 TC、SL 分别赋值。 |
| `channel.cc` | [33–72](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/channel.cc#L33-L72) | Host、AICPU 与特定设备 V2 的通道实现分开核实。 |
| `aicpu_ts_roce_channel.cc` | [274–283](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L274-L283) | 在非 V2 的 AICPU RoCE 分支读取通道的 TC、SL。 |
| `rs_drv_rdma.c` | [465–479](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/hccp/rdma_service/rs_drv_rdma.c#L465-L479) · [494–507](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/hccp/rdma_service/rs_drv_rdma.c#L494-L507) | 参考分支在 QP 进入 RTR 时写入 SL 和流量类别，调用底层修改接口。 |

### TENT 的决策边界

| 源码文件 | 固定行号 | 核对内容 |
|---|---|---|
| `common/types.h` | [32–35](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L32-L35) · [132–157](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L132-L157) | 原生请求包含意图、优先级、策略名与期限。默认优先级为 HIGH。 |
| `src/transfer_engine.cpp` | [642–664](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L642-L664) | 兼容转换没有在这里写入原生请求的业务期限、意图或优先级。 |
| `runtime/transfer_engine_impl.cpp` | [347–370](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L347-L370) · [1327–1376](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1327-L1376) · [1753–1757](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1753-L1757) · [2004–2028](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2004-L2028) | 检查合并条件、字节窗口、运行时队列开关与实际入队路径。 |
| `admission_queue.cpp` | [188–211](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L188-L211) · [330–336](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L330-L336) | 可选期限排序，在剩余字节窗口不足时可能等在队首。 |
| `runtime/transfer_engine_impl.cpp` | [1706–1723](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1706-L1723) · [1918–1924](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1918-L1924) | 命名 QP 池与设备掩码在原生 RDMA 分支传给子批。 |
| `ascend/ascend_direct_transport.cpp` | [173–207](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L173-L207) · [261–278](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L261-L278) · [345–359](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L345-L359) | TENT 昇腾分支按段和方向分组，单笔 HIXL 描述保留地址和长度。 |

### 基准工具与重复压测

| 源码文件 | 固定行号 | 核对内容 |
|---|---|---|
| `transfer_engine_ascend_direct_perf.cpp` | [35–46](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L35-L46) · [130–181](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L130-L181) · [227–263](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L227-L263) · [353–370](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L353-L370) | 两端模式、内存注册和读写。默认单轮批量、隔块传输和逐档放大。 |
| `store_kv_bench.py` | [30–65](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L30-L65) | Store 通用压测工具默认 TCP，不能代替已验证的跨机逐层范围调用。 |
| `tent_backend.cpp` | [468–496](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/tent_backend.cpp#L468-L496) | TENT 基准组装请求时传意图与期限。对照时另查实际后端及逐笔优先级。 |
| `te_backend.cpp` | [388–416](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp#L388-L416) | 普通基准的批量请求构造、提交和状态查询。 |
| `master_service.cpp` | [4032–4041](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/master_service.cpp#L4032-L4041) | 已有对象或组路由可能触发重复键错误，循环写入应按轮次分代。 |

## 四　设备文档与相关工作

- [昇腾 RDMA Traffic Class](https://www.hiascend.com/doc_center/source/zh/canncommercial/850/commlib/hcclug/hcclug_000095.html) 与 [Service Level](https://www.hiascend.com/doc_center/source/zh/canncommercial/850/commlib/hcclug/hcclug_000096.html) 用于核对报文标记及服务等级与流控要求。网络映射须以实际设备为准。
- [昇腾网卡 TC 服务质量查询](https://www.hiascend.com/doc_center/source/zh/HDK/2610/A2/A2HCCN/hccntoola2_092.html) 与 [发送侧调度说明](https://www.hiascend.com/doc_center/source/zh/HDK/2610/A2/A2HCCN/hccntoola2_151.html) 区分调度算法和带宽权重。[华为 DCB 说明](https://info.support.huawei.com/info-finder/encyclopedia/zh/DCB.html) 区分流控、调度和两端配置交换。
- [vLLM-Ascend 请求级传输优先级提案](https://github.com/vllm-project/vllm-ascend/pull/17844) 可借鉴按类准备引擎和逐层分批。所查[提案版本的适用范围](https://github.com/A-zhudong/vllm-ascend/blob/c0a41dc0c109427c5e02ca9cac367b2077d1833c/docs/source/user_guide/feature_guide/request_kv_qos.md#L43-L81)中，Store 路径要求关闭逐层模式。该提案不作为本次逐层 Store 已支持分级的证据。

评审结构参考 [Kubernetes 增强提案模板](https://github.com/kubernetes/enhancements/blob/master/keps/NNNN-kep-template/README.md) 的目标、测试与回退章节，以及 [TensorFlow RFC 模板](https://github.com/tensorflow/community/blob/master/rfcs/yyyymmdd-rfc-template.md) 的设计取舍与工程影响部分。
