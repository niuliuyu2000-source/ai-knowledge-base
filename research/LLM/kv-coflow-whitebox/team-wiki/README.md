# Mooncake TE 到 Ascend Direct 的提交、执行与完成

[下载 Wiki 包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/team-wiki/TE-Wiki.zip)　·　[查看 PNG](TE-sequence.png)　·　[可编辑 Draw.io](TE-sequence.drawio)　·　[三分钟讲稿](../speaker-notes/TE-brief.md)

## 1　远端传输时序

**入口**　直传把两端缓冲地址交给传输引擎（TE）。Store 写入时，Master 分配副本位置，Store 客户端把对象范围交给 TE，写会话结束后再由 Master 标记副本完成。Master 处理元数据，KV 字节通过 TE 后端搬运。

| TE 上一层 | 调用位置 | 如何接到图中 01–02 |
|---|---|---|
| 普通直传 | vLLM 原生 `MooncakeConnector` L1676 批写。Ascend V1 L1042、V2/Pull L1415 为批读变体 | 批读写绑定 → `submitTransfer` |
| 逐层直传 | `MooncakeLayerwiseConnector` L554–559 按非空会话批写 | 同步批写绑定 → `submitTransfer` |
| Store 读写 | `AscendStoreConnector` 的 Mooncake 后端 → Store 客户端 `client_service.cpp` L4354、4442 | `SubmitScatter` → 传统 TE 的 `submitScatter` |

**共用边界**　传统 TE 的两个入口都能进入 `MultiTransport::submitTransfer`。它们可执行相同的分派代码，仍需分别核实选中的后端类型、TE 实例和物理端口。

**图示路径**　从传统 TE 跟踪 AscendDirectTransport、默认分发器、同步执行器和自动建连。第 12–16 步展示符合条件的设备 RoCE 实现。依据 vLLM / vLLM-Ascend v0.30.0、Mooncake v0.3.13-rc1、HIXL / HCOMM v9.1.0 公开源码。

![TE 从选路到设备提交与状态回传，共 19 步](TE-sequence.png)

**六处金色节点**　02 选后端 → 04 决定入池次数 → 08 同步调用 → 14 选队列对 → 16 派发门铃 → 19 核对整批状态。第 05 步开始的等待可与第 06–18 步重叠。

| 图中位置 | 应核对的对象 | 关键判断 |
|---|---|---|
| 01–04 | 请求、TE 任务、切片、池任务 | 四种计数可能不同。实际并发先看投递与取队 |
| 05–11 | 批状态、执行器、客户端实例、设备流 | 区分调用线程的等待和工作线程的同步调用 |
| 12–16 | 实际通道、工作项、队列对、门铃 | 只在匹配的设备实现中沿该分支分析 |
| 17–19 | 同步返回值、切片计数、批状态 | 批接口返回之后，上层仍需处理业务结果 |

## 2　TE 怎样决定后端与可并行的任务数

### 01–03　选路和切片

**02 · 入口汇合与选路。** 直传和 Store 在下列两个位置进入同一个三参数重载。普通批不传分组表，传统 Scatter 传入任务大小列表。第 144 行才会为每一条请求选后端。TENT 的分派另查。

**multi_transport.cpp**　L125–127、L209

```cpp
 125  Status MultiTransport::submitTransfer(
 126      BatchID batch_id, const std::vector<TransferRequest>& entries) {
 127      return submitTransfer(batch_id, entries, nullptr);
    …
 209      return submitTransfer(submission.batch_id, entries, &submission.task_sizes);
```


**引擎归属。** vLLM 原生普通实现自行创建 TE。Ascend V1、V2/Pull 和逐层实现使用各自进程内的 `global_te`。Store 的常规客户端收到已有 TE 就复用，未收到则自建。核对点为 `mooncake_backend.py` L263–287 和 `client_service.cpp` L1115–1125。

**multi_transport.cpp**　L144、L158–159、L177、L183–184

```cpp
 144          auto status = selectTransport(request, transport);
    …
 158          if (task_sizes && group_id != TransferRequest::kNoTaskGroup &&
 159              transports[i]->supportsGroupedScatter()) {
    …
 177          submit_tasks[transports[i]].push_back(&task);
    …
 183      for (auto& entry : submit_tasks) {
 184          auto status = entry.first->submitTransferTask(entry.second);
```

L144 为每个请求选路。L158 起只有满足分组参数、组号、后端能力和连续性条件时才合组。L177 按后端实例归集，L184 调用所选后端。调用 `selectTransport` 时会读取目标段的协议，后端还须在当前构建中可用。Direct 和 HcclTransport 是分开的候选实现。

**ascend_direct_transport.cpp**　L310–314、L317–319

```cpp
 310          Slice *slice = getSliceCache().allocate();
 311          InitializeSlice(request, current_engine_id, &task, slice);
 312          task.slice_list.push_back(slice);
 313          __sync_fetch_and_add(&task.slice_count, 1);
 314          slice_list.push_back(slice);
    …
 317      if (dispatcher_) {
 318          dispatcher_->enqueue(std::move(slice_list));
 319      }
```

Direct 为每个任务创建切片并关联原任务。后续完成状态沿此关联回写。此处还没有按对端引擎组织通信。

### 04、06–07　两次分组，只有第一次投递到池

**slice_dispatcher.cpp**　L71–73、L77–78、L98–99

```cpp
  71      for (auto slice : slice_list) {
  72          seg_to_slices[{slice->target_id, slice->opcode}].push_back(slice);
  73      }
    …
  77      for (auto &[key, slices] : seg_to_slices) {
  78          pool->enqueue([executor, contexts, moved_slices = std::move(slices)] {
    …
  98              executor->processSliceList(moved_slices);
  99          });
```

第一次按目标段 ID 和操作类型分组，每组投递一个回调。分组表是本次 enqueue 的局部变量，分开调用的两批不会在此自动合并。队列锁只保护等待和取队，执行回调时已释放。进入执行器后，按目的地址解析对端引擎名，当前回调依次处理每个对端组。

**transfer_executor_base.cpp**　L608–615

```cpp
 608      for (auto* slice : slice_list) {
 609          groups[resolveTargetAdxlEngineName(target_segment_desc,
 610                                             slice->ascend_direct.dest_addr)]
 611              .push_back(slice);
 612      }
 613      for (auto& [_, group] : groups) {
 614          processHomogeneousSliceList(group);
 615      }
```

例如同一次入队的六个有效写切片都属于同一目标段，但地址对应两个远端引擎。默认分发器只投递 **一个池任务**，回调内依次处理 **两个对端组**。在远端同步、无重试的前提下，这意味着两次顺序调用。仅增加池线程数无法拆开这一个回调。若命中同引擎、未启用 FabricMem 且本地拷贝引擎可用，则走本地 Copy，跳过后面的远端通信。

**分发器选择**　`agent_mode_ && roce_mode_` 成立时改用 `RoceDummyRealSliceDispatcher`，按本地引擎、目标段与方向分组，每个本地引擎有自己的工作线程。其他情况用默认分发器。普通默认池为 8 线程，显式设置可改变大小，Buffer Pool 模式使用 1 个。单凭 RoCE 模式无法判断线程数。

## 3　同步执行器和通信库在哪里等待

### 08–10　自动连接与对象锁

**sync_transfer_executor.cpp**　L56–57、L74–76、L86、L92–94

```cpp
  56      if (!params_.auto_connect) {
  57          int ret = checkAndConnect(local_engine_idx, target_adxl_engine_name);
    …
  74      auto status =
  75          engine->TransferSync(target_adxl_engine_name.c_str(), operation,
  76                               op_descs, params_.transfer_timeout);
    …
  86      recordConnectedSegment(local_engine_idx, target_adxl_engine_name);
    …
  92      for (auto* slice : slice_list) {
  93          slice->markSuccess();
  94      }
```

同步分支将本组切片的本地地址、远端地址和长度装入描述符向量，一次交给 ADXL。当前工作线程等返回。自动连接开启时跳过 L57 的显式检查。成功后仍可能短暂加锁登记连接，短连接模式还会断开。错误分支可能重试，不能直接标记成功。

**hixl_engine.cc**　L194、L197、L204、L362–364、L374

```cpp
 194    HIXL_CHK_STATUS_RET(AutoConnect(remote_engine, timeout_in_millis),
    …
 197    ClientPtr client_ptr = client_manager_.GetClient(remote_engine.GetString());
    …
 204    Status ret = client_ptr->TransferSync(op_descs, operation, timeout_in_millis);
    …
 362    ClientPtr client_ptr = client_manager_.GetClient(remote_engine.GetString());
 363    if (client_ptr != nullptr) {
 364      return SUCCESS;
    …
 374    Status ret = client_manager_.GetOrCreateClient(config, mem_info_list, timeout_in_millis, client_ptr);
```

L194 进入同文件 L353 的自动连接逻辑。L362 先查现有客户端，缺失时 L374 进入按对端加锁、二次查重和建连。回到 L197 取客户端，再执行 L204。客户端复用能够省掉重复建连，仍需检查同步调用的实例锁。

| 锁或等待 | 源码位置 | 影响范围 |
|---|---|---|
| 取队锁 | `utils.cpp` L225–234 | 取队后放锁，其他工作线程仍可取队 |
| 对端建连锁 | `client_manager.cc` L68–95 | 约束同一管理器对同一对端的并发建连 |
| 同步调用的三层实例锁 | `hixl_client.cc` L148、`direct_client_handler.cc` L108、`hixl_cs_client.cc` L973 | 分属三个对象。先证明共享对应实例，再判断互斥。持锁时间嵌套，不能直接相加 |
| 连接登记锁 | `transfer_executor_base.cpp` L331–338 | 自动连接成功后登记已连接对端，单独观察短临界区 |

### 11　设备内核与主机等流

**hixl_cs_client.cc**　L921、L925、L934

```cpp
 921      HIXL_CHK_STATUS_RET(LaunchDeviceChunkedKernels(is_get, *handle, list_num),
    …
 925      const aclError sync_ret = aclrtSynchronizeStreamWithTimeout(handle->shared_slot->stream, timeout_ms);
    …
 934      HIXL_CHK_ACL_RET(sync_ret,
```

HIXL 根据本地端点选择 Host 或 Device。Device 分支投递通信内核，主机等待对应设备流。第 12–16 步表示设备侧可能执行的工作，可以和这里的等待重叠。Host 分支进入 `BatchTransferHostSync`，不能照搬下面的设备侧调用。

## 4　从设备通道追到 RDMA 和门铃

Ascend Direct 经 ADXL 下调所选通信引擎。以下追踪 HIXL 与 HCOMM 设备侧的 RDMA 实现。Mooncake 自带的 `RdmaTransport` 是并列的另一种 TE 后端，不要把它串到 ADXL 之后。

### 12　先验证能否进入这一分支

ADXL 引擎工厂在初始化阶段选择实现。未启用 FabricMem 且本地资源描述版本为 1.3 时，所核对版本选择 HixlEngine。端点匹配决定处理器与通道。只有选中 Direct 处理器、设备端点和相应的设备 RoCE 通道后，下文的调用才有适用依据。

| 通道选择 | 后续实现 |
|---|---|
| CPU + RoCE | HostCpuRoceChannel |
| AICPU + RoCE、DEV_TYPE_950 | AicpuTsRoceChannelV2，设备侧沿 RoceTransportLiteImpl 另查 |
| AICPU + RoCE、非 V2 路径 | AicpuTsRoceChannel。匹配设备构建时创建 TransportDeviceIbverbs |

HIXL 内核首先尝试批传。不支持时可回退到逐项接口。HCOMM 的 `HcommBatchTransferOnThread` 还会区分 A5 与其他设备。本图沿非 A5 分支，从 `Transport::BatchTransferAsync` 转交具体实现。

### 13–14　工作队列项与队列对

**transport_device_ibverbs.cc**　L1428–1430、L1435–1438、L1443

```cpp
1428          if (localAddr != nullptr) {
1429              u32 txSendDataTimes = (length == 0) ? 1 :
1430                  (length + RDMA_SEND_MAX_SIZE - 1) / RDMA_SEND_MAX_SIZE;
    …
1435              CHK_RET(ResolveRdmaAddrsAndKeys(resolve));
1436              CHK_RET(ConstructPayLoadWqe(resolve.transRemoteAddr, resolve.dstKey,
1437                  resolve.transLocalAddr, resolve.srcKey,
1438                  length, wqeType, aux, wrInfoVec, txSendDataTimes));
    …
1443          return SubmitWqeBatch(wrInfoVec, stream);
```

每项描述符先解析本地和远端地址，按长度决定所需的工作队列项（WQE），再把工作列表交给 `SubmitWqeBatch`。一个描述符可以拆成多个工作项。

**transport_device_ibverbs.cc**　L1392–1396、L1399–1404

```cpp
1392      u32 maxLength = 0;
1393      for (u32 i = 0; i < wrInfoVec.size(); i++) {
1394          if (wrInfoVec[i].wrData.memList.len > maxLength) {
1395              maxLength = wrInfoVec[i].wrData.memList.len;
1396          }
    …
1399      u32 actualMultiQpNum = GetActualQpNum(maxLength);
1400      if (UseMultiQp() && actualMultiQpNum != 1 && actualMultiQpNum <= qpsPerConnection_ && maxLength != 0) {
1401          CHK_RET(TxSendDataAndNotifyWithMultiQP(wrInfoVec, actualMultiQpNum, stream, true));
1402      } else {
1403          CHK_RET(TxSendDataAndNotifyWithSingleQP(wrInfoVec, stream, true));
1404      }
```

队列对（QP）选择看列表中最大单项长度、每连接 QP 数和阈值。四项各 1 MiB 与一项 4 MiB 的总量相同，参与判断的长度可能不同。多 QP 分支还会按队列切分长度和地址，再分别提交，同一组可共用一条设备流。

### 15–16　HNS 扩展与设备门铃

**transport_device_ibverbs.cc**　L837、L839–843、L861

```cpp
 837      CHK_RET(TxWrList(wrInfoVec, stream, opRspVec, multiQpIndex));
    …
 839      for (u32 i = 0; i < wrInfoVec.size(); i++) {
 840          if (useOneDoorbell && i != wrInfoVec.size() - 1) {
 841              // 如果useOneDoorbell为true，只敲最后一次doorbell
 842              continue;
 843          }
    …
 861          ret = dispatcher_->RdmaSend(dbIndex, dbInfo, stream, taskInfo);
```

L837 的 `TxWrList` 继续调用 `SendWrList → SendWrlistExt → TxSendWrlistExt`。常规分支经 HNS 的 `ibv_exp_post_send` 投递，部分操作使用 `ibv_ext_post_send`。这些符号由 `dlhns_function.cc` 从 `libhns-rdmav25.so` 动态加载。取得门铃信息后，L861 交给调度器。启用单门铃时，只在当前列表末项发出通知。

**dispatcher_aicpu.cc**　L965–967

```cpp
 965      u64 dbAddr = CalcDbAddr(dbindex);
 966      addOneRdmaDbSendSqe_(streamInfo.actualStreamId, taskId, dbinfo, dbAddr, wrLen,
 967          static_cast<uint8_t>(taskInfo.rdmaType), sqeBuffer, sqeTypeAddr);
```

在 AICPU 调度器这一实现中，设备侧把门铃地址和信息写入提交队列项。**公开代码可定位到驱动扩展调用和门铃任务构造。** 网卡实际发包、线上顺序、物理端口和有效链路速率需另取运行证据。不能由门铃次数推算包数。

## 5　成功怎样回到 TE 调用方

### 17–19　先查同步结果，再查切片与整批

**transport.h**　L206–212

```cpp
 206          void markSuccess() {
 207              status = Slice::SUCCESS;
 208              __atomic_fetch_add(&task->transferred_bytes, length,
 209                                 __ATOMIC_RELAXED);
 210              __atomic_fetch_add(&task->success_slice_count, 1, __ATOMIC_ACQ_REL);
 211  
 212              check_batch_completion(task, false);
```

同步执行器成功返回后逐切片执行 `markSuccess`，更新字节数与成功计数。失败另行记账。工作线程通过任务状态把结果交给等待者。

| 等待接口 | 完成判据与代码位置 |
|---|---|
| 普通批接口 | `getBatchTransferStatus` 可命中整批完成快路径，否则遍历任务。在逐项检查分支中，任务均完成才返回整批成功，遇到失败或超时返回失败。见 `multi_transport.cpp` L363–399 |
| Scatter 批操作 | `wait()` 驱动软件轮询。尚有任务或批资源忙时继续等待，结束后按条目核验。见 `transfer_engine.cpp` L987–993、1271–1279、1331–1336。该轮询不能等同网卡 CQ 轮询 |

**multi_transport.cpp**　L378–380、L397–399

```cpp
 378      for (size_t task_id = 0; task_id < task_count; task_id++) {
 379          TransferStatus task_status;
 380          auto ret = getTransferStatus(batch_id, task_id, task_status);
    …
 397      status.s = (success_count == task_count)
 398                     ? Transport::TransferStatusEnum::COMPLETED
 399                     : Transport::TransferStatusEnum::WAITING;
```


**定位瓶颈时的最低证据**　按批记录入池组数、排队时长、回调区间、对端组数、同步调用起止与最终状态。确认两笔工作同时有字节进度后，再以同一时间窗的端点协议、物理端口收发增量及单路持续吞吐作对照。仅凭后端名称、RoCE 模式或 QP 配置，不能判定两笔传输竞争同一物理端口。

## 源码定位

按图中短文件名查仓库相对路径。代码块保留原始行号，省略号表示未列出的上下文。

**kvcache-ai/Mooncake**　`e5598b0992cc258b06d22f24d875480e8931a28e`

| 仓库相对路径 | 关键行 |
|---|---|
| `mooncake-integration/transfer_engine/transfer_engine_py.cpp` | 449、458、627、647、650 |
| `mooncake-store/src/client_service.cpp` | 1115–1116、1124、1468、4354、4442、4452、4454 |
| `mooncake-store/src/master_service.cpp` | 4098、4583 |
| `mooncake-store/src/transfer_task.cpp` | 1122 |
| `mooncake-transfer-engine/include/transfer_engine_impl.h` | 130 |
| `mooncake-transfer-engine/include/transport/transport.h` | 206–212 |
| `mooncake-transfer-engine/src/multi_transport.cpp` | 125–127、144、158–159、177、183–184、199、209、289、291、369、378–380、397–399、428–429、459、461、466、471、588 |
| `mooncake-transfer-engine/src/transfer_engine.cpp` | 989、1214、1222、1276、1331、1336 |
| `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` | 156–157、160、310–314、317–319、338、342 |
| `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` | 34–35、40、43、65、67、69、71–73、77–78、98–99、120、151 |
| `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` | 56–57、74–76、86、92–94 |
| `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` | 104、135、137、225、336–337、608–615、669 |
| `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` | 225、234 |

**hicann/hixl**　`c12f9a56ab66299f62adb7f1f3f34d92e725e856`

| 仓库相对路径 | 关键行 |
|---|---|
| `src/hixl/cs/endpoint.cc` | 206、209 |
| `src/hixl/cs/hixl_cs_client.cc` | 921、925、934、973、984、994 |
| `src/hixl/engine/client_manager.cc` | 68–69、87、93 |
| `src/hixl/engine/direct_client_handler.cc` | 108、117 |
| `src/hixl/engine/engine_factory.cc` | 41、48–49 |
| `src/hixl/engine/hixl_client.cc` | 148 |
| `src/hixl/engine/hixl_engine.cc` | 194、197、204、362–364、374 |
| `src/llm_datadist/api/adxl_engine_impl.cc` | 107、151 |
| `src/ops/hixl_kernel/hixl_batch_transfer.cc` | 112–113、115 |

**hicann/hcomm**　`4ca1db912ce02a5f5075849a3fa3faaf731bdd60`

| 仓库相对路径 | 关键行 |
|---|---|
| `src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc` | 771、782 |
| `src/base_comm/resources/endpoint_pairs/channels/aicpu/device/dev_aicpu_ts_roce_channel.cc` | 151 |
| `src/base_comm/resources/endpoint_pairs/channels/aicpu/device/dev_aicpu_ts_roce_channel_v2.cc` | 54 |
| `src/base_comm/resources/endpoint_pairs/channels/channel.cc` | 43、67、69 |
| `src/legacy/ascend910/platform/common/dlhns_function.cc` | 43、47、55 |
| `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` | 647、668、692、789、796、837、839–843、850、861、1392–1396、1399–1404、1428–1430、1435–1438、1443、1451、1520、1540、1567 |
| `src/legacy/ascend910/platform/resource/transport/transport.cc` | 56、559 |
| `src/legacy/ascend910/platform/task/dispatcher_aicpu.cc` | 965–967 |

**vllm-project/vllm**　`ced6857afa0ea7b2e3f0846a62e1394e90f15607`

| 仓库相对路径 | 关键行 |
|---|---|
| `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` | 948、962、1676 |

**vllm-project/vllm-ascend**　`c09d3e20b9c45c80b34ae3781440d90904a44023`

| 仓库相对路径 | 关键行 |
|---|---|
| `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/base_worker.py` | 153 |
| `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` | 1415 |
| `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` | 1042、2197 |
| `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` | 554、557、1248 |
| `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` | 263、274、279、287 |
