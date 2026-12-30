# B 快超时了，在哪一行还能改变顺序？

**阅读范围**　vLLM、vLLM-Ascend v0.30.0，Mooncake v0.3.13，HIXL、HCOMM v9.1.0 公开参考实现。下文的 **源码事实** 对应固定提交，**拟改** 是实验选择。源码能解释允许的顺序，实际执行顺序与端口利用率要测量。

| 要查的问题 | 先看 |
|---|---|
| A、B 两个用户请求是否各有一个 Worker？ | S01 |
| B 能否在工作线程取走前先被选中？ | S02、S03 |
| B 和 A 进同一个 TE，何时失去独立选择机会？ | S04、S05 |
| TENT 的 deadline 排在哪里？ | S06、S07 |
| 是队列对在选 B，还是软件提前放行了 B？ | S08 |

## S01　多请求怎样进入已有的 Worker

**源码事实**　以下为 vLLM V1 的多进程执行示例。调度器组织一轮的新请求、已有请求及各自的 token 预算。执行器按本地并行 rank 创建 Worker 进程，把这轮调度结果交给已有进程。一个进程可处理多轮、多个请求。一个请求也可能涉及多个并行 rank。不能根据用户请求数量推算 Worker 数。

- 本轮调度结果中的请求集合　`vllm/v1/core/sched/scheduler.py` [vllm · L1407–1411](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/core/sched/scheduler.py#L1407-L1411)
- 按本地 rank 启动 Worker，向执行侧传递调度结果　`vllm/v1/executor/multiproc_executor.py` [vllm · L189–199](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L189-L199)、[vllm · L340–350](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L340-L350)
**同一 Worker 持续取工作**　[vllm · L1029–1033](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L1029-L1033)

`vllm/v1/executor/multiproc_executor.py`

```python
    def worker_busy_loop(self):
        """Main busy loop for Multiprocessing Workers"""
        assert self.rpc_broadcast_mq is not None
        while True:
            self._execute_worker_rpc(self.rpc_broadcast_mq.dequeue(indefinite=True))
```

**拟改**　在业务层保留请求的完成预算，在执行侧关联到真正阻塞计算的层和键。请求标识用于追踪，调度粒度优先选能单独放行、且依赖已满足的一小批工作。

## S02　路线 A 的第一选择点 · 发送或加载线程取队之前

**源码事实**　直传和 Store 各自有收发组件。逐层直传把层任务放入发送队列，线程取出后会按会话合并地址。Store 写入可按层提交一组保存任务，加载会在预取窗口内投递层任务。两条路径都可能在同一项工作里包含多个逻辑请求。

- 逐层直传的入队、取队、合并地址与按会话同步写　`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` [vllm-ascend · L2039](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L2039)、[vllm-ascend · L284–290](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L284-L290)、[vllm-ascend · L519–538](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L519-L538)、[vllm-ascend · L554–559](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L554-L559)
- Store 写入投递，以及加载窗口中的投递　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` [vllm-ascend · L3203–3208](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3203-L3208)、[vllm-ascend · L3099–3124](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3099-L3124)
- Store 任务队列的构造、入队与消费　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` [vllm-ascend · L547](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L547)、[vllm-ascend · L577–580](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L577-L580)、[vllm-ascend · L814–823](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L814-L823)
**工作线程从队列取走一项后直接处理**　[vllm-ascend · L817–823](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L817-L823)

`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`

```python
                request_data = self.request_queue.get()
                if request_data is None or self._stopping.is_set():
                    self.request_queue.task_done()
                    if request_data is None:
                        return
                    continue
                self._handle_request(request_data)
```

**拟改**　在上述入队与取队之间引入候选集合。任务可提前登记，等待保存事件、槽位或计算条件的任务不得冒充已就绪。若 A2 和 B 都就绪且未发出，优先给临近有效期限的 B 一个额度。若 B 的真实数据依赖 A2，必须先执行 A2。不同队列或独立 TE 需要显式共享同一份资源预算，不能只调整其中一个队列。

- 读取依赖、错误处理，以及异常也可能设置完成事件　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` [vllm-ascend · L2125–2139](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2125-L2139)、[vllm-ascend · L2151–2162](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2151-L2162)

## S03　A 已经取走，怎样让后到的 B 有机会

**源码事实**　字节上限能把单行拆成多段。行数上限决定当前函数返回几个键批。发送或加载线程会在一个循环里依次调用多个批。若 A 的整项任务已被取走，这时只给外层队列加优先级，B 仍可能等到 A 的整个循环结束。

- 行内拆片、等待源数据以及范围写与读调用　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` [vllm-ascend · L780–787](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780-L787)、[vllm-ascend · L1793–1811](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1793-L1811)、[vllm-ascend · L2095–2109](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2095-L2109)
**计算调用边界时看键行数**　[vllm-ascend · L789–799](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L789-L799)

`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`

```python
        rows_per_batch = max_transfer_blocks if max_transfer_blocks > 0 else max(1, row_count)
        return [
            (
                keys[start:end],
                normalized_buffers[start:end],
                normalized_sizes[start:end],
                normalized_offsets[start:end],
            )
            for start in range(0, row_count, rows_per_batch)
            for end in [min(start + rows_per_batch, row_count)]
        ]
```
- 范围读和写提交后等待本批操作　`mooncake-store/src/client_service.cpp` [Mooncake · L4354–4364](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4354-L4364)、[Mooncake · L4442–4452](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4442-L4452)

**拟改**　把可独立放行的批保留为 A1、A2、A3。若 A1 已经提交，先等本批释放相应额度，再从就绪集合中重新挑选下一批。B 先于 A2 被选中的前提是 A2 尚未下发、B 已就绪且两笔由同一调度点决定。上层保留每层剩余批数与消费者映射，不能每发完小批就提前提交对象、释放槽或触发整层完成。

- 组末提交、状态更新、失败及层完成收尾　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` [vllm-ascend · L1819–1825](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1819-L1825)、[vllm-ascend · L1840–1873](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1840-L1873)、[vllm-ascend · L2139–2162](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2139-L2162)

## S04　传统 TE 的池任务如何排队

**源码事实**　同一默认分发器在构造时建立线程池。每次调用 enqueue 时建立局部分组表，按目标段 ID 与读写类型收集切片，每组投递一个回调。两笔分两次调用，即使同段同向，也不会通过这张局部表跨调用合并。

- 核对分发器分支和任务转切片过程　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` [Mooncake · L156–162](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L156-L162)、[Mooncake · L294–320](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L294-L320)
- 线程池在分发器构造时创建，分组表位于函数内　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` [Mooncake · L58–70](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L58-L70)
**同次入队的分组键没有业务紧迫度**　[Mooncake · L71–78](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L71-L78)

`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp`

```cpp
    for (auto slice : slice_list) {
        seg_to_slices[{slice->target_id, slice->opcode}].push_back(slice);
    }
    auto *executor = transfer_executor_;
    auto contexts = local_engine_contexts_;
    auto *pool = thread_pool_.get();
    for (auto &[key, slices] : seg_to_slices) {
        pool->enqueue([executor, contexts, moved_slices = std::move(slices)] {
```
- 工作线程集合与 FIFO 队列，任务从队尾加入　`mooncake-transfer-engine/include/transport/ascend_transport/ascend_direct_transport/utils.h` [Mooncake · L157–160](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/ascend_transport/ascend_direct_transport/utils.h#L157-L160)、[Mooncake · L165–179](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/ascend_transport/ascend_direct_transport/utils.h#L165-L179)
**拿队首后离开队列锁作用域，再调用回调**　[Mooncake · L231–234](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L231-L234)

`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp`

```cpp
                    task = std::move(tasks_.front());
                    tasks_.pop();
                }
                task();
```

同一次调用中的 A、B 若同段同向，此处可只有一个池任务。即使有多个池线程，也只能有一个线程取走这一个任务。回调内部还要按对端引擎名再分组并逐组执行。若分开提交，FIFO 只约束取队先后，线程调度和共享客户端锁仍可能改变实际调用或完成顺序。

- 同一回调内按对端引擎名归组　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` [Mooncake · L607–615](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L607-L615)
- 同步调用按组传入描述符列表　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` [Mooncake · L63–76](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L63-L76)
- 同一客户端实例的锁覆盖同步下调　`src/hixl/engine/hixl_client.cc` [hixl · L146–165](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_client.cc#L146-L165)

**拟改**　先在 S02–S03 决定谁进入 TE。若已证明瓶颈位于这里且队内有多项积压，再考虑后端分组时区分类别并调整取队顺序。已经交给同步执行器的整组数据，不能从线程池队列中撤回重排。

## S05　TENT 会把两笔任务合在一起吗

**源码事实**　传统请求缺少通用的逐请求优先级和截止期。原生 TENT 有对应字段。传统接口转到 TENT 时，当前转换没有补齐这些字段。只有实际送入原生请求的属性才可能参与后续判断。

- 传统 TransferRequest　`mooncake-transfer-engine/include/transport/transport.h` [Mooncake · L60–75](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/transport.h#L60-L75)
- TENT 意图、优先级与期限　`mooncake-transfer-engine/tent/include/tent/common/types.h` [Mooncake · L33–35](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L33-L35)、[Mooncake · L122–153](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L122-L153)
- 兼容转换与 Scatter 请求生成　`mooncake-transfer-engine/src/transfer_engine.cpp` [Mooncake · L645–657](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L645-L657)、[Mooncake · L1194–1203](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194-L1203)

TENT 默认开启请求合并。进入该分支后先排序，再按操作、目标、后端提示、注册内存边界和两端地址连续性等条件判断。此处没有逐笔比较业务意图、优先级和期限。合并后的调度对象称为 owner。两个原始任务号可以映射到同一个 owner，因而失去独立选择先后的机会。

- 合并选项、判定与先合并后选路　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L347](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L347)、[Mooncake · L1316–1359](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1316-L1359)、[Mooncake · L1563–1579](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1563-L1579)
**已合并的请求只扩长排序后前一项，并保存原始任务映射**　[Mooncake · L1365–1372](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1365-L1372)

`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp`

```cpp
    for (const auto& item : items) {
        if (merged_items.empty() || !can_merge(merged_items.back(), item)) {
            merged_items.push_back(item);
        } else {
            merged_items.back().req.length += item.req.length;
        }
        result.task_lookup[item.orig_idx] = merged_items.size() - 1;
    }
```

**拟改**　先禁用合并或按相同语义拆批，比较输入数、owner 数和后端提交数。反转低地址与高地址所带的业务标签，再做非连续地址对照。该风险分析不代表现场已经发生合并。

## S06　TENT 在哪里排序

**源码事实**　运行时队列和截止期排序默认都关闭。打开队列后，还需要满足 shouldQueueSubmit 的分支条件。普通用户提交如果含需中转的工作，可能绕过该队列。真正进入队列的 owner 会按条件在入队时排序，随后按可用额度选取。

- 队列开关、放行窗口和实际选择分支　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L352–370](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L352-L370)、[Mooncake · L2004–2034](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2004-L2034)
- 同期限按入队顺序，期限为 0 时视为无期限　`mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp` [Mooncake · L31–33](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L31-L33)、[Mooncake · L193–208](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L193-L208)
**这里比较的是 deadline_ns，仅填 HIGH 不会启动 EDF**　[Mooncake · L193–195](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L193-L195)

`mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp`

```cpp
        if (limits_.deadline_aware) {
            const uint64_t key = deadlineKey(owner.request.deadline_ns);
            auto pos = std::upper_bound(
```
- 从队首按数量与字节额度选取。首项超过本轮剩余额度时停止　`mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp` [Mooncake · L306–338](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L306-L338)
**从尚余的窗口额度中选取并依次派发 owner**　[Mooncake · L1942–1949](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1942-L1949)

`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp`

```cpp
    const size_t owner_budget =
        runtime_queue_config_.max_dispatch_owners - dispatch_inflight_owners_;
    const size_t byte_budget =
        runtime_queue_config_.max_dispatch_bytes - dispatch_inflight_bytes_;
    auto picked = runtime_queue_->pickForDispatch(owner_budget, byte_budget);
    for (const auto owner_id : picked) {
        CHECK_STATUS(dispatchQueuedOwner(owner_id));
    }
```

**拟改**　第一组验证把独立放行窗口限制为一个 owner，确保 A1 在途时 A2 与 B 都留在队列中。固定实际消费时间，给 B 更早的有效截止期。记录 A1 完成后取出的第一项，再交换标签作对照。这个限制便于验证顺序，不作为生产并发度建议。若两项到达后均已下发，之后再改顺序不会生效。

## S07　TENT 排完序后，Ascend 实际收到什么

**源码事实**　这里有两条入口。默认直接提交路径按 Transport 类别交出请求列表。满足 S06 的队列路径则逐个调用 dispatchQueuedOwner，正常下调时传入只含当前 owner 请求的列表。一次窗口可以选出多个 owner，逐个调用不表示要等上一笔硬件传输完成。

- 默认路径传入按后端归集的请求列表　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L1701–1723](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1701-L1723)
**运行时队列路径每次交给后端一笔 owner 请求**　[Mooncake · L1922–1925](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1922-L1925)

`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp`

```cpp
    task.sub_task_id = sub_batch->size();
    startTransportAttempt(task, task.type, std::chrono::steady_clock::now());
    auto status = transport->submitTransferTasks(sub_batch, {task.request});
    if (!status.ok()) {
```
- TENT 昇腾后端在本次调用内按段和操作分组，再通过 HIXL 异步下调　`mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp` [Mooncake · L261–278](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L261-L278)、[Mooncake · L344–358](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L344-L358)

**拟改**　对照 A1、A2、B 的入队和实际发出顺序，先验证先后是否真的改变，再量出队到设备完成之间的耗时。核实传输类型、队列开关和调用入口，不能把传统 TE 的线程池机制套给 TENT。

## S08　QP、TC、SL 在这里扮演什么角色

QP 是队列对，TC 是流量类别，SL 是服务等级。当前任务能否提前放行与底层按哪类网络资源服务要分开确认。

| 层次 | 应观察的事实 |
|---|---|
| 软件待发队列 | A2 与 B 是否同时有资格，工作线程下一次实际取了谁 |
| 通道与队列对 | 两笔任务各用哪个通信实例，是否能选择不同类别的已配置通道 |
| 物理网络 | 实际端口、队列映射、各类字节和服务进度是否随标记反转 |

- 传统 Direct 在初始化选项中传递 TC 和 SL　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` [Mooncake · L193–212](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L193-L212)
**通道创建时对 tc、sl 和 qos 分别赋值**　[hixl · L1201–1208](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L1201-L1208)

`src/hixl/cs/hixl_cs_client.cc`

```cpp
  ChannelDesc channel_desc{};
  channel_desc.remote_endpoint = remote_endpoint_;
  channel_desc.tc = tc_;
  channel_desc.sl = sl_;
  channel_desc.channel_type = ChannelType::kClient;
  channel_desc.channel_index = channel_index;
  channel_desc.qos = global_config_.Qos().value_or(kQosDefault);
  ret = local_endpoint_->CreateChannel(channel_desc, channel_handle, timeout_ms);
```
- RoCE 通道属性　`src/hixl/cs/endpoint.cc` [hixl · L55–64](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/endpoint.cc#L55-L64)
- 非 V2 设备 RoCE 分支传递 TC 和 SL　`src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc` [hcomm · L274–283](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L274-L283)、[hcomm · L303](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L303)
- 创建 QP 后设置 QoS 属性　`src/legacy/ascend910/platform/resource/transport/host/transport_ibverbs.cc` [hcomm · L666–680](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/host/transport_ibverbs.cc#L666-L680)
- 底层传入 TC 与 SL　`src/legacy/ascend910/platform/common/adapter/adapter_hccp.cc` [hcomm · L2441–2455](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/common/adapter/adapter_hccp.cc#L2441-L2455)
- 此实现按最大工作项长度及配置选单或多 QP　`src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` [hcomm · L1392–1404](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1392-L1404)
- 另一个后端的例子，TENT 原生 RDMA 有可选的提交前仲裁　`mooncake-transfer-engine/tent/src/transport/rdma/workers.cpp` [Mooncake · L471–513](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/rdma/workers.cpp#L471-L513)

**结论边界**　改变 TC、SL 或 QP 数量本身，不能证明网卡根据每笔业务意图优先服务。做同类标记、分类标记和反转标记三组试验，固定其他资源并核对同一时窗的实际队列和端口。没有这些证据时，只报告软件放行顺序和关键层等待。