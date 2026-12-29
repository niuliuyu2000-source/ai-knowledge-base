# 固定源码核对表

下表按实验决策分组。行号对应本次固定归档。网络层只跟适用的设备分支。源码可以证明接口，实际启用状态需单独核实。


## 实机

| 判断 | 固定源码位置 |
|---|---|
| Direct 基准每档扩大块长，地址有间隔，每批提交后检查状态。失败和超时也可能打印速率 | [Mooncake / transfer_engine_ascend_direct_perf.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L154) L154、155、228、240、245、250、269 |
| Store 基准的协议、容量、API、缓冲与线程数。需补 NPU 缓冲与远端放置验证 | [Mooncake / store_kv_bench.py](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L56) L56、58、64、566、579、600、671、835 |
| 复制策略、读写会话、撤销和副本描述符的 Python 绑定 | [Mooncake / store_py.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L1922) L1922、1928、1933、1961、1972、1990、3030、3043、3062、3075、3092、3111、3123、3142 |
| 选完整副本可能优先本地，贡献段单独挂载 | [Mooncake / real_client.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L416) L416、424、974、1072 |
| Master 整理偏好并向分配策略申请内存 | [Mooncake / master_service.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/master_service.cpp#L4077) L4077、4080、4098 |
| 此分配策略允许偏好未满足时另选。不能把偏好当作强制 | [Mooncake / allocation_strategy.h](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/include/allocation_strategy.h#L286) L286、293、309、314 |
| 首选本地与层级批写、提交、撤销、批读和结束的封装 | [vllm-ascend / mooncake_backend.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L348) L348、350、351、352、380、395、404、407、410、420、432 |

## 注入

| 判断 | 固定源码位置 |
|---|---|
| 直传层任务、会话聚合、请求到多个描述符和同步写 | [vllm-ascend / mooncake_layerwise_connector.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L134) L134、158、519、522、535、538、554、557、2007、2039 |
| 范围元数据含请求、层与键，可定义额外旁表 | [vllm-ascend / metadata.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py#L1305) L1305、1306、1307、1309、1338、1340、1357 |
| Store 按实际分批位置建立映射，保留组末提交条件 | [vllm-ascend / kv_transfer.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L737) L737、1798、1810、1825、2095、2107 |
| 传统请求字段。transport_hint 用于选路，task_group_id 表示合组 | [Mooncake / transport.h](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/transport.h#L60) L60、65、66、67、68、69、70、72、74 |
| 范围描述保存地址、偏移、长度和完成回调 | [Mooncake / transfer_engine.h](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine.h#L137) L137、139、144、145、146、147 |
| 通知按批登记，完成路径发送，不能替代提交前排序信息 | [Mooncake / transfer_engine_impl.h](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine_impl.h#L188) L188、355、361、366 |
| 普通适配转 TENT 未填业务字段，Scatter 会另建请求 | [Mooncake / transfer_engine.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L648) L648、654、655、1194、1201、1214、1222 |
| 新建或复用传输引擎，范围列表提交与等待 | [Mooncake / client_service.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L1116) L1116、1124、4354、4364、4442、4452 |
| 一次入队按段与方向分组，另一分支还按引擎分组 | [Mooncake / slice_dispatcher.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L72) L72、78、98、151 |

## 参照

| 判断 | 固定源码位置 |
|---|---|
| 带类别的意图和期限受后端校验 | [Mooncake / main.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/main.cpp#L114) L114、127、335、353、357 |
| 传统基准明确忽略两个语义实参 | [Mooncake / te_backend.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp#L394) L394、395 |
| TENT 类别映射与意图赋值。未据此确认 NPU 显存支持 | [Mooncake / tent_backend.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/tent_backend.cpp#L106) L106、107、124、127、143、481、482 |
| 原生请求定义支持意图、优先级、策略名与截止期 | [Mooncake / types.h](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L122) L122、124、125、139、142、151、152 |
| 原生 TENT Python 绑定提供字段 | [Mooncake / pybind.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/python/pybind.cpp#L356) L356、359、360、381、382 |
| 运行时队列和截止期排序默认关闭，并非所有提交路径都排队 | [Mooncake / transfer_engine_impl.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L352) L352、363、2006、2023、2025 |
| 可选的截止期排序和附加策略。验证期不启用主动丢弃 | [Mooncake / admission_queue.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L193) L193、194、243 |
| TENT RDMA 可选提交顺序仲裁，不是 Ascend Direct 的实测证据 | [Mooncake / workers.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/rdma/workers.cpp#L478) L478、494、500、513 |
| TENT 的 Ascend 描述符路径仍应单独验证 | [Mooncake / ascend_direct_transport.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L349) L349、350、352、357 |

## 网络

| 判断 | 固定源码位置 |
|---|---|
| 直传 QoS 可写入进程配置 | [vllm-ascend / utils.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/utils/utils.py#L18) L18、19、41、42 |
| Store 注入可能改变是否独立建 TE，必须控制实例数 | [vllm-ascend / mooncake_backend.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L160) L160、176、177、196、202、206、263、274、279 |
| 按 Store 和普通引擎分别解析资源配置 | [Mooncake / utils.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L173) L173、177、178、181 |
| 引擎初始化选项中的 TC、SL 与全局资源配置 | [Mooncake / transfer_executor_base.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L193) L193、195、204、206、250、277 |
| 同步描述符只填本地、远端地址和长度 | [Mooncake / sync_transfer_executor.cpp](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L67) L67、68、70、75 |
| HIXL 参考版的 QoS 点号键 | [hixl / hixl_inner_types.h](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/common/hixl_inner_types.h#L66) L66 |
| 核查嵌套键和点号键的解析，切勿从设置推断生效 | [hixl / hixl_options.cc](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_options.cc#L71) L71、72、76、102 |
| TC、SL、qos 各自设置后创建通道 | [hixl / hixl_cs_client.cc](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L1203) L1203、1204、1207、1208 |
| RoCE 通道属性与 qos 分字段设置 | [hixl / endpoint.cc](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/endpoint.cc#L55) L55、56、57、58、64 |
| 非 V2 的 AICPU RoCE 示例将 TC、SL 传给机器参数 | [hcomm / aicpu_ts_roce_channel.cc](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L275) L275、280、303 |
| 对应实现设置 QP 的 QoS 属性 | [hcomm / transport_ibverbs.cc](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/host/transport_ibverbs.cc#L678) L678 |
| 向更底层传递 TC 和 SL | [hcomm / adapter_hccp.cc](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/common/adapter/adapter_hccp.cc#L2441) L2441、2450、2451、2455 |

## 版本

| 判断 | 固定源码位置 |
|---|---|
| 官方名称 Transfer Engine NEXT，属于 Mooncake | [Mooncake / overview.md](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/design/tent/overview.md#L1) L1、3、4 |

## 逐层

| 判断 | 固定源码位置 |
|---|---|
| 切片与独立调用的区别，末层提交与异常事件 | [vllm-ascend / kv_transfer.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780) L780、781、789、797、1793、1819、1825、2107、2158、2160 |
| 按完整对象大小发起会话，计算侧等候与错误复查 | [vllm-ascend / pool_worker.py](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2524) L2524、2536、2631、3146、3151、3154 |

## 相对路径与版本

**kvcache-ai/Mooncake**　`e5598b0992cc258b06d22f24d875480e8931a28e`

- `docs/source/design/tent/overview.md`
- `mooncake-integration/store/store_py.cpp`
- `mooncake-store/benchmarks/store_kv_bench.py`
- `mooncake-store/include/allocation_strategy.h`
- `mooncake-store/src/client_service.cpp`
- `mooncake-store/src/master_service.cpp`
- `mooncake-store/src/real_client.cpp`
- `mooncake-transfer-engine/benchmark/main.cpp`
- `mooncake-transfer-engine/benchmark/te_backend.cpp`
- `mooncake-transfer-engine/benchmark/tent_backend.cpp`
- `mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp`
- `mooncake-transfer-engine/include/transfer_engine.h`
- `mooncake-transfer-engine/include/transfer_engine_impl.h`
- `mooncake-transfer-engine/include/transport/transport.h`
- `mooncake-transfer-engine/src/transfer_engine.cpp`
- `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp`
- `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp`
- `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp`
- `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp`
- `mooncake-transfer-engine/tent/include/tent/common/types.h`
- `mooncake-transfer-engine/tent/src/python/pybind.cpp`
- `mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp`
- `mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp`
- `mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp`
- `mooncake-transfer-engine/tent/src/transport/rdma/workers.cpp`

**vllm-project/vllm-ascend**　`c09d3e20b9c45c80b34ae3781440d90904a44023`

- `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py`
- `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py`
- `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`
- `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py`
- `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py`
- `vllm_ascend/distributed/kv_transfer/utils/utils.py`

**hicann/hixl**　`c12f9a56ab66299f62adb7f1f3f34d92e725e856`

- `src/hixl/common/hixl_inner_types.h`
- `src/hixl/cs/endpoint.cc`
- `src/hixl/cs/hixl_cs_client.cc`
- `src/hixl/engine/hixl_options.cc`

**hicann/hcomm**　`4ca1db912ce02a5f5075849a3fa3faaf731bdd60`

- `src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc`
- `src/legacy/ascend910/platform/common/adapter/adapter_hccp.cc`
- `src/legacy/ascend910/platform/resource/transport/host/transport_ibverbs.cc`

