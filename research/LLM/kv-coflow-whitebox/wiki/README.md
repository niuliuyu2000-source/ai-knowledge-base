# KV 传输白盒调研 · P/D 直传与 Store 读写

[下载单页导入包](KV-Wiki.zip)　·　[编辑总图](KV-sequence.drawio)　·　[时序总图 PNG](KV-sequence.png)

**核心发现**　P/D 直传与 Store 范围读写有不同的提交入口和完成条件。两者可以在传统 TE 的后端分派处复用相同代码。调用同一段代码不保证共用同一个 TE 实例、线程池、锁、连接或网口。

**分析范围**　按公开源码构造四类业务传输。P 表示 Prefill，D 表示 Decode，Store 表示可由多个节点贡献的存储池。以一份内存副本位于 D 所在主机为例，数据方向按有效载荷标注。具体部署、内存路径、设备端点和实现分支须由运行证据确认。四类操作不代表四条同时活跃的网卡流。

**页内速查**　看方向读图 01，看一批数据如何拆分读图 02，看线程如何等待读图 03。配置核对见第 5 节，24 个方法的逐段讲解见第 6 节。按图号检索可直接定位到第 7 节的源文件，例如搜索 `F-03` 可找到默认线程池的入队位置。

## 1　从数据方向选择读图入口

### 图 01　谁发出请求，谁收到 KV？

![图 01](KV-01-paths.png)

以 P 读取已有缓存为例，**请求由 P 发出，数据从 Store 回到 P**。直传也有这种情况，D 主动向 P 发起 READ，收到数据的是 D。判断方向时先找出本地缓冲区，再看操作是 READ 还是 WRITE。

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

下面按业务路径分别阅读。下方的箭头表示控制交接或数据依赖，括号内是图号。每个图号在第 7 节都有完整的源码路径和行号。

~~~text
请求到达 → 调度与执行侧准备（N、A、B）
  │
  ├─ F1 直传   P 的设备缓冲 → D 的设备缓冲
  │    ├─ 批量（P）或逐层（Q）→ 直传批接口（T）
  │    └─ 提交给 TE → 后端执行 → 轮询整批状态 → 返回连接器
  │
  ├─ F2 入池   P 申请位置（C）→ 逐层排队（D）→ 范围写（E）
  │    └─ 等本批完成 → 组末提交 → Master 标记完成（J）
  │
  ├─ F3 取数   P 查询可读副本（K）→ 范围读 → 本层可用（L）
  │    └─ 请求由 P 发出，KV 数据从 Store 回到 P
  │
  └─ F4 回写   D 产生增量 → 检查写入条件（S）→ 复用范围写链

共用传输后端（仅在选中对应实现时）
  TE 分派（E）→ 按段和方向入池（F）→ 按对端引擎名分组
    ├─ 满足本地拷贝条件 → 本机搬运
    └─ 远端 → ADXL / HIXL（G）→ 端点分支（H）
         ├─ Host → 主机路径
         └─ Device → 通信内核 → 条件性 HCOMM / QP 路径（I）
  切片回写 → 批状态汇合 → 各入口按自身语义收尾
~~~

**读图规则**　先读 N、A、B。P、Q 是互斥的直传示例，S 是 D 回写条件，C–E 是 Store 写，K–L 是 Store 读。阶段字母只标位置，不等于业务角色。箭头表示调用、交接或状态返回，位置顺序不代表真实时间轴。表头为软件角色，同一线程可跨列。

**共用后端**　传统 TE 由 E-14 至 E-16 选择并分派后端。以下仅跟默认 Ascend Direct、同步、显式连接、HixlEngine、Direct 处理器。F-03 入池后，原调用方等待与 F-07 起的池线程执行可重叠。命中本地快路径时跳过远端通信。远端 READ 在 G-15、G-16 换用 L-07 及 hixl_cs.cc 第 197 行，设备侧读入口用 L-08。Host 端点走 H-02。H-07 至 I 为匹配通信内核及设备实现的条件路径。



### 图 02　跟一批数据走一遍，从 3 个键到 1 个池任务

![图 02](KV-02-batch.png)

取 **F2 写入** 的一层。假设该组本层有 A、B、C 三个有效键，每键有一份有效内存副本。行内拆分后每键恰有两个非空片段。三个键在同一批中，全部写同一段，目的地址都解析到同一远端引擎。选传统 TE、同一个 Ascend Direct 后端实例、默认分发器和远端同步执行器，假定成功且无重试。

| 到哪一步 | 这时处理的是什么 | 为什么数量会变化 |
|---|---|---|
| D-10 至 D-16　准备地址 | 3 行，分别对应 A、B、C | 每行携带片段的本地地址、大小与对象内偏移。字节上限切行内片段，键数上限决定每批几行 |
| E-06 至 E-08　展开 | A1、A2、B1、B2、C1、C2 | 对每键遍历内存副本和片段，合计 3 × 1 × 2 = 6 条范围。循环外一次提交整个列表 |
| E-09 至 F-01　交给 TE | 6 条请求 → 6 个 TE 任务 → 6 个切片 | 该分支没有启用 Scatter 合组，Direct 对每个任务建立一个切片 |
| F-02 至 F-03　投递 | 1 个池任务，携带全部 6 个切片 | 分组只看段 ID 和读写方向。目的地址各不相同也可以在同一组 |
| F-10 至 G-10　执行 | 1 次同步调用，带 6 条描述符 | 回调内再按对端引擎名分组。本例只有一组，未命中本地拷贝 |

**改变一个条件再看。** 只把每批键数上限改成 2，第一批是 A、B 共 4 条范围，第二批是 C 共 2 条范围。同一发送线程会调用两次范围写。若保持一批、只改为两个对端引擎名且仍在同一段，池任务仍为 1 个，回调内部依次处理两个组。两种情况都不能据此推算网卡流数。

### 如何把图号对到源码

先搜第 6 节的 `E-08`，在 L4442 看提交，L4452 看等待。想知道两行之间谁在工作，沿第 7 节的 E-09 至 F-03 查到入池点，再看 F-07 至 G-10 的回调。等到 J-01 回写切片状态、J-02 至 J-05 汇总结果，才回到提交方逐项核验。这里跨越了线程，查找下一处同名调用只能还原一部分过程。

[查看完整时序总图（PNG）](KV-sequence.png)　·　[编辑总图（Draw.io）](KV-sequence.drawio)

## 3　执行与同步边界

### 图 03　第 1 层还在传，第 2 层能继续算吗？

![图 03](KV-03-wait.png)

**可以。** 下面沿用每批最多两个键的例子，假设第 1 层尚未到组末。左右两列可重叠，顺序是源码允许的一种安排，实际耗时需要测量。

| 先后 | 模型执行线程 | 同一条发送线程 | 后端池线程 |
|---|---|---|---|
| ① 交接 | 记录第 1 层事件，投递任务 | 取出任务并等源数据就绪 | 尚未收到这一批 |
| ② 首批 | 可继续计算第 2 层 | 提交 A、B，等本批返回 | 对切片分组并调用同步传输 |
| ③ 首批未返回 | 第 2 层算完可先入队 | 仍在等 A、B，尚未调 C | 成功时逐切片回写状态 |
| ④ 首批返回 | 末层可能等队列排空 | 核对结果，处理 C，随后再取后续层任务 | 执行后续池任务 |

**为什么校验时要上锁？** 假设一条线程刚确认键 A 可写，另一条线程就封写并检查在途计数。若第一条线程还没登记，第二条会误以为写完了。E-04 把检查和登记放在同一把会话锁里，随后释放锁再搬数据。J-09 先阻止新写入，等待时释放锁，让已登记的操作能减计数并唤醒等待者。

**哪些信号容易混淆？** D-12 表示源数据可读，J-01 表示某个切片已完成，J-05 要检查本批结果，J-11 才涉及对象副本发布。F1 直传另看 T-09 的批状态和连接器通知。F3 读端即使发生错误也可能设置 L-12 的事件，仍需检查数据有效性。

### 用时间戳区分等待原因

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

## 4　结论与复核

**下一步先验证发送资格与资源重叠。** F1 和 F2 可能共享 P 到存储节点方向的带宽。F3 默认按反方向核算，F4 先核对本地拷贝和内存带宽。同机不保证命中本地快路径。直传与缓存写是否并行、是否竞争同一实例或物理端口均待测。后续流调度先按可独立排队的传输与资源归类，有共同等待条件时再补充按组到齐指标。

**版本范围**　vLLM v0.30.0 · Ascend v0.30.0 · Mooncake v0.3.13-rc1 · HIXL v9.1.0 · HCOMM v9.1.0。源码摘录归各上游项目，固定提交列于第 7 节。对象布局、连接器和同步行为以所选版本及实际参数为准。

## 5　现场核对清单

按实际运行的版本和配置回答。可以仅提供版本、类型、相对位置、匿名计数和统计区间。原始日志、主机名、物理地址、业务数据及配置文件保留在原环境。答复可分别标记“运行已确认”“仅源码支持”“未知”。

| 位置 | 核对内容 | 影响 |
|---|---|---|
| N | 顶层与子连接器的实际注册名、模块相对路径、运行时类、kv_role。是否按 MultiConnector 组合？ | 区分普通直传、逐层直传与存储读写，确定调用发起端 |
| A、G、H | TE 为传统或 TENT？后端是什么？同步或异步？CANN 版本、芯片系列、实际引擎、处理器、端点类型？ | 决定默认池、HixlEngine 和设备路径是否适用 |
| P、Q | 每个普通请求实际产生几个批调用、桶和会话？逐层任务触发几次，何时发完成信号？预建连传输是否剔除？ | 核对 F1 两种模式的有效载荷与完成条件 |
| C、K | 写副本数和相对节点、读源选择、本地快路径命中比例。能否同时记录真实 HBM 与 Host 端点类型？ | 判断 F2、F3 走哪条物理路径 |
| S | 角色是否允许写？consumer_is_to_put、save_decode_cache、块粒度、可用哈希、每步新增可写键和回写字节？ | 区分 D 生成 KV 和 F4 真写入 |
| D、E、F | 每层就绪与取队时间、有效键数、分批上限、Slice 数、每批目标段和端点分组数、同时在途峰值？ | 区分待发工作不足与传输串行 |
| G | 是否在同一进程复用同一个客户端、处理器、CS 客户端？每把锁的等待与持有时长？ | 确认是否有真实锁竞争，注意排除嵌套时间 |
| I | 每连接配置、已创建、本次选中和窗口内活跃的 QP 数各是多少？最大项长度、阈值、通道类型、端口方向？ | 不能由默认队列数直接估计流数 |
| T、J、L | 每批提交与成功返回、失败/重试、对象提交、P 加载后实际停顿分别多久？样本如何关联、时钟如何对齐？ | 形成可校准的事件记录，区分提交、传完、发布和可用 |

## 6　关键方法与代码摘录

下表列出 24 组方法的选读顺序。箭头表示跟踪顺序，涉及分支、回调或等待时不等于函数直接调用。每个小节先提出一个问题，再标出关键行和下一处核对位置。

| 要解释什么 | 建议连着看 |
|---|---|
| F1 拉取和推送有何区别 | 批量拉取 P-03 → P-06，或逐层推送 Q-06 → Q-10。两者看 T-06、T-08。逐层通知另看 Q-13 |
| F2 写入何时算完成 | D-16 → E-04 → E-08 → 共用后端 → J-09 |
| F3 读完何时可用 | K-07 → K-16 → 共用后端 → L-12 |
| F4 何时有写任务 | S-05 → S-08 → 满足条件后跟 F2 的写入逻辑 |
| 谁执行、哪里会等 | F-03 → F-11 → 远端同步分支 G-10 → G-13 → G-14 → G-17。Device 端点看 H-06，匹配相应实现才看 I-06 |

省略号表示跳过中间行。S-05 先看 998、1029、1051，再转到被调函数的 911 行。保留源文件的缩进，选段不能直接作为完整函数执行。

### P-03　D 端接收调度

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

### P-06　D 端批量拉取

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

### Q-06　按层交接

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

### Q-10　按会话批写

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

### Q-13　传输结果通知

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

### T-06　直传批号和完成点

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

### T-08　直传与 Scatter 的分界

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

### S-05　D 侧写回条件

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

### S-08　增量是否可持久化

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

### D-16　逐层范围写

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

### E-04　写会话的临界区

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

### E-08　副本展开与批等待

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

### F-03　默认分发器入池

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

### F-11　按对端引擎再分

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

### G-10　显式连接与同步提交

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

### G-13　客户端持锁下调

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

### G-14　处理器的第二层锁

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

### G-17　客户端的第三层锁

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

### H-06　设备流同步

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

### I-06　单连接内的队列选择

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

### J-09　发布前停止新写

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

### K-07　P 选择完整副本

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

### K-16　范围读取与批等待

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

### L-12　读端事件与失败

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

## 7　逐行源码索引

覆盖 17 个阶段、236 个位置。按图号查看操作、控制交接与所在文件。仓库路径相对对应提交的根目录。vLLM 和 Ascend 指不同代码库。可用同一图号核对总图。

| 仓库 | 版本 | 固定提交 |
|---|---|---|
| vllm-project/vllm | v0.30.0 | `ced6857afa0ea7b2e3f0846a62e1394e90f15607` |
| vllm-project/vllm-ascend | v0.30.0 | `c09d3e20b9c45c80b34ae3781440d90904a44023` |
| kvcache-ai/Mooncake | v0.3.13-rc1 | `e5598b0992cc258b06d22f24d875480e8931a28e` |
| hicann/hixl | v9.1.0 | `c12f9a56ab66299f62adb7f1f3f34d92e725e856` |
| hicann/hcomm | v9.1.0 | `4ca1db912ce02a5f5075849a3fa3faaf731bdd60` |

### N　连接器入口与角色识别

各段按功能组织，并非从头到尾逐行必经。F2、F3、F4 走 Store 示例。名称相近不代表调用方向和提交粒度相同。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| N-01 | 先检查外部模块 · `importlib.import_module` | 前端 / 调度 内部 · 条件 | vLLM · `vllm/distributed/kv_transfer/kv_connector/factory.py` L107 |
| N-02 | Ascend 批量拉取 · `MooncakeConnectorV2` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` L56 |
| N-03 | Ascend 逐层直传 · `mooncake_layerwise_connector` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` L87 |
| N-04 | Store 入口 · `MooncakeConnectorStoreV1` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/__init__.py` L74 |
| N-05 | 逐层块键协议 · `block_key` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_layerwise.py` L27 |
| N-06 | 组合连接器条件 · `connector.save_kv_layer` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/ascend_multi_connector.py` L165 |

### A　启动与资源注册

各端初始化的关键位置，按依赖归类。只沿传统 TE、Ascend Direct、默认分发器与同步执行器追踪。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| A-01 | 启动本地 Worker · `make_worker_process` | 前端 / 调度 → 模型 / 连接器 · 投递 | vLLM · `vllm/v1/executor/multiproc_executor.py` L195 |
| A-02 | 选择 NPU · `set_device` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/worker/worker.py` L440 |
| A-03 | 装配执行侧连接器 · `KVPoolWorker` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py` L148 |
| A-04 | 创建存储后端 · `real_backend` | 模型 / 连接器 → Store 客户端 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L460 |
| A-05 | 声明贡献容量 · `global_segment_size` | Store 客户端 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` L269 |
| A-06 | 选择 TE 后端 · `AscendDirectTransport` | Store 客户端 → TE 分派 · 条件 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L461 |
| A-07 | 创建传输执行器 · `TransferExecutorBase::Create` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` L147 |
| A-08 | 选择同步分支 · `SyncTransferExecutor` | TE 分派 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L104 |
| A-09 | 按端点初始化 ADXL · `Initialize` | TE 分派 → HIXL · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L277 |
| A-10 | 引擎工厂选路 · `CreateEngine` | HIXL 内部 · 条件 | HIXL · `src/llm_datadist/api/adxl_engine_impl.cc` L107 |
| A-11 | 本图选择 HixlEngine · `HixlEngine` | HIXL 内部 · 条件 | HIXL · `src/hixl/engine/engine_factory.cc` L49 |
| A-12 | 装配默认线程池 · `DefaultSliceDispatcher` | TE 分派 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` L160 |
| A-13 | 存储端分配段 · `allocate_buffer_allocator_memory` | Store 客户端 内部 · 条件 | Mooncake · `mooncake-store/src/real_client.cpp` L1015 |
| A-14 | 申请主机内存 · `aclrtMallocHost` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_allocator.cpp` L217 |
| A-15 | 发布可用存储段 · `MountSegment` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/real_client.cpp` L1072 |
| A-16 | 注册本地 KV 缓存 · `register_kv_caches` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/worker/model_runner_v1.py` L4684 |
| A-17 | 核对缓存组件布局 · `use_layerwise` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L1012 |
| A-18 | 按组件取传输片段 · `_get_cache_transfer_segments` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L1130 |
| A-19 | 启动 Store 发送线程 · `kv_send_thread.start` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L804 |
| A-20 | 启动 Store 接收线程 · `kv_recv_thread.start` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L871 |

### B　请求与本轮调度

下方选 V1 Runner、非混合组。F1 按实际连接器走 P 或 Q。Store 路径按方向走 C、K 或 S。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| B-01 | 接收聊天请求 · `create_chat_completion` | 前端 / 调度 内部 · 调用 | vLLM · `vllm/entrypoints/openai/chat_completion/api_router.py` L62 |
| B-02 | 登记请求 · `add_request` | 前端 / 调度 内部 · 调用 | vLLM · `vllm/v1/engine/async_llm.py` L685 |
| B-03 | 向 EngineCore 发送 ADD · `_send_input` | 前端 / 调度 内部 · 投递 | vLLM · `vllm/v1/engine/core_client.py` L1221 |
| B-04 | 送入输入队列 · `put_nowait` | 前端 / 调度 内部 · 投递 | vLLM · `vllm/v1/engine/core.py` L1787 |
| B-05 | 加入调度器 · `scheduler.add_request` | 前端 / 调度 内部 · 调用 | vLLM · `vllm/v1/engine/core.py` L484 |
| B-06 | 选择本轮请求 · `schedule` | 前端 / 调度 内部 · 调用 | vLLM · `vllm/v1/engine/core.py` L600 |
| B-07 | 查询外部前缀 · `get_num_new_matched_tokens` | 前端 / 调度 内部 · 条件 | vLLM · `vllm/v1/core/sched/scheduler.py` L937 |
| B-08 | 打包 KV 元数据 · `_build_kv_connector_meta` | 前端 / 调度 内部 · 调用 | vLLM · `vllm/v1/core/sched/scheduler.py` L1436 |
| B-09 | 投递本轮计算 · `execute_model` | 前端 / 调度 → 模型 / 连接器 · 投递 | vLLM · `vllm/v1/engine/core.py` L601 |
| B-10 | 向多个 rank 派发 · `collective_rpc` | 前端 / 调度 → 模型 / 连接器 · 投递 | vLLM · `vllm/v1/executor/multiproc_executor.py` L343 |
| B-11 | 进入 NPU Runner · `model_runner.execute_model` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/worker/worker.py` L808 |
| B-12 | 进入前向上下文 · `maybe_get_kv_connector_output` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/worker/model_runner_v1.py` L2566 |
| B-13 | 绑定本轮传输计划 · `bind_connector_metadata` | 模型 / 连接器 内部 · 调用 | vLLM · `vllm/v1/worker/kv_connector_model_runner_mixin.py` L80 |
| B-14 | 准备各层任务 · `prepare_layerwise_step` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py` L331 |
| B-15 | 按协议建立会话 · `prepare_layerwise_sessions` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2985 |

### P　F1a　按块批量直传

仅选下面一种实现。有效 KV 字节方向均为 P 到 D。READ 由 D 拉取，WRITE 由 P 推送。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| P-01 | Ascend V1 · D 发起 · `kv_recv_thread.add_request` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L3906 |
| P-02 | 按对端维护请求队列 · `peer_key` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L652 |
| P-03 | 检查活跃处理者 · `active_peer_request_handlers` | 收发与直传 内部 · 互斥 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L657 |
| P-04 | 提交对端处理循环 · `executor.submit` | 收发与直传 内部 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L662 |
| P-05 | 构造块传输列表 · `_transfer_kv_cache_all_groups` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L736 |
| P-06 | D 端批量 READ · `batch_transfer_sync_read` | 收发与直传 → TE 分派 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py` L1042 |
| P-07 | Ascend V2 / Pull · `add_requests` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L1600 |
| P-08 | 每个传输桶提交任务 · `executor.submit` | 收发与直传 内部 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L569 |
| P-09 | D 端批量 READ · `batch_transfer_sync_read` | 收发与直传 → TE 分派 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L1415 |
| P-10 | 回收各桶结果 · `as_completed` | 收发与直传 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py` L590 |
| P-11 | 上游同名实现 · D 请求 · `sock.send` | 模型 / 连接器 → 收发与直传 · 投递 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1917 |
| P-12 | P 等待发送条件 · `ready.wait` | 收发与直传 内部 · 等待 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1306 |
| P-13 | P 批量 WRITE · `batch_transfer_sync_write` | 收发与直传 → TE 分派 · 等待 | vLLM · `vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_connector.py` L1676 |

### Q　F1b　逐层直接传输

与 P 段互为候选。P 发送线程按 session 写 D 端设备缓冲，不经过 Store 对象提交。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| Q-01 | P 绑定层元数据 · `prepare_layerwise_step` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L826 |
| Q-02 | P 启动逐层发送线程 · `KVCacheSendingLayerThread` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L1533 |
| Q-03 | P 侧层保存入口 · `is_kv_producer` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L1891 |
| Q-04 | 取当前层设备事件 · `_cache_write_events` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L1908 |
| Q-05 | 组织本层任务 · `SendTask` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2001 |
| Q-06 | 投递逐层任务 · `send_queue.put` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2039 |
| Q-07 | P 发送线程取任务 · `send_queue.get` | 收发与直传 内部 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L284 |
| Q-08 | 生成传输描述 · `_transfer_kv_cache` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L290 |
| Q-09 | 等待发送条件 · `wait_event.synchronize` | 收发与直传 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L549 |
| Q-10 | 逐个 session 遍历 · `session_meta.items` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L554 |
| Q-11 | 本轮同步 WRITE · `batch_transfer_sync_write` | 收发与直传 → TE 分派 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L557 |
| Q-12 | 返回后检查末层 · `total_layers` | 收发与直传 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L302 |
| Q-13 | 发送分块结束信号 · `callback_func` | 收发与直传 → 模型 / 连接器 · 返回 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L313 |
| Q-14 | 发送控制消息 · `ensure_zmq_send` | 收发与直传 内部 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2149 |
| Q-15 | D 按来源汇总完成 · `trans_count` | 收发与直传 内部 · 返回 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L649 |
| Q-16 | 层等待钩子为空 · `pass` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` L2184 |

### T　F1　直传的 TE 提交与返回

P 或 Q 进入本段。两种接口均在发起侧调用同步批包装。与 Store 的 E 段并列，互不串接。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| T-01 | 写入分支 · `TransferOpcode::WRITE` | TE 分派 内部 · 条件 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L450 |
| T-02 | 读取分支 · `TransferOpcode::READ` | TE 分派 内部 · 条件 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L459 |
| T-03 | 锁内查询段句柄 · `lock_guard` | TE 分派 内部 · 互斥 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L582 |
| T-04 | 每个地址项构造请求 · `target_offset` | TE 分派 内部 · 调用 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L614 |
| T-05 | 分配 TE 批号 · `allocateBatchID` | TE 分派 内部 · 调用 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L621 |
| T-06 | 同步包装内部提交 · `submitTransfer` | TE 分派 内部 · 调用 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L627 |
| T-07 | 传统 TE 转交 · `submitTransfer` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/include/transfer_engine_impl.h` L130 |
| T-08 | 直传无 Scatter 合组表 · `nullptr` | TE 分派 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L127 |
| T-09 | 提交方轮询整批 · `getBatchTransferStatus` | TE 分派 内部 · 等待 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L647 |
| T-10 | 逐任务检查 · `getTransferStatus` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L380 |
| T-11 | 成功后释放并返回 · `freeBatchID` | TE 分派 → 收发与直传 · 返回 | Mooncake · `mooncake-integration/transfer_engine/transfer_engine_py.cpp` L650 |

### S　F4　D 侧 Decode 回写条件

仅缓存增量符合条件时才进入共用 Store 写链。不同于 F1 的直传接收。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| S-01 | 检查消费者写入权限 · `force_skip_save` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` L998 |
| S-02 | 核对数据平面 · `use_layerwise_transfer` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` L81 |
| S-03 | 核对复用布局 · `layerwise_offload` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` L237 |
| S-04 | 检查本步是否跳过 · `new_block_ids` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` L1033 |
| S-05 | 允许 Decode 增量 · `save_decode_cache` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` L911 |
| S-06 | 计算保存边界 · `chunk_boundary` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` L1167 |
| S-07 | 检查可用块哈希 · `full_block_count` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` L1191 |
| S-08 | 检查已有加载计划 · `load_spec` | 前端 / 调度 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` L1212 |
| S-09 | 核对执行端的保存资格 · `can_save` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2596 |
| S-10 | 按块计算终点 · `save_end_token` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2600 |

### C　F2 / F4　写入空间申请与层计划

会话保存副本位置。Master 处理控制信息，实际 KV 数据经传输后端搬运。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| C-01 | 提取需保存的新键 · `_prepare_layerwise_put_session` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2758 |
| C-02 | 生成对象 key · `_make_mooncake_layerwise_key` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2613 |
| C-03 | 确定新增键及对象大小 · `_start_layerwise_put_keys` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2631 |
| C-04 | 分批申请空间 · `batch_put_start` | 模型 / 连接器 → Store 客户端 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2524 |
| C-05 | 跨 Python 与 C++ 绑定 · `batch_put_session_start` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-integration/store/store_py.cpp` L3085 |
| C-06 | 核对重复写会话 · `session_mutex_` | Store 客户端 内部 · 互斥 | Mooncake · `mooncake-store/src/real_client.cpp` L5649 |
| C-07 | 按大小组织申请 · `StartBatchPutForSizes` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/real_client.cpp` L5680 |
| C-08 | 发送 BatchPutStart · `invoke_batch_rpc` | Store 客户端 → Master · 投递 | Mooncake · `mooncake-store/src/master_client.cpp` L614 |
| C-09 | Master 处理单键 · `PutStart` | Master 内部 · 调用 | Mooncake · `mooncake-store/src/rpc_service.cpp` L470 |
| C-10 | 分配内存副本 · `Allocate` | Master 内部 · 条件 | Mooncake · `mooncake-store/src/master_service.cpp` L4098 |
| C-11 | 安装本地写会话 · `put_sessions_` | Master → Store 客户端 · 返回 | Mooncake · `mooncake-store/src/real_client.cpp` L5700 |
| C-12 | 构造当前层计划 · `_process_save_for_layer_batch` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2988 |
| C-13 | 遍历多个请求 · `for request in requests` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L1611 |
| C-14 | 收集本层块范围 · `LayerTransferTask` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L1685 |
| C-15 | 排除重复保存键 · `seen_save_keys` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L435 |

### D　F2 / F4　逐层计算与发送队列

循环范围为每层、每组、每批。模型线程与后台发送线程可重叠，行距不表示耗时。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| D-01 | 回到上下文主体 · `yield output` | 模型 / 连接器 内部 · 返回 | vLLM · `vllm/v1/worker/kv_connector_model_runner_mixin.py` L90 |
| D-02 | 运行模型 · `_model_forward` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/worker/model_runner_v1.py` L2595 |
| D-03 | 触发层保存钩子 · `maybe_save_kv_layer_to_connector` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/attention/dsa_v1.py` L1926 |
| D-04 | 连接器转交执行侧 · `save_kv_layer` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/attention/utils.py` L610 |
| D-05 | 记录 NPU 事件 · `record` | 模型 / 连接器 内部 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3203 |
| D-06 | 投递本层任务列表 · `add_request` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3208 |
| D-07 | 末层才检查排空 · `_wait_for_final_layer_save` | 模型 / 连接器 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3222 |
| D-08 | 发送线程取队 · `request_queue.get` | 收发与直传 内部 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L817 |
| D-09 | 选范围处理路径 · `_handle_range_layer_tasks` | 收发与直传 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1888 |
| D-10 | 生成各 key 地址行 · `build_addrs` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1848 |
| D-11 | 计算对象内偏移 · `layer_object_offset` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L476 |
| D-12 | 等待本层源数据就绪 · `synchronize` | 收发与直传 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1793 |
| D-13 | 读取分批配置 · `layerwise_max_transfer_blocks` | 收发与直传 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L292 |
| D-14 | 按字节上限分片 · `packet_size` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L780 |
| D-15 | 按键数切批 · `rows_per_batch` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L789 |
| D-16 | 调用本批范围写 · `batch_copy_put` | 收发与直传 → Store 客户端 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1810 |

### E　F2 / F4　写会话校验与 Scatter

F2、F4 从 E-01 进入。F3 从 K-16 转 E-09。F1 从 T-08 转 E-14，直传不经 Store 写会话。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| E-01 | 确定底层方法名 · `batch_put_from_multi_buffer_ranges` | Store 客户端 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` L395 |
| E-02 | 进入 C++ 写接口 · `batch_put_from_multi_buffer_ranges` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-integration/store/store_py.cpp` L3103 |
| E-03 | 锁内校验 · `session_mutex_` | Store 客户端 内部 · 互斥 | Mooncake · `mooncake-store/src/real_client.cpp` L5740 |
| E-04 | 逐键登记在途 · `inflight_transfers` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/real_client.cpp` L5771 |
| E-05 | 在锁外发起传输 · `BatchTransferWriteRanges` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/real_client.cpp` L5806 |
| E-06 | 按内存副本和片段展开 · `builder.Add` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/client_service.cpp` L4426 |
| E-07 | 追加一条范围 · `ScatterTransferRange` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/client_service.cpp` L196 |
| E-08 | 循环外只提交一次 · `SubmitScatter` | Store 客户端 → TE 分派 · 调用 | Mooncake · `mooncake-store/src/client_service.cpp` L4442 |
| E-09 | 进入 TE · `submitScatter` | Store 客户端 → TE 分派 · 调用 | Mooncake · `mooncake-store/src/transfer_task.cpp` L1122 |
| E-10 | 构造批操作 · `ScatterTransferOperation` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1388 |
| E-11 | 解析对端段句柄 · `openSegment` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1183 |
| E-12 | 生成传输请求 · `TransferRequest` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1194 |
| E-13 | 选传统 TE · `legacy->submitScatter` | TE 分派 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1222 |
| E-14 | 逐请求匹配后端 · `selectTransport` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L144 |
| E-15 | 检查能否合组 · `supportsGroupedScatter` | TE 分派 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L159 |
| E-16 | 按后端实例提交 · `submitTransferTask` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L184 |

### F　共用后端　分组与线程交接

F-04 至 F-06 只演示 Store 写方。F1 看 T-09 至 T-11，F3 看 L-09。F-07 起的工作线程可以与调用者等待重叠。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| F-01 | 任务转切片 · `InitializeSlice` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp` L311 |
| F-02 | 第一次分组 · `seg_to_slices` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L72 |
| F-03 | 每组投递一个池任务 · `pool->enqueue` | TE 分派 → 后端工作线程 · 投递 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L78 |
| F-04 | 提交栈返回 · `return ScatterTransferOperation` | TE 分派 → Store 客户端 · 返回 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1387 |
| F-05 | 执行线甲 · Store 等本批 · `operation->wait` | Store 客户端 → TE 分派 · 等待 | Mooncake · `mooncake-store/src/client_service.cpp` L4452 |
| F-06 | 执行线甲 · 循环检查 · `poll` | TE 分派 内部 · 等待 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L989 |
| F-07 | 执行线乙 · 池线程取队 · `queue_mutex_` | 后端工作线程 内部 · 互斥 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` L225 |
| F-08 | 执行入队的回调 · `task()` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` L234 |
| F-09 | 进入传输执行器 · `processSliceList` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L98 |
| F-10 | 第二次分组 · `resolveTargetAdxlEngineName` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L609 |
| F-11 | 组内依次执行 · `processHomogeneousSliceList` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L614 |
| F-12 | 判断同引擎快路径 · `need_local_copy` | 后端工作线程 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L669 |
| F-13 | 执行远端读写 · `execute` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L682 |

### G　共用后端　显式建连与同步调用

远端通信示例。首次显式建连看 G-02 至 G-08，复用可跳过。READ 换用 L-07 的 Get，数据方向与 WRITE 相反。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| G-01 | 检查已连接集合 · `connection_mutex_` | 后端工作线程 内部 · 互斥 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L305 |
| G-02 | 显式连接未命中 · `Connect` | 后端工作线程 → HIXL · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L313 |
| G-03 | 按对端串行建连 · `client_lock` | HIXL 内部 · 互斥 | HIXL · `src/hixl/engine/client_manager.cc` L69 |
| G-04 | 新建本地客户端 · `MakeShared<HixlClient>` | HIXL 内部 · 条件 | HIXL · `src/hixl/engine/client_manager.cc` L59 |
| G-05 | 匹配双方端点 · `MatchEndpoints` | HIXL 内部 · 调用 | HIXL · `src/hixl/engine/hixl_client.cc` L70 |
| G-06 | 创建 Direct 处理器 · `DirectClientHandler::Create` | HIXL 内部 · 条件 | HIXL · `src/hixl/engine/client_handler_factory.cc` L21 |
| G-07 | 取得 CS 客户端句柄 · `HixlCSClientCreate` | HIXL 内部 · 调用 | HIXL · `src/hixl/engine/direct_client_handler.cc` L46 |
| G-08 | 连到对端 · `HixlCSClientConnect` | HIXL 内部 · 调用 | HIXL · `src/hixl/engine/direct_client_handler.cc` L59 |
| G-09 | 组织一组描述符 · `op_descs.emplace_back` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L71 |
| G-10 | 工作线程同步调用 · `TransferSync` | 后端工作线程 → HIXL · 等待 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L75 |
| G-11 | ADXL 向引擎转交 · `engine_->TransferSync` | HIXL 内部 · 调用 | HIXL · `src/llm_datadist/api/adxl_engine_impl.cc` L151 |
| G-12 | 查已连接客户端 · `GetClient` | HIXL 内部 · 调用 | HIXL · `src/hixl/engine/hixl_engine.cc` L197 |
| G-13 | 客户端锁 · `mutex_` | HIXL 内部 · 互斥 | HIXL · `src/hixl/engine/hixl_client.cc` L148 |
| G-14 | Direct 处理器锁 · `mutex_` | HIXL 内部 · 互斥 | HIXL · `src/hixl/engine/direct_client_handler.cc` L108 |
| G-15 | 提交同步批写 · `HixlCSClientBatchPutSync` | HIXL 内部 · 调用 | HIXL · `src/hixl/engine/direct_client_handler.cc` L117 |
| G-16 | 句柄转对象 · `BatchTransferSync` | HIXL 内部 · 调用 | HIXL · `src/hixl/cs/hixl_cs.cc` L179 |
| G-17 | CS 客户端锁 · `mutex_` | HIXL 内部 · 互斥 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L973 |

### H　共用后端　设备批处理与 HCOMM

仅对照 Device 端点且匹配所示内核与通道的情形。Host 端点走 H-02，跳过其余设备步骤。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| H-01 | 按本地端点分支 · `IsDeviceEndpoint` | HIXL 内部 · 条件 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L984 |
| H-02 | Host 端点旁路 · `BatchTransferHostSync` | HIXL 内部 · 条件 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L994 |
| H-03 | Device 端点取槽 · `AcquireSharedSlot` | HIXL 内部 · 调用 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L898 |
| H-04 | 按描述符数拆小批 · `LaunchDeviceChunkedKernels` | HIXL 内部 · 调用 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L921 |
| H-05 | 在设备流投递内核 · `aclrtLaunchKernelWithConfig` | HIXL → 设备通信 · 投递 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L822 |
| H-06 | 主机侧等共享流 · `aclrtSynchronizeStreamWithTimeout` | HIXL → 设备通信 · 等待 | HIXL · `src/hixl/cs/hixl_cs_client.cc` L925 |
| H-07 | 设备侧写内核示例 · `HixlBatchTransfer` | 设备通信 内部 · 条件 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L204 |
| H-08 | 锁定传输上下文 · `transfer_lock` | 设备通信 内部 · 互斥 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L168 |
| H-09 | 进入批量任务 · `HixlBatchTransferTask` | 设备通信 内部 · 调用 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L185 |
| H-10 | 批量调用或逐条回退 · `TransferWithBatch` | 设备通信 内部 · 条件 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L112 |
| H-11 | HCOMM 实际通道分派 · `BatchTransferAsync` | 设备通信 内部 · 条件 | HCOMM · `src/base_comm/primitives/api_c_adpt/aicpu_ts_primitives_c_adpt.cc` L782 |

### I　条件实现　工作队列与门铃

硬件相关的条件分支。I-01 对照通道初始化的配置值，其余行定位设备实际发送代码。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| I-01 | RoCE 通道配置回看 · `queueNum` | HIXL 内部 · 条件 | HIXL · `src/hixl/cs/endpoint.cc` L58 |
| I-02 | 设备批传入口 · `BatchTransferImpl` | 设备通信 内部 · 调用 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1451 |
| I-03 | 构造工作队列项 · `ConstructPayLoadWqe` | 设备通信 内部 · 调用 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1436 |
| I-04 | 提交工作队列项 · `SubmitWqeBatch` | 设备通信 内部 · 调用 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1443 |
| I-05 | 计算本次备选 QP 数 · `multiQpThreshold_` | 设备通信 内部 · 条件 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1520 |
| I-06 | 单 QP 与多 QP 分流 · `UseMultiQp` | 设备通信 内部 · 条件 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1400 |
| I-07 | 单 QP 路径 · `RdmaSendAsync` | 设备通信 内部 · 投递 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L579 |
| I-08 | 多 QP 路径 · `RdmaSendAsync` | 设备通信 内部 · 投递 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L1567 |
| I-09 | 提交 WR 列表 · `TxWrList` | 设备通信 内部 · 调用 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L837 |
| I-10 | 派发门铃任务 · `RdmaSend` | 设备通信 内部 · 投递 | HCOMM · `src/legacy/ascend910/platform/resource/transport/device/transport_device_ibverbs.cc` L861 |

### J　切片回写与 Store 写方收尾

J-01 为同步成功回写。F1 由 T-09 等待，F3 见 L-09。Store 写入在 J-02 起汇合，含本地 Copy 分支。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| J-01 | 执行线乙 · 切片回写 · `markSuccess` | HIXL → 后端工作线程 · 返回 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L93 |
| J-02 | 执行线甲 · 再读状态 · `getStatus` | TE 分派 内部 · 等待 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1276 |
| J-03 | 核对切片结果 · `success_slice_count` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/multi_transport.cpp` L309 |
| J-04 | 批操作结束 · `finish` | TE 分派 内部 · 返回 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1336 |
| J-05 | 等待返回，逐项核验 · `results` | TE 分派 → Store 客户端 · 返回 | Mooncake · `mooncake-store/src/client_service.cpp` L4454 |
| J-06 | 退出守卫回收计数 · `inflight_transfers` | Store 客户端 内部 · 互斥 | Mooncake · `mooncake-store/src/real_client.cpp` L5799 |
| J-07 | 检查失败键 · `failed_keys` | Store 客户端 → 收发与直传 · 返回 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1814 |
| J-08 | 组末层提交 · `batch_commit` | 收发与直传 → Store 客户端 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1825 |
| J-09 | 封写并等在途归零 · `session_cv_.wait` | Store 客户端 内部 · 等待 | Mooncake · `mooncake-store/src/real_client.cpp` L5868 |
| J-10 | 提交内存副本 · `BatchPutEnd` | Store 客户端 → Master · 投递 | Mooncake · `mooncake-store/src/real_client.cpp` L5890 |
| J-11 | 发布副本 · `mark_complete` | Master 内部 · 调用 | Mooncake · `mooncake-store/src/master_service.cpp` L4583 |
| J-12 | 本层任务收尾 · `layer_save_finished_events` | 收发与直传 内部 · 返回 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L1871 |
| J-13 | 回看写方末层等待 · `unfinished_tasks` | 模型 / 连接器 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3234 |

### K　F3　P 命中缓存与 GET 会话

复用已有数据时可先走此段，再计算缺失部分。与前面的写入属于独立操作。此处按 P 读取举例。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| K-01 | 判断可读性 · `batch_is_readable` | 前端 / 调度 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py` L415 |
| K-02 | 登记本地缓存块 · `update_state_after_alloc` | 前端 / 调度 内部 · 调用 | vLLM · `vllm/v1/core/sched/scheduler.py` L1187 |
| K-03 | 派发读取计划 · `_build_kv_connector_meta` | 前端 / 调度 → 模型 / 连接器 · 投递 | vLLM · `vllm/v1/core/sched/scheduler.py` L1436 |
| K-04 | 为命中键开读会话 · `_open_layerwise_get_sessions` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2756 |
| K-05 | 按批启动 GET · `batch_get_start` | 模型 / 连接器 → Store 客户端 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L2536 |
| K-06 | 向 Master 查询副本 · `BatchQuery` | Store 客户端 → Master · 投递 | Mooncake · `mooncake-store/src/real_client.cpp` L5463 |
| K-07 | 选一份完整内存副本 · `SelectCompleteMemoryReplica` | Master → Store 客户端 · 返回 | Mooncake · `mooncake-store/src/real_client.cpp` L5482 |
| K-08 | 推进预取窗口 · `window_end` | 模型 / 连接器 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3120 |
| K-09 | 投递加载任务 · `recv_thread.add_request` | 模型 / 连接器 → 收发与直传 · 投递 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3110 |
| K-10 | 按需等待旧槽释放 · `_wait_for_event` | 收发与直传 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L2127 |
| K-11 | 准备本地目标行 · `build_addrs` | 收发与直传 内部 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L2144 |
| K-12 | 逐批发起读请求 · `batch_copy_get` | 收发与直传 → Store 客户端 · 调用 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L2107 |
| K-13 | 进入 C++ 客户端 · `batch_get_into_multi_buffer_ranges` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-integration/store/store_py.cpp` L3054 |
| K-14 | 传入选中副本列表 · `BatchTransferReadRanges` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/real_client.cpp` L5581 |
| K-15 | 构造 READ 请求 · `builder.Add` | Store 客户端 内部 · 调用 | Mooncake · `mooncake-store/src/client_service.cpp` L4343 |
| K-16 | 提交读批次 · `SubmitScatter` | Store 客户端 → TE 分派 · 调用 | Mooncake · `mooncake-store/src/client_service.cpp` L4354 |

### L　F3　P 读取路径与计算恢复

若 Store 在另一台主机，跟 L-06 到 L-08。本地分支仅供对照。L-09 等待与后端执行可重叠。

| 图号 | 功能与源码符号 | 软件角色与关系 | 仓库 / 文件及行号 |
|---|---|---|---|
| L-01 | 定位读源段 · `target_id` | TE 分派 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transfer_engine.cpp` L1198 |
| L-02 | 交给池线程 · `enqueue` | TE 分派 → 后端工作线程 · 投递 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` L78 |
| L-03 | 判断本地拷贝 · `need_local_copy` | 后端工作线程 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` L671 |
| L-04 | 本地读 · 确认方向 · `ACL_MEMCPY_HOST_TO_DEVICE` | 后端工作线程 内部 · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp` L145 |
| L-05 | 本地读 · 拷贝数据 · `CopyWithBatch` | 后端工作线程 内部 · 调用 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/local_copy_engine.cpp` L118 |
| L-06 | 远端读 · 复用通信路径 · `TransferSync` | 后端工作线程 → HIXL · 条件 | Mooncake · `mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp` L75 |
| L-07 | 远端读 · 同步批取 · `HixlCSClientBatchGetSync` | HIXL 内部 · 调用 | HIXL · `src/hixl/engine/direct_client_handler.cc` L119 |
| L-08 | 远端读 · 设备示例 · `HixlBatchTransfer` | HIXL → 设备通信 · 条件 | HIXL · `src/ops/hixl_kernel/hixl_batch_transfer.cc` L214 |
| L-09 | P 侧等整批 · `operation->wait` | Store 客户端 → TE 分派 · 等待 | Mooncake · `mooncake-store/src/client_service.cpp` L4364 |
| L-10 | 再次检查读租约 · `lease_deadlines` | Store 客户端 内部 · 条件 | Mooncake · `mooncake-store/src/real_client.cpp` L5590 |
| L-11 | 失败时标记无效块 · `_mark_invalid_range_indices` | Store 客户端 → 收发与直传 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L2113 |
| L-12 | 通知本层加载结束 · `layer_load_finished_events` | 收发与直传 内部 · 返回 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` L2160 |
| L-13 | 计算侧进入等待钩子 · `wait_for_kv_layer_from_connector` | 模型 / 连接器 内部 · 等待 | Ascend · `vllm_ascend/attention/dsa_v1.py` L1887 |
| L-14 | 有任务才等待 · `layer_load_finished_events` | 模型 / 连接器 内部 · 等待 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3151 |
| L-15 | 末层或中止时清理 · `_finish_current_layerwise_load_sessions` | 模型 / 连接器 内部 · 条件 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` L3179 |
| L-16 | 终止分支释放拥有者 · `_lock` | 模型 / 连接器 内部 · 互斥 | Ascend · `vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/session_tracker.py` L124 |
| L-17 | 删除本地 GET 会话 · `get_sessions_.erase` | 模型 / 连接器 → Store 客户端 · 调用 | Mooncake · `mooncake-store/src/real_client.cpp` L5608 |
| L-18 | P 侧继续本层计算 · `_prepare_caches_before_attention` | 模型 / 连接器 内部 · 返回 | Ascend · `vllm_ascend/attention/dsa_v1.py` L1888 |
