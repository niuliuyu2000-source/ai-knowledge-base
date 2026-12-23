# 从 save_kv_layer 到 RoCE，逐层保存 KV Cache 经过哪些环节？

[LLM 专题](https://github.com/niuliuyu2000-source/ai-knowledge-base/tree/main/research/LLM) · [Coflow 离线实验](https://github.com/niuliuyu2000-source/ai-knowledge-base/tree/main/demos/kv-coflow)

**当前阶段为链路确认。** 先选定一次 KV Cache 保存操作，确认它从哪里发起、写到哪里、何时算完成。下列顺序是待核对的线索。白盒分析的范围和交付要求留到链路确认后再讨论。

## 如果只能回答三个问题

1. **实际启用哪个连接器？** 请给出 `kv_connector` 的准确名称。若为 `MultiConnector`，请列出子连接器，并指出哪个负责这次保存。还想确认 `backend` 和 `use_layerwise` 的取值。
2. **数据从哪里写到哪里？** 例如，预填充节点的 NPU 显存写入另一台机器的主存，或直接传到解码节点的 NPU 显存。请注明同机还是跨机。
3. **凭什么判断这次传输走 RoCE？** 是分析任务指定的目标、配置中选择的传输方式，还是已通过运行观察确认？如果有可公开的协议名称，保留原拼写即可。

## 当前版本基线

| 组件 | 版本 | 仍需区分的内容 |
| --- | --- | --- |
| vLLM | `v0.30.0` | 以公开标签为准，还是有额外适配 |
| vLLM-Ascend | `v0.30.0` | 是否有影响连接器或 Worker 的改动 |
| Mooncake | `0.3.13` | 如方便，补充安装包名和完整版本后缀，是否有逐层接口补丁 |

如果还出现了 `V2`，它具体修饰哪个组件？连接器名称中的版本标记与 Mooncake 软件包版本分开记录。

## 按一次写入核对

```text
vLLM 调用 save_kv_layer
  → AscendStoreConnector
  → pool_worker
  → 发送线程等待 event
  → call_layerwise_batch（函数名待核对）
  → MooncakeDistributedStore
  → 传输引擎与通信库（待确认）
  → 可能经过 RDMA / RoCE
```

| 环节 | 想确认的问题 |
| --- | --- |
| 触发保存 | 保存发生在 Prefill、Decode 还是两者？目标是跟踪逐层写入，还是也包含整批保存和读取？ |
| 连接器 | `kv_role` 是什么？是否指定了 `kv_connector_module_path`？若使用非公开实现，只需说明有无改动。 |
| Worker 和发送线程 | 一次入队的是一层、多个 KV 块，还是多个请求的合批？如果有“单线程”的限制，指每个进程、每个 Worker、每个对端，还是每张卡？ |
| 等待事件 | 哪一方记录 event，哪一方等待？它表示这一层的 KV 已经可以读取，还是前一笔传输已完成？ |
| 逐层批量调用 | 函数准确拼写是 `call_layerwise_batch`、`_call_layerwise_batch`，还是其他名称？最终传给 Store 的方法名是什么？ |
| Store 和 TE | 本次写入落到本地还是远端？TE 是否指 Mooncake Transfer Engine？Store 使用独立的 TE，还是与其他连接器共用？ |
| 昇腾通信库 | “CAM” 是否指 CANN？如已知，卡型号、CANN 版本、通信库名称和 Store 的 `protocol` 分别是什么？ |
| 网卡与完成信号 | 若使用 RoCE，经过 NPU 网口还是主机网卡？要跟踪到提交成功、传输完成，还是另一端能读取整组 KV？ |

## 简短回复模板

知道哪项就填哪项，未知可留空。只使用允许公开的名称、选项和版本号。请勿在公开仓库粘贴内部代码、完整启动命令、原始日志、网络地址、凭据或业务数据。

```text
kv_connector / 子连接器 =
backend / use_layerwise / kv_role =
保存阶段 / 源端 → 目标端 / 同机或跨机 =
RoCE 依据（目标、配置、已观察、未知） =
Mooncake 包名及后缀 / 是否有额外适配 =
V2 所指组件 =
发送线程的范围 / event 表示什么 =
逐层调用名 / Store 方法名 =
TE / 通信库 / protocol =
卡型号 / CANN 版本 / 网口类型 =
希望确认到哪个完成信号 =
```

信息补齐后，先画出这一次保存的路径，分别标明已确认的环节、仍有分支的环节和缺少证据的环节，再决定白盒分析要覆盖哪些代码。
