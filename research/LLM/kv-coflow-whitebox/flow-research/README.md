# KV 传输调度仿真调研与方案草案

**V7 · KV Cache 多流调度与 RoCE 优化**　[图文方案](semantic-flow-v7/) · [单文件 Markdown](semantic-flow-v7/single.md) · [PDF 评审稿](semantic-flow-v7/KV-RoCE-V7.pdf) · [下载完整包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/semantic-flow-v7/KV-RoCE-V7.zip)

**V5 · 逐层 KV 传输调度与 RoCE 优化**　[实验方案](semantic-flow-v5/) · [PDF 评审稿](semantic-flow-v5/KV-RoCE-V5.pdf) · [实施与源码依据](semantic-flow-v5/sources.md) · [下载完整包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/semantic-flow-v5/KV-RoCE-V5.zip)

**V4 · A 正在传，B 快超时了**　[实验方案](semantic-flow-v4/) · [个人学习与动画](semantic-flow-v4/learn/) · [完整材料包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/semantic-flow-v4/KV-urgent-V4.zip) · [讲稿](semantic-flow-v4/talk.md)

**V3 评审稿**　[逐层 KV 传输与语义调度设计](semantic-flow-v3/) · [开测条件](semantic-flow-v3/feasibility.md) · [交互演示与讲稿包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/semantic-flow-v3/KV-semantic-flow-v3.zip) · [独立队列答疑](queue-notes/)

**V2 评审稿**　[逐层 KV 业务语义调度与 RoCE 实验方案](semantic-flow-v2/) · [下载完整实验包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/semantic-flow-v2/KV-semantic-flow-v2.zip)。下方保留原有流级仿真方案。

**建议先看**　[交互导读 index.html](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/index.html)。下载到本地后用浏览器打开。左栏第 04 项是实机基准。页面可离线阅读 6 篇正文、回放 13 个合成场景并切换 3 种策略。外部论文链接需要联网。

[下载完整仿真资料包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/flow-research.zip) · [配套讲稿](../speaker-notes/) · [最小仿真算例与复现步骤](demo.md) · [场景配置](scenarios.json) · [完成时间](timings.csv) · [速率记录](rates.csv)

## 先看方案与实机验证

| 需要的材料 | 阅读入口 |
|---|---|
| 怎样设计实验、校准与评估 | 本页第 4 节的方案草案。合成结果与实测结果分开记录 |
| 如何直接压测昇腾传输引擎 | [实机基准指南](benchmark-guide.md) 包含两端命令、显存估算和验收条件 |
| 论文和开源文件 | [来源与阅读顺序](references.md) · [下载公开参考资料包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/flow-research/Flow-references.zip) |
| 直接看六个关键代码节点 | [项目组 Wiki](../team-wiki/) · [独立讲稿](../speaker-notes/TE-brief.md) |

完整仿真包内打开 `index.html` 查看实机方法与合成实验，打开 `references/index.html` 查阅参考资料。部分原作通过原站下载，目录已标明。当前方案已验证合成案例，真实硬件的校准与双路对照仍待执行。

## 决策摘要

第一阶段要回答两个问题。一是各类传输是否同时有资格发送，二是它们是否真的争用同一资源。建议先搭建**按事件推进的流级模拟器**，在每台机器上显式模拟提交线程、队列与本地搬运资源。再用实机单路和双路小实验校准参数。拥塞控制、PFC 或 ECN 成为解释瓶颈的关键时，才需要包级模拟。

本阶段按业务区分 F1 至 F4，不要求所有传输组成经典 Coflow。优化对象是等待、准入、带宽份额、放置与路径。只有存在下游必须等齐的数据集合，才统计组到齐时间。

## 1　教学拓扑与研究范围

假设两台服务器，每台一张 NPU，一台承担 P，一台承担 D。P 与 D 的端点为卡上 HBM，Store 位于 D 侧主机内存。以下的“跨机”指主要负载字节，省略反向控制消息。HBM 是逻辑端点，是否中转仍需另证。

| 代号 | 有效字节方向 | 什么时候出现 | 第一版资源模型 |
|---|---|---|---|
| F1 | P HBM → D HBM | 批量直传或逐层直传，按实装类选择其中一种 | P 出口、D 入口与两侧设备通道 |
| F2 | P HBM → D 主机 Store | 新的可保存 KV，按有效块和副本触发 | 与 F1 同向的端口候选、D 主机写带宽 |
| F3 | D 主机 Store → P HBM | P 命中前缀后主动读取 | D 出口、P 入口、D 主机读带宽 |
| F4 | D HBM → D 主机 Store | 新增 KV 满足角色和写回条件时 | 先按本地设备互连和主机写带宽处理，若观测到绕网再改路径 |

**本算例不含 D 从 Store 取 KV。** 批量直传由 D 发起 READ 的实现，目标是 P 已注册的 KV 地址。该操作就是 F1，不应额外计成一次 Store 读取。F3 是 P 发起的读取，发起方向和负载方向相反。四类需求并不对应固定的四条 QP 或四条独立网络流。

同一请求的一种先后关系如下。已有前缀与新生成区间按键区分，不能把命中部分和整段新写重复计量。

```text
旧请求已发布的前缀 ── F3 命中读取 ──┐
                                     ↓
                                 P 增量计算
                                  ├── F1 → D 收齐必要 KV → 解码 → F4 条件回写
                                  └── F2 → Store 写入 → 组末提交 → 后续请求可命中
```

这张图是因果关系示意。请求未命中时省略 F3，F2 与 F1 不保证同时开始。若读取与保存对同一条元数据互斥，应分到后续步骤。若模型允许逐层预取或流水重叠，按层的计算依赖释放工作。需要多请求交错才能较自然地观察全部四类操作。

## 2　公开实践对选型的影响

| 来源 | 借鉴点 | 应避免的外推 |
|---|---|---|
| [Mooncake FAST’25 论文](https://www.usenix.org/conference/fast25/presentation/qin)及[公开请求轨迹](https://github.com/kvcache-ai/Mooncake/tree/e5598b0992cc258b06d22f24d875480e8931a28e/FAST25-release) | 用输入输出长度、到达和前缀哈希驱动计算与存储事件 | 轨迹不含真实网络发包或 QP 信息 |
| [SGLang HiCache](https://docs.sglang.io/docs/advanced_features/hicache_design) | 把 P/D 直传和两端缓存作为独立开关，单列 D 的回写策略 | 其存储开关与 vLLM-Ascend 的参数不等价 |
| [P/D-Serve §3.6](https://arxiv.org/pdf/2408.08147#page=9) | 在 Ascend 语境下比较整次与逐层触发，纳入缓存布局、元数据与接收端准备 | 接收侧的布局恢复不能等同于 Mooncake Scatter |
| [Nuska §5–6](https://arxiv.org/pdf/2603.17456v2#page=9) | 研究中集成了 Mooncake，仿真把计算事件和网络事件放到同一时间线，是最贴近本项需求的方法之一 | 不能照抄设备参数、硬件优先级或单输出词元测试床设置 |
| [TokenSim 代码](https://github.com/pku-lemonade/TokenSim/blob/1bdbd99529510497ed9d3078b3d8ae34c2e2d41d/docs/guides/kv-storage.md) | 参考连接器分层与请求到传输计划的接口 | 单次估时不能代替共享带宽计算，要按主机而非 worker 编号判断同机 |
| [NetKV](https://arxiv.org/abs/2606.03910v1)、[SimGrid](https://simgrid.org/doc/latest/Models.html) | 以事件触发重新分配链路份额，多机时考虑接收端和汇聚链路瓶颈 | 仿真参数需要实测校准，不把通用网络模型当作特定网卡 |
| [Mooncake tebench](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/performance/mooncake/tebench.md)与 [NIXL KVBench](https://docs.nvidia.com/nixl/user-guide/benchmarking-nixl/kv-bench/) | 参考准备缓冲、工作负载分类、分离提交开销与批次完成时间的方法 | 基准工具与设备支持另查，不能用 CPU/GPU 数据替代当前 NPU 路径 |
| [HPCC 项目的 ns-3 分支](https://github.com/alibaba-edu/High-Precision-Congestion-Control/tree/9f4be2a9ead8a90e8bf732c66bd758c00e58e5be/simulation) | 只抽查影响结论的短窗口，检查队列和拥塞反馈 | 逐块建 QP 会改变系统行为，不能把每个 KV 块各填一行当作真实复现 |

详细核对见 [Mooncake 工具与轨迹](research-mooncake.md)、[通信仿真与调度](research-network.md)、[连接器代码底稿](connector-audit.md)。源码定位与证据索引见 [connector-lines.json](connector-lines.json)。三个研究方向分别做了源码或原文检查和交叉复核。此处引用项目能力与公开研究方法，不声称复现其性能数字。

## 3　为什么“一 P 一 D 没有竞争”仍待判断

| 观测结果 | 解释候选 | 下一个对照 |
|---|---|---|
| 第二个请求直到首批结束才提交 | 计算未就绪、等待事件、同一发送线程或同一 peer 排队 | 比较 ready、入队、取队、提交起止 |
| 多次提交重叠，但只有一条队列有进度 | 可能共享客户端锁、同步连接、单池任务或服务通道 | 按实例分开记录取锁与持锁时间，比较独立实例 |
| 两条传输都有进度，合计速率仍很低 | 小包、提交间隙、设备拷贝或主机内存限制 | 扫字节大小、提交深度、同机与远端，检查有效数据字节 |
| F1 + F2 会降速，F1 + F3 不明显 | 同向端口是候选瓶颈，反向不一定共享 | 对照收发方向的时间窗和端口上限 |
| F4 开启后 F2 降速，网口未满 | 同机内存、互连或锁争用 | 在同等本机负载下单独测试读写带宽 |

不要仅用两个请求到达时间重叠判断网络并发。要依次验证两份数据已就绪、存在多个在途操作、两者都有进度、共享资源受到约束。适当缩短请求间隔可以用于压力扫描，但不应把两个物理方向强制合并为一条半双工链路。

## 4　方案草案与评审要点

**输入层**　先用尺寸和到达均可控的合成事件，然后接 Mooncake 的三份公开轨迹。此次已复算 39,632 条记录。仅用时间戳、输入输出长度与 512-token 粒度哈希生成请求。按缓存初态、发布、淘汰、过期及实际传输粒度生成有效键。真实每层字节量取缓冲描述，缺数据时明确采用参数化假设。原轨迹没有精确的逐层就绪时间，须由测量或声明的计算模型补齐。

**执行层**　保留请求号、角色、阶段、层、键、片段、批号、提交线程、客户端实例、真实目标节点、收发方向和完成依赖。建模顺序为数据就绪 → 软件排队 → 获得提交名额或锁 → 实际开始 → 共享资源更新进度 → 本次传输结束 → 对象发布或接收确认 → 消费者可用。锁可以覆盖底层等待，禁止把已经包含的时间再加一遍。失败和重试分别记账。对 F1 逐层模式不能默认 D 每到一层立即恢复。

**资源层**　将主机出入端口按方向建模。将设备互连、存储内存带宽、可用提交线程及每实例锁分开。传输需要同时满足路径上的所有容量约束。资源释放、流到达或完成时，先按上一时段的速率更新剩余工作，再重算份额。E2E 模型将新完成的事件反馈给推理调度，避免固定到达与闭环背压相互混淆。

**第一轮策略**　比较按就绪顺序准入、最大最小公平、带权公平、可等待时间短的传输优先。硬件不支持抢占时只在尚未发出的批或分片边界改变顺序。优先级需纳入老化或最低份额，观察 F2/F4 长期积压。F3 命中读可能处于计算关键路径，不预设固定 F1 最高一定最优。

**场景扩展**　先测一个 P 和一个 D，再测多个 P 汇入一个 D、一个 P 分发到多个 D、不同机架共享上行、独立 Store，以及多副本落点。分层触发与整批触发须使用相同的有效字节、算子时间和请求轨迹，区别只来自释放时刻、元数据开销、分批和依赖。实验规模由可测容量决定。

**评价**　记录各流等待、完成、同时在途数、带宽及分方向利用率。业务侧区分 TTFT、相邻 token 等待、按层停顿、截止期达标率、缓存发布时延、回写排空和未完成量。成对重复比较相同输入与初始状态。先以设备可持续吞吐校准，不用额定峰值替代。对未测参数报告敏感性，不承诺固定提升比例。

| 评审节点 | 交付 | 通过条件 |
|---|---|---|
| 口径冻结 | 明确四个方向、两种直传粒度及已选分支 | 对一次样本能够解释字节、触发者和完成点 |
| 校准 | 单路、双路、同向、反向、本地拷贝、空载提交测量 | 区分链路上限与软件供给上限，记录重复测量波动 |
| 仿真验证 | 使用留出的组合负载，对照实测时间线 | 对主要瓶颈排序及重叠区间能给出可复核解释。若超出事先约定误差，暂停策略结论 |
| 策略筛选 | 多拓扑与负载下对比收益和代价 | 明确哪些场景有效、是否增加后台饥饿，决定是否投入包级模拟 |

详细的最小算例、已跑出的数据和限制见 [原型说明](demo.md)。这是方案草案，后续要结合实际调用类、时钟与资源测量再定参数。
