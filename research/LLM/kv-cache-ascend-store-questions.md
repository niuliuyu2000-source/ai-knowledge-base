# 第三轮核对 · 逐层保存 KV 时，发送线程要等到哪一步？

> **只读查阅，请只在收到任务的内部对话里回复。** 请勿向 GitHub 或其他外部平台写入回答、编辑文件、发起提交、创建 Issue 或 PR、评论或上传附件。回复由提问人自行审核和转交。
>
> 只需提供允许分享的判断。请勿粘贴内部代码、完整配置、命令、日志、镜像地址、网络地址、凭据或业务数据。没有运行环境就写“仅能查源码”，查不到就写“未知”，不便提供就写“无法披露”。无需安装、改配置、运行压测或额外申请权限。

## 先回答这三个问题

本轮聚焦一次从预填充节点（P）向 Mooncake Store 写入一层 KV 的操作。请先说明判断依据来自公开源码、构建记录、运行观察还是推测。下文使用公开版本作对照，不预设任何部署采用了哪条分支。

1. **看的是同一份代码吗？** 请确认 vLLM、vLLM-Ascend、Mooncake 的公开版本或最接近的公开标签。Mooncake 来自官方 NPU 包、镜像预装包、自行编译，还是未知？相关代码有额外修改吗？只说有、无或未知即可。
2. **一次写入实际走哪个传输后端？** 若有现成证据，请区分 `AscendDirectTransport`、`HeterogeneousRdmaTransport`、`HcclTransport`、`RdmaTransport` 或其他实现。若只能看到候选分支，请明确停在哪一层。
3. **同一发送线程能否连续交出两批任务？** 请核对下面 A、B 两项。尤其区分“同一批内的多个块同时在途”和“上一批还在传，发送线程已经开始提交下一批”。

## 四个容易读错的地方

请按 A～D 回复“相符 / 有差异 / 证据不足”。若有差异，优先指出差异来自哪个公开版本、哪个判断条件或哪一个函数，不需要提供内部源码。

### A　哪一个线程处理 Mooncake 的逐层范围写入？

公开版 vLLM-Ascend `v0.30.0` 将 Mooncake 的逐层数据路径标为 `block_key`。第 780 行用 `or` 同时判断 `block_key` 和 `gva` 两种条件。允许保存时，两者都进入第 782 行，创建 `KVCacheStoreLayerSendingThread`。第 808 行创建的 `KVCacheStoreKeyLayerSendingThread` 位于后续的 `elif`。

请核对所读版本的分支条件。实际处理 `batch_copy_put` 的线程是哪一个？“一个发送线程”的范围是每个有保存能力的 Worker 实例、每个进程还是每张卡？若只有源码，请只判断实例级别。

[后端声明](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_layerwise.py#L27) · [线程选择条件](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L774-L823) · [线程内部按任务分流](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1875-L1895)

### B　范围写入返回和对象提交有什么区别？

以写入远端内存副本、成功且非空的批次为例。请逐项检查下面的理解。

| 时点 | 公开源码中的线索 |
| --- | --- |
| 开始会话 | `_start_layerwise_put_keys` 调用 `batch_put_start`，发生在逐层范围写入的处理函数之外。 |
| 本层可以开始传 | 发送线程等待本层 NPU event，再分批调用 `batch_copy_put`。 |
| 一次范围写入返回 | `RealClient::batch_put_from_multi_buffer_ranges` 调用 `BatchTransferWriteRanges`。后者在 `SubmitScatter` 后执行 `operation->wait()`，等待此次传输操作结束并检查各项结果。 |
| 对象提交 | 到最后一层或组内最后一层时，对仍有效的键调用 `batch_commit`。失败的键有撤销路径。 |

如果认为 `batch_copy_put` 只等待受理，请说明在所读路径中，哪一个调用使发送线程能在该批传输结束前返回。还请区分写端对象提交与读端开始使用 KV 的条件。若读端也按层加载，请核对 `wait_for_layer_load`。若为整批异步加载，再核对 `finished_recving`。

[会话开始](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2517-L2527) · [逐层保存与提交](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1770-L1835) · [Store 调用](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-store/src/real_client.cpp#L5806-L5817) · [写入等待](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-store/src/client_service.cpp#L4442-L4462) · [TE 等待循环](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transfer_engine.cpp#L987-L993) · [按层读取](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3147-L3156) · [整批异步读取](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3660-L3665)

### C　配置在哪一层生效？Store 是否复用传输引擎？

- `ASCEND_ENABLE_USE_FABRIC_MEM` 在昇腾后端和 Mooncake 自建传输引擎（TE）的初始化中均有读取点。前者比较值是否为 `1`，后者在相应分支检查环境变量是否存在。请区分“未设置”和“设置为 0”，再确认是否走到该分支。
- `HCCL_INTRA_ROCE_ENABLE` 和 `ASCEND_GLOBAL_RESOURCE_CONFIG` 中的协议描述都可能影响 RoCE 模式判断。`agent_mode` 也会参与分发器选择。请指出哪个条件影响当前操作，有无实际走 RoCE 的依据。
- 依据 Store 初始化时是否传入已有引擎，区分复用 `global_te` 和单独初始化。若只有配置名称，先保留两种可能。

[昇腾后端配置](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L193-L207) · [引擎复用分支](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L263-L288) · [Store 自建引擎](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-store/src/client_service.cpp#L833-L851) · [RoCE 模式](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L185-L214) · [分发器与内存模式](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/ascend_direct_transport.cpp#L156-L195)

### D　跨机写入能确认到哪里？

请把以下判断分开回答。若无法判断，就停在已有证据的位置。

- P 端 NPU 的数据是否先复制到主机内存（D2H）？若有，是哪个模块负责？
- 接收目标能否确认为解码节点（D）上的 Store Segment？数据落在主存、设备内存，还是未知？
- 能否区分 NPU 网口与主机网卡？RoCE 是期望路径、配置选择还是已观察到的路径？
- 如果走标准 RDMA 实现，`WorkerPool::performPollCq` 会调用 `RdmaContext::poll`。如果走 ADXL，能否找到对应的完成通知或完成队列（CQ）轮询位置？不要把标准 RDMA 分支的轮询代码直接套到 ADXL。

[传输后端选择](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/multi_transport.cpp#L419-L475) · [异构 RDMA 的一次 D2H](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/ascend_transport/heterogeneous_rdma_transport/heterogeneous_rdma_transport.cpp#L59-L93) · [RDMA 轮询线程](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/rdma_transport/worker_pool.cpp#L552-L600) · [CQ 轮询入口](https://github.com/kvcache-ai/Mooncake/blob/v0.3.13/mooncake-transfer-engine/src/transport/rdma_transport/rdma_context.cpp#L1461-L1465)

## 版本和环境信息，有现成记录才补充

| 项目 | 公开资料提供的参照 | 需要补充的最少信息 |
| --- | --- | --- |
| vLLM 和 vLLM-Ascend | 两者均以 `v0.30.0` 为比对起点 | 版本是否接近，是否改过上述分支 |
| Mooncake | [公开标签](https://github.com/kvcache-ai/Mooncake/tags) `v0.3.13-rc1` 与 `v0.3.13` 指向同一提交 `e5598b0`。相同源码仍可编译出不同后端 | 公开版本后缀、包来源、已知的传输后端 |
| 硬件与角色 | 以一个有保存权限的 Worker 为例 | 卡的公开型号、`kv_role`、`use_layerwise` 和 `backend`。消费端写入时补充 `consumer_is_to_put` |
| CANN | [README](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/README.md#L73) 列出 9.1.0，[缓存池兼容表](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L1582-L1588) 列出最低要求，[910B](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/Dockerfile#L17) 和 [A3](https://github.com/vllm-project/vllm-ascend/blob/v0.30.0/Dockerfile.a3#L18) 构建文件使用 9.2.1 基础镜像 | 若知道版本，注明来自构建记录、镜像说明还是实际运行环境。只有仓库时可写“运行版本未知” |
| HIXL 和 HCOMM | 通信库有独立源码。应用仓库未检索到符号时不能据此判断是否加载 | 如已知，只需给版本或可参考的公开标签。未知可跳过 |

## 内部对话回复模板

每项给一句判断和依据即可。若只有公开代码，优先答 A、B，其他项允许写未知。

```text
可查资料范围（源码 / 构建记录 / 配置 / 运行观察） =
版本、包来源、硬件与角色（允许分享的部分） =
A 线程选择、实例范围 =
B 一批何时返回、下一批何时能发、对象何时提交 =
C 实际生效的配置、TE 复用情况 =
D 实际传输后端、D2H、网口、目的地、完成信号 =
能确认的最后一步 =
仍有分歧的地方及最小补充证据 =
```

**请在原内部对话中结束回复，不要将答案或任何内部信息写回 GitHub。**
