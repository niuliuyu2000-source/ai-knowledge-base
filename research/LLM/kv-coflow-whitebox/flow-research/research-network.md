# 网络与调度调研附录

## 推荐选型

建议首轮用**离散事件驱动的计算与通信模型**。把层就绪、排队、提交、网络进度和消费恢复放到同一个事件队列里。先验证“传输需求有没有同时到达共享资源”，再比较调度。若出现交换机队列、拥塞反馈或暂停传播问题，再抽取典型窗口做包级仿真。

下列资料分别提供系统设计、仿真方法或实现依据。本文核对了论文和公开源码，没有复现原论文的性能结果。项目建议与教学算例另列，均非现场测量。

| 要回答的问题 | 可借鉴的工作 | 适用边界 |
|---|---|---|
| 整次和逐层传输怎样公平比较 | P/D-Serve | 参考 Ascend 实践和触发时机，具体布局需重新核对 |
| 不同阶段的通信怎样共同调度 | Nuska | 文中明确集成 Mooncake，仿真使用扩展的 Vidur 和 flowsim |
| 存储流量与推理流量是否共享非网络资源 | DualPath | 参考多资源建模，不能直接套用其 GPU、网卡和存储拓扑 |
| 多条流经过相同链路如何分带宽 | SimGrid | 可作流级对照，须显式选择和校准模型 |
| 是否出现队列堆积、ECN 或 PFC | HPCC 研究用 ns-3 分支 | 用于包级抽查，需确认真实拥塞控制和交换机配置 |

## 1　P/D-Serve 提供 Ascend 上的传输粒度对照

**原文做法。** 作者报告系统运行在 Ascend 和 MindSpore 上。发送端把 KV 组织为连续缓冲，借助不同偏移与长度支持整次触发和逐层触发，接收端通过 RecvScatter 恢复所需布局。每次传输还有元信息交换。作者同时讨论了按层触发对模型改造、目标选择时机以及接收端可用槽位的要求。见 [P/D-Serve，第 1 页](https://arxiv.org/pdf/2408.08147#page=1)、[第 5 页图 4](https://arxiv.org/pdf/2408.08147#page=5) 与 [第 9 页 3.6 节及图 10](https://arxiv.org/pdf/2408.08147#page=9)。

**项目建议。** 对同一批请求固定总有效字节、出发节点、目标节点和基础计算时间。第一组让本次全部所需 KV 就绪后再提交，第二组让每层按真实可用时刻提交。两组分别计入描述符准备、元信息、调用开销、接收槽占用和接收侧整理时间。同一组大传输也可以在底层拆成多个工作请求，不能用提交次数代替线上流数。

**局限。** 该文的连续缓冲与 RecvScatter 是其系统设计。不能据此声称已有连接器会自动合并相邻地址，也不能把接收端的 RecvScatter 当成 Mooncake Store 的 SubmitScatter。

## 2　Nuska 把多阶段依赖和网络调度放进同一条时间线

**原文做法。** 按 [Stage-Aware Communication Scheduling for Disaggregated LLM Serving，arXiv:2603.17456v2](https://arxiv.org/abs/2603.17456v2) 核对。作者将可复用 KV 获取、集合通信以及 P 到 D 传输作为具有先后依赖的阶段。针对显式截止期和时间要求需要估算的早期阶段，使用不同的优先级提升规则。见 [第 6 至 8 页，4.2–4.5 节](https://arxiv.org/pdf/2603.17456v2#page=6)。

[第 9 页，第 5 节和 6.1 节](https://arxiv.org/pdf/2603.17456v2#page=9) 明确列出 Mooncake 与 NCCL 的集成，区分提交、获准发送和完成三个时点。仿真采用离线算子测量、扩展的 Vidur 和流级 flowsim。计算与网络共享一个事件队列。论文的实验以首词元延迟及达标率为主，该论文的测试床设置将解码输出限制为一个词元，不能由此推断全部仿真设置。

**项目建议。** 先实现三种可解释对照。使用先到先服务作为软件队列基线，在允许并发的传输间按共享资源公平分配速率，再增加按剩余时间余量排序的候选策略。余量可先估为“预计需要时刻减当前时刻，再减剩余传输与后续必需处理时间”。所有估值只能用决策时已知的信息。尚未明确截止期时，优先采用可测的消费前置关系，并给后台写回设置最长等待或最低服务份额。将允许重新排序的位置限定为尚未下发的任务或分片边界。

**局限。** 这是建议实现的简化对照，不能称为已复现 Nuska。论文中的集成、GPU 性能参数和优先级执行机制不能自动迁移到 ADXL。测持续解码与写回竞争时需补足多词元链路，记录相邻词元时延、写回积压和排空时间。

## 3　DualPath 说明同机搬运也可能挤占共享资源

**原文做法。** [DualPath 第 4 至 5 页](https://arxiv.org/pdf/2602.21548#page=4) 讨论存储直接供给预填充端，或先读入解码端缓冲再转交预填充端的不同路径。命中与未命中的 KV 会改变跨机传输的字节量和方向。[第 7 页 5.2 节](https://arxiv.org/pdf/2602.21548#page=7) 还说明如何借助计算网卡处理本机主存与 GPU 之间的拷贝，并协调 PCIe 上的竞争。

**项目建议。** 给每次搬运列出实际占用的资源。主机内存、设备互连、拷贝引擎、网卡发送方向、网卡接收方向分别计量。同机传输默认不占跨机链路，若使用网卡辅助本机搬运，则按证据增加相应本地资源占用。不要凭主机内存的位置推断 HIXL 的端点类型。

**局限。** 论文中的解码端参与存储读取是一种扩展拓扑。若当前业务由 P 获取历史 KV 后直接交给 D，应关闭 D 主动从 Store 加载的事件。这条路线只能作为后续对照。是否有独立存储网络、共享 PCIe 或其他设备互连，需要另行确认。

## 4　SimGrid 可作为流级网络模型的交叉检查

**原文做法。** [SimGrid 模型文档](https://simgrid.org/doc/latest/Models.html) 给出共享资源上的最大最小公平分配。Raw 模型以固定时延和按带宽计算的工作量作为简化基础。默认 LV08 包含 TCP 窗口、反向流量和经验参数。[平台构建文档](https://simgrid.org/doc/latest/Platform_cpp.html) 说明拆分双工链路可令两个方向使用独立带宽。

**项目建议。** 将应用侧等待留在外层事件系统。在网络侧，活动传输共同消耗各自路径上的容量。每到新传输开始、旧传输完成或速率上限变化，先按旧速率扣除已完成的字节，再对活动集合重新分配带宽，更新下一次完成事件。拆开上行和下行容量，另建共享的主机总线或存储服务约束。必要时以 SimGrid 的简化模型对照自研计算结果。

**局限。** 最大最小公平是假设的带宽分配规则，不能证明硬件实际公平。默认 TCP 模型参数也不能直接代表 RoCE。若底层一直只能提交一笔工作，模型中就不能凭空让多个未获准发送的请求同时分摊带宽。

## 5　HPCC 研究用 ns-3 分支适合验证包级机制

**原文做法。** [作者发布的模拟器说明](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/README.md) 包含 DCQCN、HPCC、TIMELY、PFC、ECN 等实现。其底座为 ns-3.17，文档提示新版 GCC 的编译兼容问题。DCQCN 的原始研究同时采用流体模型和网络试验床，详见 [Zhu 等，SIGCOMM 2015](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/08/dcqcn-sigcomm15.pdf)。

**源码核对。** 下表固定为上述模拟器的同一次提交。

| 边界 | 已核对的行为 | 接入时应注意 |
|---|---|---|
| [third.cc 第 130–149 行](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/scratch/third.cc#L130-L149) | 顺序读取源、目的、优先级组、目的端口、大小、开始时间。按秒安排事件 | 先按开始时间排序。输入时间应是获准注入网络的时刻 |
| [rdma-client-helper.cc 第 31–41 行](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/src/applications/helper/rdma-client-helper.cc#L31-L41) 和 [rdma-client.cc 第 51–53 行](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/src/applications/model/rdma-client.cc#L51-L53) | 输入第五列经 helper 传给 WriteSize，单位为字节 | 不要根据字段名 maxPacketCount 误填包数 |
| [rdma-client.cc 第 135–142 行](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/src/applications/model/rdma-client.cc#L135-L142) | 模拟客户端启动时调用 AddQueuePair | 先确认真实连接复用关系。直接把每个 KV 块转成输入行，会改变模拟中的 QP 数 |
| [配置说明](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/mix/config_doc.txt) 和 [third.cc 第 162–171 行](https://github.com/alibaba-edu/High-Precision-Congestion-Control/blob/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation/scratch/third.cc#L162-L171) | 可记录流完成时间、PFC 和端口队列。完成时间字段单位为纳秒 | 和上层毫秒或微秒数据统一单位。网络流完成后还要更新上层状态 |

**项目建议。** 在流级模型已显示共享出口存在持续重叠后，只截取最繁忙窗口，同时保留预热和排空区间。固定工作量与就绪顺序，单独改变拥塞控制、交换机缓冲区或队列配置。若任务的下一次提交依赖上一次完成，需由完成事件驱动后继任务，不能把原策略下整条发送时间表写死。

**局限。** 该分支对交换机与 NIC 做了特定假设，不能凭它推断现场 HCOMM 的队列数量、物理发包时间或 RoCE 流控配置。本次只复核了说明及代码，未在目标机器编译运行。

## 最小可证伪场景

下面是推荐的验证顺序，非论文测量结论。

1. **串行限制。** 两项都准备好，但同一提交线程每次等上一批结束。同一同步调用者此时最多有一个这样的批次在途。仅在单提交者、每批一笔、无内部扇出时，才预期活动传输数不超过一。
2. **同向共享。** 解除该限制后，让两项同时到达同一出口。若每项单独都能满速、没有额外瓶颈，理想均分时每项速率约为出口容量的一半。
3. **反向对照。** 改为一项 P→D、一项 D→P，使用独立的双工方向。若仍发生明显下降，优先查共用内存带宽、拷贝引擎、锁或其他共享路径。
4. **同机对照。** 增加 D 到本机 Store 的写回，仅给它分配已确认的本地资源。若它凭空占用了跨机链路，需要修正路由。
5. **扩展拓扑。** 增加 P 或 D 的实例数量，分别测试多发一收、一发多收、独立 Store 和多机共享上行。比较每类流的完成时延、排队、端口利用率、推理端停顿与饥饿情况。仅在确有等齐要求时，再报告按组计算的完成时间。