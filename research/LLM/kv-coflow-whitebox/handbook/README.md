# KV Cache 推理传输学习手册

[下载离线手册 ZIP](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/handbook/KV-handbook.zip) · [单页 HTML](index.html) · [配套代码地图](../cann-topics/) · [源码包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip)

本卷从 Worker 和线程讲到 S5 的范围写入、会话锁和并发。网页可搜索、展开源码、调整片段计数和对照锁的执行顺序。解压后直接打开 index.html 即可离线使用。下面是可直接翻阅的正文。

固定源码为 vLLM 和 vLLM-Ascend v0.30.0、Mooncake v0.3.13-rc1、HIXL v9.1.0。四卡部署、数据大小及并发交错均为示例。配套地图编号用于找原图中的片段，标有“补充”的位置另外标出具体行号。

## 目录

1. [一台服务器有四张卡，就有四个 Worker 吗？](#sec-worker)
2. [模型、KV、Store 和 TE 各占一个线程吗？](#sec-thread)
3. [一层 KV 到底写到什么地方？](#sec-range)
4. [一次提交里究竟有几个请求？](#sec-scatter)
5. [只检查可写性，为什么还要加锁？](#sec-lock)
6. [提交成功、传完、能用，是同一个时刻吗？](#sec-wait)
7. [怎样判断两条流真的在竞争？](#sec-coflow)

<a name="sec-worker"></a>

## 一台服务器有四张卡，就有四个 Worker 吗？

> 看执行模式和并行配置。这里假设单机、四张可见 NPU、一个模型实例，张量并行度为 4，其余并行度为 1，使用 vLLM 多进程执行器。此例有四个模型 Worker 进程，各自绑定一张卡。

### 先分清四个名词

|名词|怎么看|本例|
|---|---|---|
|进程|运行中的程序实例，有自己的进程号 PID 和地址空间|VllmWorker-0|
|线程|进程内执行代码的一条路径，有自己的线程标识，能与同进程的其他线程共享对象|KV 发送线程|
|对象|代码创建的一份数据和操作它的方法|NPUWorker、KVPoolWorker|
|设备|执行计算或通信的硬件资源|NPU 0|



### 进程还能创建进程吗？

可以。创建者叫父进程，新创建的叫子进程。两个进程有各自的 PID，通常通过消息队列、共享内存等交换数据。把它们画成上下级是为了表示创建关系。

执行器按本机 rank 分别启动四个进程。每个进程各自装配 Worker 对象。

  - VllmWorker-0 → NPU 0
  - VllmWorker-1 → NPU 1
  - VllmWorker-2 → NPU 2
  - VllmWorker-3 → NPU 3

图中只画模型执行相关进程。服务器还可以运行接口服务和其他进程。rank 是进程在并行组里的编号，local_rank 是本机编号，均不同于 PID。卡的可见顺序还会受设备映射影响。

**补充 · 创建 Worker**　执行器按本地编号创建进程，跟到入口和启动动作。　multiproc_executor.py [L189](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L189) · [L195](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L195) · [L737-L741](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L737-L741) · [L748](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L748)

**补充 · 选择设备**　本地编号先转换为可见设备编号，随后设置 NPU。　worker.py [L437-L440](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/worker.py#L437-L440)

> 有一个容易忽略的限制。这个版本把 Worker 子进程设为 daemon=True。按 Python multiprocessing 的规则，这种子进程不能再用该机制创建子进程，但可以启动线程。

[进程与线程的定义](https://learn.microsoft.com/en-us/windows/win32/procthread/about-processes-and-threads) · [Python 子进程限制](https://docs.python.org/3/library/multiprocessing.html#multiprocessing.Process.daemon)

### 一张卡会为每条请求再启动一个 Worker 吗？

这个例子按并行角色创建 Worker。进入工作循环后，它会持续收取执行指令。多个请求可以组成一批，同一批的计算也可以分给多个并行角色。请求数量、Worker 数量和卡数应分别记录。

**补充 · 进程的工作循环**　工作循环从队列取出指令，找到方法并执行。　multiproc_executor.py [L911](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L911) · [L935](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L935) · [L1033](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L1033) · [L1043-L1047](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/executor/multiproc_executor.py#L1043-L1047)

**自测　如果只看到类名带 Worker，能否断定它有独立 PID？**

不能。先找创建进程的语句，再找入口。普通构造函数只能证明创建了对象。

<a name="sec-thread"></a>

## 模型、KV、Store 和 TE 各占一个线程吗？

> 四个名称描述工作分工。一次普通函数调用可以沿同一线程跨过多个组件。一个组件也可以管理多个线程。找执行边界时，优先看启动、入队和取队。

### 先看谁创建了谁

|名称|这里是什么|主要工作|
|---|---|---|
|Worker 进程|操作系统进程|承载本地并行角色的执行环境|
|NPUWorker|Python 对象|初始化设备并调用 ModelRunner|
|KVPoolWorker|连接器在执行侧创建的对象|组织每层任务、事件和收发线程|
|Mooncake Store 客户端|可被调用的本地客户端组件|检查写会话，组织副本与提交|
|Transfer Engine，简称 TE|传输引擎组件|选择后端、分派工作和报告状态|



**补充 · 昇腾 Worker 调用 Runner**　装配 Runner 后，Worker 调用它执行模型。选择 V1 或 V2 不代表新增进程。　worker.py [L510-L516](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/worker.py#L510-L516) · [L808](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/worker.py#L808)

**P50 · 调度和执行两种角色**　调度侧和执行侧创建不同对象。这里创建 KVPoolWorker。　ascend_store_connector.py [L144-L148](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L144-L148)

**A06 · 创建线程的 if 与 elif**　逐层保存条件满足时，构造发送线程并启动。　pool_worker.py [L779-L782](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L779-L782) · [L804](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L804)

**P72 · 分层接收线程**　逐层分支选择接收线程的具体类，随后启动所选线程。　pool_worker.py [L825-L826](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L825-L826) · [L854](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L854) · [L871](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L871)

KV 传输确实可以由多个线程协作。以逐层块键路径为例，能保存时有发送线程，接收线程另建。启动接收线程也不代表当前这一批一定发生了读取。只算这两个线程，会漏掉模型执行、传输后端以及其他辅助工作。

### 再看一次数据交接

模型执行线程记录事件并入队 → 发送线程取队，进入 Store 与 TE → 后端向线程池投递工作。发送线程等待该批操作，池线程执行分组任务并报告状态。

这张图只画一次远端写的主要交接点。读侧接收线程另有任务队列，未画入写入流程。这里假设普通 RealClient、传统 TE、Ascend Direct 默认分发器。Master 和远端存储服务不会因此变成这个 Worker 的内部线程。

**A08 · 记录事件和任务入队**　执行侧记录本层事件，并把本层任务交出去。　pool_worker.py [L3203-L3208](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3203-L3208)

**补充 · 线程与队列**　看继承、入队、取队和处理。这里才发生从调用者到传输线程的交接。　kv_transfer.py [L520](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L520) · [L580](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L580) · [L817](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L817) · [L823](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L823)

**B02 · 先等事件再分批写入**　发送线程先等设备事件，再调用 Store。释放 Python 全局解释器锁也不会自动切换到新线程。　kv_transfer.py [L1793](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1793) · [L1810](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1810)

**B04 · Python 与 C++ 绑定**　绑定层释放 GIL 后直接调用 C++ 接口。调用者仍要等它返回。　store_py.cpp [L3102-L3103](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3102-L3103)

**补充 · 分发器入池**　默认分发器有自己的池，提交的是分组后的任务。　slice_dispatcher.cpp [L62](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L62) · [L72](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L72) · [L78](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L78) · [L98](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L98)

**M24 · 工作线程出队后执行**　池线程在锁内取任务，退出锁的作用域后执行。task() 在右花括号后，这是读锁范围的一个线索。　utils.cpp [L219](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L219) · [L225](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L225) · [L231-L234](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L231-L234)

> 读图顺序建议　先查源码索引 P50、A06、P72，再跟 S3 的保存入口和 S5 第 8 步。S6 第 3 步解释后端如何继续分组。

**自测　发送线程在等本批完成，整个 Worker 是否都停住了？**

不能这样推断。另一个线程仍可能工作。模型能否继续还要检查事件、锁和这一步是否依赖传输结果。

<a name="sec-range"></a>

## 一层 KV 到底写到什么地方？

> 在这里讨论的逐层块键路径，一行 key 可以携带多个片段，一次调用也可以包含多个 key。只写当前层需要更新的那一部分。

### 从对象到片段

假设存储对象 A 放同一组的四层数据，每层占 100 KiB，层号从 0 开始。现在写第 1 层，假设 K 和 V 分开存放，各 50 KiB。以下偏移均以对象起点为零。

|层号|对象内区间，单位 KiB|本次操作|
|---|---|---|
|0|[0, 100)|不写|
|1|[100, 200)|K 写 [100, 150)，V 写 [150, 200)|
|2|[200, 300)|不写|
|3|[300, 400)|不写|



区间左闭右开，即起点算在内、终点不算。这里的大小和 K、V 布局都是教学假设。实际片段数看本层缓存布局、键去重和分批设置。

**补充 · 从块准备键**　按块准备键，随后按对象大小发起会话。　pool_worker.py [L2612-L2614](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2612-L2614) · [L2631](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2631)

**B01 · 开始会话**　S4 的开始阶段。申请可写的存储对象。　pool_worker.py [L2524](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2524)

**M03 · 申请副本与安装会话**　Store 客户端把返回的副本描述和对象大小存入写会话。　real_client.cpp [L5680](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5680) · [L5692](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5692) · [L5700-L5702](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5700-L5702)

**P75 · 块地址、大小与目标偏移**　当前层之前的数据长度决定层起点，再叠加层内偏移。每个块有自己的一行。　kv_transfer.py [L476-L480](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L476-L480) · [L486-L489](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L486-L489)

### 从调用参数读地址

|参数|含义|示例中 Key A 对应的值|
|---|---|---|
|keys|写哪个对象|A|
|buffers|本地数据在哪里|K 的本地地址、V 的本地地址|
|sizes|每段写多长|50 KiB、50 KiB|
|offsets|目标对象里的相对位置|100 KiB、150 KiB|



真实接口的长度和偏移以字节计。副本的目标段和基址来自会话。TE 把目标基址与片段偏移相加，同时保留目标段标识。给定同一片段，两份副本可有不同目标。

**M10 · 构造散布传输范围**　一条范围描述引用实际源缓冲区，同时描述远端存储位置。　client_service.cpp [L198-L206](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L198-L206)

**M12 · 长度、段句柄和远端偏移**　展开成 TE 请求时要带上源地址、目标段、目标位置与长度。　transfer_engine.cpp [L1194-L1200](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194-L1200)

### 什么情况会改变调用次数？

按块数限制会把多行分成几批。字节限制会将一段拆成多段，仍保留在同一行。比如一段 100 KiB、分段上限 40 KiB，结果是 40、40、20 KiB。同一 key 可以仍只占一行。

**P74 · 分段字节数与每批键数**　先拆片段，再按 key 行数切批。分段上限与整批大小是两个概念。　kv_transfer.py [L780-L789](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780-L789) · [L797](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L797)

**自测　如果一个对象大小 400 KiB，从偏移 350 KiB 写 60 KiB 会怎样？**

终点为 410 KiB，超出对象边界。该条目不能通过 RealClient 范围校验。下一章只数校验成功的非空条目。

<a name="sec-scatter"></a>

## 一次提交里究竟有几个请求？

> 先说清楚自己数的是哪一层。一次成功的范围写入可以只返回一个批操作句柄，同时在内部产生多个传输请求。

### 一批三块的例子

假设同一层的 A、B、C 三个 key 同批写入，每个 key 含两个非空片段，只有一份内存副本。三个 key 全都走同一传统 TE 的 Ascend Direct 实例、同一远端段和相同写操作，采用默认分发器。

下表计算的是传统 TE 的一个有效批次。换成支持合组的标准 RDMA 实例时，连续、同组且同一后端的请求可合并。

|从上往下数|数量|为什么|
|---|---|---|
|batch_copy_put 调用|1|一次交出三行|
|ScatterTransferRange|6|三行，每行两个片段，每段写往一份内存副本|
|SubmitScatter|1|构造列表的循环结束后才提交|
|TransferRequest|6|这条构造路径每个 Range 只有一个片段|
|TransferTask|6|此版本传统 Ascend Direct 没有启用 TE 合组|
|submitTransferTask 调用|1|同一后端实例的任务装在一个列表里|
|后端 Slice|6|此入口逐个任务创建切片|
|默认分发器入池任务|1|目标段和读写方向均相同|



这些数字不能推出底层发了几个包、用了几条网卡队列或同时有多少次传输。线程池拿到一组切片之后还会按目标引擎再分组。

### 第一遍只找两个循环外的动作

**M11 · 每个有效内存副本的分片**　按每个有效内存副本和片段调用 Add。各 key 片段数与副本数不同，应逐行相乘后求和。　client_service.cpp [L4419-L4426](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4419-L4426)

**M10 · 构造散布传输范围**　本构造器给三个数组的长度都设为 1。通用接口可以容纳多片段。　client_service.cpp [L196](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L196) · [L203-L206](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L203-L206)

**B06 · 非空范围写入先提交再等待，检查逐项结果**　全部条目准备好，非空时提交一次。提交成功后等待本批，空列表直接返回。　client_service.cpp [L4438-L4442](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4438-L4442) · [L4452](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4452)

**M12 · 长度、段句柄和远端偏移**　遍历片段并追加请求。长度为零的片段会跳过。这里写入的 task_group_id 是常量 1。　transfer_engine.cpp [L1152](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1152) · [L1172](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1172) · [L1194](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194) · [L1201](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1201)

**M13 · 传统引擎与 TENT 分路**　TENT 与传统实现从这里分开。表中的后端计数只适用于传统实现。　transfer_engine.cpp [L1214-L1222](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1214-L1222)

### 同一批为什么会得到不同任务数？

**M16 · 按传输实现分组并派发**　相邻、同组、同一后端实例且支持合组时，多条请求才可能共用一个 Task。最后按后端实例分别调用提交接口。　multi_transport.cpp [L157-L162](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L157-L162) · [L173-L177](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L173-L177) · [L184](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L184)

**补充 · Transport 基类**　基类的合组能力默认关闭。　transport.h [L430](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/transport.h#L430)

**补充 · Ascend Direct 声明**　传统 AscendDirectTransport 继承该基类，核对本文件没有覆盖此方法。　ascend_direct_transport.h [L34](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.h#L34)

**补充 · 标准 RDMA 声明**　标准 RDMA 明确支持合组。同一组连续的六条请求满足条件时可以构成一个 Task。　rdma_transport.h [L95](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/rdma_transport/rdma_transport.h#L95)

**M19 · Ascend Direct 生成切片并排队**　传统 Direct 入口按任务构造 Slice，再把列表交给分发器。　ascend_direct_transport.cpp [L304](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L304) · [L310-L312](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L310-L312) · [L318](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L318)

**C13 · 分发器的额外条件**　若 agent_mode 与 roce_mode 同时满足，分发器会改变。此时不能套用默认线程池的计数。　ascend_direct_transport.cpp [L156-L160](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L156-L160)

**M21 · 按目标和操作分组**　默认分发器按目标段和操作分组，每组入池。　slice_dispatcher.cpp [L72-L78](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L72-L78)

**M25 · 同一列表再按目标引擎分组**　执行时又按目标 ADXL 引擎分组。同一列表内的分组依次调用处理函数。　transfer_executor_base.cpp [L607-L614](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L607-L614)

> 地图路线　S5 第 3 到 8 步，再转到 S6 第 1 到 4 步。S6R 是另一条标准 RDMA 路径。若跟踪 ADXL 内部通信，接着看 S6C。

**自测　副本数从 1 改成 2，其他条件不变，Scatter 提交会变成两次吗？**

这个例子仍在一次 SubmitScatter 中提交。范围和有效请求增至 12 条。若两个副本落在两个目标段，默认分发器会分到两个组。

<a name="sec-lock"></a>

## 只检查可写性，为什么还要加锁？

> 写线程要同时完成“检查可写”和“登记在途”。锁在这两件事之间阻止其他线程封闭会话。完成登记后，即便锁已释放，收尾方仍能看到还有写操作没有退出。

### 先看共享的三项状态

|字段|作用|
|---|---|
|writable|这份写会话是否还接纳新写入|
|object_size|这次片段的偏移和长度能否放进对象|
|inflight_transfers|这个 key 已登记且尚未退出的范围写操作计数|



以下是同一 RealClient 上两个调用者的假设交错。它解释这把锁防什么。不能据此认定现场已有两个线程在争锁。这里先假设一批只有一个 key 且它只出现一次。

对照情景 A 为写入先登记，B 为收尾先封写。无论谁先取得会话锁，都应避免收尾后又接受新的写入。

### 如果把检查和登记拆开

写方看到可以写，随后被暂停。收尾方封闭会话，发现计数仍是 0，便可能提前提交。写方随后才尝试登记，先前依据的状态已经失效，甚至可能连会话都已被移除。这类结果取决于执行顺序，叫作竞态条件。

### 实际代码怎样避免这个问题？

|顺序|写方 A|收尾方 B|
|---|---|---|
|1|加锁，查可写状态和边界，把计数加到 1|若同时来，等待同一把锁|
|2|释放锁，开始传输|加锁，先把 writable 设为 false|
|3|传输仍在进行|发现计数为 1，等待条件时释放锁|
|4|退出守卫重新取得锁，计数减到 0，通知后释放锁|被唤醒后重新取得锁，再检查计数|
|5|这次调用结束|确认归零后才能继续收尾|



如果 B 先取得锁并封闭会话，A 随后检查 writable 就不会通过。锁本身不会判断 key 合不合法。判断由代码执行，互斥锁只管同一时刻谁能进入受保护区域。

**M08 · 校验会话并计数**　查会话、核对范围和增加计数属于同一个临界区。锁属于 RealClient 实例，计数按 key 保存。　real_client.cpp [L5740](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5740) · [L5749-L5750](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5749-L5750) · [L5759](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5759) · [L5771](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5771) · [L5778](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5778)

**M09 · 退出清理和通知**　先定义退出守卫，再执行传输。守卫中的减一和通知在离开作用域时才运行，源码行号靠前不表示先执行。　real_client.cpp [L5792](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5792) · [L5799-L5806](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5799-L5806)

**M35 · 提交前封写及等待**　提交先封写，再检查在途数。条件变量等待期间释放锁，醒后重新持锁检查。否则写方就拿不到锁去减一。　real_client.cpp [L5837](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5837) · [L5852](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5852) · [L5868-L5876](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5868-L5876)

**M42 · 撤销也检查在途计数**　撤销也先禁止新写入，再等已登记的操作退出。　real_client.cpp [L5969](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5969) · [L5977-L5986](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5977-L5986)

> 地图路线　S5 第 2 步看登记，S4 第 12 步看提交，S9 第 3 步看撤销。也可直接看「锁与等待」第 13、14 项。

**自测　两个线程写到同一个 key 的重叠字节范围，这把锁能保证两个写操作完全互斥吗？**

不能据此保证。它保护会话状态和登记过程，实际传输在锁外进行。还要核对上游是否允许重叠写、是否有其他同步机制。

<a name="sec-wait"></a>

## 提交成功、传完、能用，是同一个时刻吗？

> 先问是谁在等，以及它拿到什么结果才会继续。发送线程在等，传输池里的线程仍可能在做事。

### 沿一次写操作追到读端

|观察位置|这一步能说明什么|还要核对什么|
|---|---|---|
|S4 · B02|当前层数据已满足相应事件条件|此前等了多久，是否已有待发任务|
|S5 · B06|SubmitScatter 成功时拿到批操作句柄|所有条目是否已经传完|
|S6 · M32 或 M31|同步返回或异步查询后写回切片结果|同一批中其他切片是否成功|
|S5 · M33、B11|TE 汇总状态，处理完成、失败和等待|Store 还要核对每项结果|
|S4 · B12|组末层满足条件后提交，检查各键结果|读端是否已恢复数据|
|S7 · B15|此处读侧按层等待加载事件|消费者何时实际恢复计算|



**M32 · 同步返回后设置完成**　同步路径的成功回写。　sync_transfer_executor.cpp [L93](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L93)

**M31 · 查询完成和归还名额**　异步路径的成功回写与名额归还。两条路径按配置选择。　async_transfer_executor.cpp [L304](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/async_transfer_executor.cpp#L304) · [L329-L331](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/async_transfer_executor.cpp#L329-L331)

**M33 · 任务层统计切片**　统计成功与失败的切片。任务结束也可能意味着失败。　multi_transport.cpp [L309-L313](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L309-L313) · [L320](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L320)

**B11 · TE 任务状态与终止条件**　外层查询任务状态并检查本批是否已收齐。这里无法推出谁轮询网卡完成队列。　transfer_engine.cpp [L1276](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1276) · [L1331-L1332](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1331-L1332)

**B06 · 非空范围写入先提交再等待，检查逐项结果**　同一普通写调用等待结束后，还要逐项检查错误。　client_service.cpp [L4452-L4454](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4452-L4454) · [L4460](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4460)

**B12 · 分组最后一层、失败撤销和提交**　到对应的末层才处理提交。提交结果非零的键要单独处理。　kv_transfer.py [L1819](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1819) · [L1825](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1825) · [L1831-L1834](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1831-L1834)

**B15 · 按层加载的等待**　把读侧事件与上游的写入提交分开记录。　pool_worker.py [L3151](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3151)

### 看到锁时，先找它在哪里释放

线程池的队列锁覆盖取任务，执行 task() 时已离开锁的作用域。与它不同，HIXL 的一个同步通道实现持有提交锁时还会等待流。两把锁对并发的影响可能完全不同。

**M24 · 工作线程出队后执行**　观察括号，先出队，再出锁，然后执行。　utils.cpp [L225](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L225) · [L231-L234](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L231-L234)

**N12 · 通道同步等待锁范围**　CommEngine 直接同步路径下，锁覆盖发起操作和流同步。只有共享同一锁对象的调用才会在这里相互阻塞。　comm_channel.cc [L509](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/llm_datadist/adxl/comm_channel.cc#L509) · [L515-L516](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/llm_datadist/adxl/comm_channel.cc#L515-L516) · [L523](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/llm_datadist/adxl/comm_channel.cc#L523)

**自测　发送线程等了 1 毫秒，等于网络传输了 1 毫秒吗？**

无法直接换算。里面还可能包含后端排队、等待设备、状态查询和错误处理。要分开量各处时间，并核实重叠区间。

<a name="sec-coflow"></a>

## 怎样判断两条流真的在竞争？

> 同一批有多个请求，只说明有多份工作。研究调度前，要确认它们能否同时推进、是否共享瓶颈，以及哪些片段必须一起到齐。

### 先确定一组数据由谁消费

假设一层计算等 A、B 两份数据。A 在第 3 毫秒可用，B 在第 7 毫秒可用，这一组最早在第 7 毫秒满足数据依赖。若计算到第 6 毫秒才需要它们，单看这一依赖产生的停顿只有 1 毫秒。把 A 提前到第 2 毫秒不会改变这次停顿。

组的划分来自下游依赖。M12 的固定组号、线程池任务数或一个请求编号都不足以单独恢复这组关系。记录读端成功可用时刻，别把失败退出算作数据到齐。

### 只改一个变量做对照

|对照|重点记录|要排查的原因|
|---|---|---|
|同一发送线程分两批|第二次进入时间与第一次退出时间|上一批等待是否挡住下一批|
|同样字节数合成一批多片|任务分组、同时在途峰值|是否有机会重叠|
|两个 Worker 共享端口|并发区间、端口吞吐、队列压力|是否存在共享资源竞争|
|同样负载分到独立端口|组到齐、读侧停顿、尾部等待|共享端口是否为主要限制|



这些是实验设计，尚无硬件实测结论。保持总有效字节数、计算负载、副本策略和通信方向可比。记录进程、线程、key、层号、实际目标段、通道和端口。跨机时先明确时间基准。同名对象、相同指针数值都不足以证明两个进程共享同一把锁。

### 下次看源码，只问五件事

|问题|以 S5 第 2 步为例|
|---|---|
|谁在执行？|发送线程进入客户端函数|
|它正在改什么？|本客户端共享的写会话和在途计数|
|为什么要做？|让收尾方知道哪些写操作尚未退出|
|拿掉会怎样？|收尾方可能在登记前看到零并提前提交|
|会限制哪种并发？|同一会话表的临界区互斥，网络传输在这把锁之外|



> 下一次复习　从 M16 数 Task，到 M21 数入池分组，再到 M25 核对同一列表的执行顺序。若继续追 ADXL，进入扩展地图 S6C 的第 6 个专题，对照每一处观察点。

**自测　先看吞吐还是先改调度？**

先测数据是否就绪、有没有并发在途以及端口是否持续受限。确认竞争后再比较调度策略，并同时检查读侧停顿、吞吐和最慢请求。
