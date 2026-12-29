# 逐层 KV 传输实验 · 能直接测什么

**建议先做**　跑通一笔跨机 Direct 传输，确认端口和数据方向，再把 Store 的范围读写接入独立测试驱动。两步都可先不启动模型。原生 TENT 另做接口验证，暂不作为传统路径首轮的依赖。

| 要验证的能力 | 可以直接复用什么 | 还缺什么 |
|---|---|---|
| 语义标签是否改变服务顺序 | 随包的 layer_replay.py，在普通电脑用 Python 3.10+ 运行 | 合成数据只能验证策略对照，无法证明设备吞吐 |
| 单批 NPU 到 NPU 的耗时与吞吐 | Mooncake v0.3.13 的 transfer_engine_ascend_direct_perf | 两端具备兼容驱动、CANN、可用 NPU、通信网络及按 Direct 选项构建的程序。仅装 Python 包未必带可执行文件 |
| Store 基本操作 | store_kv_bench.py 的普通读写、批处理及 mixed_rw | 可用 Master 和客户端。工具默认 TCP，先确认目标后端、落点和内存类型，不能用结果替代设备范围读写 |
| 逐层 Store / Load 接口直压 | 已有写会话、范围写、提交、撤销与读会话、范围读、结束接口 | 需编写驱动，按层触发、注册两端缓冲、预置已发布读集、核对每键偏移和实际远端副本 |
| 同一对端两笔独立任务排队 | 原有接口可以分别提交到相同对端 | 先造两笔同时待选的工作，并记录入队、取队、提交、完成。若 A 返回后 B 才到达，池内无从选择 |
| 持续负载、优先级及 RoCE 分类 | 原生 TENT 可作意图与期限参照，传统路径可先在提交前做选择 | 需补持续循环、独立队列和在途预算、标签关联与切换对照。网络结论还需确认实际通道、物理端口、分类计数 |

## 首轮运行顺序

1. 在隔离环境用双端 Direct 示例测试。目标端先运行，发起端按这次监听地址打开段。两端设置相同的块长、批大小和档数，留出足够内存。程序逐档增大块长，每档仅一批，不能用增加档数代替持续时长。
2. 固定内存路径测 Store。只让远端提供存储容量可以减少本地回退。若两端都贡献段，应逐个核对目标段与实际副本。选用已发布的独立对象做读，校验内容、租约和逐项成功状态。
3. 先做同向的两笔工作并让它们在同一个决策点等待，再比较 FIFO、只记标签、按语义放行、故意交换标签。用真实消费依赖打分。分片要能独立放行，不能把同一次提交里的每个地址当成一次重排机会。
4. 判断性能时，失败或超时批不能作为有效吞吐样本。若不能同时观测两笔有进度，先定位软件等待。若没有端口证据，结论限于端到端耗时，不能宣称 RoCE 路径已经跑满。

## 固定源码入口

- Mooncake 的 [Direct 目标构建条件](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/CMakeLists.txt#L51-L55) 与 [单批等待循环](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L227-L271)。
- [Store 压测工具参数](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L53-L89) 与 [逐层范围读写绑定](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3030-L3133)。
- 方案第 08 节给出调用顺序，随包《实机基准》提供双端示例。随包的 Python 回放只在本地计算，没有连接 NPU 或发起网络压测。
