# 两个请求，是怎么排队的？

[下载交互图解](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/queue-notes/queue-notes.zip) · [V3 实验方案](../semantic-flow-v3/)

解压后打开 `index.html`，选择五种场景逐步观察入队、取队与完成。

**先数入队任务，再看有几个线程。** 假设 A 是预取，B 是当前计算需要的数据，两笔都是 READ，发往同一目标段、同一个对端引擎。以下以传统 TE、同一 Ascend Direct 后端实例、默认分发器、远端同步成功且无重试为例。

## 01　A、B 什么时候会分开？

| A、B 到达后端的方式 | 线程池数 | 池任务数 | 调度器能看到什么 |
|---|---:|---:|---|
| 在同一次分发器调用里 | 1 | 1 | 只有一个包含 A、B 的任务，池里无法单独挑 B |
| 分两次入队，取队前两笔都在等 | 1 | 2 | 队首 A、队尾 B。默认先取 A |
| 分两次入队，两个线程空闲 | 1 | 2 | 两个线程可以分别取走任务。实际执行仍受后端锁影响 |
| 同一个同步调用者，等 A 返回才交 B | 1 | 先后共 2 | 最多只能在这两笔中看到一笔，没有同时选择的机会 |

同一台远端机器也可能提供多个段。读和写、不同目标段在同一次分发中可能分开。直传与 Store 若各用自己的 TE 和后端实例，需要分开查各自的队列。

## 02　谁给谁分配工作？

线程池包含一条共享任务队列和一组工作线程。工作线程空闲时会等队列有工作，再竞争同一把队列锁。取得锁的线程取出队首，释放锁，然后运行回调。线程编号不决定任务顺序。

```text
                 同一个池
       ┌─────────────────────────┐
先入队 │  队首 [ A ] [ B ] 队尾  │
       │         ↓ 取一个         │
       │    线程 1      线程 2    │
       └─────────────────────────┘
```

**先入先出约束取队顺序。** 即使 A 先被取出，拿到 A 的线程也可能被暂停。拿到 B 的线程可能先到通信接口。即使使用同一客户端锁，也只保证受保护的调用互斥，不能推断谁先拿到锁。网卡发包与完成顺序要另外观测。

## 03　把一层 KV 分成小片，就能让 B 插队吗？

假设后台 A 有 16 MiB，紧急 B 有 4 MiB。A 已被整体提交时，软件队列不能把它叫回来。如果 A 的四份 4 MiB 数据仍在同一批回调里，池里也看不到四次独立选择。

只有把 A1 至 A4 做成可独立放行的单元，并暂时只提交 A1，A2 至 A4 留在上层，才有机会在 A1 返回后选 B。这里的 4 MiB 是教学示例。Store 路径中，字节阈值能拆行内片段，按键行数切批才直接改变本段代码的批调用边界。单个键能否继续拆成多次调用，仍须保证偏移、依赖与缓冲有效。

## 04　优先级从哪来，在哪里排？

- **语义来源**。Connector 或测试驱动指出谁在等数据，Worker 在合批前保留每个请求与片段的对应关系。两个用户请求可能组成一个批，一个用户请求也可能拆成多批。
- **传统 TE**。默认线程池按入队顺序取任务。建议先在调用前准备可独立选择的工作，让急需的 B 在尚未发出的 A2 前获得机会。这是拟议策略。
- **原生 TENT**。满足入队条件并打开运行时队列后，可在 Transport 之前选择实际调度对象 owner。开启截止期排序时按期限先后排列。填写 HIGH 并不自动开启截止期排序。合并后的两项可能只剩一个 owner。
- **QP 与网口**。QP 指队列对。图示的 HCOMM 设备实现按最大项长度和配置等选择队列数量。是否按业务选择网络资源，要另外核对通道、队列和端口。没有必要等到 QP 层才决定先交哪笔。

## 05　回到项目组时序图，先查哪几步？

| 位置 | 只问一个问题 |
|---|---|
| 进入 TE 之前 | A、B 有无已经合成同一个调用？ |
| 04 投递 | 这次产生了几个池任务？ |
| 06 取队 | 第一笔取走时，第二笔已经入队了吗？ |
| 07 再分组 | 是同一回调依次处理两个组，还是两次独立回调？ |
| 08 同步执行 | 谁在等返回，是否争用同一实例锁？ |
| 14 与 19 | 一批用了几个 QP，何时完成？两者均不能替代入队记录 |

## 06　怎样判断现场有没有可排的工作？

记录 A、B 各自的就绪、入队、取队、进入同步调用和返回时间。若两笔在同一池，且都已经入队而尚未被取走，池队列才有同时挑选这两笔的机会。若 B 就绪时 A 已经取走，则只能比较 B 和其他未取走的工作。

**排队、并行、网口竞争要分开判断。** 一个线程也能选择先后。两个线程也可能等同一把锁。要确认网络竞争，需要两笔在同一时间段都有传输进度，且共享受限资源。

## 07　查源码时只看这些位置

Mooncake v0.3.13、vLLM-Ascend v0.30.0、HIXL 与 HCOMM v9.1.0 参考源码。链接指向固定提交。只看线程池时，先读下方四行。

```cpp
                    task = std::move(tasks_.front());
                    tasks_.pop();
                }
                task();
```

utils.cpp L231–234。第一行从队首取任务，第二行移除队首，右花括号结束队列锁作用域。最后一行执行刚取出来的任务。

- 同一会话汇集多个请求的地址，再发起同步写。 `mooncake_layerwise_connector.py` [L518-538](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L518-L538)、[L554-559](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L554-L559)

- 行内切片、按行切批与实际读写调用。 `kv_transfer.py` [L780-799](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780-L799)、[L1798-1811](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1798-L1811)、[L2095-2109](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2095-L2109)

- 选择分发器与一次切片列表提交。 `ascend_direct_transport.cpp` [L156-162](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L156-L162)、[L294-320](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L294-L320)

- 池在分发器构造时创建，每次入队单独归组。 `slice_dispatcher.cpp` [L58-79](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L58-L79)、[L98-99](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L98-L99)

- 共享队列、线程集合和队尾入队。 `utils.h` [L157-159](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/ascend_transport/ascend_direct_transport/utils.h#L157-L159)、[L165-179](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/ascend_transport/ascend_direct_transport/utils.h#L165-L179)

- 取队首、出队、锁外执行。 `utils.cpp` [L217-238](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L217-L238)

- 回调内按对端再分组，本地与远端分支。 `transfer_executor_base.cpp` [L607-615](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L607-L615)、[L669-683](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L669-L683)

- 同组组成描述符列表，同步交给 ADXL。 `sync_transfer_executor.cpp` [L63-76](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L63-L76)

- 同一客户端的互斥锁。 `hixl_client.cc` [L146-165](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/engine/hixl_client.cc#L146-L165)

- 原生 TENT 的合并、可选队列、窗口与逐个 owner 提交。 `transfer_engine_impl.cpp` [L347-371](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L347-L371)、[L1563-1574](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1563-L1574)、[L1924](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1924-L1924)、[L1942-1949](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1942-L1949)、[L2004-2033](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2004-L2033)

- 按期限或 FIFO 排队，再按预算放行。 `admission_queue.cpp` [L188-208](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L188-L208)、[L306-338](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L306-L338)

- 特定设备分支的 QP 数量选择。 `transport_device_ibverbs.cc` [L1392-1404](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc#L1392-L1404)
