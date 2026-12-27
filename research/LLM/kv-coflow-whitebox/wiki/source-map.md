# 源码定位索引

在本页查图号或符号。蓝色路径指向对应提交中的实际行，含函数调用、分支条件或状态变量。最后一列对应交互图的源码编号，带 @ 的位置为同文件的指定行。

[返回调研页](README.md)　·　[打开矢量图](KV-sequence.svg)

## A　启动与资源注册

各端初始化的关键位置，按依赖归类。只沿传统 TE、Ascend Direct、默认分发器与同步执行器追踪。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| A-01 | 启动本地 Worker · `make_worker_process` | [vllm-project/vllm/vllm/v1/executor/multiproc_executor.py#L195](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L195) | X49 |
| A-02 | 选择 NPU · `set_device` | [vllm-project/vllm-ascend/vllm_ascend/worker/worker.py#L440](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/worker.py#L440) | X50 |
| A-03 | 装配执行侧连接器 · `KVPoolWorker` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L148](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L148) | P50@148 |
| A-04 | 创建存储后端 · `real_backend` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L460](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L460) | P58@460 |
| A-05 | 声明贡献容量 · `global_segment_size` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L269](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L269) | Y07 |
| A-06 | 选择 TE 后端 · `AscendDirectTransport` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/multi_transport.cpp#L461](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L461) | D01 |
| A-07 | 创建传输执行器 · `TransferExecutorBase::Create` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L147](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L147) | X01 |
| A-08 | 选择同步分支 · `SyncTransferExecutor` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L104](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L104) | D02@104 |
| A-09 | 按端点初始化 ADXL · `Initialize` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L277](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L277) | M48 |
| A-10 | 引擎工厂选路 · `CreateEngine` | [hicann/hixl/src/llm_datadist/api/adxl_engine_impl.cc#L107](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/llm_datadist/api/adxl_engine_impl.cc#L107) | N09 |
| A-11 | 本图选择 HixlEngine · `HixlEngine` | [hicann/hixl/src/hixl/engine/engine_factory.cc#L49](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/engine_factory.cc#L49) | R02@49 |
| A-12 | 装配默认线程池 · `DefaultSliceDispatcher` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L160](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L160) | C13@160 |
| A-13 | 存储端分配段 · `allocate_buffer_allocator_memory` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L1015](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L1015) | Y02 |
| A-14 | 申请主机内存 · `aclrtMallocHost` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_allocator.cpp#L217](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_allocator.cpp#L217) | Y04 |
| A-15 | 发布可用存储段 · `MountSegment` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L1072](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L1072) | Y05 |
| A-16 | 注册本地 KV 缓存 · `register_kv_caches` | [vllm-project/vllm-ascend/vllm_ascend/worker/model_runner_v1.py#L4684](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/model_runner_v1.py#L4684) | P48 |
| A-17 | 核对缓存组件布局 · `use_layerwise` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1012](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1012) | P58@1012 |
| A-18 | 按组件取传输片段 · `_get_cache_transfer_segments` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1130](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1130) | P58@1130 |
| A-19 | 启动 KV 发送线程 · `kv_send_thread.start` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L804](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L804) | A06@804 |
| A-20 | 启动 KV 接收线程 · `kv_recv_thread.start` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L871](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L871) | P72@871 |

## B　P 侧请求与本轮调度

以聊天请求、普通调度步、多进程执行和 V1 Runner 为例。省略采样及非 KV 相关返回链。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| B-01 | 接收聊天请求 · `create_chat_completion` | [vllm-project/vllm/vllm/entrypoints/openai/chat_completion/api_router.py#L62](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/entrypoints/openai/chat_completion/api_router.py#L62) | P01 |
| B-02 | 登记请求 · `add_request` | [vllm-project/vllm/vllm/v1/engine/async_llm.py#L685](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/engine/async_llm.py#L685) | P08 |
| B-03 | 向 EngineCore 发送 ADD · `_send_input` | [vllm-project/vllm/vllm/v1/engine/core_client.py#L1221](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/engine/core_client.py#L1221) | P11 |
| B-04 | 送入输入队列 · `put_nowait` | [vllm-project/vllm/vllm/v1/engine/core.py#L1787](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/engine/core.py#L1787) | P14 |
| B-05 | 加入调度器 · `scheduler.add_request` | [vllm-project/vllm/vllm/v1/engine/core.py#L484](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/engine/core.py#L484) | P17 |
| B-06 | 选择本轮请求 · `schedule` | [vllm-project/vllm/vllm/v1/engine/core.py#L600](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/engine/core.py#L600) | P20 |
| B-07 | 查询外部前缀 · `get_num_new_matched_tokens` | [vllm-project/vllm/vllm/v1/core/sched/scheduler.py#L937](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L937) | P22 |
| B-08 | 打包 KV 元数据 · `_build_kv_connector_meta` | [vllm-project/vllm/vllm/v1/core/sched/scheduler.py#L1436](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L1436) | P25 |
| B-09 | 投递本轮计算 · `execute_model` | [vllm-project/vllm/vllm/v1/engine/core.py#L601](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/engine/core.py#L601) | P20@601 |
| B-10 | 向多个 rank 派发 · `collective_rpc` | [vllm-project/vllm/vllm/v1/executor/multiproc_executor.py#L343](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L343) | P26 |
| B-11 | 进入 NPU Runner · `model_runner.execute_model` | [vllm-project/vllm-ascend/vllm_ascend/worker/worker.py#L808](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/worker.py#L808) | P27 |
| B-12 | 进入前向上下文 · `maybe_get_kv_connector_output` | [vllm-project/vllm-ascend/vllm_ascend/worker/model_runner_v1.py#L2566](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/model_runner_v1.py#L2566) | P28@2566 |
| B-13 | 绑定本轮传输计划 · `bind_connector_metadata` | [vllm-project/vllm/vllm/v1/worker/kv_connector_model_runner_mixin.py#L80](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/worker/kv_connector_model_runner_mixin.py#L80) | P29 |
| B-14 | 准备各层任务 · `prepare_layerwise_step` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L331](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L331) | P52 |
| B-15 | 按协议建立会话 · `prepare_layerwise_sessions` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2985](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2985) | P54 |

## C　P 侧空间申请与层计划

会话保存副本位置。Master 处理控制信息，实际 KV 数据经传输后端搬运。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| C-01 | 提取需保存的新键 · `_prepare_layerwise_put_session` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2758](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2758) | P56@2758 |
| C-02 | 生成对象 key · `_make_mooncake_layerwise_key` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2613](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2613) | X53 |
| C-03 | 确定新增键及对象大小 · `_start_layerwise_put_keys` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2631](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2631) | P58 |
| C-04 | 分批申请空间 · `batch_put_start` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2524](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2524) | B01 |
| C-05 | 跨 Python 与 C++ 绑定 · `batch_put_session_start` | [kvcache-ai/Mooncake/mooncake-integration/store/store_py.cpp#L3085](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3085) | U02 |
| C-06 | 核对重复写会话 · `session_mutex_` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5649](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5649) | M02 |
| C-07 | 按大小组织申请 · `StartBatchPutForSizes` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5680](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5680) | M03 |
| C-08 | 发送 BatchPutStart · `invoke_batch_rpc` | [kvcache-ai/Mooncake/mooncake-store/src/master_client.cpp#L614](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/master_client.cpp#L614) | M06 |
| C-09 | Master 处理单键 · `PutStart` | [kvcache-ai/Mooncake/mooncake-store/src/rpc_service.cpp#L470](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/rpc_service.cpp#L470) | M07 |
| C-10 | 分配内存副本 · `Allocate` | [kvcache-ai/Mooncake/mooncake-store/src/master_service.cpp#L4098](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/master_service.cpp#L4098) | Y01 |
| C-11 | 安装本地写会话 · `put_sessions_` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5700](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5700) | M03@5700 |
| C-12 | 构造当前层计划 · `_process_save_for_layer_batch` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2988](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2988) | P54@2988 |
| C-13 | 遍历多个请求 · `for request in requests` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1611](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1611) | P58@1611 |
| C-14 | 收集本层块范围 · `LayerTransferTask` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1685](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1685) | P58@1685 |
| C-15 | 排除重复保存键 · `seen_save_keys` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L435](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L435) | X44 |

## D　当前层计算与发送队列

循环范围为每层、每组、每批。模型线程与后台发送线程可重叠，行距不表示耗时。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| D-01 | 回到上下文主体 · `yield output` | [vllm-project/vllm/vllm/v1/worker/kv_connector_model_runner_mixin.py#L90](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/worker/kv_connector_model_runner_mixin.py#L90) | P29@90 |
| D-02 | 运行模型 · `_model_forward` | [vllm-project/vllm-ascend/vllm_ascend/worker/model_runner_v1.py#L2595](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/model_runner_v1.py#L2595) | P28 |
| D-03 | 触发层保存钩子 · `maybe_save_kv_layer_to_connector` | [vllm-project/vllm-ascend/vllm_ascend/attention/dsa_v1.py#L1926](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/dsa_v1.py#L1926) | P35 |
| D-04 | 连接器转交执行侧 · `save_kv_layer` | [vllm-project/vllm-ascend/vllm_ascend/attention/utils.py#L610](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/utils.py#L610) | P36 |
| D-05 | 记录 NPU 事件 · `record` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3203](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3203) | A08@3203 |
| D-06 | 投递本层任务列表 · `add_request` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3208](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3208) | A08 |
| D-07 | 末层才检查排空 · `_wait_for_final_layer_save` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3222](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3222) | P58@3222 |
| D-08 | 发送线程取队 · `request_queue.get` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L817](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L817) | A09@817 |
| D-09 | 选范围处理路径 · `_handle_range_layer_tasks` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1888](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1888) | U03 |
| D-10 | 生成各 key 地址行 · `build_addrs` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1848](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1848) | A13@1848 |
| D-11 | 计算对象内偏移 · `layer_object_offset` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L476](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L476) | P75 |
| D-12 | 等待本层源数据就绪 · `synchronize` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1793](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1793) | B02@1793 |
| D-13 | 读取分批配置 · `layerwise_max_transfer_blocks` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L292](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L292) | V01 |
| D-14 | 按字节上限分片 · `packet_size` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780) | P74 |
| D-15 | 按键数切批 · `rows_per_batch` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L789](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L789) | P74@789 |
| D-16 | 调用本批范围写 · `batch_copy_put` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1810](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1810) | B02 |

## E　写会话校验与 Scatter

范围描述包含源位置、远端段、对象基址、偏移和长度。以下取有效非空写入的成功路径。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| E-01 | 确定底层方法名 · `batch_put_from_multi_buffer_ranges` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L395](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L395) | B03 |
| E-02 | 进入 C++ 写接口 · `batch_put_from_multi_buffer_ranges` | [kvcache-ai/Mooncake/mooncake-integration/store/store_py.cpp#L3103](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3103) | B04 |
| E-03 | 锁内校验 · `session_mutex_` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5740](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5740) | M08@5740 |
| E-04 | 逐键登记在途 · `inflight_transfers` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5771](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5771) | M08 |
| E-05 | 在锁外发起传输 · `BatchTransferWriteRanges` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5806](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5806) | M09@5806 |
| E-06 | 按内存副本和片段展开 · `builder.Add` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4426](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4426) | M11 |
| E-07 | 追加一条范围 · `ScatterTransferRange` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L196](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L196) | M10@196 |
| E-08 | 循环外只提交一次 · `SubmitScatter` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4442](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4442) | B06@4442 |
| E-09 | 进入 TE · `submitScatter` | [kvcache-ai/Mooncake/mooncake-store/src/transfer_task.cpp#L1122](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/transfer_task.cpp#L1122) | B08 |
| E-10 | 构造批操作 · `ScatterTransferOperation` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1388](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1388) | M44 |
| E-11 | 解析对端段句柄 · `openSegment` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1183](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1183) | M12@1183 |
| E-12 | 生成传输请求 · `TransferRequest` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1194](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194) | M12@1194 |
| E-13 | 选传统 TE · `legacy->submitScatter` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1222](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1222) | M13 |
| E-14 | 逐请求匹配后端 · `selectTransport` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/multi_transport.cpp#L144](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L144) | M16@144 |
| E-15 | 检查能否合组 · `supportsGroupedScatter` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/multi_transport.cpp#L159](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L159) | M16 |
| E-16 | 按后端实例提交 · `submitTransferTask` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/multi_transport.cpp#L184](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L184) | M16@184 |

## F　传输分组与两个执行上下文

F-03 以后，Store 等待与池线程执行可在时间上重叠。J 段汇合。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| F-01 | 任务转切片 · `InitializeSlice` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L311](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L311) | M19@311 |
| F-02 | 第一次分组 · `seg_to_slices` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L72](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L72) | M21 |
| F-03 | 每组投递一个池任务 · `pool->enqueue` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L78](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L78) | M21@78 |
| F-04 | 提交栈返回 · `return ScatterTransferOperation` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1387](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1387) | M44@1387 |
| F-05 | 执行线甲 · Store 等本批 · `operation->wait` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4452](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4452) | B06 |
| F-06 | 执行线甲 · 循环检查 · `poll` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L989](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L989) | B10@989 |
| F-07 | 执行线乙 · 池线程取队 · `queue_mutex_` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L225](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L225) | M24@225 |
| F-08 | 执行入队的回调 · `task()` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L234](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L234) | M24 |
| F-09 | 进入传输执行器 · `processSliceList` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L98](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L98) | M21@98 |
| F-10 | 第二次分组 · `resolveTargetAdxlEngineName` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L609](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L609) | M25@609 |
| F-11 | 组内依次执行 · `processHomogeneousSliceList` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L614](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L614) | M25 |
| F-12 | 判断同引擎快路径 · `need_local_copy` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L669](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L669) | M26@669 |
| F-13 | 执行远端操作 · `execute` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L682](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L682) | M26@682 |

## G　显式建连与同步调用

连接可复用。首次建连见 G-02 至 G-08。自动建连时移至 HixlEngine 内检查。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| G-01 | 检查已连接集合 · `connection_mutex_` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L305](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L305) | M27 |
| G-02 | 显式连接未命中 · `Connect` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L313](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L313) | M27@313 |
| G-03 | 按对端串行建连 · `client_lock` | [hicann/hixl/src/hixl/engine/client_manager.cc#L69](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/client_manager.cc#L69) | X11@69 |
| G-04 | 新建本地客户端 · `MakeShared<HixlClient>` | [hicann/hixl/src/hixl/engine/client_manager.cc#L59](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/client_manager.cc#L59) | X12 |
| G-05 | 匹配双方端点 · `MatchEndpoints` | [hicann/hixl/src/hixl/engine/hixl_client.cc#L70](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_client.cc#L70) | X15 |
| G-06 | 创建 Direct 处理器 · `DirectClientHandler::Create` | [hicann/hixl/src/hixl/engine/client_handler_factory.cc#L21](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/client_handler_factory.cc#L21) | X16 |
| G-07 | 取得 CS 客户端句柄 · `HixlCSClientCreate` | [hicann/hixl/src/hixl/engine/direct_client_handler.cc#L46](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/direct_client_handler.cc#L46) | X17 |
| G-08 | 连到对端 · `HixlCSClientConnect` | [hicann/hixl/src/hixl/engine/direct_client_handler.cc#L59](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/direct_client_handler.cc#L59) | X18 |
| G-09 | 组织一组描述符 · `op_descs.emplace_back` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L71](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L71) | D03@71 |
| G-10 | 工作线程同步调用 · `TransferSync` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L75](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L75) | D03 |
| G-11 | ADXL 向引擎转交 · `engine_->TransferSync` | [hicann/hixl/src/llm_datadist/api/adxl_engine_impl.cc#L151](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/llm_datadist/api/adxl_engine_impl.cc#L151) | T06 |
| G-12 | 查已连接客户端 · `GetClient` | [hicann/hixl/src/hixl/engine/hixl_engine.cc#L197](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_engine.cc#L197) | N27@197 |
| G-13 | 客户端锁 · `mutex_` | [hicann/hixl/src/hixl/engine/hixl_client.cc#L148](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_client.cc#L148) | N28@148 |
| G-14 | Direct 处理器锁 · `mutex_` | [hicann/hixl/src/hixl/engine/direct_client_handler.cc#L108](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/direct_client_handler.cc#L108) | N29@108 |
| G-15 | 提交同步批写 · `HixlCSClientBatchPutSync` | [hicann/hixl/src/hixl/engine/direct_client_handler.cc#L117](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/direct_client_handler.cc#L117) | N29 |
| G-16 | 句柄转对象 · `BatchTransferSync` | [hicann/hixl/src/hixl/cs/hixl_cs.cc#L179](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs.cc#L179) | X38 |
| G-17 | CS 客户端锁 · `mutex_` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L973](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L973) | N31@973 |

## H　设备批处理与 HCOMM

仅对照 Device 端点且匹配所示内核与通道的情形。Host 端点走 H-02，跳过其余设备步骤。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| H-01 | 按本地端点分支 · `IsDeviceEndpoint` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L984](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L984) | N31@984 |
| H-02 | Host 端点旁路 · `BatchTransferHostSync` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L994](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L994) | N31@994 |
| H-03 | Device 端点取槽 · `AcquireSharedSlot` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L898](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L898) | X19 |
| H-04 | 按描述符数拆小批 · `LaunchDeviceChunkedKernels` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L921](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L921) | N38@921 |
| H-05 | 在设备流投递内核 · `aclrtLaunchKernelWithConfig` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L822](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L822) | X23 |
| H-06 | 主机侧等共享流 · `aclrtSynchronizeStreamWithTimeout` | [hicann/hixl/src/hixl/cs/hixl_cs_client.cc#L925](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L925) | N38 |
| H-07 | 设备侧写内核 · `HixlBatchTransfer` | [hicann/hixl/src/ops/hixl_kernel/hixl_batch_transfer.cc#L204](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/ops/hixl_kernel/hixl_batch_transfer.cc#L204) | X40 |
| H-08 | 锁定传输上下文 · `transfer_lock` | [hicann/hixl/src/ops/hixl_kernel/hixl_batch_transfer.cc#L168](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/ops/hixl_kernel/hixl_batch_transfer.cc#L168) | X26 |
| H-09 | 进入批量任务 · `HixlBatchTransferTask` | [hicann/hixl/src/ops/hixl_kernel/hixl_batch_transfer.cc#L185](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/ops/hixl_kernel/hixl_batch_transfer.cc#L185) | X27 |
| H-10 | 批量调用或逐条回退 · `TransferWithBatch` | [hicann/hixl/src/ops/hixl_kernel/hixl_batch_transfer.cc#L112](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/ops/hixl_kernel/hixl_batch_transfer.cc#L112) | N32 |
| H-11 | HCOMM 实际通道分派 · `BatchTransferAsync` | [hicann/hcomm/src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc#L782](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc#L782) | N33 |

## I　工作队列与门铃

硬件相关的条件分支。I-01 对照通道初始化的配置值，其余行定位设备实际发送代码。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| I-01 | RoCE 通道配置回看 · `queueNum` | [hicann/hixl/src/hixl/cs/endpoint.cc#L58](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/endpoint.cc#L58) | N30@58 |
| I-02 | 设备批传入口 · `BatchTransferImpl` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1451](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1451) | N34@1451 |
| I-03 | 构造工作队列项 · `ConstructPayLoadWqe` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1436](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1436) | N34@1436 |
| I-04 | 提交工作队列项 · `SubmitWqeBatch` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1443](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1443) | N34 |
| I-05 | 计算本次备选 QP 数 · `multiQpThreshold_` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1520](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1520) | N34@1520 |
| I-06 | 单 QP 与多 QP 分流 · `UseMultiQp` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1400](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1400) | X29 |
| I-07 | 单 QP 路径 · `RdmaSendAsync` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L579](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L579) | X30 |
| I-08 | 多 QP 路径 · `RdmaSendAsync` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1567](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1567) | X31 |
| I-09 | 提交 WR 列表 · `TxWrList` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L837](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L837) | N35 |
| I-10 | 派发门铃任务 · `RdmaSend` | [hicann/hcomm/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L861](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L861) | N35@861 |

## J　P 侧汇合、提交与收尾

成功、失败、超时分开统计。非末层继续处理后续任务，末层才提交相应对象。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| J-01 | 执行线乙 · 切片回写 · `markSuccess` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L93](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L93) | M32 |
| J-02 | 执行线甲 · 再读状态 · `getStatus` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1276](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1276) | B11@1276 |
| J-03 | 核对切片结果 · `success_slice_count` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/multi_transport.cpp#L309](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L309) | M33@309 |
| J-04 | 批操作结束 · `finish` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1336](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1336) | B11@1336 |
| J-05 | 等待返回，逐项核验 · `results` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4454](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4454) | B06@4454 |
| J-06 | 退出守卫回收计数 · `inflight_transfers` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5799](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5799) | M09@5799 |
| J-07 | 检查失败键 · `failed_keys` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1814](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1814) | B12@1814 |
| J-08 | 组末层提交 · `batch_commit` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1825](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1825) | B12 |
| J-09 | 封写并等在途归零 · `session_cv_.wait` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5868](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5868) | M35 |
| J-10 | 提交内存副本 · `BatchPutEnd` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5890](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5890) | B14 |
| J-11 | 发布副本 · `mark_complete` | [kvcache-ai/Mooncake/mooncake-store/src/master_service.cpp#L4583](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/master_service.cpp#L4583) | M41 |
| J-12 | 本层任务收尾 · `layer_save_finished_events` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1871](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1871) | A13@1871 |
| J-13 | 回看 P 的末层等待 · `unfinished_tasks` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3234](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3234) | P58@3234 |

## K　D 侧独立调度与 GET 会话

下方假设命中完整可读前缀，非混合块键路径。上一步的发布不是 D 侧的直接函数入口。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| K-01 | 判断可读性 · `batch_is_readable` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L415](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L415) | P65 |
| K-02 | 登记本地缓存块 · `update_state_after_alloc` | [vllm-project/vllm/vllm/v1/core/sched/scheduler.py#L1187](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L1187) | P23 |
| K-03 | 派发读取计划 · `_build_kv_connector_meta` | [vllm-project/vllm/vllm/v1/core/sched/scheduler.py#L1436](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L1436) | P25 |
| K-04 | 为命中键开读会话 · `_open_layerwise_get_sessions` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2756](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2756) | P56 |
| K-05 | 按批启动 GET · `batch_get_start` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2536](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2536) | G03 |
| K-06 | 向 Master 查询副本 · `BatchQuery` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5463](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5463) | G06@5463 |
| K-07 | 选一份完整内存副本 · `SelectCompleteMemoryReplica` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5482](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5482) | G06 |
| K-08 | 推进预取窗口 · `window_end` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3120](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3120) | G08 |
| K-09 | 投递加载任务 · `recv_thread.add_request` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3110](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3110) | G08@3110 |
| K-10 | 按需等待旧槽释放 · `_wait_for_event` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2127](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2127) | G17@2127 |
| K-11 | 准备本地目标行 · `build_addrs` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2144](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2144) | L11@2144 |
| K-12 | 逐批发起读请求 · `batch_copy_get` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2107](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2107) | G10 |
| K-13 | 进入 C++ 客户端 · `batch_get_into_multi_buffer_ranges` | [kvcache-ai/Mooncake/mooncake-integration/store/store_py.cpp#L3054](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3054) | G05@3054 |
| K-14 | 传入选中副本列表 · `BatchTransferReadRanges` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5581](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5581) | G11 |
| K-15 | 构造 READ 请求 · `builder.Add` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4343](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4343) | G12 |
| K-16 | 提交读批次 · `SubmitScatter` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4354](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4354) | G12@4354 |

## L　D 读取分支与使用

本地和远端是两个候选分支。副本同机不保证走本地快路径。L-09 起汇合。

| 图号 | 操作 | 所在仓库及完整路径 | 映射 |
|---|---|---|---|
| L-01 | 定位读源段 · `target_id` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transfer_engine.cpp#L1198](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1198) | M12@1198 |
| L-02 | 交给池线程 · `enqueue` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L78](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L78) | M21@78 |
| L-03 | 判断本地拷贝 · `need_local_copy` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L671](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L671) | M26@671 |
| L-04 | 本地读 · 确认方向 · `ACL_MEMCPY_HOST_TO_DEVICE` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp#L145](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp#L145) | X51@145 |
| L-05 | 本地读 · 拷贝数据 · `CopyWithBatch` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp#L118](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp#L118) | X52 |
| L-06 | 远端读 · 复用通信路径 · `TransferSync` | [kvcache-ai/Mooncake/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L75](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L75) | D03 |
| L-07 | 远端读 · 同步批取 · `HixlCSClientBatchGetSync` | [hicann/hixl/src/hixl/engine/direct_client_handler.cc#L119](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/direct_client_handler.cc#L119) | N29@119 |
| L-08 | 远端读 · 设备示例 · `HixlBatchTransfer` | [hicann/hixl/src/ops/hixl_kernel/hixl_batch_transfer.cc#L214](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/ops/hixl_kernel/hixl_batch_transfer.cc#L214) | X41 |
| L-09 | D 侧等整批 · `operation->wait` | [kvcache-ai/Mooncake/mooncake-store/src/client_service.cpp#L4364](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4364) | G12@4364 |
| L-10 | 再次检查读租约 · `lease_deadlines` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5590](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5590) | G11@5590 |
| L-11 | 失败时标记无效块 · `_mark_invalid_range_indices` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2113](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2113) | L11@2113 |
| L-12 | 通知本层加载结束 · `layer_load_finished_events` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2160](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2160) | L11@2160 |
| L-13 | 计算侧进入等待钩子 · `wait_for_kv_layer_from_connector` | [vllm-project/vllm-ascend/vllm_ascend/attention/dsa_v1.py#L1887](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/dsa_v1.py#L1887) | P34 |
| L-14 | 有任务才等待 · `layer_load_finished_events` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3151](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3151) | B15 |
| L-15 | 末层或中止时清理 · `_finish_current_layerwise_load_sessions` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3179](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3179) | G13 |
| L-16 | 终止分支释放拥有者 · `_lock` | [vllm-project/vllm-ascend/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/session_tracker.py#L124](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/session_tracker.py#L124) | G20@124 |
| L-17 | 删除本地 GET 会话 · `get_sessions_.erase` | [kvcache-ai/Mooncake/mooncake-store/src/real_client.cpp#L5608](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5608) | G15 |
| L-18 | D 侧继续本层计算 · `_prepare_caches_before_attention` | [vllm-project/vllm-ascend/vllm_ascend/attention/dsa_v1.py#L1888](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/dsa_v1.py#L1888) | P34@1888 |
