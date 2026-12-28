# 关键方法与控制逻辑

对应 [总图](KV-sequence.svg) 的固定源码行。片段按实际行号截取，断行处用省略号表示省略的上下文。分支与返回约束见各节。所有片段仅用于代码审阅，版权归各上游项目。

vLLM v0.30.0 · Ascend v0.30.0 · Mooncake v0.3.13-rc1 · HIXL v9.1.0 · HCOMM v9.1.0

## P-03　D 端接收调度

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py`

**_submit_request**　V1 先按对端排队，只有未激活的对端才启动处理者。多请求进入同一 peer 队列不等于生成同数的并发传输。V2 分桶与 Future 路径见 P-07 至 P-10。

```text
 655          with self.peer_request_queues_lock:
 656              self.peer_request_queues[peer_key].append(request_data)
 657              if peer_key not in self.active_peer_request_handlers:
 658                  self.active_peer_request_handlers.add(peer_key)
 659                  should_start_worker = True
 660  
 661          if should_start_worker:
 662              self.executor.submit(self._handle_peer_requests, peer_key)
```

## P-06　D 端批量拉取

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py`

**_transfer_kv_cache_all_groups**　这里名为 src_list 的变量装本端缓冲，实际方向由 READ 决定。普通拉取既能跨层组织地址，又受分组和对端分片影响。只数 API 调用会低估搬运条目。

```text
1013                          src = src_layer_base_addr + local_block_id[0] * block_stride + inner_offset * inner_block_len
1014                          dst = dst_layer_base_addr + remote_block_id[0] * remote_block_stride
1015                          length = inner_block_len * len(local_block_id)
1016                          src_list.append(src)
1017                          dst_list.append(dst)
1018                          length_list.append(length)
   …
1042          ret = self.engine.batch_transfer_sync_read(session_id, src_list, dst_list, length_list)
1043          if ret < 0:
```

## Q-06　按层交接

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py`

**save_kv_layer**　生产侧把层任务和等待事件交给独立发送线程。模型继续计算与后台传输有重叠机会，复用同一缓冲时还要检查发送完成。

```text
2001              layer_send_task = SendTask(
2002                  wait_event=cache_write_event,
2003                  k_cache=keys,
   …
2007                  layer_idx=self.current_layer,
2008                  layer_name=layer_name,
2009                  layer_names=layer_names,
   …
2039                  self.kv_send_layer_thread.send_queue.put(layer_send_task)
```

## Q-10　按会话批写

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py`

**_transfer_kv_cache**　事件或重排流就绪后，遍历各会话的非空列表。当前线程必须等一次同步调用返回才能继续循环。不能把层数直接当成 TE 调用次数。

```text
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
```

## Q-13　传输结果通知

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py`

**_handle_request**　检查末层与 chunk_finish，再把成功标志交给回调。Q-16 的 wait_for_layer_load 为空，不能据层级发送推断 D 每层独立开算。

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
```

## T-06　直传批号和完成点

Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp`

**batchTransferSync**　用对端句柄和远端地址组请求列表，分配批号并提交。本文无 notify 的入口走 submitTransfer。查询的是同步批的 TE 状态，失败与重试另计。

```text
 611          entry.length = lengths[i];
 612          entry.source = (void*)buffers[i];
 613          entry.target_id = handle;
 614          entry.target_offset = peer_buffer_addresses[i];
 615          entry.advise_retry_cnt = 0;
 616          entry.transport_hint = parseTransportHint(transport_hint);
 617          entries.push_back(entry);
   …
 621          auto batch_id = engine_->allocateBatchID(batch_size);
 622          Status s =
 623              notify
 624                  ? engine_->submitTransferWithNotify(
 625                        batch_id, entries,
 626                        TransferMetadata::NotifyDesc{notify->name, notify->msg})
 627                  : engine_->submitTransfer(batch_id, entries);
   …
 646          while (!completed) {
 647              Status s = engine_->getBatchTransferStatus(batch_id, status);
 648              LOG_ASSERT(s.ok());
 649              if (status.s == TransferStatusEnum::COMPLETED) {
 650                  engine_->freeBatchID(batch_id);
 651                  return 0;
```

## T-08　直传与 Scatter 的分界

Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp`

**MultiTransport::submitTransfer**　普通两参数入口传空 task_sizes，不进入 Scatter 专用合组条件。两路都可以在后面按 Transport 实例收集任务，后端还会重新分组。

```text
 125  Status MultiTransport::submitTransfer(
 126      BatchID batch_id, const std::vector<TransferRequest>& entries) {
 127      return submitTransfer(batch_id, entries, nullptr);
 128  }
 129  
 130  Status MultiTransport::submitTransfer(
 131      BatchID batch_id, const std::vector<TransferRequest>& entries,
 132      std::vector<size_t>* task_sizes) {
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
 177          submit_tasks[transports[i]].push_back(&task);
 178          if (task_sizes) task_sizes->push_back(count);
 179          i += count;
 180      }
 181      if (task_sizes) batch_desc.batch_size = task_list.size();
 182      Status overall_status = Status::OK();
 183      for (auto& entry : submit_tasks) {
 184          auto status = entry.first->submitTransferTask(entry.second);
```

## S-05　D 侧写回条件

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py`

**build_connector_meta → _process_running_cached_request**　消费角色的写入权限、保存解码增量的选项和本轮缓存状态依次筛选。此处讨论 block_key，不能把 GVA 专用的层复用分支作为默认条件。

```text
 998          force_skip_save = self.kv_role == "kv_consumer" and not self.consumer_is_to_put
   …
1028          cached_reqs = scheduler_output.scheduled_cached_reqs
1029          if not force_skip_save:
1030              for i, req_id in enumerate(cached_reqs.req_ids):
1031                  new_block_ids = cached_reqs.new_block_ids[i]
1032                  if (
1033                      not new_block_ids
1034                      and not self.tp_mismatch
1035                      and not self.layerwise_offload
1036                      and not self.save_decode_cache
1037                  ):
1038                      continue
   …
1050                  else:
1051                      req_meta = self._process_running_cached_request(
1052                          new_block_ids,
1053                          req_id,
1054                          i,
1055                          cached_reqs,
1056                          scheduler_output,
1057                          force_skip_save,
1058                      )
 909          req_tuple = self._unfinished_requests.get(req_id)
 910          is_decoding = req_tuple is not None and req_tuple[0].num_computed_tokens >= req_tuple[0].num_prompt_tokens
 911          if is_decoding and not self.save_decode_cache and not self.layerwise_offload:
 912              return None
```

## S-08　增量是否可持久化

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py`

**ReqMeta.from_request_tracker**　检查未保存的增量、传输粒度、可用哈希和已有读计划。只有产生有效可写键时才形成实际的 Store 写任务。

```text
1167          chunk_boundary = (
1168              cdiv(tracker.num_saved_tokens + 1, cache_transfer_granularity) * cache_transfer_granularity
1169              if discard_partial_chunks
1170              else 0
1171          )
1172          num_tokens_to_save = (
1173              (target_token_len // cache_transfer_granularity * cache_transfer_granularity)
1174              if discard_partial_chunks
1175              else target_token_len
1176          )
   …
1181          hashes_per_transfer_block = cache_transfer_granularity // hash_block_size
1182          full_block_count = target_token_len // cache_transfer_granularity
1183          available_full_block_count = len(block_hashes) // hashes_per_transfer_block
   …
1191          if full_block_count > available_full_block_count:
1192              num_tokens_to_save = available_full_block_count * cache_transfer_granularity
   …
1202          should_save_partial_block = save_partial_block and (
1203              target_token_len % cache_transfer_granularity != 0 or full_block_count > available_full_block_count
1204          )
1205          skip_save = skip_save or (
1206              num_tokens_to_save < chunk_boundary and partial_block_index is None and not should_save_partial_block
1207          )
1208          # A ReqMeta must never carry both a save AND a load.
1209          # The save would also be wasted work — the bytes are being looked up
1210          # in the store right now. Later cached_reqs steps save new tokens
1211          # normally.
1212          if load_spec is not None and load_spec.can_load and not save_partial_block:
1213              skip_save = True
1214          if skip_save and load_spec is None:
1215              return None
```

## D-16　逐层范围写

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`

**_handle_range_request**　同一发送线程先等本层事件，再逐批调用 batch_copy_put。本组非末层返回，末层对仍有效的键提交。计算、传输、发布是不同完成点。

```text
1791          active_keys = [req_meta.keys[index] for index in active_indices]
1792          if active_keys:
1793              self.sync_save_events[layer_id].synchronize()
1794              active_buffers = [req_meta.all_buffers[index] for index in active_indices]
1795              active_sizes = [req_meta.all_sizes[index] for index in active_indices]
1796              active_offsets = [req_meta.all_offsets[index] for index in active_indices]
1797              results: list[int] = []
1798              for keys, buffers, sizes, offsets in self._range_transfer_batches(
1799                  active_keys,
   …
1803                  self.max_transfer_blocks,
1804                  self.max_transfer_bytes,
1805              ):
1806                  results.extend(
1807                      require_aligned_batch_results(
1808                          "batch_copy_put",
1809                          keys,
1810                          self.m_store.batch_copy_put(keys, buffers, sizes, offsets),
1811                      )
   …
1819          if not (layer_id == self.final_layer_id if final_group_layer is None else final_group_layer):
1820              return
1821          active_keys = [key for key in req_meta.keys if key in self._active_put_keys]
1822          if active_keys:
1823              try:
1824                  commit_results = require_aligned_batch_results(
1825                      "batch_commit", active_keys, self.m_store.batch_commit(active_keys)
```

## E-04　写会话的临界区

Mooncake · `mooncake-store/src/real_client.cpp`

**batch_put_from_multi_buffer_ranges**　检查可写状态并登记在途计数，两者同锁。退出守卫的定义在调用之前，减计数发生在退出时。网络传输在锁外。

```text
5740          std::lock_guard<std::mutex> lock(session_mutex_);
   …
5749              auto it = put_sessions_.find(keys[i]);
5750              if (it == put_sessions_.end() || !it->second.writable) {
5751                  continue;
   …
5771              ++it->second.inflight_transfers;
5772              inflight_keys.push_back(keys[i]);
5773              replicas_per_entry.push_back(it->second.replicas);
5774              slices.push_back(std::move(entry_slices));
5775              dst_offsets.push_back(std::move(entry_offsets));
5776              idx_map.push_back(i);
5777          }
5778      }
   …
5792              std::lock_guard<std::mutex> lock(self->session_mutex_);
   …
5798                  if (it->second.inflight_transfers > 0) {
5799                      --it->second.inflight_transfers;
5800                  }
5801              }
5802              self->session_cv_.notify_all();
5803          }
5804      } inflight_guard{this, std::move(inflight_keys)};
5805  
5806      auto transfer = client_->BatchTransferWriteRanges(replicas_per_entry,
```

## E-08　副本展开与批等待

Mooncake · `mooncake-store/src/client_service.cpp`

**BatchTransferWriteRanges**　每个有效内存副本的每个片段都形成范围，循环外提交一次。普通成功路径中，等待整批后仍要检查逐项结果。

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
4443      if (!operation) {
   …
4452      (void)operation->wait();
4453  
4454      for (size_t i = 0; i < results.size(); ++i) {
4455          if (!results[i].has_value() || !entry_errors[i].has_value()) {
4456              continue;
```

## F-03　默认分发器入池

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp`

**DefaultSliceDispatcher::enqueue**　分组键是目标段与操作类型。每组投递一个池任务。回调由池线程稍后执行，其他引擎队列分支见 A-12 的相邻分支。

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

## F-11　按对端引擎再分

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp`

**processSliceList → processHomogeneousSliceList**　同一回调再按目的地址所属的对端名分组，顺序处理各组。同引擎与本地拷贝条件满足时绕开远端同步执行器。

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
 684          if (result.ret == 0 || !result.retryable ||
```

## G-10　显式连接与同步提交

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp`

**SyncTransferExecutor::execute**　每个切片填一条描述符，同组向量一次交给 ADXL。返回成功后逐切片标记完成。连接检查与传输主体应分开计时。

```text
  55      auto* engine = adxl_engines_[local_engine_idx].get();
  56      if (!params_.auto_connect) {
  57          int ret = checkAndConnect(local_engine_idx, target_adxl_engine_name);
  58          if (ret != 0) {
  59              return {.ret = -1, .status = adxl::FAILED, .retryable = true};
   …
  63      std::vector<adxl::TransferOpDesc> op_descs;
  64      op_descs.reserve(slice_list.size());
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

## G-13　客户端持锁下调

HIXL · `src/hixl/engine/hixl_client.cc`

**HixlClient::TransferSync**　客户端对象的互斥锁覆盖同步调用。不同线程要先证明共享同一实例，才能将等待归因于这把锁。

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

## G-14　处理器的第二层锁

HIXL · `src/hixl/engine/direct_client_handler.cc`

**DirectClientHandler::TransferSync**　处理器再取得自己的锁。按 WRITE 或 READ 选择 Put 或 Get。两个方向都把列表长度交给 CS 客户端。

```text
 106  Status DirectClientHandler::TransferSync(const std::vector<TransferOpDesc> &op_descs, TransferOp operation,
 107                                           uint32_t timeout_ms) {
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
 120  }
```

## G-17　客户端的第三层锁

HIXL · `src/hixl/cs/hixl_cs_client.cc`

**HixlCSClient::BatchTransferSync**　锁覆盖地址检查及同步传输。Device 与 Host 由本端端点决定，主机内存映射不必然走 Host 分支。三段持锁时间有重叠。

```text
 971  Status HixlCSClient::BatchTransferSync(bool is_get, uint32_t list_num, const HixlOneSideOpDesc *desc_list,
 972                                         uint32_t timeout_ms) {
 973    std::lock_guard<std::mutex> lock(mutex_);
 974    HIXL_CHK_BOOL_RET_STATUS(!transfer_failure_latched_, FAILED,
   …
 980    HIXL_CHK_STATUS_RET(ValidateAddress(list_num, desc_list), "[HixlClient] ValidateAddress failed.");
 981    HIXL_CHECK_NOTNULL(local_endpoint_);
 982    const EndpointDesc endpoint = local_endpoint_->GetEndpoint();
 983    Status ret = FAILED;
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

## H-06　设备流同步

HIXL · `src/hixl/cs/hixl_cs_client.cc`

**BatchTransferDeviceSync**　先按描述符拆批并提交通信内核，再等共享流。H-07 至 I-10 是候选设备实现，与这里的主机等待可重叠。

```text
 916    HIXL_LOGI("[HixlClient] BatchTransferDeviceSync. is_get=%d list_num=%u slot=%u", static_cast<int32_t>(is_get),
 917              list_num, handle->shared_slot->slot_index);
 918  
 919    {
 920      hixl::TemporaryRtContext ctx_guard(handle->shared_slot->ctx);
 921      HIXL_CHK_STATUS_RET(LaunchDeviceChunkedKernels(is_get, *handle, list_num),
 922                          "[HixlClient] LaunchDeviceChunkedKernels failed, is_get=%d, list_num=%u, slot=%u, thread=%lu",
 923                          static_cast<int32_t>(is_get), list_num, handle->shared_slot->slot_index,
 924                          static_cast<uint64_t>(handle->shared_slot->thread));
 925      const aclError sync_ret = aclrtSynchronizeStreamWithTimeout(handle->shared_slot->stream, timeout_ms);
```

## I-06　单连接内的队列选择

HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc`

**SubmitWqeBatch / UseMultiQp / GetActualQpNum**　候选实现取当前列表最大工作项的长度，结合每连接 QP 数和阈值决定单队列或多队列。配置值、实际分支和窗口内活跃队列要分别核验。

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
1515  
1516  u32 TransportDeviceIbverbs::GetActualQpNum(u32 maxLength)
1517  {
1518      u32 actualMultiQpNum = 1;
1519      const u32 KByteToByte = 1024;  // 1024 多QP阈值单位是KB
1520      if (maxLength / qpsPerConnection_ >= multiQpThreshold_ * KByteToByte) {
1521          actualMultiQpNum = qpsPerConnection_;
1522      } else {
1523          u32 quotient = maxLength / (multiQpThreshold_ * KByteToByte);
1524          u32 remainder =  maxLength % (multiQpThreshold_ * KByteToByte);
1525          actualMultiQpNum = quotient + (remainder != 0 ? 1 : 0);
1526      }
1527  
1528      return actualMultiQpNum;
1529  }
```

## J-09　发布前停止新写

Mooncake · `mooncake-store/src/real_client.cpp`

**batch_put_session_end**　先封写，再通过条件变量等在途归零。等待时释放互斥锁，醒后重查。失败时不能直接视作可读。

```text
5837          std::unique_lock<std::mutex> lock(session_mutex_);
5838          for (size_t i = 0; i < keys.size(); ++i) {
5839              auto it = put_sessions_.find(keys[i]);
5840              if (it == put_sessions_.end()) {
5841                  results[i] = static_cast<int>(toInt(ErrorCode::INVALID_PARAMS));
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

## K-07　P 选择完整副本

Mooncake · `mooncake-store/src/real_client.cpp`

**batch_get_session_start**　执行查询与租约检查，只选一份完整内存副本保存在本地会话。实际读源决定是否跨机。

```text
5462      // Master interaction only here: query replicas + lease.
5463      const auto query_results = client_->BatchQuery(keys);
5464      auto local_endpoints = client_->GetLocalEndpoints();
5465  
5466      std::lock_guard<std::mutex> lock(session_mutex_);
5467      for (size_t i = 0; i < keys.size(); ++i) {
5468          if (!query_results[i]) {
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

## K-16　范围读取与批等待

Mooncake · `mooncake-store/src/client_service.cpp`

**BatchTransferReadRanges**　调用方是 P。远端地址是读源，数据从 Store 回到 P 的本地目标。不能按函数名中的 source 一词推断方向。

```text
4334          if (!replicas[i].is_memory_replica()) {
4335              LOG(ERROR) << "Range read requires a memory replica, entry=" << i;
4336              continue;
4337          }
4338  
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

## L-12　读端事件与失败

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`

**_handle_range_layer_task**　异常也可能走 finally 并设置事件。因此应结合失败记录、无效块及模型恢复时刻判断读取成功与否。

```text
2144                  req_meta = builder.build_addrs(shared, task.layer_idx_in_group)
2145                  if not isinstance(req_meta, LayerRangeReqMeta):
2146                      raise TypeError(f"Expected layerwise range metadata, got {type(req_meta).__name__}")
2147                  req_meta.layer_id = layer_id
2148                  self._active_load_indices = self._group_load_indices.get(task.group_id)
2149                  self._handle_range_request(req_meta, shared)
2150                  self._group_load_indices[task.group_id] = None if task.final_group_layer else self._active_load_indices
2151          except Exception as exc:
2152              self._fatal_error = exc
2153              if self._active_load_indices is not None:
2154                  self._active_load_indices.clear()
2155              self._mark_invalid_transfer_task_blocks(data.transfer_tasks)
2156              self._load_abort_event.set()
2157              raise
2158          finally:
2159              if not self.layer_load_finished_events[layer_id].is_set():
2160                  self.layer_load_finished_events[layer_id].set()
2161              self.request_queue.task_done()
2162              self.get_event.set()
```
