# 关键方法与控制逻辑

对应 [总图](KV-sequence.png) 的固定源码行。片段按实际行号截取，断行处用省略号表示省略的上下文。分支与返回约束见各节。所有片段仅用于代码审阅，版权归各上游项目。

vLLM v0.30.0 · Ascend v0.30.0 · Mooncake v0.3.13-rc1 · HIXL v9.1.0 · HCOMM v9.1.0

## P-03　D 端接收调度

**同一对端又来一笔请求，会再启动一个处理者吗？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` · `_submit_request`

L656 先入队，L657 检查这个对端是否已有活跃处理者。若已有，第二笔留在队列里。只有需要新处理者时才在 L662 提交任务。

**接着看**　沿 P-04 至 P-06 看处理者如何取出请求并向 P 读数据。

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

**谁发起读取，谁接收数据？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` · `_transfer_kv_cache_all_groups`

L1013–1018 把本地地址、远端地址和长度按相同下标装入三个列表。L1042 的 READ 决定方向。第 i 项表示从 P 端取指定长度，写到 D 端本地缓冲。

**接着看**　转 T-06 看这些地址如何变成带批号的请求。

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

**这一层算完时，模型线程交出了什么？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` · `save_kv_layer`

L2001–2009 把层号、缓存引用和等待事件装进 SendTask。L2039 把任务放进发送队列，此时只完成了交接。

**接着看**　到 Q-10，看发送线程何时可以安全读这层数据。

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

**一层只调一次 TE 吗？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` · `_transfer_kv_cache`

L549 或 L551 等源数据就绪。L554–559 遍历会话。若两条会话都有数据，当前线程会先调完第一笔同步写，再调第二笔。

**接着看**　每次写从 T-06 进入 TE，返回后才继续循环。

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

**怎样判断逐层直传已经收尾？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` · `_handle_request`

L302 先判断末层。L310–311 跳过尚未完成的分块，L312–317 再把请求的成功或失败标记交给回调。收到通知仍要读标记。

**接着看**　沿 Q-14、Q-15 查 D 端如何汇总信号。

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

**拿到批号时，数据到 D 了吗？**

Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` · `batchTransferSync`

L611–617 逐项填写传输描述，L621 分配批号，L627 在无通知分支提交。L647–651 才用同一批号检查完成、释放并成功返回。

**接着看**　看 T-08 理解提交过程，再看 T-09 理解等待过程。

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

**为什么直传也进了分派器，却没有做 Scatter 合组？**

Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` · `MultiTransport::submitTransfer`

L127 传入空指针，L158 的合组条件因此不成立。L177 仍可把多个任务放入同一后端列表，L184 再把列表交给这个后端。

**接着看**　转 F-03。把任务交给同一后端后，仍要按目标段和读写方向分组。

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

**D 每生成一个 token 就会写一次吗？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` · `build_connector_meta → _process_running_cached_request`

L998 判断 consumer 是否允许写，L1029 决定是否继续处理。L1051 调到 L909–912，解码状态下若两个相关开关都关闭，这里直接返回空结果。

**接着看**　通过这一关后还要看 S-08 的增量和哈希条件。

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

**有新 token，为什么仍没有可写的键？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` · `ReqMeta.from_request_tracker`

举例，启用丢弃不完整块、粒度为 16、已有 16 个 token 保存、本轮累计 19 个。L1167–1176 算得下一边界为 32，只凑出 16 个完整 token。若无部分块例外，L1205–1207 跳过保存。

**接着看**　再查 L1191–1192、L1212–1215 的可用哈希和读计划。满足写条件后转 C 段。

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

**上一层还在传，下一层算完了怎么办？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` · `_handle_range_request`

D-06 可先把后续层任务排进队列。当前发送线程在 L1793 等本层就绪，L1798–1810 逐批调用。若三个键按两行一批切分，就先处理前两个，再处理最后一个。

**接着看**　每批进 E-04。回来后看 L1819–1825，只有到组末才对仍有效的键提交。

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

**只检查能不能写，为什么还要加锁？**

Mooncake · `mooncake-store/src/real_client.cpp` · `batch_put_from_multi_buffer_ranges`

若检查与登记之间可被打断，提交方可能先封写并误判没有在途写。L5740、L5750、L5771 把两步放进同一临界区。L5806 搬运时已经放锁。

**接着看**　L5799 写在退出守卫里，实际在退出时执行。对照 J-09 看谁在等计数归零。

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

**三个键为什么只调一次 SubmitScatter？**

Mooncake · `mooncake-store/src/client_service.cpp` · `BatchTransferWriteRanges`

L4419 遍历一个键的内存副本，L4425–4427 再遍历片段。三个键、每键一份内存副本、每份两个有效片段，会追加六条范围。L4442 在循环外一次交出整个列表。

**接着看**　L4452 等批，L4454 起逐项检查。想知道六条范围交给谁，沿 E-09 至 E-16 查。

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

**六个切片需要六个池线程吗？**

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` · `DefaultSliceDispatcher::enqueue`

L72 仅取目标段 ID 和操作类型作为分组键。若六个切片写同一段，即使目标地址不同，L77–78 也只投递一个池任务。换成两个段则投递两个任务。

**接着看**　L98 在池线程执行回调。转 F-11，检查这个任务内还要处理几个对端。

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

**一个池任务有两个对端时，会再开一个线程吗？**

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` · `processSliceList → processHomogeneousSliceList`

L609 用每个目的地址解析对端引擎名。L613–615 在当前回调内依次处理各组。L669–673 检查本机拷贝条件，满足就拷贝并返回。

**接着看**　需走通信的组从 L682 进入执行器。此处分组本身没有再次投递池任务。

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

**同步调用到底让谁等待？**

Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` · `SyncTransferExecutor::execute`

显式连接模式先看 L56–59。L65–71 把每个切片的本地地址、远端地址和长度填进列表。L75 由当前池线程调用并等待返回，成功路径在 L92–94 逐个标记切片。

**接着看**　沿 G-11 至 G-17 看调用内部。返回后到 J-01，其他组仍可能未完成。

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

**为什么两个池线程可能在这里排队？**

HIXL · `src/hixl/engine/hixl_client.cc` · `HixlClient::TransferSync`

L148 获取当前客户端的锁，L165 在持锁期间调用下一层。如果两笔使用同一客户端，后到者要等前一笔释放锁。不同实例要分别判断。

**接着看**　核对客户端身份和锁等待时间，再进 G-14。单看函数耗时无法定位等待原因。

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

**同一个入口怎样决定读还是写？**

HIXL · `src/hixl/engine/direct_client_handler.cc` · `DirectClientHandler::TransferSync`

L108 获取处理器的锁，L109–115 转换整组描述符。L116–119 按操作类型选择写入 Put 或读取 Get。两种操作都保留本地和远端地址。

**接着看**　写跟 G-15、G-16，读看 L-07。再到 G-17 判断本端端点类型。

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

**数据落在主机内存，一定走 Host 分支吗？**

HIXL · `src/hixl/cs/hixl_cs_client.cc` · `HixlCSClient::BatchTransferSync`

L982 取本端端点。L984–991 的 Device 路径仍可能转换主机映射地址。只有命中 L993 条件才调 L994 的 Host 接口。

**接着看**　Host 看 H-02，Device 看 H-06。当前锁包含下层同步调用，计时要避免重复相加。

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

**主机线程等待时，设备在做什么？**

HIXL · `src/hixl/cs/hixl_cs_client.cc` · `BatchTransferDeviceSync`

L921 启动分批通信内核，L925 才在主机侧等对应的流。两段活动可以重叠。若把等流时间和设备执行时间相加，就可能重复计时。

**接着看**　继续到 H-07 和 I 段前，先核对实际内核及通道实现。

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

**同样的总字节数，一定选相同数量的 QP 吗？**

HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` · `SubmitWqeBatch / UseMultiQp / GetActualQpNum`

L1392–1399 取列表中最大单项。示例中四项各 1 MiB 与一项 4 MiB 的总量相同，参与判断的长度分别为 1 和 4 MiB。L1516–1528 还要结合每连接配置和阈值。

**接着看**　L1400–1403 决定单或多队列分支。QP 是队列对，现场活跃数仍需计数器核实。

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

**写完一批后，其他请求就能读到对象了吗？**

Mooncake · `mooncake-store/src/real_client.cpp` · `batch_put_session_end`

L5852 将会话设为不可再写。L5868–5877 检查相关键是否还有在途写。等待期间释放锁，其他写操作才有机会减计数并唤醒等待者。

**接着看**　L5890 发起结束操作。到 J-11 核对 Master 是否成功发布，再由读方查询。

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

**P 命中缓存后从哪一份取？**

Mooncake · `mooncake-store/src/real_client.cpp` · `batch_get_session_start`

L5463 先查询，L5475 排除过期租约。L5482 选一份完整内存副本，L5492–5494 把选择记在本地读会话里。此时只确定了读源。

**接着看**　到 K-16 查真正的读操作。是否跨机取决于被选副本和读方的位置。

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

**为什么是 P 发出的请求，字节却流回 P？**

Mooncake · `mooncake-store/src/client_service.cpp` · `BatchTransferReadRanges`

L4343–4344 用 READ 把远端副本和源偏移配到本地目标。L4354 提交列表，L4364 等待。与 E-08 对照，写入使用目标偏移，读取使用源偏移。

**接着看**　转 L-09 至 L-12，继续核对租约、逐项结果与失败块。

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

**加载事件亮了，能直接开始计算吗？**

Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` · `_handle_range_layer_task`

L2149 处理读操作。异常时 L2152–2156 记录失败、标记无效块并发出中止信号。L2158–2160 的 finally 仍可能设置完成事件，让等待者醒来。

**接着看**　沿 L-13 至 L-18 查等待和恢复。只有本层所需数据有效，才能把唤醒记为可用。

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
