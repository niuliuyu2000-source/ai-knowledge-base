# P2P 直传、Store 与 TE 逐行源码索引

各路径相对该仓库固定提交的根目录。先找图号，再按文件行号定位。静态调用关系可据此复核，实际部署分支另行确认。

| 仓库 | 版本 | 固定提交 |
|---|---|---|
| kvcache-ai/Mooncake | v0.3.13-rc1 | `e5598b0992cc258b06d22f24d875480e8931a28e` |
| hicann/hixl | v9.1.0 | `c12f9a56ab66299f62adb7f1f3f34d92e725e856` |
| hicann/hcomm | v9.1.0 | `4ca1db912ce02a5f5075849a3fa3faaf731bdd60` |
| vllm-project/vllm | v0.30.0 | `ced6857afa0ea7b2e3f0846a62e1394e90f15607` |
| vllm-project/vllm-ascend | v0.30.0 | `c09d3e20b9c45c80b34ae3781440d90904a44023` |

### A　启动与资源注册

先确认编译后端、分发器、执行器和端点类型。本图以默认分发器、同步执行器及 HixlEngine 为例。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| A-06 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L461 · `AscendDirectTransport` | 选择 TE 后端。依赖编译选项。仅凭 ascend 字样不能定路。 |
| A-07 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` L147 · `TransferExecutorBase::Create` | 创建传输执行器。决定如何发起传输和回收结果。 |
| A-08 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L104 · `SyncTransferExecutor` | 选择同步分支。同文件 L135–138 检查异步选项，另有查询路径。 |
| A-09 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L277 · `Initialize` | 按端点初始化 ADXL。传递端点名及内存、连接选项。 |
| A-10 | HIXL · `src/llm_datadist/api/adxl_engine_impl.cc` L107 · `CreateEngine` | 引擎工厂选路。FabricMemEngine、HixlEngine 或 CommEngine。 |
| A-11 | HIXL · `src/hixl/engine/engine_factory.cc` L49 · `HixlEngine` | 本图选择 HixlEngine。资源描述 1.3 是一种入口。另见同文件 58–61 行。 |
| A-12 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` L160 · `DefaultSliceDispatcher` | 装配默认线程池。agent_mode 与 roce_mode 同时启用时改走引擎队列。 |
| A-13 | Mooncake · `mooncake-store/src/real_client.cpp` L1015 · `allocate_buffer_allocator_memory` | 存储端分配段。示例取普通 Ascend 分支，非 FabricMem。 |
| A-14 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_allocator.cpp` L217 · `aclrtMallocHost` | 申请主机内存。此处是 Host RAM。设备缓冲另行登记。 |
| A-15 | Mooncake · `mooncake-store/src/real_client.cpp` L1072 · `MountSegment` | 发布可用存储段。具体放置要核对写会话返回的副本描述。 |

### N　先确认连接器身份

显式模块路径优先。普通注册名和 Ascend 的 V1、V2 等注册名需分开核对。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| N-01 | vLLM · `vllm/distributed/kv_transfer/kv_connector/factory.py` L107 · `importlib.import_module` | 先检查外部模块。外部模块路径可能改变最终解析到的实现。 |
| N-07 | vLLM · `vllm/distributed/kv_transfer/kv_connector/factory.py` L225 · `MooncakeConnector` | 默认批量直传注册。未覆盖模块时，按 vLLM 注册项选择。 |
| N-03 | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` L87 · `mooncake_layerwise_connector` | Ascend 逐层直传。独立连接器，向 D 侧目标地址写入。 |
| N-08 | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` L46 · `MooncakeConnectorV1` | Ascend V1 注册。注册名和代码中的类名不同。 |
| N-02 | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` L56 · `MooncakeConnectorV2` | Ascend 批量拉取。V1 与 V2 是不同实现。V2 / Pull 从 P 读。 |

### P　按块批量直传

默认 vLLM 注册名沿 P-11 至 P-18。Ascend 的 V1 看 P-01 至 P-06，V2 看 P-07 至 P-10。三者按实际实现择一。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| P-11 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1917 · `sock.send` | vLLM · D 发控制请求。D 发出接收需求。实际批写在 P-13。 |
| P-12 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1306 · `ready.wait` | P 等待发送条件。按就绪情况整理传输参数，再看 P-14。 |
| P-14 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1382 · `run_in_executor` | P 投递发送执行器。调用下方 P-13 的 _send_blocks，等结果返回。 |
| P-13 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1676 · `batch_transfer_sync_write` | P 批量 WRITE。P-14 投递后执行，转 T-01。成功返回再看 P-15。 |
| P-15 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1415 · `finished_sending_reqs` | P 汇总成功发送。检查 sent 与 need_send，按条件登记。 |
| P-16 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1423 · `send_multipart` | P 返回批响应。成功和失败条目分别传回。 |
| P-17 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1928 · `process_pulling_result` | D 处理接收结果。由 P-11 所在接收循环处理。 |
| P-18 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1992 · `finished_recving_reqs` | D 登记接收完成。成功项减少待收计数，归零时登记。 |
| P-01 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L3906 · `kv_recv_thread.add_request` | Ascend V1 · D 发起。D 交付本地与远端块信息，任务可按分片拆分。 |
| P-02 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L652 · `peer_key` | 按对端维护请求队列。主机与握手端口构成 peer_key，队列操作见 L655。 |
| P-03 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L657 · `active_peer_request_handlers` | 检查活跃处理者。有活跃处理者时先排队，不为每个请求立即开线程。 |
| P-04 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L662 · `executor.submit` | 提交对端处理循环。出队后进入请求处理，非整卡独占线程。 |
| P-05 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L736 · `_transfer_kv_cache_all_groups` | 构造块传输列表。按实际层、组与地址拼列表，不保证整请求一次发完。 |
| P-06 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L1042 · `batch_transfer_sync_read` | D 端批量 READ。转 T 段。成功后再跟踪任务计数和远端释放通知。 |
| P-07 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L1600 · `add_requests` | Ascend V2 / Pull。L1596 按对端分组，随后交给 D 接收线程。 |
| P-08 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L569 · `executor.submit` | 每个传输桶提交任务。按远端并行角色及缓存规格组织描述符。 |
| P-09 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L1415 · `batch_transfer_sync_read` | D 端批量 READ。同一请求可跨多个桶，调用量取决于实际布局。 |
| P-10 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L590 · `as_completed` | 回收各桶结果。在接收侧汇总 Future 及错误，检查 finished_requests。 |

### Q　逐层直传

发送侧按层投递，按会话写。Q-11 进入 T 段，返回后再看 Q-12 至 Q-16。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| Q-01 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L826 · `prepare_layerwise_step` | P 绑定层元数据。为当前传输准备层元数据，独立于 Store 写会话。 |
| Q-02 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L1533 · `KVCacheSendingLayerThread` | P 启动逐层发送线程。D 接收侧另有控制消息处理线程。 |
| Q-03 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L1891 · `is_kv_producer` | P 侧层保存入口。检查生产者身份和本轮请求元数据。 |
| Q-04 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L1908 · `_cache_write_events` | 取当前层设备事件。没有提前记录时可以补记事件。 |
| Q-05 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2001 · `SendTask` | 组织本层任务。携带层名列表、请求、块布局和等待事件。 |
| Q-06 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2039 · `send_queue.put` | 投递逐层任务。队列大小依配置而异。不要与 Store 发送队列混用。 |
| Q-07 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L284 · `send_queue.get` | P 发送线程取任务。取队之后调用请求处理函数。 |
| Q-08 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L290 · `_transfer_kv_cache` | 生成传输描述。根据实际分片、层列表及 session 构造源和目标地址。 |
| Q-09 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L549 · `wait_event.synchronize` | 等待发送条件。只在对应分支等此事件，其他布局可能等待重排流。 |
| Q-10 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L554 · `session_meta.items` | 逐个 session 遍历。一个层任务可分到多个目标会话。 |
| Q-11 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L557 · `batch_transfer_sync_write` | 本轮同步 WRITE。非空会话逐次调用。预建连操作另计。 |
| Q-12 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L302 · `total_layers` | 返回后检查末层。达到末层及分块结束条件才回调。 |
| Q-13 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L313 · `callback_func` | 发送分块结束信号。还需 chunk_finish。成功和失败通过标记区分。 |
| Q-14 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2149 · `ensure_zmq_send` | 发送控制消息。D 侧分流成功与失败通知，见 L687、692。 |
| Q-15 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L649 · `trans_count` | D 按来源汇总完成。按请求累计信号，达到预期数量才登记成功。 |
| Q-16 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2184 · `pass` | 层等待钩子为空。不能把逐层发送解释为 D 每收到一层就开始下一步。 |

### T　直传批接口与等待

T-08 接 E-14 至 E-16。T-09 与后端工作可重叠，成功返回连接器。直传不经过 Store 写会话。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| T-01 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L450 · `TransferOpcode::WRITE` | 写入分支。P 主动写，peer 为 D。 |
| T-02 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L459 · `TransferOpcode::READ` | 读取分支。D 主动读，peer 为 P，数据仍到 D。 |
| T-03 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L582 · `lock_guard` | 锁内查询段句柄。保护缓存查找和打开，不覆盖整段网络传输。 |
| T-04 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L614 · `target_offset` | 每个地址项构造请求。本地地址、对端地址和长度一一对齐。 |
| T-05 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L621 · `allocateBatchID` | 分配 TE 批号。批大小来自传入缓冲列表。 |
| T-06 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L627 · `submitTransfer` | 同步包装内部提交。无通知参数时直接调用 submitTransfer。 |
| T-07 | Mooncake · `mooncake-transfer-engine/include/transfer_engine_impl.h` L130 · `submitTransfer` | 传统 TE 转交。进入 MultiTransport，TENT 需要另核对。 |
| T-08 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L127 · `nullptr` | 直传无 Scatter 合组表。走 E-14 至 E-16、F-01 至 F-03 及 F-07 起。 |
| T-09 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L647 · `getBatchTransferStatus` | 提交方轮询整批。与后端工作并行，不调用 Store 的 operation->wait。 |
| T-10 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L380 · `getTransferStatus` | 逐任务检查。未命中整批完成快路径时，遍历各任务并处理失败。 |
| T-11 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L650 · `freeBatchID` | 成功后释放并返回。回到对应 P 或 Q 入口。另有失败、重试和超时处理。 |

### C　写会话与副本分配

Master 分配副本。写会话保留副本描述、对象大小和写模式。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| C-05 | Mooncake · `mooncake-integration/store/store_py.cpp` L3085 · `batch_put_session_start` | 跨 Python 与 C++ 绑定。按名称调用写会话入口，选普通 RealClient。 |
| C-06 | Mooncake · `mooncake-store/src/real_client.cpp` L5649 · `session_mutex_` | 核对重复写会话。保护实例内的会话表。Master RPC 在锁外。 |
| C-07 | Mooncake · `mooncake-store/src/real_client.cpp` L5680 · `StartBatchPutForSizes` | 按大小组织申请。按键和目标尺寸准备申请。 |
| C-08 | Mooncake · `mooncake-store/src/master_client.cpp` L614 · `invoke_batch_rpc` | 发送 BatchPutStart。申请控制面 RPC。 |
| C-09 | Mooncake · `mooncake-store/src/rpc_service.cpp` L470 · `PutStart` | Master 处理单键。按对象及放置策略分配资源。 |
| C-10 | Mooncake · `mooncake-store/src/master_service.cpp` L4098 · `Allocate` | 分配内存副本。候选空间由已挂载段和配置决定。 |
| C-11 | Mooncake · `mooncake-store/src/real_client.cpp` L5700 · `put_sessions_` | 记录本地写会话。记录副本列表和对象大小，后续范围写复用。 |

### E　范围写入与 TE 提交

Store 写从 E-02 开始，读从 K-16 接 E-09。直传由 T-08 接 E-14。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| E-02 | Mooncake · `mooncake-integration/store/store_py.cpp` L3103 · `batch_put_from_multi_buffer_ranges` | 进入 C++ 写接口。绑定层释放 GIL，仍由当前调用者等待返回。 |
| E-03 | Mooncake · `mooncake-store/src/real_client.cpp` L5740 · `session_mutex_` | 锁内校验。检查键是否可写，偏移和长度是否越界。 |
| E-04 | Mooncake · `mooncake-store/src/real_client.cpp` L5771 · `inflight_transfers` | 逐键登记在途。登记后出锁。计数单位与切片数不同。 |
| E-05 | Mooncake · `mooncake-store/src/real_client.cpp` L5806 · `BatchTransferWriteRanges` | 在锁外发起传输。退出守卫会重新加锁减计数。 |
| E-06 | Mooncake · `mooncake-store/src/client_service.cpp` L4426 · `builder.Add` | 按内存副本和片段展开。外层条目、中层副本、内层源片段。 |
| E-07 | Mooncake · `mooncake-store/src/client_service.cpp` L196 · `ScatterTransferRange` | 追加一条范围。这里每条范围只有一个片段。远端目标见 L198–200。 |
| E-08 | Mooncake · `mooncake-store/src/client_service.cpp` L4442 · `SubmitScatter` | 循环外只提交一次。一批可以覆盖多个请求、key 和副本。 |
| E-09 | Mooncake · `mooncake-store/src/transfer_task.cpp` L1122 · `submitScatter` | 进入 TE。由 Store 内部的提交器转交。 |
| E-10 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1388 · `ScatterTransferOperation` | 构造批操作。构造期间调用 build，等待句柄稍后返回。 |
| E-11 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1183 · `openSegment` | 解析对端段句柄。复用已打开的段，跳过零长度片段。 |
| E-12 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1194 · `TransferRequest` | 生成传输请求。目标位置等于副本基址加片段偏移。 |
| E-13 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1222 · `legacy->submitScatter` | 选传统 TE。TENT 在同文件 L1214–1218 分流。 |
| E-14 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L144 · `selectTransport` | 逐请求匹配后端。目标段描述和路由共同决定。 |
| E-15 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L159 · `supportsGroupedScatter` | 检查能否合组。连续、同组、同后端且支持才合组。Direct 默认不合。 |
| E-16 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L184 · `submitTransferTask` | 按后端实例提交。同一实例收到任务列表，提交次序不代表完成次序。 |

### F　切片分组与线程交接

F-03 后池线程从 F-07 取任务。直传等 T-09，Store 写等 F-05，读等 L-09。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| F-01 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` L311 · `InitializeSlice` | 任务转切片。本 Direct 入口对每个任务建立切片。 |
| F-02 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L72 · `seg_to_slices` | 第一次分组。按目标段 ID 和 READ 或 WRITE 分组。 |
| F-03 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L78 · `pool->enqueue` | 每组投递一个池任务。同段同方向的多个地址在此可只形成一个池任务。 |
| F-04 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1387 · `return ScatterTransferOperation` | 提交栈返回。调用方取得批操作句柄，后端可已开始工作。 |
| F-05 | Mooncake · `mooncake-store/src/client_service.cpp` L4452 · `operation->wait` | 执行线甲 · Store 等本批。等待者轮询软件状态。与下面的执行线乙重叠。 |
| F-06 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L989 · `poll` | 执行线甲 · 循环检查。未结束时休眠再查。完成汇总见 J 段。 |
| F-07 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` L225 · `queue_mutex_` | 执行线乙 · 池线程取队。等待条件变量时放锁，取队后在锁外执行回调。 |
| F-08 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` L234 · `task()` | 执行入队的回调。回到 slice_dispatcher.cpp 第 98 行。 |
| F-09 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L98 · `processSliceList` | 进入传输执行器。本组共享目标段和方向。 |
| F-10 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L609 · `resolveTargetAdxlEngineName` | 第二次分组。按对端引擎名再分。一个段可映射多个端点。 |
| F-11 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L614 · `processHomogeneousSliceList` | 组内依次执行。同一列表的各端点组顺序调用，其他池任务可重叠。 |
| F-12 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L669 · `need_local_copy` | 判断同引擎快路径。本地走 Copy，跳过 G–I 和 J-01。远端见下一行。 |
| F-13 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L682 · `execute` | 执行远端读写。此例走同步调用。可重试错误可能重入。 |

### G　显式建连与同步调用

需要通信时进入此段，已建连可复用。写用 Put，读通过 L-07 换为 Get。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| G-01 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L305 · `connection_mutex_` | 检查已连接集合。锁内查询并按需 Connect。命中可直接复用。 |
| G-02 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L313 · `Connect` | 显式连接未命中。调用目标 ADXL 引擎的连接入口。 |
| G-03 | HIXL · `src/hixl/engine/client_manager.cc` L69 · `client_lock` | 按对端串行建连。按远端引擎名查本地客户端并保护建连。 |
| G-04 | HIXL · `src/hixl/engine/client_manager.cc` L59 · `MakeShared<HixlClient>` | 新建本地客户端。对象位于发起端，已有客户端则复用。 |
| G-05 | HIXL · `src/hixl/engine/hixl_client.cc` L70 · `MatchEndpoints` | 匹配双方端点。选择实际处理器，以下要求 DIRECT。 |
| G-06 | HIXL · `src/hixl/engine/client_handler_factory.cc` L21 · `DirectClientHandler::Create` | 创建 Direct 处理器。其他处理器不沿以下分支。 |
| G-07 | HIXL · `src/hixl/engine/direct_client_handler.cc` L46 · `HixlCSClientCreate` | 取得 CS 客户端句柄。每个连接可复用，非逐 key 创建。 |
| G-08 | HIXL · `src/hixl/engine/direct_client_handler.cc` L59 · `HixlCSClientConnect` | 连到对端。完成初始化并进入连接表。 |
| G-09 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L71 · `op_descs.emplace_back` | 组织一组描述符。每个切片贡献本地地址、对端地址和长度。 |
| G-10 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L75 · `TransferSync` | 工作线程同步调用。进入 ADXL。同步成功返回后才标记切片。 |
| G-11 | HIXL · `src/llm_datadist/api/adxl_engine_impl.cc` L151 · `engine_->TransferSync` | ADXL 向引擎转交。由 A 段已选的实现接手。 |
| G-12 | HIXL · `src/hixl/engine/hixl_engine.cc` L197 · `GetClient` | 查已连接客户端。按对端名查本地客户端。显式模式先建连。 |
| G-13 | HIXL · `src/hixl/engine/hixl_client.cc` L148 · `mutex_` | 客户端锁。持锁执行到下层处理器返回。 |
| G-14 | HIXL · `src/hixl/engine/direct_client_handler.cc` L108 · `mutex_` | Direct 处理器锁。保护同一处理器的同步调用。 |
| G-15 | HIXL · `src/hixl/engine/direct_client_handler.cc` L117 · `HixlCSClientBatchPutSync` | 提交同步批写。读方向在 L119 调用对应的 Get 接口。 |
| G-16 | HIXL · `src/hixl/cs/hixl_cs.cc` L179 · `BatchTransferSync` | 句柄转对象。写入传入 is_get 为 false。 |
| G-17 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L973 · `mutex_` | CS 客户端锁。持锁检查地址，执行设备或主机分支。 |

### H　端点选择与设备批处理

Host 走 H-02，Device 才继续往下看。主机等待与设备执行可以重叠。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| H-01 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L984 · `IsDeviceEndpoint` | 按本地端点分支。有主机地址映射时先转换。端点类型与副本介质需分开核实。 |
| H-02 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L994 · `BatchTransferHostSync` | Host 端点旁路。内部异步发起并查询完成。成功后到 J-01。 |
| H-03 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L898 · `AcquireSharedSlot` | Device 端点取槽。流、任务和完成通知使用本次共享槽。 |
| H-04 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L921 · `LaunchDeviceChunkedKernels` | 按描述符数拆小批。仅在选中 Device 分支时按描述符数量拆分。 |
| H-05 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L822 · `aclrtLaunchKernelWithConfig` | 在设备流投递内核。与下方设备执行可重叠，依赖实际加载的内核。 |
| H-06 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L925 · `aclrtSynchronizeStreamWithTimeout` | 主机侧等共享流。这是等待方。下面切到设备执行，未结束前不能宣告批成功。 |
| H-07 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L204 · `HixlBatchTransfer` | 设备侧写内核示例。按 HixlBatchPut 同名入口对照，非普通函数跳转。 |
| H-08 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L168 · `transfer_lock` | 锁定传输上下文。仅在同一传输上下文中判断此锁的争用。 |
| H-09 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L185 · `HixlBatchTransferTask` | 进入批量任务。写入时构造本地源和对端目标描述。 |
| H-10 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L112 · `TransferWithBatch` | 批量调用或逐条回退。仅不支持批量的结果触发逐笔回退。 |
| H-11 | HCOMM · `src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc` L782 · `BatchTransferAsync` | HCOMM 实际通道分派。下一段只在匹配 TransportDeviceIbverbs 时成立。 |

### I　条件分支 · QP 与门铃

仅当通道匹配 TransportDeviceIbverbs 时适用。I-01 回看配置，I-07 与 I-08 二选一。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| I-01 | HIXL · `src/hixl/cs/endpoint.cc` L58 · `queueNum` | RoCE 通道配置回看。L25 默认值为 1，不能代表全卡活跃 QP。 |
| I-02 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1451 · `BatchTransferImpl` | 设备批传入口。按描述符解析地址和传输类型。 |
| I-03 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1436 · `ConstructPayLoadWqe` | 构造工作队列项。一个描述符与线上数据包并非一一映射。 |
| I-04 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1443 · `SubmitWqeBatch` | 提交工作队列项。取本列表中的最大长度，准备选择队列。 |
| I-05 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1520 · `multiQpThreshold_` | 计算本次备选 QP 数。依据最大项长度、每连接 QP 数和阈值。见 L1511–1528。 |
| I-06 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1400 · `UseMultiQp` | 单 QP 与多 QP 分流。按长度、阈值与队列数选单或多 QP。 |
| I-07 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L579 · `RdmaSendAsync` | 单 QP 路径。提交给对应队列。不能推出只能有一笔在途。 |
| I-08 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1567 · `RdmaSendAsync` | 多 QP 路径。按队列拆分后分别投递。实际选择需现场记录。 |
| I-09 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L837 · `TxWrList` | 提交 WR 列表。零长度项会改变提交方式，见同文件 L636–655。 |
| I-10 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L861 · `RdmaSend` | 派发门铃任务。可按条件只通知一次。此处不能推出链路利用率或包序。 |

### J　切片完成、整批汇合与发布

J-01 回写成功状态。直传回 T-09。Store 在 J-02 起检查批状态，写会话通过 J-09 单独结束。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| J-01 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L93 · `markSuccess` | 执行线乙 · 切片回写。下层同步成功返回后更新切片状态。失败另走重试或报错。 |
| J-02 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1276 · `getStatus` | 执行线甲 · 再读状态。承接 F-06。按任务汇总，与切片标记通过状态衔接。 |
| J-03 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L309 · `success_slice_count` | 核对切片结果。比较成功数、失败数和总数，未完成则继续检查。 |
| J-04 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1336 · `finish` | 批操作结束。完成状态汇总并释放批资源后结束。 |
| J-05 | Mooncake · `mooncake-store/src/client_service.cpp` L4454 · `results` | 等待返回，逐项核验。检查每个对象的传输结果。 |
| J-06 | Mooncake · `mooncake-store/src/real_client.cpp` L5799 · `inflight_transfers` | 退出守卫回收计数。重取会话锁并回收计数，通知可能的等待者。 |
| J-09 | Mooncake · `mooncake-store/src/real_client.cpp` L5868 · `session_cv_.wait` | 封写并等在途归零。等待时释放会话锁，醒后重取并检查。 |
| J-10 | Mooncake · `mooncake-store/src/real_client.cpp` L5890 · `BatchPutEnd` | 提交内存副本。经 MasterClient RPC 进入 Master 服务。 |
| J-11 | Mooncake · `mooncake-store/src/master_service.cpp` L4583 · `mark_complete` | 发布副本。只处理仍在处理状态且符合条件的目标副本。 |

### K　读会话与范围读取

读操作独立发起。K-16 提交后复用 E-09 起的路径。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| K-06 | Mooncake · `mooncake-store/src/real_client.cpp` L5463 · `BatchQuery` | 向 Master 查询副本。取回副本描述与租约，核对是否过期。 |
| K-07 | Mooncake · `mooncake-store/src/real_client.cpp` L5482 · `SelectCompleteMemoryReplica` | 选一份完整内存副本。在客户端选一份完整内存副本并记录在读会话。 |
| K-13 | Mooncake · `mooncake-integration/store/store_py.cpp` L3054 · `batch_get_into_multi_buffer_ranges` | 进入 C++ 客户端。核对租约和对象读取边界。 |
| K-14 | Mooncake · `mooncake-store/src/real_client.cpp` L5581 · `BatchTransferReadRanges` | 传入选中副本列表。每个有效键按一份完整副本展开范围。 |
| K-15 | Mooncake · `mooncake-store/src/client_service.cpp` L4343 · `builder.Add` | 构造 READ 请求。此处指定方向。数据从副本流向本地缓冲。 |
| K-16 | Mooncake · `mooncake-store/src/client_service.cpp` L4354 · `SubmitScatter` | 提交读批次。复用 E-09 及之后的范围展开、F 段分组和等待机制。 |

### L　读路径差异与租约复核

本地读走 L-04、L-05。远端读走 L-06 起。返回后核对租约。

| 图号 | 位置与符号 | 作用及条件 |
|---|---|---|
| L-01 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1198 · `target_id` | 定位读源段。经 TE 按目标段和 READ 方向组织任务。 |
| L-02 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L78 · `enqueue` | 交给池线程。按 F 段再解析对端名和实际路径。 |
| L-03 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L671 · `need_local_copy` | 判断本地拷贝。须满足同引擎、非 FabricMem 且本地拷贝引擎可用。 |
| L-04 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp` L145 · `ACL_MEMCPY_HOST_TO_DEVICE` | 本地读 · 确认方向。本地目标为设备、源为 Host 时，READ 选 H2D。 |
| L-05 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp` L118 · `CopyWithBatch` | 本地读 · 拷贝数据。示例跟批量拷贝，另有同步和异步拷贝分支。转 L-09。 |
| L-06 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L75 · `TransferSync` | 远端读 · 复用通信路径。未走本地旁路时，按 G 段提交 READ。 |
| L-07 | HIXL · `src/hixl/engine/direct_client_handler.cc` L119 · `HixlCSClientBatchGetSync` | 远端读 · 同步批取。hixl_cs.cc L197 传 true，再接 G-17。 |
| L-08 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L214 · `HixlBatchTransfer` | 远端读 · 设备示例。替代 H-07，接 H-08。使用 READ 描述。 |
| L-09 | Mooncake · `mooncake-store/src/client_service.cpp` L4364 · `operation->wait` | 读方等待整批。等待可与后端执行重叠，返回后核对逐项结果。 |
| L-10 | Mooncake · `mooncake-store/src/real_client.cpp` L5590 · `lease_deadlines` | 再次检查读租约。过期时撤销本地会话，不能把过期结果当成有效命中。 |
