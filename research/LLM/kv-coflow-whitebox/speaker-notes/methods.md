# KV 传输关键方法逐项讲稿

[三分钟讲解](README.md) · [总图与调研页](../wiki/) · [源码定位索引](../wiki/source-map.md)

讲解顺序为四类数据方向、TE 入口、共用后端、完成点。图中 F1 的两个直传示例择一讲，另一个只用来比较。

先说清楚哪一端发起操作，以及有效字节往哪里走。后面主要看 TE 把这些工作交给谁、在哪儿等待以及什么条件才算完成。

### P-03　D 端接收调度 · _submit_request

先按对端看队列。同一对端可能只有一个活跃处理者。　mooncake_connector.py L657

### P-06　D 端批量拉取 · _transfer_kv_cache_all_groups

D 负责发起读，字节仍从 P 到 D。核对每次列表长度。　mooncake_connector.py L1042

### Q-06　按层交接 · save_kv_layer

在这里发生线程交接。入队不代表本层数据已经到 D。　mooncake_layerwise_connector.py L2039

### Q-10　按会话批写 · _transfer_kv_cache

按层触发后还会按会话分组，一个层任务可以调用多次 TE。　mooncake_layerwise_connector.py L554

### Q-13　传输结果通知 · _handle_request

先查末层、分块结束和成功通知，再判断消费端何时可用。　mooncake_layerwise_connector.py L313

### T-06　直传批号和完成点 · batchTransferSync

第 627 行提交。等本批完成看 T-09 第 647 行，不能照搬 Store 的 wait。　transfer_engine_py.cpp L627

### T-08　直传与 Scatter 的分界 · MultiTransport::submitTransfer

比较 task_sizes 是否为空，区分 TE 合组和后端分组。　multi_transport.cpp L127

### S-05　D 侧写回条件 · build_connector_meta → _process_running_cached_request

生成 token 是计算事件。保存还要经过角色和配置筛选。　pool_scheduler.py L911

### S-08　增量是否可持久化 · ReqMeta.from_request_tracker

把解码步、可写完整块和实际回写三项分开统计。　metadata.py L1212

### D-16　逐层范围写 · _handle_range_request

上一层可以在传，下一层可以在算。批调用返回和对象发布要分开。　kv_transfer.py L1810

### E-04　写会话的临界区 · batch_put_from_multi_buffer_ranges

会话锁保护检查与登记，不包住整个传输。　real_client.cpp L5771

### E-08　副本展开与批等待 · BatchTransferWriteRanges

一次 Scatter 可含多键多副本，一次 wait 也可能包含多条传输。　client_service.cpp L4442

### F-03　默认分发器入池 · DefaultSliceDispatcher::enqueue

先数真正投递了多少次，再考虑线程池是否足够大。　slice_dispatcher.cpp L78

### F-11　按对端引擎再分 · processSliceList → processHomogeneousSliceList

分到两个端点不保证有两个同时运行的池任务。　transfer_executor_base.cpp L614

### G-10　显式连接与同步提交 · SyncTransferExecutor::execute

工作线程等的是一组描述符。切片标记成功不代表整个对象已发布。　sync_transfer_executor.cpp L75

### G-13　客户端持锁下调 · HixlClient::TransferSync

锁按对象生效。相同函数名或同一台机器都不足以证明共锁。　hixl_client.cc L148

### G-14　处理器的第二层锁 · DirectClientHandler::TransferSync

先确认实际处理器类型，再跟这把锁和读写分支。　direct_client_handler.cc L108

### G-17　客户端的第三层锁 · HixlCSClient::BatchTransferSync

把取锁等待和持锁执行分开计时，嵌套耗时不能累加。　hixl_cs_client.cc L973

### H-06　设备流同步 · BatchTransferDeviceSync

主机等流时设备可以正在执行，不能把两份耗时相加。　hixl_cs_client.cc L925

### I-06　单连接内的队列选择 · SubmitWqeBatch / UseMultiQp / GetActualQpNum

先查每连接配置，再查本次选择，最后查窗口内哪些队列真有字节通过。　transport_device_ibverbs.cc L1400

### J-09　发布前停止新写 · batch_put_session_end

对象何时可读，看成功发布。不能把每层写完当成对象发布。　real_client.cpp L5868

### K-07　P 选择完整副本 · batch_get_session_start

P 命中只说明有候选数据，读完还需要后续传输。　real_client.cpp L5482

### K-16　范围读取与批等待 · BatchTransferReadRanges

这是 F3，发起方在 P，负载字节在相反方向。　client_service.cpp L4354

### L-12　读端事件与失败 · _handle_range_layer_task

事件解除等待之后仍须核对块有效性。　kv_transfer.py L2160

## 函数速查

下表按时序图顺序列出所有关键位置，数字是图号，符号和行号可直接查图。下方只作备查，不需要整表朗读。

### N　连接器入口与角色识别

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| N-01 | factory.py L107 · `importlib.import_module` | 先检查外部模块。外部模块路径可能改变最终解析到的实现。 |
| N-02 | __init__.py L56 · `MooncakeConnectorV2` | Ascend 批量拉取。V1 与 V2 是不同实现。V2 / Pull 从 P 读。 |
| N-03 | __init__.py L87 · `mooncake_layerwise_connector` | Ascend 逐层直传。独立连接器，向 D 侧目标地址写入。 |
| N-04 | __init__.py L74 · `MooncakeConnectorStoreV1` | Store 入口。该名与 AscendStoreConnector 注册到同一个类。 |
| N-05 | mooncake_layerwise.py L27 · `block_key` | 逐层块键协议。Store 以键和对象偏移组织范围，不用直传的目标块表。 |
| N-06 | ascend_multi_connector.py L165 · `connector.save_kv_layer` | 组合连接器条件。若使用组合，按处理器顺序分派，不能据此认定同时启用。 |

### A　启动与资源注册

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| A-01 | multiproc_executor.py L195 · `make_worker_process` | 启动本地 Worker。多进程执行器按本地 rank 创建执行进程。 |
| A-02 | worker.py L440 · `set_device` | 选择 NPU。将逻辑设备映射到可见设备。 |
| A-03 | ascend_store_connector.py L148 · `KVPoolWorker` | 装配执行侧连接器。调度侧另建 KVPoolScheduler。 |
| A-04 | pool_worker.py L460 · `real_backend` | 创建存储后端。以下假设选中 Mooncake Store。 |
| A-05 | mooncake_backend.py L269 · `global_segment_size` | 声明贡献容量。不贡献内存的实例将容量设为 0。 |
| A-06 | multi_transport.cpp L461 · `AscendDirectTransport` | 选择 TE 后端。依赖编译选项。仅凭 ascend 字样不能定路。 |
| A-07 | ascend_direct_transport.cpp L147 · `TransferExecutorBase::Create` | 创建传输执行器。决定如何发起传输和回收结果。 |
| A-08 | transfer_executor_base.cpp L104 · `SyncTransferExecutor` | 选择同步分支。同文件 L135–138 检查异步选项，另有查询路径。 |
| A-09 | transfer_executor_base.cpp L277 · `Initialize` | 按端点初始化 ADXL。传递端点名及内存、连接选项。 |
| A-10 | adxl_engine_impl.cc L107 · `CreateEngine` | 引擎工厂选路。FabricMemEngine、HixlEngine 或 CommEngine。 |
| A-11 | engine_factory.cc L49 · `HixlEngine` | 本图选择 HixlEngine。资源描述 1.3 是一种入口。另见同文件 58–61 行。 |
| A-12 | ascend_direct_transport.cpp L160 · `DefaultSliceDispatcher` | 装配默认线程池。agent_mode 与 roce_mode 同时启用时改走引擎队列。 |
| A-13 | real_client.cpp L1015 · `allocate_buffer_allocator_memory` | 存储端分配段。示例取普通 Ascend 分支，非 FabricMem。 |
| A-14 | ascend_allocator.cpp L217 · `aclrtMallocHost` | 申请主机内存。此处是 Host RAM。设备缓冲另行登记。 |
| A-15 | real_client.cpp L1072 · `MountSegment` | 发布可用存储段。具体放置要核对写会话返回的副本描述。 |
| A-16 | model_runner_v1.py L4684 · `register_kv_caches` | 注册本地 KV 缓存。分别登记各层地址、长度与步长。 |
| A-17 | pool_worker.py L1012 · `use_layerwise` | 核对缓存组件布局。逐层模式跳过相邻 MLA 组件合并优化。 |
| A-18 | pool_worker.py L1130 · `_get_cache_transfer_segments` | 按组件取传输片段。独立张量按各自布局处理，页间空隙可导致再拆分。 |
| A-19 | pool_worker.py L804 · `kv_send_thread.start` | 启动 Store 发送线程。逐层块键且可保存时，使用 LayerSendingThread。 |
| A-20 | pool_worker.py L871 · `kv_recv_thread.start` | 启动 Store 接收线程。另有接收任务队列，实际读写取决于角色与任务。 |

### B　请求与本轮调度

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| B-01 | api_router.py L62 · `create_chat_completion` | 接收聊天请求。服务层构造模型输入，进入异步生成。 |
| B-02 | async_llm.py L685 · `add_request` | 登记请求。为当前请求准备输出接收机制。 |
| B-03 | core_client.py L1221 · `_send_input` | 向 EngineCore 发送 ADD。跨进程消息，下行从输入侧继续。 |
| B-04 | core.py L1787 · `put_nowait` | 送入输入队列。引擎主循环取出后分派。 |
| B-05 | core.py L484 · `scheduler.add_request` | 加入调度器。新请求进入等候队列，后到请求可参加后续调度步。 |
| B-06 | core.py L600 · `schedule` | 选择本轮请求。根据预算、可用块等确定本步 token。 |
| B-07 | scheduler.py L937 · `get_num_new_matched_tokens` | 查询外部前缀。仅在满足连接器与命中检查条件时执行。 |
| B-08 | scheduler.py L1436 · `_build_kv_connector_meta` | 打包 KV 元数据。供执行端恢复本轮的读写计划。 |
| B-09 | core.py L601 · `execute_model` | 投递本轮计算。普通路径取得 future，控制线程以后再收结果。 |
| B-10 | multiproc_executor.py L343 · `collective_rpc` | 向多个 rank 派发。各个执行进程接到相应指令。 |
| B-11 | worker.py L808 · `model_runner.execute_model` | 进入 NPU Runner。示例跟随 V1 Runner。 |
| B-12 | model_runner_v1.py L2566 · `maybe_get_kv_connector_output` | 进入前向上下文。先绑定元数据，随后才执行模型。 |
| B-13 | kv_connector_model_runner_mixin.py L80 · `bind_connector_metadata` | 绑定本轮传输计划。按实例分派。以下 B-14、15 仅 Store。 |
| B-14 | ascend_store_connector.py L331 · `prepare_layerwise_step` | 准备各层任务。早于该轮逐层 KV 产生。 |
| B-15 | pool_worker.py L2985 · `prepare_layerwise_sessions` | 按协议建立会话。以下跟非混合组的 block_key 路径。 |

### P　F1a　按块批量直传

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| P-01 | mooncake_connector.py L3906 · `kv_recv_thread.add_request` | Ascend V1 · D 发起。D 交付本地与远端块信息，任务可按分片拆分。 |
| P-02 | mooncake_connector.py L652 · `peer_key` | 按对端维护请求队列。主机与握手端口构成 peer_key，队列操作见 L655。 |
| P-03 | mooncake_connector.py L657 · `active_peer_request_handlers` | 检查活跃处理者。有活跃处理者时先排队，不为每个请求立即开线程。 |
| P-04 | mooncake_connector.py L662 · `executor.submit` | 提交对端处理循环。出队后进入请求处理，非整卡独占线程。 |
| P-05 | mooncake_connector.py L736 · `_transfer_kv_cache_all_groups` | 构造块传输列表。按实际层、组与地址拼列表，不保证整请求一次发完。 |
| P-06 | mooncake_connector.py L1042 · `batch_transfer_sync_read` | D 端批量 READ。转 T 段。成功后再跟踪任务计数和远端释放通知。 |
| P-07 | pull_worker.py L1600 · `add_requests` | Ascend V2 / Pull。L1596 按对端分组，随后交给 D 接收线程。 |
| P-08 | pull_worker.py L569 · `executor.submit` | 每个传输桶提交任务。按远端并行角色及缓存规格组织描述符。 |
| P-09 | pull_worker.py L1415 · `batch_transfer_sync_read` | D 端批量 READ。同一请求可跨多个桶，调用量取决于实际布局。 |
| P-10 | pull_worker.py L590 · `as_completed` | 回收各桶结果。在接收侧汇总 Future 及错误，检查 finished_requests。 |
| P-11 | mooncake_connector.py L1917 · `sock.send` | 上游同名实现 · D 请求。此处为 vLLM 自带连接器，仅作名称消歧。 |
| P-12 | mooncake_connector.py L1306 · `ready.wait` | P 等待发送条件。在 P 侧准备数据并构建地址表。 |
| P-13 | mooncake_connector.py L1676 · `batch_transfer_sync_write` | P 批量 WRITE。同样的字节方向，发起方与 Ascend Pull 不同。 |

### Q　F1b　逐层直接传输

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| Q-01 | mooncake_layerwise_connector.py L826 · `prepare_layerwise_step` | P 绑定层元数据。从 B-13 接入，独立于 Store 生命周期。 |
| Q-02 | mooncake_layerwise_connector.py L1533 · `KVCacheSendingLayerThread` | P 启动逐层发送线程。D 接收侧另有控制消息处理线程。 |
| Q-03 | mooncake_layerwise_connector.py L1891 · `is_kv_producer` | P 侧层保存入口。检查生产者身份和本轮请求元数据。 |
| Q-04 | mooncake_layerwise_connector.py L1908 · `_cache_write_events` | 取当前层设备事件。没有提前记录时可以补记事件。 |
| Q-05 | mooncake_layerwise_connector.py L2001 · `SendTask` | 组织本层任务。携带层名列表、请求、块布局和等待事件。 |
| Q-06 | mooncake_layerwise_connector.py L2039 · `send_queue.put` | 投递逐层任务。队列大小依配置而异。不要与 Store 发送队列混用。 |
| Q-07 | mooncake_layerwise_connector.py L284 · `send_queue.get` | P 发送线程取任务。取队之后调用请求处理函数。 |
| Q-08 | mooncake_layerwise_connector.py L290 · `_transfer_kv_cache` | 生成传输描述。根据实际分片、层列表及 session 构造源和目标地址。 |
| Q-09 | mooncake_layerwise_connector.py L549 · `wait_event.synchronize` | 等待发送条件。只在对应分支等此事件，其他布局可能等待重排流。 |
| Q-10 | mooncake_layerwise_connector.py L554 · `session_meta.items` | 逐个 session 遍历。一个层任务可分到多个目标会话。 |
| Q-11 | mooncake_layerwise_connector.py L557 · `batch_transfer_sync_write` | 本轮同步 WRITE。每个非空列表走 T 段。L2115 的预建连流量另计。 |
| Q-12 | mooncake_layerwise_connector.py L302 · `total_layers` | 返回后检查末层。达到末层及分块结束条件才回调。 |
| Q-13 | mooncake_layerwise_connector.py L313 · `callback_func` | 发送分块结束信号。还需 chunk_finish。成功和失败通过标记区分。 |
| Q-14 | mooncake_layerwise_connector.py L2149 · `ensure_zmq_send` | 发送控制消息。D 侧分流成功与失败通知，见 L687、692。 |
| Q-15 | mooncake_layerwise_connector.py L649 · `trans_count` | D 按来源汇总完成。按请求累计信号，达到预期数量才登记成功。 |
| Q-16 | mooncake_layerwise_connector.py L2184 · `pass` | 层等待钩子为空。不能把逐层发送解释为 D 每收到一层就开始下一步。 |

### T　F1　直传的 TE 提交与返回

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| T-01 | transfer_engine_py.cpp L450 · `TransferOpcode::WRITE` | 写入分支。P 主动写，peer 为 D。 |
| T-02 | transfer_engine_py.cpp L459 · `TransferOpcode::READ` | 读取分支。D 主动读，peer 为 P，数据仍到 D。 |
| T-03 | transfer_engine_py.cpp L582 · `lock_guard` | 锁内查询段句柄。保护缓存查找和打开，不覆盖整段网络传输。 |
| T-04 | transfer_engine_py.cpp L614 · `target_offset` | 每个地址项构造请求。本地地址、对端地址和长度一一对齐。 |
| T-05 | transfer_engine_py.cpp L621 · `allocateBatchID` | 分配 TE 批号。批大小来自传入缓冲列表。 |
| T-06 | transfer_engine_py.cpp L627 · `submitTransfer` | 同步包装内部提交。无通知参数时直接调用 submitTransfer。 |
| T-07 | transfer_engine_impl.h L130 · `submitTransfer` | 传统 TE 转交。进入 MultiTransport，TENT 需要另核对。 |
| T-08 | multi_transport.cpp L127 · `nullptr` | 直传无 Scatter 合组表。走 E-14 至 E-16、F-01 至 F-03 及 F-07 起。 |
| T-09 | transfer_engine_py.cpp L647 · `getBatchTransferStatus` | 提交方轮询整批。与后端工作并行，不调用 Store 的 operation->wait。 |
| T-10 | multi_transport.cpp L380 · `getTransferStatus` | 逐任务检查。未命中整批完成快路径时，遍历各任务并处理失败。 |
| T-11 | transfer_engine_py.cpp L650 · `freeBatchID` | 成功后释放并返回。回到对应 P 或 Q 入口。另有失败、重试和超时处理。 |

### S　F4　D 侧 Decode 回写条件

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| S-01 | pool_scheduler.py L998 · `force_skip_save` | 检查消费者写入权限。kv_consumer 默认不写，需要确认 consumer_is_to_put。 |
| S-02 | pool_scheduler.py L81 · `use_layerwise_transfer` | 核对数据平面。此变量对应 GVA，不能将其与 block_key 混同。 |
| S-03 | pool_scheduler.py L237 · `layerwise_offload` | 核对复用布局。这里仅 GVA 条件可继续修改调度器的 offload 标志。 |
| S-04 | pool_scheduler.py L1033 · `new_block_ids` | 检查本步是否跳过。无新块时还要核对 TP 差异、保存策略和缓存选项。 |
| S-05 | pool_scheduler.py L911 · `save_decode_cache` | 允许 Decode 增量。在本文块键分支，运行中请求还需开启相应保存选项。 |
| S-06 | metadata.py L1167 · `chunk_boundary` | 计算保存边界。是否舍弃尾块会影响本轮可保存长度。 |
| S-07 | metadata.py L1191 · `full_block_count` | 检查可用块哈希。实际可写完整块受可用哈希数量约束。 |
| S-08 | metadata.py L1212 · `load_spec` | 检查已有加载计划。有加载计划时可能跳过保存。本图不展开 D 侧 GET。 |
| S-09 | pool_worker.py L2596 · `can_save` | 核对执行端的保存资格。只处理可保存且本 rank 属于保存方的范围。 |
| S-10 | pool_worker.py L2600 · `save_end_token` | 按块计算终点。有新 token 不保证生成新的写入。满足条件转 C-02。 |

### C　F2 / F4　写入空间申请与层计划

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| C-01 | pool_worker.py L2758 · `_prepare_layerwise_put_session` | 提取需保存的新键。排除不可保存和已复用的块。 |
| C-02 | pool_worker.py L2613 · `_make_mooncake_layerwise_key` | 生成对象 key。对象可承载本阶段同一块的多层数据。 |
| C-03 | pool_worker.py L2631 · `_start_layerwise_put_keys` | 确定新增键及对象大小。本地已启动集合用于避免重复申请。 |
| C-04 | pool_worker.py L2524 · `batch_put_start` | 分批申请空间。从连接器进入 Store 客户端。 |
| C-05 | store_py.cpp L3085 · `batch_put_session_start` | 跨 Python 与 C++ 绑定。按名称调用写会话入口，选普通 RealClient。 |
| C-06 | real_client.cpp L5649 · `session_mutex_` | 核对重复写会话。保护实例内的会话表。Master RPC 在锁外。 |
| C-07 | real_client.cpp L5680 · `StartBatchPutForSizes` | 按大小组织申请。按键和目标尺寸准备申请。 |
| C-08 | master_client.cpp L614 · `invoke_batch_rpc` | 发送 BatchPutStart。申请控制面 RPC。 |
| C-09 | rpc_service.cpp L470 · `PutStart` | Master 处理单键。按对象及放置策略分配资源。 |
| C-10 | master_service.cpp L4098 · `Allocate` | 分配内存副本。候选空间由已挂载段和配置决定。 |
| C-11 | real_client.cpp L5700 · `put_sessions_` | 安装本地写会话。记录副本列表和对象大小，后续范围写复用。 |
| C-12 | pool_worker.py L2988 · `_process_save_for_layer_batch` | 构造当前层计划。对本步每个层和缓存组分别处理。 |
| C-13 | pool_worker.py L1611 · `for request in requests` | 遍历多个请求。不同 token 内容不阻止进入同一轮保存任务。 |
| C-14 | pool_worker.py L1685 · `LayerTransferTask` | 收集本层块范围。保留各请求的范围。没有保存任务则跳过。 |
| C-15 | kv_transfer.py L435 · `seen_save_keys` | 排除重复保存键。在共享块表中去重，不保证模型只计算一次。 |

### D　F2 / F4　逐层计算与发送队列

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| D-01 | kv_connector_model_runner_mixin.py L90 · `yield output` | 回到上下文主体。初始化完成后进入本轮模型前向。 |
| D-02 | model_runner_v1.py L2595 · `_model_forward` | 运行模型。下面以 DSA 注意力的一个非空分支举例。 |
| D-03 | dsa_v1.py L1926 · `maybe_save_kv_layer_to_connector` | 触发层保存钩子。其他模型需确认触发点。 |
| D-04 | utils.py L610 · `save_kv_layer` | 连接器转交执行侧。经 AscendStoreConnector 到 KVPoolWorker。 |
| D-05 | pool_worker.py L3203 · `record` | 记录 NPU 事件。仅记录当前层的计算进度。 |
| D-06 | pool_worker.py L3208 · `add_request` | 投递本层任务列表。队列衔接，不等于这一层已经传完。 |
| D-07 | pool_worker.py L3222 · `_wait_for_final_layer_save` | 末层才检查排空。仅默认末层分支。可延至下一步，见 J 段。 |
| D-08 | kv_transfer.py L817 · `request_queue.get` | 发送线程取队。可与后续模型计算并行。队列按提交顺序处理。 |
| D-09 | kv_transfer.py L1888 · `_handle_range_layer_tasks` | 选范围处理路径。按当前层中的组任务执行。 |
| D-10 | kv_transfer.py L1848 · `build_addrs` | 生成各 key 地址行。一行表示本层的一个键，可有多个片段。 |
| D-11 | kv_transfer.py L476 · `layer_object_offset` | 计算对象内偏移。前面各层的长度加本层组件偏移。 |
| D-12 | kv_transfer.py L1793 · `synchronize` | 等待本层源数据就绪。等待设备计算，尚未完成网络写入。 |
| D-13 | pool_worker.py L292 · `layerwise_max_transfer_blocks` | 读取分批配置。初始化读取，图中在使用点对照。默认 0 不限行数。 |
| D-14 | kv_transfer.py L780 · `packet_size` | 按字节上限分片。拆行内缓冲，不直接限制整批总字节量。 |
| D-15 | kv_transfer.py L789 · `rows_per_batch` | 按键数切批。不足上限也提交，不等未来用户补满。 |
| D-16 | kv_transfer.py L1810 · `batch_copy_put` | 调用本批范围写。同一发送线程等本次调用返回后再处理下一批。 |

### E　F2 / F4　写会话校验与 Scatter

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| E-01 | mooncake_backend.py L395 · `batch_put_from_multi_buffer_ranges` | 确定底层方法名。调用包装函数，回看同文件 L373–376。 |
| E-02 | store_py.cpp L3103 · `batch_put_from_multi_buffer_ranges` | 进入 C++ 写接口。绑定层释放 GIL，仍由当前调用者等待返回。 |
| E-03 | real_client.cpp L5740 · `session_mutex_` | 锁内校验。检查键是否可写，偏移和长度是否越界。 |
| E-04 | real_client.cpp L5771 · `inflight_transfers` | 逐键登记在途。登记后出锁。计数单位与切片数不同。 |
| E-05 | real_client.cpp L5806 · `BatchTransferWriteRanges` | 在锁外发起传输。退出守卫会重新加锁减计数。 |
| E-06 | client_service.cpp L4426 · `builder.Add` | 按内存副本和片段展开。外层条目、中层副本、内层源片段。 |
| E-07 | client_service.cpp L196 · `ScatterTransferRange` | 追加一条范围。这里每条范围只有一个片段。远端目标见 L198–200。 |
| E-08 | client_service.cpp L4442 · `SubmitScatter` | 循环外只提交一次。一批可以覆盖多个请求、key 和副本。 |
| E-09 | transfer_task.cpp L1122 · `submitScatter` | 进入 TE。由 Store 内部的提交器转交。 |
| E-10 | transfer_engine.cpp L1388 · `ScatterTransferOperation` | 构造批操作。构造期间调用 build，等待句柄稍后返回。 |
| E-11 | transfer_engine.cpp L1183 · `openSegment` | 解析对端段句柄。复用已打开的段，跳过零长度片段。 |
| E-12 | transfer_engine.cpp L1194 · `TransferRequest` | 生成传输请求。目标位置等于副本基址加片段偏移。 |
| E-13 | transfer_engine.cpp L1222 · `legacy->submitScatter` | 选传统 TE。TENT 在同文件 L1214–1218 分流。 |
| E-14 | multi_transport.cpp L144 · `selectTransport` | 逐请求匹配后端。目标段描述和路由共同决定。 |
| E-15 | multi_transport.cpp L159 · `supportsGroupedScatter` | 检查能否合组。连续、同组、同后端且支持才合组。Direct 默认不合。 |
| E-16 | multi_transport.cpp L184 · `submitTransferTask` | 按后端实例提交。同一实例收到任务列表，提交次序不代表完成次序。 |

### F　共用后端　分组与线程交接

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| F-01 | ascend_direct_transport.cpp L311 · `InitializeSlice` | 任务转切片。本 Direct 入口对每个任务建立切片。 |
| F-02 | slice_dispatcher.cpp L72 · `seg_to_slices` | 第一次分组。按目标段 ID 和 READ 或 WRITE 分组。 |
| F-03 | slice_dispatcher.cpp L78 · `pool->enqueue` | 每组投递一个池任务。同段同方向的多个地址在此可只形成一个池任务。 |
| F-04 | transfer_engine.cpp L1387 · `return ScatterTransferOperation` | 提交栈返回。调用方取得批操作句柄，后端可已开始工作。 |
| F-05 | client_service.cpp L4452 · `operation->wait` | 执行线甲 · Store 等本批。等待者轮询软件状态。与下面的执行线乙重叠。 |
| F-06 | transfer_engine.cpp L989 · `poll` | 执行线甲 · 循环检查。未结束时休眠再查。完成汇总见 J 段。 |
| F-07 | utils.cpp L225 · `queue_mutex_` | 执行线乙 · 池线程取队。锁覆盖等待和取队，执行 task 时已出锁。 |
| F-08 | utils.cpp L234 · `task()` | 执行入队的回调。回到 slice_dispatcher.cpp 第 98 行。 |
| F-09 | slice_dispatcher.cpp L98 · `processSliceList` | 进入传输执行器。本组共享目标段和方向。 |
| F-10 | transfer_executor_base.cpp L609 · `resolveTargetAdxlEngineName` | 第二次分组。按对端引擎名再分。一个段可映射多个端点。 |
| F-11 | transfer_executor_base.cpp L614 · `processHomogeneousSliceList` | 组内依次执行。同一列表的各端点组顺序调用，其他池任务可重叠。 |
| F-12 | transfer_executor_base.cpp L669 · `need_local_copy` | 判断同引擎快路径。本地走 Copy，跳过 G–I 和 J-01。远端见下一行。 |
| F-13 | transfer_executor_base.cpp L682 · `execute` | 执行远端读写。此例走同步调用。可重试错误可能重入。 |

### G　共用后端　显式建连与同步调用

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| G-01 | transfer_executor_base.cpp L305 · `connection_mutex_` | 检查已连接集合。锁内查询并按需 Connect。命中可直接复用。 |
| G-02 | transfer_executor_base.cpp L313 · `Connect` | 显式连接未命中。调用目标 ADXL 引擎的连接入口。 |
| G-03 | client_manager.cc L69 · `client_lock` | 按对端串行建连。ClientManager 按远端引擎名查本地客户端。 |
| G-04 | client_manager.cc L59 · `MakeShared<HixlClient>` | 新建本地客户端。对象位于发起端，已有客户端则复用。 |
| G-05 | hixl_client.cc L70 · `MatchEndpoints` | 匹配双方端点。选择实际处理器，以下要求 DIRECT。 |
| G-06 | client_handler_factory.cc L21 · `DirectClientHandler::Create` | 创建 Direct 处理器。其他处理器不沿以下分支。 |
| G-07 | direct_client_handler.cc L46 · `HixlCSClientCreate` | 取得 CS 客户端句柄。每个连接可复用，非逐 key 创建。 |
| G-08 | direct_client_handler.cc L59 · `HixlCSClientConnect` | 连到对端。完成初始化并进入连接表。 |
| G-09 | sync_transfer_executor.cpp L71 · `op_descs.emplace_back` | 组织一组描述符。每个切片贡献本地地址、对端地址和长度。 |
| G-10 | sync_transfer_executor.cpp L75 · `TransferSync` | 工作线程同步调用。从这里进入 HIXL。成功返回后才标记切片。 |
| G-11 | adxl_engine_impl.cc L151 · `engine_->TransferSync` | ADXL 向引擎转交。由 A 段已选的实现接手。 |
| G-12 | hixl_engine.cc L197 · `GetClient` | 查已连接客户端。未启用自动连接时须事先建好。 |
| G-13 | hixl_client.cc L148 · `mutex_` | 客户端锁。持锁执行到下层处理器返回。 |
| G-14 | direct_client_handler.cc L108 · `mutex_` | Direct 处理器锁。保护同一处理器的同步调用。 |
| G-15 | direct_client_handler.cc L117 · `HixlCSClientBatchPutSync` | 提交同步批写。读方向在 L119 调用对应的 Get 接口。 |
| G-16 | hixl_cs.cc L179 · `BatchTransferSync` | 句柄转对象。写入传入 is_get 为 false。 |
| G-17 | hixl_cs_client.cc L973 · `mutex_` | CS 客户端锁。持锁检查地址，执行设备或主机分支。 |

### H　共用后端　设备批处理与 HCOMM

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| H-01 | hixl_cs_client.cc L984 · `IsDeviceEndpoint` | 按本地端点分支。有主机地址映射时先转换。端点类型与副本介质需分开核实。 |
| H-02 | hixl_cs_client.cc L994 · `BatchTransferHostSync` | Host 端点旁路。内部异步发起并查询完成。成功后到 J-01。 |
| H-03 | hixl_cs_client.cc L898 · `AcquireSharedSlot` | Device 端点取槽。流、任务和完成通知使用本次共享槽。 |
| H-04 | hixl_cs_client.cc L921 · `LaunchDeviceChunkedKernels` | 按描述符数拆小批。此版本每个通信内核最多 128 条。见 X20。 |
| H-05 | hixl_cs_client.cc L822 · `aclrtLaunchKernelWithConfig` | 在设备流投递内核。与下方设备执行可重叠，依赖实际加载的内核。 |
| H-06 | hixl_cs_client.cc L925 · `aclrtSynchronizeStreamWithTimeout` | 主机侧等共享流。这是等待方。下面切到设备执行，未结束前不能宣告批成功。 |
| H-07 | hixl_batch_transfer.cc L204 · `HixlBatchTransfer` | 设备侧写内核示例。按 HixlBatchPut 同名入口对照，非普通函数跳转。 |
| H-08 | hixl_batch_transfer.cc L168 · `transfer_lock` | 锁定传输上下文。仅同一传输上下文的争用相关。 |
| H-09 | hixl_batch_transfer.cc L185 · `HixlBatchTransferTask` | 进入批量任务。写入时构造本地源和对端目标描述。 |
| H-10 | hixl_batch_transfer.cc L112 · `TransferWithBatch` | 批量调用或逐条回退。仅不支持批量的结果触发逐笔回退。 |
| H-11 | aicpu_ts_primitives_c_adpt.cc L782 · `BatchTransferAsync` | HCOMM 实际通道分派。下一段只在匹配 TransportDeviceIbverbs 时成立。 |

### I　条件实现　工作队列与门铃

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| I-01 | endpoint.cc L58 · `queueNum` | RoCE 通道配置回看。L25 默认值为 1，不能代表全卡活跃 QP。 |
| I-02 | transport_device_ibverbs.cc L1451 · `BatchTransferImpl` | 设备批传入口。按描述符解析地址和传输类型。 |
| I-03 | transport_device_ibverbs.cc L1436 · `ConstructPayLoadWqe` | 构造工作队列项。一个描述符与线上数据包并非一一映射。 |
| I-04 | transport_device_ibverbs.cc L1443 · `SubmitWqeBatch` | 提交工作队列项。取本列表中的最大长度，准备选择队列。 |
| I-05 | transport_device_ibverbs.cc L1520 · `multiQpThreshold_` | 计算本次备选 QP 数。依据最大项长度、每连接 QP 数和阈值。见 L1511–1528。 |
| I-06 | transport_device_ibverbs.cc L1400 · `UseMultiQp` | 单 QP 与多 QP 分流。结合长度与可用队列约束，下面两行二选一。 |
| I-07 | transport_device_ibverbs.cc L579 · `RdmaSendAsync` | 单 QP 路径。提交给对应队列。不能推出只能有一笔在途。 |
| I-08 | transport_device_ibverbs.cc L1567 · `RdmaSendAsync` | 多 QP 路径。按队列拆分后分别投递。实际选择需现场记录。 |
| I-09 | transport_device_ibverbs.cc L837 · `TxWrList` | 提交 WR 列表。零长度项会改变提交方式，见同文件 L636–655。 |
| I-10 | transport_device_ibverbs.cc L861 · `RdmaSend` | 派发门铃任务。可按条件只通知一次。此处不能推出链路利用率或包序。 |

### J　切片回写与 Store 写方收尾

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| J-01 | sync_transfer_executor.cpp L93 · `markSuccess` | 执行线乙 · 切片回写。下层同步成功返回后更新切片状态。失败另走重试或报错。 |
| J-02 | transfer_engine.cpp L1276 · `getStatus` | 执行线甲 · 再读状态。承接 F-06。按任务汇总，与切片标记通过状态衔接。 |
| J-03 | multi_transport.cpp L309 · `success_slice_count` | 核对切片结果。比较成功数、失败数和总数，未完成则继续检查。 |
| J-04 | transfer_engine.cpp L1336 · `finish` | 批操作结束。完成状态汇总并释放批资源后结束。 |
| J-05 | client_service.cpp L4454 · `results` | 等待返回，逐项核验。检查每个对象的传输结果。 |
| J-06 | real_client.cpp L5799 · `inflight_transfers` | 退出守卫回收计数。重取会话锁并通知等待者，随后返回发送线程。 |
| J-07 | kv_transfer.py L1814 · `failed_keys` | 检查失败键。失败键撤销。其余批及层复用上面路径。 |
| J-08 | kv_transfer.py L1825 · `batch_commit` | 组末层提交。按成功键提交。失败或异常走撤销分支。 |
| J-09 | real_client.cpp L5868 · `session_cv_.wait` | 封写并等在途归零。等待时释放会话锁，醒后重取并检查。 |
| J-10 | real_client.cpp L5890 · `BatchPutEnd` | 提交内存副本。经 MasterClient RPC 进入 Master 服务。 |
| J-11 | master_service.cpp L4583 · `mark_complete` | 发布副本。符合条件的副本标成完成。发布本身不触发直传。 |
| J-12 | kv_transfer.py L1871 · `layer_save_finished_events` | 本层任务收尾。事件与队列完成用于唤醒，错误路径仍须检查。 |
| J-13 | pool_worker.py L3234 · `unfinished_tasks` | 回看写方末层等待。承接 D-07。等待未完成任务归零，默认在本步末层执行。 |

### K　F3　P 命中缓存与 GET 会话

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| K-01 | pool_scheduler.py L415 · `batch_is_readable` | 判断可读性。外部命中查询只涉及元数据，尚未把数据搬到 NPU。 |
| K-02 | scheduler.py L1187 · `update_state_after_alloc` | 登记本地缓存块。结合分配结果形成加载计划。 |
| K-03 | scheduler.py L1436 · `_build_kv_connector_meta` | 派发读取计划。复用 B 段的调度与 Worker 派发边界。 |
| K-04 | pool_worker.py L2756 · `_open_layerwise_get_sessions` | 为命中键开读会话。从绑定阶段准备读取槽位。 |
| K-05 | pool_worker.py L2536 · `batch_get_start` | 按批启动 GET。由连接器按名称调用 Store。 |
| K-06 | real_client.cpp L5463 · `BatchQuery` | 向 Master 查询副本。取回副本描述与租约，核对是否过期。 |
| K-07 | real_client.cpp L5482 · `SelectCompleteMemoryReplica` | 选一份完整内存副本。选中结果存入 P 本地客户端的读会话表。 |
| K-08 | pool_worker.py L3120 · `window_end` | 推进预取窗口。按预取层数裁剪。计算和读取可以重叠。 |
| K-09 | pool_worker.py L3110 · `recv_thread.add_request` | 投递加载任务。交给 P 的接收线程。 |
| K-10 | kv_transfer.py L2127 · `_wait_for_event` | 按需等待旧槽释放。按条件等待保存事件、注意力门控或外部缓冲依赖。 |
| K-11 | kv_transfer.py L2144 · `build_addrs` | 准备本地目标行。读时副本偏移为源，本地缓存地址为目标。 |
| K-12 | kv_transfer.py L2107 · `batch_copy_get` | 逐批发起读请求。沿用块数限制和行内片段切分。 |
| K-13 | store_py.cpp L3054 · `batch_get_into_multi_buffer_ranges` | 进入 C++ 客户端。核对租约和对象读取边界。 |
| K-14 | real_client.cpp L5581 · `BatchTransferReadRanges` | 传入选中副本列表。每个有效键按一份完整副本展开范围。 |
| K-15 | client_service.cpp L4343 · `builder.Add` | 构造 READ 请求。此处指定方向。数据从副本流向本地缓冲。 |
| K-16 | client_service.cpp L4354 · `SubmitScatter` | 提交读批次。复用 E-09 及之后的范围展开、F 段分组和等待机制。 |

### L　F3　P 读取路径与计算恢复

| 图号 | 源码 | 作用与讲解重点 |
|---|---|---|
| L-01 | transfer_engine.cpp L1198 · `target_id` | 定位读源段。经 TE 按目标段和 READ 方向组织任务。 |
| L-02 | slice_dispatcher.cpp L78 · `enqueue` | 交给池线程。按 F 段再解析对端名和实际路径。 |
| L-03 | transfer_executor_base.cpp L671 · `need_local_copy` | 判断本地拷贝。须满足同引擎、非 FabricMem 且本地拷贝引擎可用。 |
| L-04 | local_copy_engine.cpp L145 · `ACL_MEMCPY_HOST_TO_DEVICE` | 本地读 · 确认方向。本地目标为设备、源为 Host 时，READ 选 H2D。 |
| L-05 | local_copy_engine.cpp L118 · `CopyWithBatch` | 本地读 · 拷贝数据。示例跟批量拷贝，另有同步和异步拷贝分支。转 L-09。 |
| L-06 | sync_transfer_executor.cpp L75 · `TransferSync` | 远端读 · 复用通信路径。未走本地旁路时，按 G 段提交 READ。 |
| L-07 | direct_client_handler.cc L119 · `HixlCSClientBatchGetSync` | 远端读 · 同步批取。hixl_cs.cc L197 传 true，再接 G-17。 |
| L-08 | hixl_batch_transfer.cc L214 · `HixlBatchTransfer` | 远端读 · 设备示例。替代 H-07，接 H-08。使用 READ 描述。 |
| L-09 | client_service.cpp L4364 · `operation->wait` | P 侧等整批。接收线程在提交后等待，并行于后端工作。核对逐项结果。 |
| L-10 | real_client.cpp L5590 · `lease_deadlines` | 再次检查读租约。过期时撤销本地会话，不能把过期结果当成有效命中。 |
| L-11 | kv_transfer.py L2113 · `_mark_invalid_range_indices` | 失败时标记无效块。保留失败结果，成功路径跳过本行。 |
| L-12 | kv_transfer.py L2160 · `layer_load_finished_events` | 通知本层加载结束。finally 中也会通知，因此该信号本身不证明数据可用。 |
| L-13 | dsa_v1.py L1887 · `wait_for_kv_layer_from_connector` | 计算侧进入等待钩子。另一执行线可以更早到达此处。DSA 示例。 |
| L-14 | pool_worker.py L3151 · `layer_load_finished_events` | 有任务才等待。只计模型实际卡住的区间，检查加载失败和无效块。 |
| L-15 | pool_worker.py L3179 · `_finish_current_layerwise_load_sessions` | 末层或中止时清理。区分重试和终止。其他层可直接继续。 |
| L-16 | session_tracker.py L124 · `_lock` | 终止分支释放拥有者。仅最后一个拥有者退出后才结束对应键会话。 |
| L-17 | real_client.cpp L5608 · `get_sessions_.erase` | 删除本地 GET 会话。此处不删除 Store 中已发布的对象。 |
| L-18 | dsa_v1.py L1888 · `_prepare_caches_before_attention` | P 侧继续本层计算。以消费所需 KV 已有效就绪为前提。 |
