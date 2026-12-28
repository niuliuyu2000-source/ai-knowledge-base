# P2P 直传、Store、TE 与底层通信关键代码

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
