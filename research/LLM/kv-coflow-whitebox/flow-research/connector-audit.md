# 四类 KV 传输与连接器源码核对

以 vLLM v0.30.0、vLLM-Ascend v0.30.0、Mooncake v0.3.13-rc1 的固定归档为准。下文标记调用条件和源码允许的行为，不据此判断部署时实际装载的二进制。编号仅用于本底稿，与其他图的编号分开使用。

## 传输方向和触发边界

| 逻辑方向 | 实际发起方和入口 | 调用范围 | 对照位置 |
|---|---|---|---|
| P → D 直传，普通模式 | 上游 MooncakeConnector 由 D 发接收需求，P 发起批写。Ascend 的 V1、V2 与 Pull 候选由 D 侧接收线程发起批读。两者数据方向一致 | 依据就绪块、地址区间、分片和对端划批。无法保证一个用户请求只调用一次 TE | VR1–VR3、V01–V08、P01–P10、V201–V210 |
| P → D 直传，逐层模式 | MooncakeLayerwiseConnector 由 P 侧在逐层保存路径入队，发送线程按会话发起批写 | 一个层任务可以涉及多个请求和多个会话，非空列表按会话逐一调用。跳过空任务、处理重排、失败和收尾 | AR7、L01–L21 |
| P → Store | 在 AscendStoreConnector、Mooncake 后端、use_layerwise 启用示例中，P 侧为需存键申请写会话，执行范围写，再提交或撤销 | 写入位置由 Master 分配的内存副本决定。不能从连接器名推断一定写到哪个节点 | AR5–AR6、S01–S09 |
| Store → P | P 侧有有效缓存命中、分配了本地目标并满足加载条件时，提前打开 GET 会话，按需与预取窗口投递范围读 | 查询元数据不等于已经搬运数据。读源由本次选中的可读副本决定 | S10–S14、D02 |
| D → Store | 假设 D 使用同一类 Store 连接器，先核对 Store 子连接器的保存角色、解码保存开关和有效键，再沿同一 PUT 链路 | 解码步生成了 KV，不保证该步实际向 Store 写了一次。需核实目标段及本地拷贝条件 | D01–D18、S08–S09 |

前两行是同一类 P → D 数据方向下两种可选粒度。上述四类逻辑方向是分析口径，不表示同时存在四条独立网络流。如果 Store 副本与 D 同机，D 写入仍可能消耗设备内存带宽、主机内存带宽或设备互连资源，是否经过物理网口须根据实际传输分支验证。

## 名称与代码入口

1. 先查顶层和每个子连接器的 kv_connector、kv_connector_module_path 及运行时实际类名。显式模块路径优先。未指定模块时查看注册表，单凭 Mooncake 这个词不能断定 Push、Pull 或 Store。
2. 上游的 MooncakeStoreConnector 是单独的类。Ascend 注册的 MooncakeConnectorStoreV1 与 AscendStoreConnector 指向同一个 AscendStoreConnector 类。MooncakeLayerwiseConnector 是直传入口。两类代码都有逐层处理，接收目标和 API 不同。
3. Ascend 注册的 MooncakeConnectorV1 指向 kv_p2p/mooncake_connector.py。MooncakeConnectorV2 使用 kv_p2p/mooncake/connector.py 中的 MooncakeConnector 别名，指向 MooncakePullConnector。该模块中的 MooncakePushConnector 只有占位实现。还存在 D2RH 等注册项，不据主机内存位置猜测使用了哪种连接器。
4. MultiConnector 在 Ascend 侧被注册为 AscendMultiConnector。逐层保存钩子先通知承担缓冲复用同步的子连接器，再通知其他子连接器。通用加载选择按配置顺序选择报告有效前缀的提供者，专项前缀或抢占恢复逻辑可能优先。不能据存在多个子连接器推断每个请求都从所有来源读取。
5. 连接器控制业务交接；ascend 是 TE 的传输选项。HixlEngine、设备端点、RoCE 和 QP 属于更低层的选择。几者需要分别确认。

## 提交、线程和等待

- **普通直传**。上游进入 send_kv_to_decode 后按就绪请求构造批参数，再经发送执行器同步写入。Ascend V1 按对端主机和握手端口维护队列，同一对端有活跃处理者限制。Ascend V2 以远端引擎分组，在接收线程内将各远端并行秩的数据交给执行器，收齐任务结果。线程池大小不能用来代替活跃传输数。
- **逐层直传**。发送队列由线程顺序取任务，普通路径等本层缓存写事件，量化或重分片分支可能等待相关 stream。按目标会话汇集数组，逐个执行同步写。末层还要检查 chunk_finish 再通知接收端。第 2115 行的 128 字节写仅在特定头数比条件下预建连，不应计入主体 KV 字节。与逐层 Store 共享缓冲时还要核对复用门控，不能只比较两个 save_kv_layer 的进入时刻。
- **两个 TE 入口**。直传的一般同步绑定经 batchTransferSync → submitTransfer → getBatchTransferStatus，段句柄缓存短锁与后续传输分离。Store 范围路径经 BatchTransferWriteRanges 或 BatchTransferReadRanges → SubmitScatter → operation->wait()。这两条路径有可能在传统 MultiTransport 的选路和后端分派处汇合。不能把 Store 的对象提交或 Scatter 等待套给直传。
- **TE 实例范围**。Ascend 直接传输可借助进程内 global_te。Store 在普通分支注入一个现有 TE；使用 FabricMem 或有效的全局资源配置时，当前 Python 逻辑改用不注入该对象的 setup。该分支不能证明两个进程共用一份 TE，也不能单凭 Python 条件推断所有设备资源一定隔离。

## Decode 增量写的必要检查

- Store 子连接器若为 kv_consumer，consumer_is_to_put 需有效开启。kv_producer 和 kv_both 直接满足基本保存角色。仍受实际保存所有者、请求 can_save 等条件约束。consumer_is_to_load 是单独的读取许可，在普通外部命中查询中独立检查。
- 对已经运行过的 Decode 请求，pool_scheduler.py 第 911 行在 save_decode_cache 与 layerwise_offload 均关闭时直接返回。第 80–81、237–256 行说明本版本此处的 layerwise_offload 来自 GVA 相关的层复用布局。Mooncake 的 block_key 模式不能仅凭 use_layerwise 为真而套用该例外。
- 普通 Mooncake 块键路径默认按传输粒度舍弃未完成尾块，并检查有效哈希。举例，粒度 16、已写到第 16 个 token 时，新增到第 17 个并不表示立刻发布新完整块。达到第 32 个且该块哈希已具备、其余条件满足时，才有下一完整块可写。该例不覆盖部分块快照或其他专用逻辑。
- 启用逐层保存时，一个新块的 K、V 会按当前层范围陆续更新。一个 token、一次模型执行、一次保存钩子、一次 TE 提交、一次对象提交不能直接等同。

## 核实部署所需最少信息

请确认每个角色的实际连接器名称、模块路径、组合顺序、use_layerwise、backend、kv_role、consumer_is_to_put、consumer_is_to_load、save_decode_cache 和层复用配置。观察正常请求中是否进入直传批读、直传批写、Store 范围 PUT 或 GET。分别记录发起侧、有效字节、层及目标分组计数、在途重叠、完成结果。只需分类结论和匿名计数。

## 复核范围

本底稿与 connector-lines.json 中的 121 条定位已逐行对照固定源码包内的三个项目，共核对 22 个文件。机器索引包含仓库短标识、文件相对路径、行号、行内符号和简注。每行证明局部实现，不能替代运行证据。

- v　vllm-project/vllm　v0.30.0　ced6857afa0ea7b2e3f0846a62e1394e90f15607
- a　vllm-project/vllm-ascend　v0.30.0　c09d3e20b9c45c80b34ae3781440d90904a44023
- m　kvcache-ai/Mooncake　v0.3.13-rc1　e5598b0992cc258b06d22f24d875480e8931a28e

## 逐行定位

### a · vllm_ascend/distributed/kv_transfer/__init__.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| AR1 | 42 | `AscendMultiConnector` | Ascend注册MultiConnector |
| AR2 | 46 | `MooncakeConnectorV1` | Ascend普通直传V1 |
| AR3 | 56 | `MooncakeConnectorV2` | Ascend普通直传V2 |
| AR4 | 62 | `MooncakePullConnector` | Ascend拉取式直传 |
| AR5 | 74 | `MooncakeConnectorStoreV1` | Store注册别名 |
| AR6 | 81 | `kv_pool.ascend_store.ascend_store_connector` | AscendStoreConnector实现路径 |
| AR7 | 87 | `kv_p2p.mooncake_layerwise_connector` | 逐层直传入口 |
| AR9 | 50 | `MooncakeD2RHConnectorV1` | 另有D2RH注册项，不凭名称替代Store |

### a · vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| P01 | 1699 | `pass` | 非逐层钩子 |
| P02 | 2679 | `global_te.register_buffer` | 注册缓存 |
| P03 | 2726 | `KVCacheRecvingThread` | D启动接收路径 |
| P04 | 3858 | `_get_kv_split_metadata` | 按远端映射拆任务 |
| P05 | 3906 | `self.kv_recv_thread.add_request` | 投递接收线程 |
| P06 | 652 | `peer_key` | 按远端主机和握手端口分组 |
| P07 | 657 | `active_peer_request_handlers` | 每对端活跃处理器限制 |
| P08 | 662 | `executor.submit` | 按对端提交线程池 |
| P09 | 736 | `_transfer_kv_cache_all_groups` | 准备组内批量传输 |
| P10 | 1042 | `batch_transfer_sync_read` | D发起TE同步读，数据从P到D |

### a · vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| AR8 | 269 | `MooncakePullConnector` | V2中MooncakeConnector为Pull别名 |
| V201 | 251 | `MooncakePullConnectorWorker` | 选择拉取执行器 |

### a · vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| V202 | 1592 | `is_kv_consumer` | 仅消费角色开启接收请求 |
| V203 | 1596 | `request_groups` | 按远端引擎归组 |
| V204 | 1600 | `add_requests` | 交给接收线程 |
| V205 | 179 | `request_queue.get` | 取出一批 |
| V206 | 569 | `self.executor.submit` | 提交远端并行秩传输桶 |
| V207 | 1388 | `_append_spec_transfer_addresses` | 汇集请求块和层的地址 |
| V208 | 1415 | `batch_transfer_sync_read` | D发起TE批量读 |
| V209 | 590 | `as_completed` | 逐个收取完成任务 |
| V210 | 206 | `finished_requests.put` | 报告请求结果 |

### a · vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| L01 | 1248 | `global_te.get_transfer_engine` | 获取直传TE |
| L02 | 1499 | `global_te.register_buffer` | 预注册缓冲区 |
| L03 | 1533 | `KVCacheSendingLayerThread` | 发送侧创建逐层线程 |
| L04 | 858 | `save_kv_layer` | 逐层钩子转入执行端 |
| L05 | 1891 | `is_kv_producer` | 需生产角色且有请求 |
| L06 | 1908 | `_cache_write_events` | 检查本层已有事件 |
| L07 | 2001 | `SendTask` | 组装单层发送任务 |
| L08 | 2039 | `send_queue.put` | 投递本层任务 |
| L09 | 284 | `send_queue.get` | 发送线程取队 |
| L10 | 290 | `_transfer_kv_cache` | 开始本层搬运 |
| L11 | 524 | `session_id` | 汇总同一会话的请求 |
| L12 | 528 | `get_transfer_meta` | 生成地址与长度 |
| L13 | 549 | `wait_event.synchronize` | 普通分支等待就绪 |
| L14 | 554 | `session_meta.items` | 按会话依次提交 |
| L15 | 557 | `batch_transfer_sync_write` | P发起逐层同步批写 |
| L16 | 302 | `total_layers` | 最后一层汇合 |
| L17 | 310 | `chunk_finish` | 块完成条件 |
| L18 | 313 | `callback_func` | 回调通知结果 |
| L19 | 2115 | `batch_transfer_sync_write` | 非主路径的预建连 |
| L20 | 2119 | `[128]` | 预建连长度 |
| L21 | 268 | `queue.Queue` | 发送队列上限受重分片配置影响 |

### v · vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| V01 | 1917 | `sock.send` | D向P提交目标端元信息和接收需求 |
| V02 | 1306 | `send_meta.ready.wait` | P等待可用发送块 |
| V03 | 1367 | `_build_transfer_params` | 按就绪请求构造地址列表 |
| V04 | 1382 | `run_in_executor` | 将发送工作交给线程池 |
| V05 | 1676 | `batch_transfer_sync_write` | P发起TE批量写 |
| V06 | 1423 | `sock.send_multipart` | 向D回传传输结果 |
| V07 | 612 | `pass` | 普通连接器逐层保存钩子为空 |
| V08 | 2108 | `send_meta.ready.set` | 标记发送元数据就绪 |

### v · vllm/distributed/kv_transfer/kv_connector/factory.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| VR1 | 107 | `importlib.import_module` | 外部模块路径优先 |
| VR2 | 125 | `cls._registry` | 未指定路径时按注册表解析 |
| VR3 | 226 | `vllm.distributed.kv_transfer.kv_connector.v1.mooncake.mooncake_connector` | 上游普通直传入口 |
| VR4 | 231 | `vllm.distributed.kv_transfer.kv_connector.v1.mooncake.store.connector` | 上游独立Store入口 |

### v · vllm/distributed/kv_transfer/kv_connector/v1/mooncake/store/connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| VR5 | 125 | `MooncakeStoreConnector` | 上游Store类 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| S11 | 2756 | `_open_layerwise_get_sessions` | 打开Store读会话 |
| S12 | 3110 | `recv_thread.add_request` | 提交层加载 |
| S14 | 3151 | `layer_load_finished_events` | 等待本层可用 |
| D12 | 2596 | `_is_layerwise_save_owner` | 检查保存资格 |
| D13 | 2600 | `save_end_token` | 只展开满足边界的块 |
| D14 | 2612 | `block_index` | 同时检查可用哈希数 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| S10 | 624 | `_get_block_key_layerwise_hit_tokens` | 前缀读命中判断 |
| D02 | 616 | `consumer_is_to_load` | 消费端外部前缀加载开关 |
| D03 | 998 | `force_skip_save` | 消费者保存权限 |
| D04 | 911 | `save_decode_cache` | 判断是否跳过Decode增量 |
| D05 | 81 | `use_layerwise_transfer` | 此字段对应GVA |
| D06 | 237 | `self.layerwise_offload` | 复用布局标志默认关闭 |
| D07 | 809 | `save_partial_block` | 是否保存部分块 |
| D15 | 115 | `save_decode_cache` | Decode保存默认关闭 |
| D16 | 156 | `discard_partial_chunks` | 默认舍弃不完整块 |
| D17 | 238 | `self.use_layerwise_transfer` | 仅GVA分支更新该调度标志 |
| D18 | 1033 | `new_block_ids` | 缓存请求若无新块的跳过条件 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| S01 | 113 | `use_layerwise` | 确认是否逐层 |
| S02 | 116 | `mooncake` | 默认后端 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| D01 | 22 | `consumer_is_to_put` | 保存角色判定 |
| D08 | 1167 | `chunk_boundary` | 计算下一保存边界 |
| D09 | 1191 | `full_block_count` | 检查已获得有效哈希的完整块 |
| D10 | 1205 | `skip_save` | 块大小与哈希条件筛选 |
| D11 | 1212 | `load_spec` | 可加载时抑制重复写的条件 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| S08 | 1810 | `batch_copy_put` | 按批写入Store范围 |
| S09 | 1825 | `batch_commit` | 末层提交键 |
| S13 | 2107 | `batch_copy_get` | 按批从Store加载 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| S04 | 202 | `ASCEND_ENABLE_USE_FABRIC_MEM` | Python侧严格比较字符串1 |
| S05 | 206 | `ASCEND_GLOBAL_RESOURCE_CONFIG` | 全局资源配置不为空时可分离TE |
| S06 | 274 | `engine=transfer_engine.get_engine` | 将现有TE传给Store |
| S07 | 279 | `store.setup` | 不注入全局TE的分支 |

### a · vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_layerwise.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| S03 | 27 | `block_key` | 块键数据平面 |

### a · vllm_ascend/distributed/kv_transfer/ascend_multi_connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| M01 | 161 | `_layerwise_slot_release_providers` | 先通知承担槽位释放的子连接器 |
| M02 | 165 | `connector.save_kv_layer` | 再通知其他子连接器 |
| M03 | 224 | `get_num_new_matched_tokens` | 普通路径回到上游匹配选择 |
| M05 | 183 | `needs_full_blocks` | 决定哪些子连接器获得完整块信息 |

### v · vllm/distributed/kv_transfer/kv_connector/v1/multi_connector.py

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| M04 | 427 | `toks` | 首个报告有效外部token的连接器被选中 |

### m · mooncake-integration/transfer_engine/transfer_engine_py.cpp

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| T01 | 1260 | `batch_transfer_sync_write` | Python写绑定 |
| T02 | 1265 | `batch_transfer_sync_read` | Python读绑定 |
| T03 | 450 | `TransferOpcode::WRITE` | 批量写操作码 |
| T04 | 459 | `TransferOpcode::READ` | 批量读操作码 |
| T05 | 579 | `gil_scoped_release` | 释放GIL |
| T06 | 582 | `lock_guard` | 仅保护段句柄查找和打开 |
| T07 | 586 | `openSegment` | 打开未缓存的远端段 |
| T08 | 604 | `batch_size` | 按地址列表长度构造请求 |
| T09 | 612 | `entry.source` | 本地缓冲区 |
| T10 | 614 | `entry.target_offset` | 对端位置 |
| T11 | 621 | `allocateBatchID` | 分配传输批号 |
| T12 | 627 | `submitTransfer` | 直传普通非通知分支 |
| T13 | 647 | `getBatchTransferStatus` | 同步调用内查询批状态 |
| T14 | 650 | `freeBatchID` | 成功后释放批号 |
| T15 | 661 | `timeout` | 检查超时 |

### m · mooncake-transfer-engine/src/transfer_engine.cpp

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| T16 | 170 | `impl_->submitTransfer` | 未编译TENT时转交传统实现 |

### m · mooncake-transfer-engine/include/transfer_engine_impl.h

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| T17 | 130 | `multi_transports_->submitTransfer` | 普通路径交给MultiTransport |

### m · mooncake-transfer-engine/src/multi_transport.cpp

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| T18 | 144 | `selectTransport` | 传统TE按每个请求选后端 |
| T19 | 158 | `task_sizes` | Scatter合组的前提 |
| T20 | 184 | `submitTransferTask` | 按后端提交 |

### m · mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp

| 定位 | 行 | 源码符号 | 含义 |
|---|---:|---|---|
| T21 | 318 | `dispatcher_->enqueue` | Direct切片分发 |
