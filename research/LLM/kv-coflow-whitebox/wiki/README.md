# KV 传输白盒调研 · P/D 直传与 Store 读写

**核心发现**　P/D 直传与 Store 范围读写有不同的提交入口和完成条件。两者可以在传统 TE 的后端分派处复用相同代码。调用同一段代码不保证共用同一个 TE 实例、线程池、锁、连接或网口。

**分析范围**　按公开源码构造四类业务传输。P 表示 Prefill，D 表示 Decode，Store 表示可由多个节点贡献的存储池。以一份内存副本位于 D 所在主机为例，数据方向按有效载荷标注。具体部署、内存路径、设备端点和实现分支须由运行证据确认。四类操作不代表四条同时活跃的网卡流。

## 1　从数据方向选择读图入口

| 类别 | 数据去向 | 谁发起、何时触发 | 图中路线 |
|---|---|---|---|
| F1 直传 | P 的设备缓冲 → D 的设备缓冲 | 按块批量可由 D 读或 P 写，取决于实际类。逐层示例由 P 发起写。端点是逻辑缓冲，不能据此排除中转 | P 或 Q → T → 共用后端 |
| F2 写入池 | P → Store | P 有新的有效键，申请位置、逐层写范围、组末提交。示例主要跨机 | C → D → E → 共用后端 → J |
| F3 读取池 | Store → P | P 前缀命中，取完整内存副本，按需要或预取窗口加载。示例方向与 F1、F2 相反 | K → E-09 起 → F → L |
| F4 回写池 | D → Store | Decode 增量满足角色、策略和块边界后才写。同机仍消耗设备和主机资源 | S → C-02 起 → D、E、F → J |

一次请求可先发生 F3，再为缺失部分触发计算与 F1、F2。命中与新增范围要分别计算。F4 仅在适用解码步发生。**本页不将 D 从 Store 读取列入四类路径。** F1 的 D 发起 READ 读取的是 P 的缓冲，不能记到 Store 读取。

### 如何查连接器

| 检查实际模块与类 | 可见行为 |
|---|---|
| Ascend 的 `MooncakeConnectorV1` | D 侧接收线程按对端维护队列，批量读多个地址。P-01 至 P-06 |
| Ascend 的 `MooncakeConnectorV2` 或 `MooncakePullConnector` | V2 注册名指向模块内的 `MooncakeConnector`，该符号是 `MooncakePullConnector` 的别名。D 按远端引擎归组，再按桶投递线程池。P-07 至 P-10 |
| vLLM 自带 `MooncakeConnector` | D 传接收需求，P 侧执行批写。只作同名实现对照。P-11 至 P-13 |
| Ascend 的 `MooncakeLayerwiseConnector` | 层任务入队，P 发送线程等数据就绪后按会话批写。末层和分块完成时另有通知。Q 段 |
| `AscendStoreConnector` 或 `MooncakeConnectorStoreV1` | 同一类的两个注册名。以下选择 Mooncake 后端、逐层、block_key。上游 MooncakeStoreConnector 另有实现 |

先看 N 段的注册、模块覆盖及组合逻辑。“整批”指一次调用可以携带多条地址描述，不能保证一个请求只有一次调用。逐层直传也可能有多条会话、分片或预建连调用。连接器控制业务传输，TE 选择搬运后端，ADXL 是通信接口，HixlEngine 是候选实现。

## 2　全链路时序与源码定位

[编辑总图](KV-sequence.drawio)　·　[查看矢量图](KV-sequence.svg)　·　[原尺寸 PNG](KV-sequence.png)　·　[按图号查完整路径](source-map.md)

![KV 四类传输调用时序，按 N、A、B 公共准备之后的分支阅读](KV-sequence.png)

**读图规则**　先读 N、A、B。P、Q 是互斥的直传示例，S 是 D 回写条件，C–E 是 Store 写，K–L 是 Store 读。阶段字母只标位置，不等于业务角色。箭头表示调用、交接或状态返回，位置顺序不代表真实时间轴。表头为软件角色，同一线程可跨列。

**共用后端**　传统 TE 由 E-14 至 E-16 选择并分派后端。以下仅跟默认 Ascend Direct、同步、显式连接、HixlEngine、Direct 处理器。F-03 入池后，原调用方等待与 F-07 起的池线程执行可重叠。命中本地快路径时跳过远端通信。远端 READ 在 G-15、G-16 换用 L-07 及 hixl_cs.cc 第 197 行，设备侧读入口用 L-08。Host 端点走 H-02。H-07 至 I 为匹配通信内核及设备实现的条件路径。

## 3　关键代码摘读

选取决定路径、并发与完成语义的调用行。片段从下方固定版本提取，行号跳跃表示省略了部分上下文。S-05 先看 998、1029、1051，再进入被调函数的 911 行。[全部关键方法、源码和调用说明](core-methods.md)

**P-06 · D 端批量拉取**　`mooncake_connector.py` / `_transfer_kv_cache_all_groups`

```text
1042          ret = self.engine.batch_transfer_sync_read(session_id, src_list, dst_list, length_list)
```

这里名为 src_list 的变量装本端缓冲，实际方向由 READ 决定。普通拉取既能跨层组织地址，又受分组和对端分片影响。只数 API 调用会低估搬运条目。

**Q-10 · 按会话批写**　`mooncake_layerwise_connector.py` / `_transfer_kv_cache`

```text
 554          for session_id, transfer_meta in session_meta.items():
 555              if len(transfer_meta.src) > 0:
   …
 557                  ret = self.engine.batch_transfer_sync_write(
 558                      session_id, transfer_meta.src, transfer_meta.dst, transfer_meta.length
 559                  )
```

事件或重排流就绪后，遍历各会话的非空列表。当前线程必须等一次同步调用返回才能继续循环。不能把层数直接当成 TE 调用次数。

**T-06 · 直传批号和完成点**　`transfer_engine_py.cpp` / `batchTransferSync`

```text
 621          auto batch_id = engine_->allocateBatchID(batch_size);
   …
 627                  : engine_->submitTransfer(batch_id, entries);
   …
 647              Status s = engine_->getBatchTransferStatus(batch_id, status);
```

用对端句柄和远端地址组请求列表，分配批号并提交。本文无 notify 的入口走 submitTransfer。查询的是同步批的 TE 状态，失败与重试另计。

**S-05 · D 侧写回条件**　`pool_scheduler.py` / `build_connector_meta → _process_running_cached_request`

```text
 998          force_skip_save = self.kv_role == "kv_consumer" and not self.consumer_is_to_put
   …
1029          if not force_skip_save:
   …
1051                      req_meta = self._process_running_cached_request(
   …
 911          if is_decoding and not self.save_decode_cache and not self.layerwise_offload:
 912              return None
```

消费角色的写入权限、保存解码增量的选项和本轮缓存状态依次筛选。此处讨论 block_key，不能把 GVA 专用的层复用分支作为默认条件。

**E-08 · 副本展开与批等待**　`client_service.cpp` / `BatchTransferWriteRanges`

```text
4426                  builder.Add(TransferRequest::WRITE, handle, slices[i][j],
4427                              dst_offsets[i][j], &entry_errors[i]);
   …
4442      auto operation = SubmitScatter(builder.ranges());
   …
4452      (void)operation->wait();
```

每个有效内存副本的每个片段都形成范围，循环外提交一次。普通成功路径中，等待整批后仍要检查逐项结果。

**F-03 · 默认分发器入池**　`slice_dispatcher.cpp` / `DefaultSliceDispatcher::enqueue`

```text
  72          seg_to_slices[{slice->target_id, slice->opcode}].push_back(slice);
   …
  77      for (auto &[key, slices] : seg_to_slices) {
  78          pool->enqueue([executor, contexts, moved_slices = std::move(slices)] {
   …
  98              executor->processSliceList(moved_slices);
```

分组键是目标段与操作类型。每组投递一个池任务。回调由池线程稍后执行，其他引擎队列分支见 A-12 的相邻分支。

**F-11 · 按对端引擎再分**　`transfer_executor_base.cpp` / `processSliceList → processHomogeneousSliceList`

```text
 609          groups[resolveTargetAdxlEngineName(target_segment_desc,
 610                                             slice->ascend_direct.dest_addr)]
 611              .push_back(slice);
   …
 613      for (auto& [_, group] : groups) {
 614          processHomogeneousSliceList(group);
```

同一回调再按目的地址所属的对端名分组，顺序处理各组。同引擎与本地拷贝条件满足时绕开远端同步执行器。

**G-13 · 客户端持锁下调**　`hixl_client.cc` / `HixlClient::TransferSync`

```text
 148    std::lock_guard<std::mutex> lock(mutex_);
   …
 165    return client_handler_->TransferSync(op_descs, operation, timeout_ms);
```

客户端对象的互斥锁覆盖同步调用。不同线程要先证明共享同一实例，才能将等待归因于这把锁。

**G-14 · 处理器的第二层锁**　`direct_client_handler.cc` / `DirectClientHandler::TransferSync`

```text
 108    std::lock_guard<std::mutex> lock(mutex_);
   …
 116    if (operation == WRITE) {
 117      return static_cast<Status>(HixlCSClientBatchPutSync(handle_, list_num, hixl_descs.data(), timeout_ms));
 118    }
 119    return static_cast<Status>(HixlCSClientBatchGetSync(handle_, list_num, hixl_descs.data(), timeout_ms));
```

处理器再取得自己的锁。按 WRITE 或 READ 选择 Put 或 Get。两个方向都把列表长度交给 CS 客户端。

**G-17 · 客户端的第三层锁**　`hixl_cs_client.cc` / `HixlCSClient::BatchTransferSync`

```text
 973    std::lock_guard<std::mutex> lock(mutex_);
   …
 984    if (IsDeviceEndpoint(endpoint)) {
 985      if (local_endpoint_->NeedHostVaMapping()) {
 986        std::vector<HixlOneSideOpDesc> mutable_descs(desc_list, desc_list + list_num);
 987        HIXL_CHK_STATUS_RET(ConvertHostMappedDescs(list_num, mutable_descs.data()),
 988                            "[HixlClient] convert host mapped descs failed.");
 989        ret = BatchTransferDeviceSync(is_get, list_num, mutable_descs.data(), timeout_ms);
 990      } else {
 991        ret = BatchTransferDeviceSync(is_get, list_num, desc_list, timeout_ms);
 992      }
 993    } else if (endpoint.loc.locType == ENDPOINT_LOC_TYPE_HOST) {
 994      ret = BatchTransferHostSync(is_get, list_num, desc_list, timeout_ms);
 995    } else {
```

锁覆盖地址检查及同步传输。Device 与 Host 由本端端点决定，主机内存映射不必然走 Host 分支。三段持锁时间有重叠。

**I-06 · 单连接内的队列选择**　`transport_device_ibverbs.cc` / `SubmitWqeBatch / UseMultiQp / GetActualQpNum`

```text
1399      u32 actualMultiQpNum = GetActualQpNum(maxLength);
1400      if (UseMultiQp() && actualMultiQpNum != 1 && actualMultiQpNum <= qpsPerConnection_ && maxLength != 0) {
1401          CHK_RET(TxSendDataAndNotifyWithMultiQP(wrInfoVec, actualMultiQpNum, stream, true));
1402      } else {
1403          CHK_RET(TxSendDataAndNotifyWithSingleQP(wrInfoVec, stream, true));
1404      }
```

候选实现取当前列表最大工作项的长度，结合每连接 QP 数和阈值决定单队列或多队列。配置值、实际分支和窗口内活跃队列要分别核验。

**K-16 · 范围读取与批等待**　`client_service.cpp` / `BatchTransferReadRanges`

```text
4343              builder.Add(TransferRequest::READ, handle, slices[i][j],
4344                          src_offsets[i][j], &entry_errors[i]);
   …
4354      auto operation = SubmitScatter(builder.ranges());
   …
4364      (void)operation->wait();
```

调用方是 P。远端地址是读源，数据从 Store 回到 P 的本地目标。不能按函数名中的 source 一词推断方向。

## 4　执行与同步边界

| 位置 | 源码行为 | 建议区分的观测量 |
|---|---|---|
| P-02 至 P-04、P-08 | V1 每个 peer 有活跃处理者限制，V2 可按桶下发任务 | 按 peer 的队列长度、取出时间、桶数与活跃线程 |
| Q-05 至 Q-12 | 同一 P 发送线程按会话执行同步批写。末层与 chunk 完成通知另算 | 层就绪、入队、取队、同步返回和 D 确认 |
| D-06 至 D-16 | 逐层提交可以与后续计算重叠。同一发送线程顺序调用各范围批。末层可能等待未完成任务 | 设备事件等待、批调用区间、末层排空 |
| E-03、E-04、J-06、J-09 | 会话锁保护校验和登记，传输在锁外。封写后等待在途归零，条件变量等待时放锁 | 锁等待、临界区、在途周期和提交耗时 |
| F-02 至 F-11 | 默认分发器按目标段和读写方向入池。取队锁在回调前释放，池任务内按对端名顺序处理 | 每批的实际段数、池任务数、端点数、线程重叠 |
| G-01、G-03、G-13 至 G-17 | 连接锁与三处同步实例锁分属不同对象。只能对实际共享者判断互斥 | 首次连接、复用、各锁等待和持锁时长。嵌套时长不可直接相加 |
| H-06、I-01 至 I-10 | 主机等流可与设备执行重叠。RoCE 通道初始化示例给出队列值 1，设备批传实现另有单、多 QP 选择 | 区分配置、已建和有数据进展的 QP，核实通道类型与端口 |
| K-09、L-09 至 L-18 | P 侧读取在等待、校验和按层恢复之间有多个边界，异常清理也会发事件 | 取数时间、有效性、计算实际停顿分别记录 |

## 5　结论与复核

**下一步先验证发送资格与资源重叠。** F1 和 F2 可能共享 P 到存储节点方向的带宽。F3 默认按反方向核算，F4 先核对本地拷贝和内存带宽。同机不保证命中本地快路径。直传与缓存写是否并行、是否竞争同一实例或物理端口均待测。后续流调度先按可独立排队的传输与资源归类，有共同等待条件时再补充按组到齐指标。

**版本**　vLLM v0.30.0 · Ascend v0.30.0 · Mooncake v0.3.13-rc1 · HIXL v9.1.0 · HCOMM v9.1.0。文中代码片段归各上游项目，完整路径、提交标识与文件摘要见 [源码索引](source-map.md) 和 [证据清单](evidence.json)。使用 Python 3.10+ 在解压目录执行 `python verify.py source-review-r1.zip`，参数为此前 R1 开源源码包路径。[现场复核问题](checklist.md)

