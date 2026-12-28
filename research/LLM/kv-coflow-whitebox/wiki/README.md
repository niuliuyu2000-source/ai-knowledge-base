# Mooncake 的 P→D 直传、Store 读写与 TE 后端

**本页保留全链路版本。** 只看 TE 到设备提交和完成回传，可直接打开 [项目组 TE 专题](../team-wiki/) 或 [配套讲稿](../speaker-notes/TE-brief.md)。

[下载单页 Wiki 包](KV-Wiki.zip)　·　[可编辑时序图](KV-sequence.drawio)

**先看数据写到哪里。** P 指预填充端，D 指解码端。P2P（Peer-to-Peer，点对点）在本文指 P 和 D 直接对接 KV 缓冲区。即使 P2P 与写缓存池都把数据送到同一台 D 主机，前者的目标是 D 的接收缓冲，后者的目标是 Store 管理的对象副本。直传不要求先把 KV 发布为 Store 对象。物理路径是否经过主机中转仍需实测。

![入口图　普通直传、逐层直传与 Store 写入](KV-00-direct.png)

| 要跟的路径 | 触发与提交 | 成功时还要检查 |
|---|---|---|
| 普通直传 · `MooncakeConnector` | vLLM 默认注册实现由 D 发需求，P 等数据就绪，按地址列表批写 | T-09 整批状态，再看 P-15 至 P-18 的发送与接收计数 |
| 逐层直传 · `MooncakeLayerwiseConnector` | P 将层任务交给发送线程，按非空会话同步批写 | 批写结果、末层、分块完成、D 收齐通知，见 Q-12 至 Q-15 |
| Store 写 | 客户端向 Master 申请副本，按对象范围提交 Scatter | 逐项核验，另行结束会话并确认副本发布 |
| Store 读 | 客户端选完整副本，提交 READ 范围 | 逐项结果和租约，见 L-10 |

### 两种直传从哪里进入 TE

```text
普通批量   D 发接收需求 → P 等就绪 → P 发送执行器批写
逐层发送   P 层任务入队 → 等数据就绪 → P 按会话批写
拉取变体   D 组织读地址 → D 批读 P 的缓冲区

直传入口   同步批接口 → submitTransfer
Store 入口 对象范围 → SubmitScatter → 传统 submitScatter
共同分派   传统 MultiTransport → 选后端 → 投递任务
```

**普通批量直传。** 先查 N-01、N-07。未指定外部模块且使用 vLLM 默认注册名时，D 发送接收需求（P-11），P 等待就绪（P-12），再由执行器（P-14）调用 `_send_blocks`（P-13）。一次调用能带多个地址，不能据此假设整个请求恰好只传一次。传完后，P 返回结果。D 对成功项减少待收任务数，归零时登记完成。

**逐层直传。** 从 Q-06 的队列交接开始。P 发送线程在 Q-07 取任务，Q-09 按布局等待事件或重排流，Q-10 至 Q-11 逐个处理有数据的会话。若一层对应两个非空会话，同一发送线程会先等第一笔同步写返回，再调用第二笔。Q-16 的等待钩子为空，不能据此认定 D 每收到一层就立即开算。

**同名类的例外。** 显式配置 `kv_connector_module_path` 时优先看外部模块。Ascend 的 `MooncakeConnectorV1` 和 `MooncakeConnectorV2` / `MooncakePullConnector` 在这里核对的路径上是 D 主动 READ，KV 仍从 P 到 D。请按实际模块、注册名和读写调用确定版本。连接器名描述软件入口，无法据此断言使用了某种网卡协议。

### 哪些下层逻辑可以共用

| 核对点 | 直传 | Store 范围读写 |
|---|---|---|
| 提交 | T-06 `submitTransfer`，T-08 不传 Scatter 分组表 | E-08、K-16 `SubmitScatter`，E-13 选择实现 |
| 分派 | 传统 TE 在 E-14 至 E-16 选后端并投递 | 传统 TE 可进入同一段分派代码 |
| 等待 | T-09 `getBatchTransferStatus` 检查整批 | F-05 或 L-09 `operation->wait()`，再看每项结果 |
| 收尾 | 批号回收后由连接器处理收发结果 | 写会话单独发布，读会话复核租约 |

**判断是否存在竞争。** 两条路径都能走同一段代码，不足以证明共享同一个 TE、线程池、客户端锁、连接或端口。先对齐两笔操作的提交和完成时间，再核对后端实例与端口，并确认同一时段两笔传输的字节数都在增长。

源码版本为 vLLM 与 vLLM-Ascend v0.30.0、Mooncake v0.3.13-rc1、HIXL 和 HCOMM v9.1.0。下文仅沿已选择传统 TE、Ascend Direct、默认分发器及同步执行器时的代码展开。具体设备分支和实际运行参数仍需核对。

## 一　一次范围写从哪里开始，在哪里结束

![图 1　写会话、范围写与对象发布](KV-01-paths.png)

**Store 的控制与搬运。** Master 分配副本并更新状态，Store 客户端把范围交给 TE。同步范围写返回前会等这一批，写完一批与发布对象仍是两个完成点。

**先看写会话。** 例如一个对象要分多次写入，客户端先请求空间，再用返回的副本描述确定远端位置。每次范围写只提供本次要写的本地缓冲、长度和对象内偏移。后续可以继续写同一个对象的其他范围。最后由调用方单独结束写会话。

| 要核对的结果 | 看哪个位置 | 还不能证明什么 |
|---|---|---|
| 客户端拿到副本位置 | C-11 记录写会话 | 数据已到达 |
| 后端完成一个切片 | J-01 标记成功 | 其余切片或其他键已完成 |
| 本批操作结束 | F-06、J-02 至 J-05 检查状态与逐项结果 | 对象已发布 |
| 目标副本标记完成 | J-09 至 J-11 封写、等待、提交并发布 | 后续读取一定成功，读方仍需检查租约 |

## 二　TE 怎样把一批范围变成实际工作

![图 2　范围展开与线程池分组](KV-02-batch.png)

假设同一批有 3 个有效键，每键 2 个非空片段、1 份内存副本。每个片段生成一条范围，整个列表只调用一次 `SubmitScatter`。在未做 Scatter 合组的 Direct 路径，六条范围生成六个请求、六个 TE 任务和六个切片。以下都假设通信成功、无重试。

| 改变哪一个条件 | 投递给线程池 | 池内怎样执行 |
|---|---|---|
| 同一后端、同一段、全是写、同一远端引擎 | 1 个任务 | 1 组描述符，调用 1 次 TransferSync |
| 同一段内的地址解析到两个远端引擎 | 仍是 1 个任务 | 在同一回调中依次处理 2 组 |
| 同一后端，改写两个目标段 | 2 个任务 | 有机会重叠，还受可用线程、连接和实例锁限制 |

分组发生在不同位置。E-15 至 E-16 按后端实例收集 TE 任务，F-03 用段 ID 和读写方向决定投递次数，F-11 在回调内按对端引擎名再分。要判断能否并发，应先数真实的入池次数，再看回调执行区间和共享锁。

## 三　等待与锁怎样影响并发

![图 3　调用线程、池线程与会话锁](KV-03-wait.png)

`SubmitScatter` 返回批操作句柄后，Store 调用线程可以在 `wait()` 中查询状态，同时池线程调用后端。两个线程的工作可以重叠。池线程也可能在调用方拿到句柄之前就开始执行。

| 哪把锁 | 保护范围 | 判断并发时要记录什么 |
|---|---|---|
| E-04、J-06、J-09 会话锁 | 写资格、在途登记、回收与封写。搬运在锁外 | 会话锁等待、在途数、封写等待分别计时 |
| F-07 队列锁 | 等待和取出任务。执行回调前释放 | 入队与取队时间、线程编号 |
| G-01、G-03 连接相关锁 | 检查已有连接，按需建立连接 | 区分首次连接和复用 |
| G-13、G-14、G-17 三处实例锁 | 各自覆盖对应的同步调用 | 先确认是否共享实例，再分开量锁等待与持锁时间 |

**读路径的差异**　读方查询并选中一份完整内存副本，再用 READ 构建列表。K-16 之后复用 TE 分派。远端读改走 Get，本地可拷贝时直接走 L-04、L-05。批操作结束后，L-10 还会复查租约。

## 四　条件分支与源码时序总图

| 遇到的分支 | 怎么往下读 |
|---|---|
| A-06 至 A-12 初始化 | 核对实际装配的后端、执行器、引擎和分发器。同步与异步执行器需分开追踪 |
| E-13 两种 TE 入口 | 本文沿传统 TE。选 TENT 时不能直接套用下文的 MultiTransport 调用顺序 |
| F-12 本地拷贝 | 满足本地条件时跳过远端通信，不经过后面的同步建连路径 |
| G-11、H-01 通信路径 | ADXL 转交给所选引擎。HixlEngine 中 Host 端点走 H-02，Device 才继续看通信内核 |
| H-11、I-01 至 I-10 设备实现 | 只有核实 HCOMM 通道类型后才沿设备 RDMA 实现查队列对和门铃。源码不能确定现场活跃 QP 数、网口带宽和报文顺序 |

![图 4　直传、Store、TE 与通信后端源码时序总图](KV-sequence.png)

**直传**从 P-11 或 Q-06 开始，经 T-06、T-08 接 E-14。与工作线程并行的等待在 T-09。**Store 写入**先找 E-08 的提交位置。沿 E-09 至 F-03 看请求如何入池，再横向对照 F-05 的等待和 F-07 起的回调。到 J-01 切片回写后，回到 J-02 至 J-05 检查状态。图号沿用原编号以便查找，中间跳号表示省略范围外节点。纵向间距不代表耗时。

## 五　关键方法与代码摘录

每个小节标明文件、函数或关键符号。行号来自对应版本的原文件，省略号表示跳过部分源码。顺着正文阅读时，直传先读 P、Q、T。Store 写从 C 开始，读从 K 开始。共用后端沿 F、G、H、I 看。不同线程靠队列与状态交接，相邻两节不一定直接调用。

### 直传　从 P 和 D 的缓冲区进入 TE

### P-13　普通直传由谁调用写接口

vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` · `send_kv_to_decode → _send_blocks`

vLLM 默认注册分支中，D 发控制请求，P 按就绪情况把地址和长度交给发送执行器。L1676 的 WRITE 由 P 调用。

```text
1306              await send_meta.ready.wait()
   …
1382                  ret_value = await self.sender_loop.run_in_executor(
1383                      self._sender_executor,
1384                      self._send_blocks,
1385                      remote_session,
1386                      src_ptrs,
1387                      dst_ptrs,
1388                      lengths,
1389                  )
   …
1668      def _send_blocks(
   …
1676          ret_value = self.engine.batch_transfer_sync_write(
1677              remote_session, src_ptrs, dst_ptrs, lengths
1678          )
```

**接着看**　转 T-06。批接口返回后看 P-18。若实际模块是 Ascend 拉取实现，则查 P-06 或 P-09。

### P-18　一批传完就能算接收完成吗

vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` · `process_pulling_result`

D 处理返回的成功项时减少剩余任务计数。某个请求若有两项待收，第一项完成时计数只从 2 降到 1。到 0 才登记接收完成。

```text
1917                  await sock.send(encoded_data)
1918                  while True:
1919                      ret_msg = await sock.recv()
1920                      response = self._xfer_resp_decoder.decode(ret_msg)
1921                      if response.status == MooncakeXferResponseStatus.ERROR:
   …
1928                      self.process_pulling_result(response, pull_metas)
1929                      if response.status == MooncakeXferResponseStatus.FINISH:
1930                          break
   …
1983          ok_reqs: list[ReqId] = response.ok_reqs or []
1984  
1985          for req_id in ok_reqs:
1986              pull_meta = pull_metas[req_id]
1987              if pull_meta.failed:
1988                  continue
1989              # No race because we are in async loop.
1990              pull_meta.pull_tasks_count -= 1
1991              if pull_meta.pull_tasks_count == 0:
1992                  self.finished_recving_reqs.add(pull_meta.d_req_id)
```

**接着看**　P 侧另看 P-15、P-16 的发送计数和结果响应。错误项有单独的处理路径。

### Q-11　一层对应几个同步批写

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` · `_transfer_kv_cache`

事件或重排流就绪后，遍历当前层任务的目标会话。每个非空列表调用一次同步写，失败会记录相关请求。

```text
 540          if send_task.k_quant_cache is not None:
 541              self.resharding_stream.synchronize()
 542          elif send_task.k_cache is None or self.pd_head_ratio == 1:
   …
 549              send_task.wait_event.synchronize()  # type:ignore
 550          elif self.pd_head_ratio > 1:
 551              self.resharding_stream.synchronize()
   …
 554          for session_id, transfer_meta in session_meta.items():
 555              if len(transfer_meta.src) > 0:
 556                  req_start_time = time.perf_counter()
 557                  ret = self.engine.batch_transfer_sync_write(
 558                      session_id, transfer_meta.src, transfer_meta.dst, transfer_meta.length
 559                  )
 560                  if ret < 0:
 561                      self.failed_reqs.update(transfer_meta.req_ids)
```

**接着看**　沿 T-06、T-09 看每批如何结束。回到 Q-12 至 Q-15 再查连接器通知。

### Q-15　逐层发送如何确认收齐

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` · `_handle_request → update_done_task`

P 检查末层与 chunk_finish，回调中携带成功标记。D 在成功通知路径对来源去重，收齐预期数量后登记完成。

```text
 302              if send_task.layer_idx == (self.total_layers - 1):
   …
 309                      for req_id, req_meta in completion_requests.items():
 310                          if not req_meta.chunk_finish:
 311                              continue
 312                          transfer_succeeded = req_id not in self.failed_reqs
 313                          self.callback_func(
 314                              req_id,
 315                              req_meta,
 316                              primary_group_idx,
 317                              trans_flag=transfer_succeeded,
   …
 645          with self.lock:
 646              if req_id not in self.task_tracker:
 647                  self.task_tracker[req_id] = set()
 648              self.task_tracker[req_id].add(side_channel_path)
 649              if len(self.task_tracker[req_id]) == trans_count:
 650                  self.task_tracker.pop(req_id)
 651                  self.done_requests.add(req_id)
```

**接着看**　Q-14 是通知链上的另一端，和数据写入分开。不能把第一层批写返回当成请求完成。

### T-06　批写和批读怎样交给 TE

Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` · `TransferEnginePy::batchTransferSync`

读写包装使用不同操作码，均提供本地缓冲、对端地址及长度。这里传入空通知，L627 走普通提交。

```text
 449      return batchTransferSync(target_hostname, buffers, peer_buffer_addresses,
 450                               lengths, TransferOpcode::WRITE, nullptr,
 451                               transport_hint);
   …
 458      return batchTransferSync(target_hostname, buffers, peer_buffer_addresses,
 459                               lengths, TransferOpcode::READ, nullptr,
 460                               transport_hint);
   …
 611          entry.length = lengths[i];
 612          entry.source = (void*)buffers[i];
 613          entry.target_id = handle;
 614          entry.target_offset = peer_buffer_addresses[i];
   …
 617          entries.push_back(entry);
   …
 621          auto batch_id = engine_->allocateBatchID(batch_size);
 622          Status s =
 623              notify
 624                  ? engine_->submitTransferWithNotify(
 625                        batch_id, entries,
 626                        TransferMetadata::NotifyDesc{notify->name, notify->msg})
 627                  : engine_->submitTransfer(batch_id, entries);
```

**接着看**　传统 TE 走 T-07、T-08，接 E-14 至 E-16。跳过 Store 申请和范围展开。

### T-09　直传与 Store 等的是同一个接口吗

Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` · `TransferEnginePy::batchTransferSync`

这里按批号查询状态。成功时释放批号并返回，失败另有处理。调用者与后端池线程可以同时处在等待和推进状态。

```text
 646          while (!completed) {
 647              Status s = engine_->getBatchTransferStatus(batch_id, status);
 648              LOG_ASSERT(s.ok());
 649              if (status.s == TransferStatusEnum::COMPLETED) {
 650                  engine_->freeBatchID(batch_id);
 651                  return 0;
 652              } else if (status.s == TransferStatusEnum::FAILED) {
 653                  engine_->freeBatchID(batch_id);
 654                  already_freed = true;
```

**接着看**　按来源返回 P 或 Q 段。只有 Store 范围分支才用 F-05 或 L-09 的等待方式。

### 1　Store 如何记录位置并发起写入

### C-11　写会话保存了什么

Mooncake · `mooncake-store/src/real_client.cpp` · `StartBatchPutForSizes → PutSessionEntry`

先按键和对象大小申请。返回的副本列表里要有内存副本。成功后，客户端把副本位置、对象总大小和写模式记到键名下。此时已有写入位置，数据还没搬。

```text
5679      auto start_responses =
5680          client_->StartBatchPutForSizes(start_keys, start_sizes, start_config);
   …
5692              auto replicas = std::move(start_responses[j].value());
5693              if (!HasMemoryReplica(replicas)) {
   …
5700              put_sessions_[keys[i]] = PutSessionEntry{
5701                  .replicas = std::move(replicas),
5702                  .object_size = static_cast<uint64_t>(sizes[i]),
5703                  .write_mode = write_mode,
5704              };
```

**接着看**　沿 C-07 至 C-10 查 Master 分配，沿 E-04 查后续写入如何复用这条记录。

### E-04　只做检查，为什么需要锁

Mooncake · `mooncake-store/src/real_client.cpp` · `batch_put_from_multi_buffer_ranges`

假设检查通过后还没登记，另一线程就把键封写并检查在途数，它可能误判所有写入均已结束。因此 L5740 的锁覆盖可写检查、越界检查和在途登记。L5806 调起实际传输时锁已释放。

```text
5740          std::lock_guard<std::mutex> lock(session_mutex_);
   …
5749              auto it = put_sessions_.find(keys[i]);
5750              if (it == put_sessions_.end() || !it->second.writable) {
5751                  continue;
5752              }
   …
5759                  if (is_object_range_overflow(
5760                          offsets[j], sizes[j],
5761                          static_cast<size_t>(it->second.object_size))) {
5762                      overflow = true;
5763                      break;
5764                  }
   …
5768              if (overflow) {
5769                  continue;  // results[i] stays INVALID_PARAMS
5770              }
5771              ++it->second.inflight_transfers;
5772              inflight_keys.push_back(keys[i]);
5773              replicas_per_entry.push_back(it->second.replicas);
   …
5799                      --it->second.inflight_transfers;
   …
5802              self->session_cv_.notify_all();
   …
5804      } inflight_guard{this, std::move(inflight_keys)};
   …
5806      auto transfer = client_->BatchTransferWriteRanges(replicas_per_entry,
```

**接着看**　L5799 位于退出守卫，函数退出时才减计数并通知。对照 J-09 看等待者。

### E-08　一次提交中有几条范围

Mooncake · `mooncake-store/src/client_service.cpp` · `BatchTransferWriteRanges`

内层每次把本地片段、目标副本和对象内偏移配在一起。所有有效条目先追加到列表，非空才在 L4442 提交一次。L4452 等待，之后仍会把局部错误写回对应条目。

```text
4419          for (const auto& replica : replicas_per_entry[i]) {
4420              if (!replica.is_memory_replica()) {
4421                  continue;
4422              }
4423              const auto& handle =
4424                  replica.get_memory_descriptor().buffer_descriptor;
4425              for (size_t j = 0; j < slices[i].size(); ++j) {
4426                  builder.Add(TransferRequest::WRITE, handle, slices[i][j],
4427                              dst_offsets[i][j], &entry_errors[i]);
4428                  submitted = true;
   …
4438      if (builder.empty()) {
4439          return results;
4440      }
4441  
4442      auto operation = SubmitScatter(builder.ranges());
   …
4452      (void)operation->wait();
   …
4454      for (size_t i = 0; i < results.size(); ++i) {
4455          if (!results[i].has_value() || !entry_errors[i].has_value()) {
4456              continue;
4457          }
   …
4460          results[i] = tl::unexpected(entry_errors[i].value());
4461      }
4462      return results;
```

**接着看**　提交进入 E-09。想知道等待如何结束，可直接对照 F-06 和 J-02。

### 2　TE 如何把范围分给执行线程

### E-12　从对象内偏移到传输请求

Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` · `ScatterTransferOperation · build`

例如副本基址是 4096，片段偏移是 128，L1199 填入的目标位置为 4224。目标段句柄另存于 L1198。READ 的本地缓冲接收数据，WRITE 的本地缓冲提供数据。

```text
1194                  requests_.push_back(TransferRequest{
1195                      .opcode = range.opcode,
1196                      .source =
1197                          static_cast<char*>(range.local_buffer) + local_offset,
1198                      .target_id = *segment_handle,
1199                      .target_offset = range.remote_base_offset + remote_offset,
1200                      .length = length,
1201                      .task_group_id = 1,
1202                  });
1203                  request_fragments_.emplace_back(range_index, fragment_index);
   …
1214          if (useTent()) {
1215              task_sizes_.assign(requests_.size(), 1);
1216              batch_id_ = engine.allocateBatchID(requests_.size());
1217              if (batch_id_ != INVALID_BATCH_ID)
1218                  submit_status = engine.submitTransfer(batch_id_, requests_);
1219          } else {
1220              MultiTransport::ScatterSubmission submission;
1221              submit_status =
1222                  backend_.legacy->submitScatter(requests_, submission);
```

**接着看**　L1214 的 useTent() 决定提交入口。只有进入 L1222 的传统实现，才沿这里的 E-15 继续。

### E-15　先合组，还是先选后端

Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` · `MultiTransport::submitTransfer`

L144 先逐请求选后端。L158 起要求传入分组表、组号有效、后端支持，且连续条目同组同后端，才扩大一个任务包含的请求数。L177 把任务按后端实例收集。

```text
 144          auto status = selectTransport(request, transport);
 145          if (!status.ok()) return status;
 146          assert(transport);
 147          transports.push_back(transport);
   …
 155      for (size_t i = 0; i < entries.size();) {
 156          size_t count = 1;
 157          const auto group_id = entries[i].task_group_id;
 158          if (task_sizes && group_id != TransferRequest::kNoTaskGroup &&
 159              transports[i]->supportsGroupedScatter()) {
 160              while (i + count < entries.size() &&
 161                     entries[i + count].task_group_id == group_id &&
 162                     transports[i + count] == transports[i])
 163                  ++count;
   …
 173          task.request_count = count;
   …
 177          submit_tasks[transports[i]].push_back(&task);
 178          if (task_sizes) task_sizes->push_back(count);
 179          i += count;
   …
 183      for (auto& entry : submit_tasks) {
 184          auto status = entry.first->submitTransferTask(entry.second);
```

**接着看**　L184 交给后端。这里的合组、按后端收集、F-03 投递池任务是三个不同步骤。

### F-01　任务怎样变成切片

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` · `InitializeSlice → enqueue`

所选 Direct 入口从每个任务取请求，创建一个切片，并把它关联回任务。后面回写切片结果时，就能按任务汇总。

```text
 304      for (auto index : task_list) {
 305          assert(index);
 306          auto &task = *index;
 307          assert(task.request);
 308          auto &request = *task.request;
 309          task.total_bytes = request.length;
 310          Slice *slice = getSliceCache().allocate();
 311          InitializeSlice(request, current_engine_id, &task, slice);
 312          task.slice_list.push_back(slice);
 313          __sync_fetch_and_add(&task.slice_count, 1);
 314          slice_list.push_back(slice);
   …
 317      if (dispatcher_) {
 318          dispatcher_->enqueue(std::move(slice_list));
```

**接着看**　先核对 A-12。仅在默认分发器分支继续看 F-03。

### F-03　为什么六个切片只投递一次

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` · `DefaultSliceDispatcher::enqueue`

L72 只用目标段 ID 和操作类型分组。六个地址不同，只要同段且都是写，就只产生一个组。L78 投递一次，L98 是稍后由池线程执行的回调。

```text
  71      for (auto slice : slice_list) {
  72          seg_to_slices[{slice->target_id, slice->opcode}].push_back(slice);
  73      }
  74      auto *executor = transfer_executor_;
  75      auto contexts = local_engine_contexts_;
  76      auto *pool = thread_pool_.get();
  77      for (auto &[key, slices] : seg_to_slices) {
  78          pool->enqueue([executor, contexts, moved_slices = std::move(slices)] {
   …
  98              executor->processSliceList(moved_slices);
  99          });
```

**接着看**　F-07 至 F-09 看线程交接。A-12 所在文件 L156–161 另有两个模式同时启用时的替代分发器。

### F-07　执行回调会一直占着队列锁吗

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` · `queue_mutex_ → task()`

L225 取得队列锁，条件变量等待时放锁。取到任务后，L233 退出持锁作用域，L234 才调用回调。因此其他线程仍可取队。

```text
 223                  std::function<void()> task;
 224                  {
 225                      std::unique_lock<std::mutex> lock(queue_mutex_);
 226                      condition_.wait(
 227                          lock, [this] { return !running_ || !tasks_.empty(); });
 228  
 229                      if (!running_ && tasks_.empty()) return;
 230  
 231                      task = std::move(tasks_.front());
 232                      tasks_.pop();
 233                  }
 234                  task();
```

**接着看**　回调进入 F-11。能否并行还要看实际任务数量和后续共享锁。

### F-11　同一池任务里出现两个对端怎么办

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` · `processSliceList → processHomogeneousSliceList`

按目的地址解析对端引擎名，再分组。L613–615 在同一回调内依次处理，没有再次入池。未启用 FabricMem、对端名等于本地引擎名且存在本地拷贝引擎时，直接 Copy 并返回。

```text
 607      std::map<std::string, std::vector<Transport::Slice*>> groups;
 608      for (auto* slice : slice_list) {
 609          groups[resolveTargetAdxlEngineName(target_segment_desc,
 610                                             slice->ascend_direct.dest_addr)]
 611              .push_back(slice);
 612      }
 613      for (auto& [_, group] : groups) {
 614          processHomogeneousSliceList(group);
 615      }
   …
 669          auto need_local_copy = !params_.use_fabric_mem &&
 670                                 (target_adxl_engine_name == local_engine_name);
 671          if (need_local_copy && local_copy_engine_) {
 672              auto start = std::chrono::steady_clock::now();
 673              local_copy_engine_->Copy(slice_list[0]->opcode, slice_list);
   …
 679              return;
 680          }
 681  
 682          result = execute(local_engine_idx, target_adxl_engine_name, operation,
 683                           slice_list);
```

**接着看**　本地路径跳过后面的通信调用。通信路径从 L682 进入执行器。

### 3　远端同步调用在哪些地方会等

### G-10　谁在等 TransferSync 返回

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` · `SyncTransferExecutor::execute`

当前池线程在显式连接模式下先检查连接。每个切片贡献本地地址、对端地址和长度，整组描述符一次交给 ADXL。成功返回后逐切片标记完成。

```text
  55      auto* engine = adxl_engines_[local_engine_idx].get();
  56      if (!params_.auto_connect) {
  57          int ret = checkAndConnect(local_engine_idx, target_adxl_engine_name);
  58          if (ret != 0) {
  59              return {.ret = -1, .status = adxl::FAILED, .retryable = true};
   …
  65      for (const auto* slice : slice_list) {
  66          adxl::TransferOpDesc op_desc{};
  67          op_desc.local_addr = reinterpret_cast<uintptr_t>(slice->source_addr);
  68          op_desc.remote_addr =
  69              reinterpret_cast<uintptr_t>(slice->ascend_direct.dest_addr);
  70          op_desc.len = slice->length;
  71          op_descs.emplace_back(op_desc);
  72      }
  73  
  74      auto status =
  75          engine->TransferSync(target_adxl_engine_name.c_str(), operation,
  76                               op_descs, params_.transfer_timeout);
   …
  92      for (auto* slice : slice_list) {
  93          slice->markSuccess();
  94      }
  95      return {.ret = 0, .status = status, .retryable = false};
```

**接着看**　G-01 的连接锁只覆盖连接检查和按需建连。G-11 将传输调用转给初始化时选中的引擎。

### G-13　两条线程为何可能在客户端排队

HIXL · `src/hixl/engine/hixl_client.cc` · `HixlClient::TransferSync`

选中 HixlEngine 时，客户端在 L148 取得自身的锁，再在锁内检查连接状态并下调。两条线程若使用同一客户端实例，后到者需要等该实例的锁。

```text
 146  Status HixlClient::TransferSync(const std::vector<TransferOpDesc> &op_descs, TransferOp operation,
 147                                  uint32_t timeout_ms) {
 148    std::lock_guard<std::mutex> lock(mutex_);
 149    if (op_descs.empty()) {
   …
 157    if (!is_connected_) {
 158      HIXL_LOGE(NOT_CONNECTED, "HixlClient is not connected");
 159      return NOT_CONNECTED;
 160    }
 161    if (is_finalized_) {
 162      HIXL_LOGE(FAILED, "HixlClient TransferSync rejected, client is finalized");
 163      return FAILED;
 164    }
 165    return client_handler_->TransferSync(op_descs, operation, timeout_ms);
```

**接着看**　G-14 的处理器和 G-17 的 CS 客户端还各有自己的锁。只有共享同一实例才会争用同一把锁。

### G-14　读写在哪一行分开

HIXL · `src/hixl/engine/direct_client_handler.cc` · `DirectClientHandler::TransferSync`

L108 取得处理器锁，L109–115 逐项转换地址和长度。WRITE 调用批量 Put，读取分支走批量 Get。

```text
 108    std::lock_guard<std::mutex> lock(mutex_);
 109    uint32_t list_num = static_cast<uint32_t>(op_descs.size());
 110    std::vector<HixlOneSideOpDesc> hixl_descs(list_num);
 111    for (size_t i = 0; i < list_num; i++) {
 112      hixl_descs[i].remote_buf = reinterpret_cast<void *>(op_descs[i].remote_addr);
 113      hixl_descs[i].local_buf = reinterpret_cast<void *>(op_descs[i].local_addr);
 114      hixl_descs[i].len = op_descs[i].len;
 115    }
 116    if (operation == WRITE) {
 117      return static_cast<Status>(HixlCSClientBatchPutSync(handle_, list_num, hixl_descs.data(), timeout_ms));
 118    }
 119    return static_cast<Status>(HixlCSClientBatchGetSync(handle_, list_num, hixl_descs.data(), timeout_ms));
```

**接着看**　写看 G-15、G-16，读看 L-07。接下来都要核对 G-17 的端点类型。

### G-17　写入主机内存就一定走 Host 吗

HIXL · `src/hixl/cs/hixl_cs_client.cc` · `HixlCSClient::BatchTransferSync`

L982 查的是本端端点。Device 分支也可以处理需要映射的主机地址。仅依据远端副本在主机内存，无法判断这里走哪条路。L973 的锁覆盖了下面的同步传输。

```text
 973    std::lock_guard<std::mutex> lock(mutex_);
   …
 980    HIXL_CHK_STATUS_RET(ValidateAddress(list_num, desc_list), "[HixlClient] ValidateAddress failed.");
 981    HIXL_CHECK_NOTNULL(local_endpoint_);
 982    const EndpointDesc endpoint = local_endpoint_->GetEndpoint();
 983    Status ret = FAILED;
 984    if (IsDeviceEndpoint(endpoint)) {
 985      if (local_endpoint_->NeedHostVaMapping()) {
   …
 989        ret = BatchTransferDeviceSync(is_get, list_num, mutable_descs.data(), timeout_ms);
 990      } else {
 991        ret = BatchTransferDeviceSync(is_get, list_num, desc_list, timeout_ms);
 992      }
 993    } else if (endpoint.loc.locType == ENDPOINT_LOC_TYPE_HOST) {
 994      ret = BatchTransferHostSync(is_get, list_num, desc_list, timeout_ms);
```

**接着看**　Host 走 H-02。Device 才接 H-06。三层锁的持有时间可能嵌套，不能把三段耗时直接相加。

### H-06　主机等待和设备执行能否重叠

HIXL · `src/hixl/cs/hixl_cs_client.cc` · `BatchTransferDeviceSync`

L921 启动通信内核，L925 在主机上等待相应设备流。等待期间设备可以继续执行。只看到主机线程停在同步函数，无法判断设备空闲。

```text
 920      hixl::TemporaryRtContext ctx_guard(handle->shared_slot->ctx);
 921      HIXL_CHK_STATUS_RET(LaunchDeviceChunkedKernels(is_get, *handle, list_num),
 922                          "[HixlClient] LaunchDeviceChunkedKernels failed, is_get=%d, list_num=%u, slot=%u, thread=%lu",
 923                          static_cast<int32_t>(is_get), list_num, handle->shared_slot->slot_index,
 924                          static_cast<uint64_t>(handle->shared_slot->thread));
 925      const aclError sync_ret = aclrtSynchronizeStreamWithTimeout(handle->shared_slot->stream, timeout_ms);
```

**接着看**　核对实际加载内核和通道。H-07 至 H-11 是设备侧对照，不是从 L925 直接调用过去。

### 4　匹配设备通信实现时，怎样继续查到 RDMA

### H-11　怎样判断是否能继续追到 QP

HCOMM · `src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc` · `BatchTransferAsync`

L780 从通道取得传输对象，L782 通过该对象调用批量接口。只有运行时对象确为 TransportDeviceIbverbs，下面两组代码才能解释该次传输。

```text
 778          Stream *stream = GetStream(thread);
 779          CHK_PTR_NULL(stream);
 780          hccl::Transport *transport = reinterpret_cast<hccl::Transport *>(channel);
 781          CHK_PTR_NULL(transport);
 782          ret = transport->BatchTransferAsync(transferDescs, transferDescNum, *stream);
 783          if (ret == HCCL_E_NOT_SUPPORT) {
 784              return HCCL_E_NOT_SUPPORT;
 785          }
```

**接着看**　核对通道实现和调用记录，再看 I-02 至 I-06。若返回不支持，回看 H-10 的逐项回退。

### I-06　选单个还是多个队列对

HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` · `SubmitWqeBatch / GetActualQpNum`

QP 指队列对。L1392–1399 用列表中的最大单项长度参与计算。四项各 1 MiB 与一项 4 MiB 的总量相同，传给判断函数的长度分别是 1 和 4 MiB。是否多 QP 还取决于每连接配置和阈值。

```text
1392      u32 maxLength = 0;
1393      for (u32 i = 0; i < wrInfoVec.size(); i++) {
1394          if (wrInfoVec[i].wrData.memList.len > maxLength) {
1395              maxLength = wrInfoVec[i].wrData.memList.len;
1396          }
1397      }
1398  
1399      u32 actualMultiQpNum = GetActualQpNum(maxLength);
1400      if (UseMultiQp() && actualMultiQpNum != 1 && actualMultiQpNum <= qpsPerConnection_ && maxLength != 0) {
1401          CHK_RET(TxSendDataAndNotifyWithMultiQP(wrInfoVec, actualMultiQpNum, stream, true));
1402      } else {
1403          CHK_RET(TxSendDataAndNotifyWithSingleQP(wrInfoVec, stream, true));
1404      }
   …
1511  bool TransportDeviceIbverbs::UseMultiQp()
1512  {
1513      return qpsPerConnection_ != 1;
1514  }
   …
1520      if (maxLength / qpsPerConnection_ >= multiQpThreshold_ * KByteToByte) {
1521          actualMultiQpNum = qpsPerConnection_;
1522      } else {
1523          u32 quotient = maxLength / (multiQpThreshold_ * KByteToByte);
1524          u32 remainder =  maxLength % (multiQpThreshold_ * KByteToByte);
1525          actualMultiQpNum = quotient + (remainder != 0 ? 1 : 0);
```

**接着看**　L1400–1403 决定进入 I-07 或 I-08。配置值、本次选择数和实际有进度的 QP 数要分别记录。

### I-10　每个工作请求都要单独通知吗

HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` · `TxWrList → RdmaSend`

L837 先处理工作请求列表。启用 useOneDoorbell 时，循环跳过末项之前的通知，把当前列表一起交给门铃任务。否则逐项处理。门铃是通知设备处理已提交工作的机制。

```text
 837      CHK_RET(TxWrList(wrInfoVec, stream, opRspVec, multiQpIndex));
   …
 839      for (u32 i = 0; i < wrInfoVec.size(); i++) {
 840          if (useOneDoorbell && i != wrInfoVec.size() - 1) {
 841              // 如果useOneDoorbell为true，只敲最后一次doorbell
 842              continue;
 843          }
   …
 850          if (useOneDoorbell) {
 851              // 如果useOneDoorbell为true，一次性传入所有wr
 852              taskInfo.wrInfos = wrInfoVec;
 853          } else {
 854              taskInfo.wrInfos.push_back(wrInfoVec[i]);
 855          }
   …
 861          ret = dispatcher_->RdmaSend(dbIndex, dbInfo, stream, taskInfo);
```

**接着看**　L861 是派发位置。不能直接由调用次数推断网络包数、传输完成或实际带宽。

### 5　回到 Store，批完成与对象发布在哪里分开

### F-06　等待者到底在轮询什么

Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` · `ScatterTransferOperation · wait / poll`

L989 轮询批操作的软件状态，尚未完成就短暂休眠。L1276 按批号和任务号查询。尚有任务或批资源仍忙时会继续等待。

```text
 987      Status wait() {
 988          while (!completed_) {
 989              poll();
 990              if (!completed_) std::this_thread::sleep_for(kPollInterval);
 991          }
 992          return aggregate_status_;
 993      }
   …
1272              const size_t request_start = request_index;
1273              request_index += task_sizes_[task_id];
1274              if (done_[request_start]) continue;
1275              TransferStatus status;
1276              auto result = getStatus(batch_id_, task_id, status);
1277              if (!result.ok()) {
1278                  requestAbort(result);
1279                  continue;
   …
1331          if (remaining_ != 0) return;
1332          auto free_status = freeBatch(batch_id_);
1333          if (free_status.IsBatchBusy()) return;
1334          remember(free_status);
1335          batch_id_ = INVALID_BATCH_ID;
1336          finish();
```

**接着看**　这段代码不能说明网卡完成队列由谁轮询。J-05 回到 Store 核对每项，J-06 减在途计数。

### J-09　什么条件下才能结束写会话

Mooncake · `mooncake-store/src/real_client.cpp` · `batch_put_session_end`

这是独立的结束调用。先封写，阻止新范围进入。等待条件变量时释放会话锁，给已经在途的操作机会回收计数。醒来后再查相关键，归零后才发起 BatchPutEnd。

```text
5837          std::unique_lock<std::mutex> lock(session_mutex_);
5838          for (size_t i = 0; i < keys.size(); ++i) {
5839              auto it = put_sessions_.find(keys[i]);
   …
5851              // Seal first so concurrent range writes cannot start.
5852              it->second.writable = false;
   …
5867          if (!end_keys.empty()) {
5868              session_cv_.wait(lock, [&] {
5869                  for (const auto &key : end_keys) {
5870                      auto it = put_sessions_.find(key);
5871                      if (it != put_sessions_.end() &&
5872                          it->second.inflight_transfers > 0) {
5873                          return false;
5874                      }
5875                  }
5876                  return true;
5877              });
   …
5890      auto end_responses = client_->BatchPutEnd(end_metas, ReplicaType::MEMORY);
```

**接着看**　J-11 中 Master 对符合条件的目标副本执行 mark_complete。还应检查结束调用的返回结果。

### 6　范围读取与写入有哪些差别

### K-07　从哪一个副本读取

Mooncake · `mooncake-store/src/real_client.cpp` · `batch_get_session_start`

先查 Master。客户端排除过期租约，选择一份完整内存副本，保存在本地读会话。读源由实际选中副本的位置决定。

```text
5463      const auto query_results = client_->BatchQuery(keys);
5464      auto local_endpoints = client_->GetLocalEndpoints();
5465  
5466      std::lock_guard<std::mutex> lock(session_mutex_);
   …
5474          auto query_result = query_results[i].value();
5475          if (query_result.IsLeaseExpired()) {
5476              results[i] = static_cast<int>(toInt(ErrorCode::LEASE_EXPIRED));
5477              get_sessions_.erase(keys[i]);
5478              continue;
5479          }
5480  
5481          const auto *replica =
5482              SelectCompleteMemoryReplica(query_result.replicas, local_endpoints);
5483          if (!replica) {
5484              LOG(ERROR) << "No complete memory replica for key: " << keys[i];
   …
5491          get_sessions_.erase(keys[i]);
5492          get_sessions_.emplace(keys[i],
5493                                FilterQueryResult(query_result, *replica));
5494          results[i] = 0;
```

**接着看**　K-13 至 K-16 使用这份副本构建读范围。

### K-16　同一套 TE 怎样反向搬运

Mooncake · `mooncake-store/src/client_service.cpp` · `BatchTransferReadRanges`

L4343 明确使用 READ，远端偏移指定读源。L4354 提交，L4364 等本批结果。读方本地缓冲是数据目的地。

```text
4339          const auto& handle =
4340              replicas[i].get_memory_descriptor().buffer_descriptor;
4341          int64_t transferred = 0;
4342          for (size_t j = 0; j < slices[i].size(); ++j) {
4343              builder.Add(TransferRequest::READ, handle, slices[i][j],
4344                          src_offsets[i][j], &entry_errors[i]);
4345              transferred += static_cast<int64_t>(slices[i][j].size);
   …
4350      if (builder.empty()) {
4351          return results;
4352      }
4353  
4354      auto operation = SubmitScatter(builder.ranges());
4355      if (!operation) {
   …
4364      (void)operation->wait();
4365  
4366      for (size_t i = 0; i < results.size(); ++i) {
4367          if (!results[i].has_value() || !entry_errors[i].has_value()) {
```

**接着看**　提交复用 E-09 以后的处理。L-04 至 L-05 是本地读示例，L-06 至 L-08 是远端读取。

### L-10　字节已经搬完，为什么仍可能读失败

Mooncake · `mooncake-store/src/real_client.cpp` · `BatchTransferReadRanges 返回后的租约检查`

L5581 下调读取。返回后，即使传输本身成功，L5590 仍检查等待期间租约是否过期。过期则返回租约错误并移除本地会话。

```text
5581          client_->BatchTransferReadRanges(replicas, slices, src_offsets);
   …
5584      {
5585          std::lock_guard<std::mutex> lock(session_mutex_);
5586          const auto now = std::chrono::steady_clock::now();
5587          for (size_t k = 0; k < transfer.size(); ++k) {
5588              const size_t i = idx_map[k];
5589              if (transfer[k]) {
5590                  if (now >= lease_deadlines[k]) {
5591                      results[i] =
5592                          static_cast<int>(toInt(ErrorCode::LEASE_EXPIRED));
5593                      get_sessions_.erase(keys[i]);
5594                  } else {
5595                      results[i] = static_cast<int>(transfer[k].value());
5596                  }
5597              } else {
5598                  results[i] = static_cast<int>(toInt(transfer[k].error()));
```

**接着看**　判断是否可用应记录逐项结果和租约状态，不能只看传输计时结束。

## 六　逐行源码索引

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
