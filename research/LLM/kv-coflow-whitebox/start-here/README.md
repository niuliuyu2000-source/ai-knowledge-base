# 跟着一层 KV 读源码

[下载单页离线导读](https://github.com/niuliuyu2000-source/ai-knowledge-base/raw/refs/heads/main/research/LLM/kv-coflow-whitebox/start-here/KV-guide.zip)　[查看 HTML 文件](KV-guide.html)　[回到 R1 源码地图及报告](../)

下载后解压，双击 **KV-guide.html**。不用另开 R1 地图就能看关键行、白话解释和前后文。离线页默认停在 P29 的 `yield`。点“03 P28 跑模型”就能看到执行接到哪里。想快速了解全程，选“一分钟看主线”。

## 先选一个问题

| 今天想弄清什么 | 导读里点哪里 | 如果只看原版 R1 |
| --- | --- | --- |
| P29 为什么又回到 P28 | 接上 P28 到 P35 → 控制权往返 | S3 第 3、4 步 |
| P30 在哪儿 | 搜 P30，切换 V1 和 V2 | 调用时序 → S3 第 4 步 → 右侧 P30 |
| 从调用模型怎样找到保存入口 | 进入模型 → 定位注意力 → 到保存入口 | S3 第 8 至 12 步。中间的分派由本导读补充 |
| 发送线程到底在等谁 | 谁在等谁 → 关键证据 B06 | S5 第 10 步 |
| 哪一层适合研究 Coflow | Coflow 看哪里 → 怎么分组 → 四个片段 | S7 第 12 步、S5 第 7 步、S6 第 3 步 |
| 哪些话可以用于汇报 | 一页汇报 | S8 和 F4 |

**F1 适合找组件。** 一个框里的 P 编号是源码位置，编号的先后不代表执行顺序。“上下游”还可能涉及跨进程交接、条件和回调。先跟一个问题，找到答案再停。原版覆盖更多分支，本页只展开与这三课有关的位置。

## 第一课　P28 到 P35 之间发生了什么

[Worker 在初始化时选择 Runner](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/worker.py#L510-L516)。选择 V1 时可以把 [P28](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/model_runner_v1.py#L2550-L2609) 和 [P29](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/worker/kv_connector_model_runner_mixin.py#L67-L110) 摆在一起读。

```text
P27  调用已经选好的 Runner
 └─ P28  第 2566 行，进入 with
     ├─ P29  第 80 行绑定这一步的任务，第 90 行 yield，暂停在这里
     ├─ P28  第 2595 行开始执行模型
     │   └─ 模型内部逐层运行，可能在某层调用 P34、P35 和保存入口
     └─ P29  退出 with，执行 finally 的相应收尾逻辑
```

P29 负责管理这一段执行所需的连接器上下文。绑定的是本步任务说明。逐层读取的实际等待要看 [wait_for_layer_load](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3146-L3155)。若选 V2，前向准备看 [P30 的 pre_forward](https://github.com/vllm-project/vllm/blob/ced6857afa0ea7b2e3f0846a62e1394e90f15607/vllm/v1/worker/gpu/kv_connector.py#L66-L91)，无需把它接在 P29 后面。

### 补上模型里面的几跳

以下只用昇腾版 DeepSeek V4 文本模型、即时执行、普通 DSA 后端、有实际词元的分支举例。其他模型或图回放可能走不同入口。阅读时先忽略张量数学。

1. [第 3241 到 3249 行](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/worker/model_runner_v1.py#L3241-L3250) 用 `partial` 先装好参数，再用 `run_model()` 调用模型。
2. [模型按层执行](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/models/deepseek_v4/model.py#L954-L964)。[解码层](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/models/deepseek_v4/model.py#L757-L779) 调用 `self_attn`，[注意力模块](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/models/deepseek_v4/model.py#L639-L668) 再调用 `dsa_attn`。
3. [包装层按注册名调用算子](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/ops/dsa.py#L149-L229)。找第 224、225 行的名字和函数，再回到第 201 或 210 行的 `impl.forward`。具体类取决于[后端选择](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/dsa_v1.py#L263-L277)。
4. 现在才接上 [P34 与 P35](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/dsa_v1.py#L1879-L1928)。它们属于同一个函数。第 1926 行经过 [P36](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/utils.py#L596-L610)、[A07](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py#L398-L408)，最后在 [A08](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3199-L3223) 判断是否需要入队。

**留意提前入队的分支。** 混合块键布局的非循环层可在[读前钩子中登记回调](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3131-L3140)，再由[注意力窗口](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/attention/dsa_v1.py#L2375-L2379)触发[保存任务](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L3020-L3039)。层号已登记时，后面的 A08 会跳过重复入队。

## 第二课　一次等待能证明什么

在普通 RealClient 的有效非空远端内存写入中，先从 [B06 第 4452 行](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4438-L4463) 开始。向上看 [B02 的循环](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1792-L1814)，向下看 [B10 的等待](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L985-L994)。可以确认同一个发送线程跨批要等。再看 [M21 的目标分组](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L65-L99)，批内不同任务仍可能由后端重叠推进。

## 第三课　从消费依赖找 Coflow

先找“哪些数据必须到齐，计算才能继续”，再找“哪些流实际在争用同一资源”。两者不一定是同一组。这里的 [Scatter 请求把 task_group_id 设成 1](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194-L1203)，仅靠这个字段无法区分请求。建议在合批前保留请求阶段和块键的关联，再跟踪目标、完成与读端停顿。

首轮用同量数据对比同一线程分批、同批多片和独立 Worker。先区分事件晚到、软件排队和端口竞争，再决定是否试按组调序。本文没有对目标设备做性能测试。

以上为公开版本的静态教学示例。导读中的时序、算例和测试建议不代表具体部署。
