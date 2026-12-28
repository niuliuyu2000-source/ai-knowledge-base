# 源码定位索引

按图号查文件、行号与实际符号。仓库路径相对固定提交根目录。图中省略的调用上下文可按完整路径打开。

| 仓库 | 版本 | 固定提交 |
|---|---|---|
| vllm-project/vllm | v0.30.0 | `ced6857afa0ea7b2e3f0846a62e1394e90f15607` |
| vllm-project/vllm-ascend | v0.30.0 | `c09d3e20b9c45c80b34ae3781440d90904a44023` |
| kvcache-ai/Mooncake | v0.3.13-rc1 | `e5598b0992cc258b06d22f24d875480e8931a28e` |
| hicann/hixl | v9.1.0 | `c12f9a56ab66299f62adb7f1f3f34d92e725e856` |
| hicann/hcomm | v9.1.0 | `4ca1db912ce02a5f5075849a3fa3faaf731bdd60` |

## N　连接器入口与角色识别

各段按功能组织，并非从头到尾逐行必经。F2、F3、F4 走 Store 示例。名称相近不代表调用方向和提交粒度相同。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| N-01 | 先检查外部模块 · `importlib.import_module` | vLLM · `vllm/distributed/kv_transfer/kv_connector/factory.py` | 107 |
| N-02 | Ascend 批量拉取 · `MooncakeConnectorV2` | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` | 56 |
| N-03 | Ascend 逐层直传 · `mooncake_layerwise_connector` | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` | 87 |
| N-04 | Store 入口 · `MooncakeConnectorStoreV1` | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` | 74 |
| N-05 | 逐层块键协议 · `block_key` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_layerwise.py` | 27 |
| N-06 | 组合连接器条件 · `connector.save_kv_layer` | Ascend · `vllm_ascend/distributed/kv_transfer/ascend_multi_connector.py` | 165 |

## A　启动与资源注册

各端初始化的关键位置，按依赖归类。只沿传统 TE、Ascend Direct、默认分发器与同步执行器追踪。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| A-01 | 启动本地 Worker · `make_worker_process` | vLLM · `vllm/v1/executor/multiproc_executor.py` | 195 |
| A-02 | 选择 NPU · `set_device` | Ascend · `vllm_ascend/worker/worker.py` | 440 |
| A-03 | 装配执行侧连接器 · `KVPoolWorker` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py` | 148 |
| A-04 | 创建存储后端 · `real_backend` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 460 |
| A-05 | 声明贡献容量 · `global_segment_size` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` | 269 |
| A-06 | 选择 TE 后端 · `AscendDirectTransport` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 461 |
| A-07 | 创建传输执行器 · `TransferExecutorBase::Create` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` | 147 |
| A-08 | 选择同步分支 · `SyncTransferExecutor` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 104 |
| A-09 | 按端点初始化 ADXL · `Initialize` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 277 |
| A-10 | 引擎工厂选路 · `CreateEngine` | HIXL · `src/llm_datadist/api/adxl_engine_impl.cc` | 107 |
| A-11 | 本图选择 HixlEngine · `HixlEngine` | HIXL · `src/hixl/engine/engine_factory.cc` | 49 |
| A-12 | 装配默认线程池 · `DefaultSliceDispatcher` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` | 160 |
| A-13 | 存储端分配段 · `allocate_buffer_allocator_memory` | Mooncake · `mooncake-store/src/real_client.cpp` | 1015 |
| A-14 | 申请主机内存 · `aclrtMallocHost` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_allocator.cpp` | 217 |
| A-15 | 发布可用存储段 · `MountSegment` | Mooncake · `mooncake-store/src/real_client.cpp` | 1072 |
| A-16 | 注册本地 KV 缓存 · `register_kv_caches` | Ascend · `vllm_ascend/worker/model_runner_v1.py` | 4684 |
| A-17 | 核对缓存组件布局 · `use_layerwise` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 1012 |
| A-18 | 按组件取传输片段 · `_get_cache_transfer_segments` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 1130 |
| A-19 | 启动 Store 发送线程 · `kv_send_thread.start` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 804 |
| A-20 | 启动 Store 接收线程 · `kv_recv_thread.start` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 871 |

## B　请求与本轮调度

下方选 V1 Runner、非混合组。F1 按实际连接器走 P 或 Q。Store 路径按方向走 C、K 或 S。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| B-01 | 接收聊天请求 · `create_chat_completion` | vLLM · `vllm/entrypoints/openai/chat_completion/api_router.py` | 62 |
| B-02 | 登记请求 · `add_request` | vLLM · `vllm/v1/engine/async_llm.py` | 685 |
| B-03 | 向 EngineCore 发送 ADD · `_send_input` | vLLM · `vllm/v1/engine/core_client.py` | 1221 |
| B-04 | 送入输入队列 · `put_nowait` | vLLM · `vllm/v1/engine/core.py` | 1787 |
| B-05 | 加入调度器 · `scheduler.add_request` | vLLM · `vllm/v1/engine/core.py` | 484 |
| B-06 | 选择本轮请求 · `schedule` | vLLM · `vllm/v1/engine/core.py` | 600 |
| B-07 | 查询外部前缀 · `get_num_new_matched_tokens` | vLLM · `vllm/v1/core/sched/scheduler.py` | 937 |
| B-08 | 打包 KV 元数据 · `_build_kv_connector_meta` | vLLM · `vllm/v1/core/sched/scheduler.py` | 1436 |
| B-09 | 投递本轮计算 · `execute_model` | vLLM · `vllm/v1/engine/core.py` | 601 |
| B-10 | 向多个 rank 派发 · `collective_rpc` | vLLM · `vllm/v1/executor/multiproc_executor.py` | 343 |
| B-11 | 进入 NPU Runner · `model_runner.execute_model` | Ascend · `vllm_ascend/worker/worker.py` | 808 |
| B-12 | 进入前向上下文 · `maybe_get_kv_connector_output` | Ascend · `vllm_ascend/worker/model_runner_v1.py` | 2566 |
| B-13 | 绑定本轮传输计划 · `bind_connector_metadata` | vLLM · `vllm/v1/worker/kv_connector_model_runner_mixin.py` | 80 |
| B-14 | 准备各层任务 · `prepare_layerwise_step` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py` | 331 |
| B-15 | 按协议建立会话 · `prepare_layerwise_sessions` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2985 |

## P　F1a　按块批量直传

仅选下面一种实现。有效 KV 字节方向均为 P 到 D。READ 由 D 拉取，WRITE 由 P 推送。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| P-01 | Ascend V1 · D 发起 · `kv_recv_thread.add_request` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 3906 |
| P-02 | 按对端维护请求队列 · `peer_key` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 652 |
| P-03 | 检查活跃处理者 · `active_peer_request_handlers` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 657 |
| P-04 | 提交对端处理循环 · `executor.submit` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 662 |
| P-05 | 构造块传输列表 · `_transfer_kv_cache_all_groups` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 736 |
| P-06 | D 端批量 READ · `batch_transfer_sync_read` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 1042 |
| P-07 | Ascend V2 / Pull · `add_requests` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` | 1600 |
| P-08 | 每个传输桶提交任务 · `executor.submit` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` | 569 |
| P-09 | D 端批量 READ · `batch_transfer_sync_read` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` | 1415 |
| P-10 | 回收各桶结果 · `as_completed` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` | 590 |
| P-11 | 上游同名实现 · D 请求 · `sock.send` | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` | 1917 |
| P-12 | P 等待发送条件 · `ready.wait` | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` | 1306 |
| P-13 | P 批量 WRITE · `batch_transfer_sync_write` | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` | 1676 |

## Q　F1b　逐层直接传输

与 P 段互为候选。P 发送线程按 session 写 D 端设备缓冲，不经过 Store 对象提交。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| Q-01 | P 绑定层元数据 · `prepare_layerwise_step` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 826 |
| Q-02 | P 启动逐层发送线程 · `KVCacheSendingLayerThread` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 1533 |
| Q-03 | P 侧层保存入口 · `is_kv_producer` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 1891 |
| Q-04 | 取当前层设备事件 · `_cache_write_events` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 1908 |
| Q-05 | 组织本层任务 · `SendTask` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 2001 |
| Q-06 | 投递逐层任务 · `send_queue.put` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 2039 |
| Q-07 | P 发送线程取任务 · `send_queue.get` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 284 |
| Q-08 | 生成传输描述 · `_transfer_kv_cache` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 290 |
| Q-09 | 等待发送条件 · `wait_event.synchronize` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 549 |
| Q-10 | 逐个 session 遍历 · `session_meta.items` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 554 |
| Q-11 | 本轮同步 WRITE · `batch_transfer_sync_write` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 557 |
| Q-12 | 返回后检查末层 · `total_layers` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 302 |
| Q-13 | 发送分块结束信号 · `callback_func` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 313 |
| Q-14 | 发送控制消息 · `ensure_zmq_send` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 2149 |
| Q-15 | D 按来源汇总完成 · `trans_count` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 649 |
| Q-16 | 层等待钩子为空 · `pass` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 2184 |

## T　F1　直传的 TE 提交与返回

P 或 Q 进入本段。两种接口均在发起侧调用同步批包装。与 Store 的 E 段并列，互不串接。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| T-01 | 写入分支 · `TransferOpcode::WRITE` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 450 |
| T-02 | 读取分支 · `TransferOpcode::READ` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 459 |
| T-03 | 锁内查询段句柄 · `lock_guard` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 582 |
| T-04 | 每个地址项构造请求 · `target_offset` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 614 |
| T-05 | 分配 TE 批号 · `allocateBatchID` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 621 |
| T-06 | 同步包装内部提交 · `submitTransfer` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 627 |
| T-07 | 传统 TE 转交 · `submitTransfer` | Mooncake · `mooncake-transfer-engine/include/transfer_engine_impl.h` | 130 |
| T-08 | 直传无 Scatter 合组表 · `nullptr` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 127 |
| T-09 | 提交方轮询整批 · `getBatchTransferStatus` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 647 |
| T-10 | 逐任务检查 · `getTransferStatus` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 380 |
| T-11 | 成功后释放并返回 · `freeBatchID` | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 650 |

## S　F4　D 侧 Decode 回写条件

仅缓存增量符合条件时才进入共用 Store 写链。不同于 F1 的直传接收。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| S-01 | 检查消费者写入权限 · `force_skip_save` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` | 998 |
| S-02 | 核对数据平面 · `use_layerwise_transfer` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` | 81 |
| S-03 | 核对复用布局 · `layerwise_offload` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` | 237 |
| S-04 | 检查本步是否跳过 · `new_block_ids` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` | 1033 |
| S-05 | 允许 Decode 增量 · `save_decode_cache` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` | 911 |
| S-06 | 计算保存边界 · `chunk_boundary` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` | 1167 |
| S-07 | 检查可用块哈希 · `full_block_count` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` | 1191 |
| S-08 | 检查已有加载计划 · `load_spec` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` | 1212 |
| S-09 | 核对执行端的保存资格 · `can_save` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2596 |
| S-10 | 按块计算终点 · `save_end_token` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2600 |

## C　F2 / F4　写入空间申请与层计划

会话保存副本位置。Master 处理控制信息，实际 KV 数据经传输后端搬运。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| C-01 | 提取需保存的新键 · `_prepare_layerwise_put_session` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2758 |
| C-02 | 生成对象 key · `_make_mooncake_layerwise_key` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2613 |
| C-03 | 确定新增键及对象大小 · `_start_layerwise_put_keys` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2631 |
| C-04 | 分批申请空间 · `batch_put_start` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2524 |
| C-05 | 跨 Python 与 C++ 绑定 · `batch_put_session_start` | Mooncake · `mooncake-integration/store/store_py.cpp` | 3085 |
| C-06 | 核对重复写会话 · `session_mutex_` | Mooncake · `mooncake-store/src/real_client.cpp` | 5649 |
| C-07 | 按大小组织申请 · `StartBatchPutForSizes` | Mooncake · `mooncake-store/src/real_client.cpp` | 5680 |
| C-08 | 发送 BatchPutStart · `invoke_batch_rpc` | Mooncake · `mooncake-store/src/master_client.cpp` | 614 |
| C-09 | Master 处理单键 · `PutStart` | Mooncake · `mooncake-store/src/rpc_service.cpp` | 470 |
| C-10 | 分配内存副本 · `Allocate` | Mooncake · `mooncake-store/src/master_service.cpp` | 4098 |
| C-11 | 安装本地写会话 · `put_sessions_` | Mooncake · `mooncake-store/src/real_client.cpp` | 5700 |
| C-12 | 构造当前层计划 · `_process_save_for_layer_batch` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2988 |
| C-13 | 遍历多个请求 · `for request in requests` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 1611 |
| C-14 | 收集本层块范围 · `LayerTransferTask` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 1685 |
| C-15 | 排除重复保存键 · `seen_save_keys` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 435 |

## D　F2 / F4　逐层计算与发送队列

循环范围为每层、每组、每批。模型线程与后台发送线程可重叠，行距不表示耗时。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| D-01 | 回到上下文主体 · `yield output` | vLLM · `vllm/v1/worker/kv_connector_model_runner_mixin.py` | 90 |
| D-02 | 运行模型 · `_model_forward` | Ascend · `vllm_ascend/worker/model_runner_v1.py` | 2595 |
| D-03 | 触发层保存钩子 · `maybe_save_kv_layer_to_connector` | Ascend · `vllm_ascend/attention/dsa_v1.py` | 1926 |
| D-04 | 连接器转交执行侧 · `save_kv_layer` | Ascend · `vllm_ascend/attention/utils.py` | 610 |
| D-05 | 记录 NPU 事件 · `record` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3203 |
| D-06 | 投递本层任务列表 · `add_request` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3208 |
| D-07 | 末层才检查排空 · `_wait_for_final_layer_save` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3222 |
| D-08 | 发送线程取队 · `request_queue.get` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 817 |
| D-09 | 选范围处理路径 · `_handle_range_layer_tasks` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1888 |
| D-10 | 生成各 key 地址行 · `build_addrs` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1848 |
| D-11 | 计算对象内偏移 · `layer_object_offset` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 476 |
| D-12 | 等待本层源数据就绪 · `synchronize` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1793 |
| D-13 | 读取分批配置 · `layerwise_max_transfer_blocks` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 292 |
| D-14 | 按字节上限分片 · `packet_size` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 780 |
| D-15 | 按键数切批 · `rows_per_batch` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 789 |
| D-16 | 调用本批范围写 · `batch_copy_put` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1810 |

## E　F2 / F4　写会话校验与 Scatter

F2、F4 从 E-01 进入。F3 从 K-16 转 E-09。F1 从 T-08 转 E-14，直传不经 Store 写会话。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| E-01 | 确定底层方法名 · `batch_put_from_multi_buffer_ranges` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` | 395 |
| E-02 | 进入 C++ 写接口 · `batch_put_from_multi_buffer_ranges` | Mooncake · `mooncake-integration/store/store_py.cpp` | 3103 |
| E-03 | 锁内校验 · `session_mutex_` | Mooncake · `mooncake-store/src/real_client.cpp` | 5740 |
| E-04 | 逐键登记在途 · `inflight_transfers` | Mooncake · `mooncake-store/src/real_client.cpp` | 5771 |
| E-05 | 在锁外发起传输 · `BatchTransferWriteRanges` | Mooncake · `mooncake-store/src/real_client.cpp` | 5806 |
| E-06 | 按内存副本和片段展开 · `builder.Add` | Mooncake · `mooncake-store/src/client_service.cpp` | 4426 |
| E-07 | 追加一条范围 · `ScatterTransferRange` | Mooncake · `mooncake-store/src/client_service.cpp` | 196 |
| E-08 | 循环外只提交一次 · `SubmitScatter` | Mooncake · `mooncake-store/src/client_service.cpp` | 4442 |
| E-09 | 进入 TE · `submitScatter` | Mooncake · `mooncake-store/src/transfer_task.cpp` | 1122 |
| E-10 | 构造批操作 · `ScatterTransferOperation` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1388 |
| E-11 | 解析对端段句柄 · `openSegment` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1183 |
| E-12 | 生成传输请求 · `TransferRequest` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1194 |
| E-13 | 选传统 TE · `legacy->submitScatter` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1222 |
| E-14 | 逐请求匹配后端 · `selectTransport` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 144 |
| E-15 | 检查能否合组 · `supportsGroupedScatter` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 159 |
| E-16 | 按后端实例提交 · `submitTransferTask` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 184 |

## F　共用后端　分组与线程交接

F-04 至 F-06 只演示 Store 写方。F1 看 T-09 至 T-11，F3 看 L-09。F-07 起的工作线程可以与调用者等待重叠。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| F-01 | 任务转切片 · `InitializeSlice` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` | 311 |
| F-02 | 第一次分组 · `seg_to_slices` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` | 72 |
| F-03 | 每组投递一个池任务 · `pool->enqueue` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` | 78 |
| F-04 | 提交栈返回 · `return ScatterTransferOperation` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1387 |
| F-05 | 执行线甲 · Store 等本批 · `operation->wait` | Mooncake · `mooncake-store/src/client_service.cpp` | 4452 |
| F-06 | 执行线甲 · 循环检查 · `poll` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 989 |
| F-07 | 执行线乙 · 池线程取队 · `queue_mutex_` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` | 225 |
| F-08 | 执行入队的回调 · `task()` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` | 234 |
| F-09 | 进入传输执行器 · `processSliceList` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` | 98 |
| F-10 | 第二次分组 · `resolveTargetAdxlEngineName` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 609 |
| F-11 | 组内依次执行 · `processHomogeneousSliceList` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 614 |
| F-12 | 判断同引擎快路径 · `need_local_copy` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 669 |
| F-13 | 执行远端读写 · `execute` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 682 |

## G　共用后端　显式建连与同步调用

远端通信示例。首次显式建连看 G-02 至 G-08，复用可跳过。READ 换用 L-07 的 Get，数据方向与 WRITE 相反。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| G-01 | 检查已连接集合 · `connection_mutex_` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 305 |
| G-02 | 显式连接未命中 · `Connect` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 313 |
| G-03 | 按对端串行建连 · `client_lock` | HIXL · `src/hixl/engine/client_manager.cc` | 69 |
| G-04 | 新建本地客户端 · `MakeShared<HixlClient>` | HIXL · `src/hixl/engine/client_manager.cc` | 59 |
| G-05 | 匹配双方端点 · `MatchEndpoints` | HIXL · `src/hixl/engine/hixl_client.cc` | 70 |
| G-06 | 创建 Direct 处理器 · `DirectClientHandler::Create` | HIXL · `src/hixl/engine/client_handler_factory.cc` | 21 |
| G-07 | 取得 CS 客户端句柄 · `HixlCSClientCreate` | HIXL · `src/hixl/engine/direct_client_handler.cc` | 46 |
| G-08 | 连到对端 · `HixlCSClientConnect` | HIXL · `src/hixl/engine/direct_client_handler.cc` | 59 |
| G-09 | 组织一组描述符 · `op_descs.emplace_back` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` | 71 |
| G-10 | 工作线程同步调用 · `TransferSync` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` | 75 |
| G-11 | ADXL 向引擎转交 · `engine_->TransferSync` | HIXL · `src/llm_datadist/api/adxl_engine_impl.cc` | 151 |
| G-12 | 查已连接客户端 · `GetClient` | HIXL · `src/hixl/engine/hixl_engine.cc` | 197 |
| G-13 | 客户端锁 · `mutex_` | HIXL · `src/hixl/engine/hixl_client.cc` | 148 |
| G-14 | Direct 处理器锁 · `mutex_` | HIXL · `src/hixl/engine/direct_client_handler.cc` | 108 |
| G-15 | 提交同步批写 · `HixlCSClientBatchPutSync` | HIXL · `src/hixl/engine/direct_client_handler.cc` | 117 |
| G-16 | 句柄转对象 · `BatchTransferSync` | HIXL · `src/hixl/cs/hixl_cs.cc` | 179 |
| G-17 | CS 客户端锁 · `mutex_` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 973 |

## H　共用后端　设备批处理与 HCOMM

仅对照 Device 端点且匹配所示内核与通道的情形。Host 端点走 H-02，跳过其余设备步骤。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| H-01 | 按本地端点分支 · `IsDeviceEndpoint` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 984 |
| H-02 | Host 端点旁路 · `BatchTransferHostSync` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 994 |
| H-03 | Device 端点取槽 · `AcquireSharedSlot` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 898 |
| H-04 | 按描述符数拆小批 · `LaunchDeviceChunkedKernels` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 921 |
| H-05 | 在设备流投递内核 · `aclrtLaunchKernelWithConfig` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 822 |
| H-06 | 主机侧等共享流 · `aclrtSynchronizeStreamWithTimeout` | HIXL · `src/hixl/cs/hixl_cs_client.cc` | 925 |
| H-07 | 设备侧写内核示例 · `HixlBatchTransfer` | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` | 204 |
| H-08 | 锁定传输上下文 · `transfer_lock` | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` | 168 |
| H-09 | 进入批量任务 · `HixlBatchTransferTask` | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` | 185 |
| H-10 | 批量调用或逐条回退 · `TransferWithBatch` | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` | 112 |
| H-11 | HCOMM 实际通道分派 · `BatchTransferAsync` | HCOMM · `src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc` | 782 |

## I　条件实现　工作队列与门铃

硬件相关的条件分支。I-01 对照通道初始化的配置值，其余行定位设备实际发送代码。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| I-01 | RoCE 通道配置回看 · `queueNum` | HIXL · `src/hixl/cs/endpoint.cc` | 58 |
| I-02 | 设备批传入口 · `BatchTransferImpl` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 1451 |
| I-03 | 构造工作队列项 · `ConstructPayLoadWqe` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 1436 |
| I-04 | 提交工作队列项 · `SubmitWqeBatch` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 1443 |
| I-05 | 计算本次备选 QP 数 · `multiQpThreshold_` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 1520 |
| I-06 | 单 QP 与多 QP 分流 · `UseMultiQp` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 1400 |
| I-07 | 单 QP 路径 · `RdmaSendAsync` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 579 |
| I-08 | 多 QP 路径 · `RdmaSendAsync` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 1567 |
| I-09 | 提交 WR 列表 · `TxWrList` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 837 |
| I-10 | 派发门铃任务 · `RdmaSend` | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 861 |

## J　切片回写与 Store 写方收尾

J-01 为同步成功回写。F1 由 T-09 等待，F3 见 L-09。Store 写入在 J-02 起汇合，含本地 Copy 分支。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| J-01 | 执行线乙 · 切片回写 · `markSuccess` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` | 93 |
| J-02 | 执行线甲 · 再读状态 · `getStatus` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1276 |
| J-03 | 核对切片结果 · `success_slice_count` | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` | 309 |
| J-04 | 批操作结束 · `finish` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1336 |
| J-05 | 等待返回，逐项核验 · `results` | Mooncake · `mooncake-store/src/client_service.cpp` | 4454 |
| J-06 | 退出守卫回收计数 · `inflight_transfers` | Mooncake · `mooncake-store/src/real_client.cpp` | 5799 |
| J-07 | 检查失败键 · `failed_keys` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1814 |
| J-08 | 组末层提交 · `batch_commit` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1825 |
| J-09 | 封写并等在途归零 · `session_cv_.wait` | Mooncake · `mooncake-store/src/real_client.cpp` | 5868 |
| J-10 | 提交内存副本 · `BatchPutEnd` | Mooncake · `mooncake-store/src/real_client.cpp` | 5890 |
| J-11 | 发布副本 · `mark_complete` | Mooncake · `mooncake-store/src/master_service.cpp` | 4583 |
| J-12 | 本层任务收尾 · `layer_save_finished_events` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 1871 |
| J-13 | 回看写方末层等待 · `unfinished_tasks` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3234 |

## K　F3　P 命中缓存与 GET 会话

复用已有数据时可先走此段，再计算缺失部分。与前面的写入属于独立操作。此处按 P 读取举例。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| K-01 | 判断可读性 · `batch_is_readable` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` | 415 |
| K-02 | 登记本地缓存块 · `update_state_after_alloc` | vLLM · `vllm/v1/core/sched/scheduler.py` | 1187 |
| K-03 | 派发读取计划 · `_build_kv_connector_meta` | vLLM · `vllm/v1/core/sched/scheduler.py` | 1436 |
| K-04 | 为命中键开读会话 · `_open_layerwise_get_sessions` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2756 |
| K-05 | 按批启动 GET · `batch_get_start` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 2536 |
| K-06 | 向 Master 查询副本 · `BatchQuery` | Mooncake · `mooncake-store/src/real_client.cpp` | 5463 |
| K-07 | 选一份完整内存副本 · `SelectCompleteMemoryReplica` | Mooncake · `mooncake-store/src/real_client.cpp` | 5482 |
| K-08 | 推进预取窗口 · `window_end` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3120 |
| K-09 | 投递加载任务 · `recv_thread.add_request` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3110 |
| K-10 | 按需等待旧槽释放 · `_wait_for_event` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 2127 |
| K-11 | 准备本地目标行 · `build_addrs` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 2144 |
| K-12 | 逐批发起读请求 · `batch_copy_get` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 2107 |
| K-13 | 进入 C++ 客户端 · `batch_get_into_multi_buffer_ranges` | Mooncake · `mooncake-integration/store/store_py.cpp` | 3054 |
| K-14 | 传入选中副本列表 · `BatchTransferReadRanges` | Mooncake · `mooncake-store/src/real_client.cpp` | 5581 |
| K-15 | 构造 READ 请求 · `builder.Add` | Mooncake · `mooncake-store/src/client_service.cpp` | 4343 |
| K-16 | 提交读批次 · `SubmitScatter` | Mooncake · `mooncake-store/src/client_service.cpp` | 4354 |

## L　F3　P 读取路径与计算恢复

若 Store 在另一台主机，跟 L-06 到 L-08。本地分支仅供对照。L-09 等待与后端执行可重叠。

| 图号 | 功能与源码符号 | 仓库 / 文件 | 行 |
|---|---|---|---:|
| L-01 | 定位读源段 · `target_id` | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` | 1198 |
| L-02 | 交给池线程 · `enqueue` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` | 78 |
| L-03 | 判断本地拷贝 · `need_local_copy` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 671 |
| L-04 | 本地读 · 确认方向 · `ACL_MEMCPY_HOST_TO_DEVICE` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp` | 145 |
| L-05 | 本地读 · 拷贝数据 · `CopyWithBatch` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp` | 118 |
| L-06 | 远端读 · 复用通信路径 · `TransferSync` | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` | 75 |
| L-07 | 远端读 · 同步批取 · `HixlCSClientBatchGetSync` | HIXL · `src/hixl/engine/direct_client_handler.cc` | 119 |
| L-08 | 远端读 · 设备示例 · `HixlBatchTransfer` | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` | 214 |
| L-09 | P 侧等整批 · `operation->wait` | Mooncake · `mooncake-store/src/client_service.cpp` | 4364 |
| L-10 | 再次检查读租约 · `lease_deadlines` | Mooncake · `mooncake-store/src/real_client.cpp` | 5590 |
| L-11 | 失败时标记无效块 · `_mark_invalid_range_indices` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 2113 |
| L-12 | 通知本层加载结束 · `layer_load_finished_events` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` | 2160 |
| L-13 | 计算侧进入等待钩子 · `wait_for_kv_layer_from_connector` | Ascend · `vllm_ascend/attention/dsa_v1.py` | 1887 |
| L-14 | 有任务才等待 · `layer_load_finished_events` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3151 |
| L-15 | 末层或中止时清理 · `_finish_current_layerwise_load_sessions` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` | 3179 |
| L-16 | 终止分支释放拥有者 · `_lock` | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/session_tracker.py` | 124 |
| L-17 | 删除本地 GET 会话 · `get_sessions_.erase` | Mooncake · `mooncake-store/src/real_client.cpp` | 5608 |
| L-18 | P 侧继续本层计算 · `_prepare_caches_before_attention` | Ascend · `vllm_ascend/attention/dsa_v1.py` | 1888 |
