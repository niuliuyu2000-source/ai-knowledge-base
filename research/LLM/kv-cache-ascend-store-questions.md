# 第二轮核对 · 从 save_kv_layer 到 Mooncake Store，写入是否经过 RoCE？

> **给核对者的回复要求**
>
> GitHub 仅供只读查阅。请只在收到任务的内部对话中回复，由提问人审核后手动转交。请勿在 GitHub 编辑文件、提交代码、创建 Issue 或 PR、发表评论、填写在线表单或上传附件。请勿将回答、内部材料或配置发送给任何外部服务，也不要把内部信息写进搜索词。
>
> 回复只需给出允许分享的结论。无需粘贴内部代码、完整命令、原始日志、主机名、网络地址、凭据或业务数据。无法披露的项写“无法披露”，查不到的项写“未知”。

本轮只核对链路与版本。请以**预填充端保存一层 KV Cache 到 Store** 为例，逐项判断下面的理解是否正确。暂不展开完整白盒分析，不改配置，不跑压测。

请优先回答 **Q1～Q4**。每个判断尽量区分依据是公开源码、构建记录、部署配置、运行观察，还是推测。有错误时请直接给出正确的名称、顺序或条件。

## 1. 版本能否对上

| 组件 | 本轮比对基线 | 请核对 |
| --- | --- | --- |
| [vLLM](https://github.com/vllm-project/vllm/tree/v0.30.0) | `v0.30.0` | 有无改变 KV 保存入口的适配 |
| [vLLM-Ascend](https://github.com/vllm-project/vllm-ascend/tree/v0.30.0) | `v0.30.0` | 有无改变逐层保存行为的补丁 |
| [Mooncake](https://github.com/kvcache-ai/Mooncake/releases/tag/v0.3.13) | `0.3.13` | 安装包名、完整后缀、构建来源 |
| CANN、HIXL、HCOMM | 待确认 | 哪些组件实际参与这条链路，版本能否对应到公开标签 |

**有一处需要重点核对的版本差异。** [昇腾缓存池指南](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L30-L39) 对逐层功能列出 Mooncake ≥ 0.3.14。[昇腾后端](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L355-L376) 会检查七个会话和范围读写方法是否可调用。[Mooncake v0.3.13 的 Python 绑定](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-integration/store/store_py.cpp#L3030-L3131) 已列出这七个方法。

静态核对 [PyPI 上的 0.3.13 NPU 包](https://pypi.org/project/mooncake-transfer-engine-npu/0.3.13/) 时，Linux 的 aarch64、x86_64 两个 CPython 3.12 构建中都能找到七个方法名。这只说明包内含有对应名称。**请确认目标环境是否通过了逐层接口检查，是否有一次成功写入并提交的记录，是否依赖额外补丁。** 未验证时请保留未知。

## 2. 目前对调用顺序的理解

以下以 `backend=mooncake`、`use_layerwise=true`、具备写入权限的 Worker 为前提。只画一次有效写入的主要步骤。

```text
vLLM 的逐层保存入口
  → AscendStoreConnector.save_kv_layer()
  → KVPoolWorker.save_kv_layer()
  → 记录该层 NPU event，将该层待保存的任务入队
  → KVCacheStoreLayerSendingThread 等待该层 event
  → MooncakeBackend.batch_copy_put()
  → MooncakeBackend._call_layerwise_batch()
  → MooncakeDistributedStore.batch_put_from_multi_buffer_ranges()
  → 若写入远端内存，继续核对 Transfer Engine（TE）及传输后端
```

| 编号 | 当前理解，请指出不适用之处 |
| --- | --- |
| A | [注册表](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/__init__.py#L55-L83) 中，`MooncakeConnectorStoreV1` 与 `AscendStoreConnector` 指向同一个类。`MooncakeConnectorV2` 是 P2P 连接器，`KVConnectorBase_V1` 是接口基类。若使用 `MultiConnector`，请指出负责本次写入的子连接器。 |
| B | [保存入口](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L398-L408) 受保存角色和逐层开关约束。请分别确认 P 端和 D 端的 `kv_role`，是否为 `kv_producer`、`kv_consumer` 或 `kv_both`，以及消费端是否也允许写入。 |
| C | [Worker](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3189-L3211) 可以把同层多个 KV 块的任务一起入队。[发送线程](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1784-L1828) 等该层 event 后，可按块数和字节数分批提交。一次入队可能产生多次 Store 调用。 |
| D | [批量调用](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L369-L407) 的方法名是 `_call_layerwise_batch`，带前导下划线。成功路径还包括会话开始和最终提交。请区分“本层数据可读”“本次范围写入返回”“整个对象提交成功”和“对端可以使用”。 |
| E | [线程创建位置](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L774-L805) 对应具备保存条件的 `KVPoolWorker` 实例。请核实现场是否恰好每个 Worker 进程一个实例、一个逐层发送线程，以及同一卡上是否有多个 Worker。 |

## 3. 数据走哪条路

待验证的业务场景是 P（Prefill，预填充）节点产生 KV，写入 D（Decode，解码）节点上的 Store Segment。这里先把写入远端存储与 D 端后续加载到 NPU 分成两个动作。

```text
P 端 NPU 显存
  → 是否先复制到 P 端 Host 内存？（D2H）
  → 哪个传输后端、哪个网口？是否跨机走 RoCE？
  → D 节点的 Store Segment？实际介质是主存还是其他内存？
  → 本次核对到此为止，D 端后续加载另行确认
```

**为什么先问传输后端？** 同一个 `protocol=ascend`，在 [Mooncake v0.3.13 的传输注册代码](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/multi_transport.cpp#L419-L475) 中可以对应不同构建分支。编译选项决定可用的实现，运行配置和两端拓扑还会影响实际路径。

| 候选分支 | 判断依据与需要核实的边界 |
| --- | --- |
| `AscendDirectTransport` | [官方 NPU 发布脚本](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/.github/workflows/release-npu.yaml#L109-L120) 启用 `USE_ASCEND_DIRECT`。若用同类构建，优先核对 [ADXL / HIXL](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/docs/source/design/transfer-engine/ascend_direct_transport.md) 的实际通道。仅凭类名无法判断 D2H 和 RoCE 是否发生。 |
| `HeterogeneousRdmaTransport` | [异构 RDMA 实现](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/ascend_transport/heterogeneous_rdma_transport/heterogeneous_rdma_transport.cpp) 中可以找到设备到主机的拷贝。还需要确认本次写入是否命中该路径。 |
| `HcclTransport`、`RdmaTransport` 或其他 | 请给出实际名称。普通 RDMA 分支可在 [RdmaContext::poll](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/rdma_transport/rdma_context.cpp#L1461-L1466) 看到 `ibv_poll_cq`。仅看到该符号，无法确定这笔传输由它轮询，或线上使用 RoCEv2。 |

**TE 的作用范围也要单独确认。** [进程内的 global_te](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/utils/mooncake_transfer_engine.py) 提供复用途径。[Store 初始化](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L263-L288) 既可以传入已有引擎，也有独立初始化分支。请确认目标进程的 Store 采用哪一种。

## 4. 请按编号回答

| 编号 | 需要确认的问题 |
| --- | --- |
| Q1 硬件 | P、D 两端卡型号是什么？传输使用 NPU 网口还是主机独立网卡？ |
| Q2 通信库 | CANN、HIXL、HCOMM 各是什么版本？哪些是此次调用实际依赖的组件？ |
| Q3 构建来源 | Mooncake 是官方 `mooncake-transfer-engine-npu`、自行编译还是定制构建？完整版本后缀、逐层接口检查和实际写入情况如何？ |
| Q4 传输路径 | 哪个 Transport 实际处理了这笔写入？有无 D2H，发生在哪一层？跨机 RoCE 和目标 Segment 的位置有何依据？若能确认，请注明 RoCE 版本和 CQ（完成队列）由谁轮询。 |
| Q5 配置 | 请只概括 `use_layerwise`、`backend`、`protocol` 和读写角色。`ASCEND_ENABLE_USE_FABRIC_MEM`、`ASCEND_USE_ASYNC_TRANSFER`、`HCCL_INTRA_ROCE_ENABLE` 是开启、关闭还是未知？`ASCEND_GLOBAL_RESOURCE_CONFIG` 是否为 Store 单独指定了传输协议？只需协议名称，不要贴配置内容。 |
| Q6 并发与完成 | 发送线程的数量按 Worker 实例、进程还是卡统计？Store TE 是独立还是复用？同一发送线程能否在第一批未完成时再提交一批？下游在哪个完成点才可以继续？ |

研究 Coflow 时，需要知道哪些传输必须一起完成。请额外指出一次请求要等齐哪些层或分片。单个发送线程、同时在途的任务数、网卡队列数需要分开确认。

## 5. 内部对话回复模板

每项可以写“正确 / 部分正确 / 需要修正 / 未知”，再附一句依据。能判断到哪一层就写到哪一层，无需为了填满模板做额外测试。

```text
Q1  卡型号与网口 =
Q2  CANN / HIXL / HCOMM =
Q3  包名、版本、构建来源、逐层验证情况 =
Q4  Transport、D2H、RoCE、目标 Segment、CQ =
Q5  连接器、角色和配置摘要 =
Q6  发送线程、TE 复用、在途并发、完成点 =
A～E 需要修正的编号与原因 =
可确认的一条写入路径 =
仍缺证据的环节 =
```

**请在原内部对话中回复，到此结束。无需在 GitHub 留下任何回复或修改。**
