# 从业务意图到 RoCE 的源码定位与可摘抄代码

**建议先读 S01 → S02 → S04 → S09。** 这四处分别说明传统请求有哪些字段、TENT 已经提供什么、兼容入口是否赋值、昇腾后端最终把什么交给通信库。

版本为 Mooncake v0.3.13（`e5598b0992cc258b06d22f24d875480e8931a28e`）、vLLM-Ascend v0.30.0，以及 HIXL、HCOMM v9.1.0 的公开参考源码。每个链接指向固定提交。下列代码块逐段保留原文，行号标在块外。摘抄时请保留仓库、文件和行号。片段依赖所在函数的上下文。**实验设计**段落说明拟改内容，不代表已有功能。

| 需要回答的问题 | 阅读位置 |
|---|---|
| 两条方案是否要重新发明一套字段？ | S01–S04。先定业务含义，传统路径补载体，TENT 复用已有字段 |
| 上层最早在哪里知道哪一层、哪个请求？ | S05–S06。沿任务、会话、有效键、范围跟到提交 |
| 语义会在哪一步被忽略或合并？ | S04、S08、S09。转换、相邻合并、后端按段和方向分组 |
| 怎样证明改变了网络服务？ | S10。区分软件放行顺序与通道、队列和物理端口证据 |
| 哪个工具可以直接做哪项对照？ | S11。比较同一基准在两种后端的实际赋值 |

## S01　传统 TE 的请求和范围能表达什么

**传统 TransferRequest 的完整定义**　[Mooncake · L60–75](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transport/transport.h#L60-L75)

`mooncake-transfer-engine/include/transport/transport.h`

```cpp
    struct TransferRequest {
        enum OpCode { READ, WRITE };

        static constexpr uint64_t kNoTaskGroup = 0;

        OpCode opcode;
        void *source;
        SegmentID target_id;
        uint64_t target_offset;
        size_t length;
        int advise_retry_cnt = 0;
        // Per-request transport pin, TENT only.
        int transport_hint = 0;
        // Adjacent requests in a group may be scheduled as one unit.
        uint64_t task_group_id = kNoTaskGroup;
    };
```

读这段时先看操作、地址、目标段和长度。它能表达一次搬运。重试、指定传输后端和合组各有专门字段。仅凭这份结构无法区分两笔同大小 READ 中哪笔阻塞当前计算。

**Store 交给 TE 的范围描述**　[Mooncake · L137–148](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine.h#L137-L148)

`mooncake-transfer-engine/include/transfer_engine.h`

```cpp
    struct ScatterTransferRange {
        TransferRequest::OpCode opcode;
        std::string remote_segment;
        uint64_t remote_base_offset;
        size_t remote_size;
        void* local_buffer;
        size_t local_capacity;
        std::span<const size_t> local_offsets;
        std::span<const size_t> remote_offsets;
        std::span<const size_t> lengths;
        std::function<void(size_t, const Status&)> on_fragment_complete;
    };
```

这里有片段完成回调。回调解决结果归属，未提供在提交前按业务紧迫性排序的字段。

- 直传批接口实际填入的字段和提交入口　`mooncake-integration/transfer_engine/transfer_engine_py.cpp` [Mooncake · L605–617](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L605-L617)、[Mooncake · L621–627](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/transfer_engine/transfer_engine_py.cpp#L621-L627)
- 带通知的调用按批登记，在完成检查路径上发送　`mooncake-transfer-engine/include/transfer_engine_impl.h` [Mooncake · L162–188](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine_impl.h#L162-L188)、[Mooncake · L349–366](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/include/transfer_engine_impl.h#L349-L366)

**实验设计。** 路线 A 可以先在 Worker 侧记录每批的业务类别并在调用前控制准入。如需在 TE 内调度，再增加可选的上下文参数及向下传递规则。复用已有调用时保持旧接口行为，不挪用通知、组号或地址。

## S02　原生 TENT 已经定义哪些语义

**原生 C++ 的意图枚举与请求结构**　[Mooncake · L122–153](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/common/types.h#L122-L153)

`mooncake-transfer-engine/tent/include/tent/common/types.h`

```cpp
enum class IntentType : int {
    INTENT_UNSPEC = 0,
    FOREGROUND_GET,
    BACKGROUND_PREFETCH,
    MIGRATION,
    CHECKPOINT,
    WEIGHT_LOADING,
    STAGING_INTERNAL,
};

struct Request {
    enum OpCode { READ, WRITE };
    OpCode opcode;
    void* source;
    SegmentID target_id;
    uint64_t target_offset;
    size_t length;
    int priority =
        PRIO_HIGH;  // Request priority (PRIO_HIGH, PRIO_MEDIUM, PRIO_LOW)
    std::optional<std::string>
        policy_name;  // Optional: bind to specific policy by name
    TransportType transport_hint =
        UNSPEC;  // UNSPEC = follow policy; otherwise pin this request to the
                 // name transport.
    // Optional SLO deadline as an absolute steady_clock timestamp in
    // nanoseconds. 0 = no deadline (default), behaves exactly as today.
    // When set, the engine emits an observability-only feasibility metric
    // (MLU = actual transfer time / available window) on completion; it does
    // not yet drive any admission or scheduling decision. See RFC #2519.
    uint64_t deadline_ns = 0;
    IntentType intent_type = IntentType::INTENT_UNSPEC;
};
```

| 字段 | 业务侧必须补的决策 |
|---|---|
| `intent_type` | 将按需读映射到 FOREGROUND_GET，预取映射到 BACKGROUND_PREFETCH。该枚举没有专门的逐层直传或缓存回写项，不能假装它们就是某种 GET |
| `priority` | 明确由谁赋予实际优先级。默认 PRIO_HIGH 不会自动区分两个业务 |
| `deadline_ns` | 本地单调时钟域中的绝对纳秒时刻。跨进程转发前先核对时钟域。预算必须扣掉已经消耗的时间，0 表示未指定截止期 |
| `policy_name` | 可选策略名，需要和实际加载的策略一致。仅填写一个名字不能证明命中了策略 |
| `transport_hint` | 选路约束，不代表业务紧迫度 |

**实验设计。** 两条路线共用同一套业务定义。层号、组号、分片归属、尝试次数、下游等待关系等保留在上层记录。只有调度所需的信息需要下沉。路线 B 优先复用上述字段。

**注释与行为要分开核对。** 这里关于 deadline 只做观测的注释不能涵盖全部可选配置。S08 的执行代码同时显示了可选的截止期队列。没有打开对应开关的提交不能按该队列解释。

## S03　原生 Python 可以设置哪些字段，C 接口又有哪些

**原生 Python 绑定直接暴露的属性**　[Mooncake · L375–382](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/python/pybind.cpp#L375-L382)

`mooncake-transfer-engine/tent/src/python/pybind.cpp`

```cpp
        .def_readwrite("target_id", &Request::target_id)
        .def_readwrite("target_offset", &Request::target_offset)
        .def_readwrite("length", &Request::length)
        .def_readwrite("priority", &Request::priority)
        .def_readwrite("transport_hint", &Request::transport_hint)
        .def_readwrite("policy_name", &Request::policy_name)
        .def_readwrite("deadline_ns", &Request::deadline_ns)
        .def_readwrite("intent_type", &Request::intent_type);
```

- 构造器对各字段赋值和默认值　`mooncake-transfer-engine/tent/src/python/pybind.cpp` [Mooncake · L342–368](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/python/pybind.cpp#L342-L368)

**此版本 C 请求结构**　[Mooncake · L35–48](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/include/tent/transfer_engine.h#L35-L48)

`mooncake-transfer-engine/tent/include/tent/transfer_engine.h`

```c
/* IMPORTANT: callers MUST zero-initialize this struct
 * (e.g. `tent_request_t r = {0};`). transport_hint relies on
 * UNSPEC == 0 for the no-hint default. */
struct tent_request {
    int opcode;
    void* source;
    tent_segment_id_t target_id;
    uint64_t target_offset;
    uint64_t length;
    int priority;       /* Request priority (0=HIGH, 1=MEDIUM, 2=LOW) */
    int transport_hint; /* TRANSPORT_UNSPEC=follow policy, else pin transport */
};

typedef struct tent_request tent_request_t;
```

- C 请求转换到 C++ 的实际赋值　`mooncake-transfer-engine/tent/src/transfer_engine_c.cpp` [Mooncake · L207–223](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transfer_engine_c.cpp#L207-L223)、[Mooncake · L232–250](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transfer_engine_c.cpp#L232-L250)

原生 Python Request 可以填上述业务字段。此版 C 请求只显式包含优先级和传输提示，以及基本搬运字段。C 结构按要求清零后 priority 为 0，在该定义下对应 HIGH。项目中调用普通批接口的 Python 代码也不会自动变成使用原生 TENT Request 的代码。

**实验设计。** 先用原生 TENT 的可用接口设置非默认值，在选路和实际分派点核对同一个条目。要测自有封装，必须另外记录封装后的有效字段。将未传字段、显式高优先级和未识别意图区分记账。

## S04　传统 API 切换到 TENT 的第一个断点

**兼容提交在构造原生请求时复制了什么**　[Mooncake · L642–657](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L642-L657)

`mooncake-transfer-engine/src/transfer_engine.cpp`

```cpp
Status TransferEngine::submitTransfer(
    BatchID batch_id, const std::vector<TransferRequest>& entries) {
    if (use_tent_) {
        std::vector<mooncake::tent::Request> requests;
        for (auto& item : entries) {
            mooncake::tent::Request req;
            req.opcode = (mooncake::tent::Request::OpCode)(int)item.opcode;
            req.length = item.length;
            req.source = item.source;
            req.target_id = item.target_id;
            req.target_offset = item.target_offset;
            req.transport_hint =
                mooncake::tent::c_to_transport_hint(item.transport_hint);
            requests.push_back(req);
        }
        auto status = impl_tent_->submitTransfer(batch_id, requests);
```

此处拷贝了搬运字段和 transport_hint。这里没有把上层业务标签写入 S02 中的意图、优先级、截止期和策略名，因此开启兼容分支后，仍可能全部按默认值进入 TENT。

**Scatter 展开为传统请求的现场**　[Mooncake · L1194–1203](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1194-L1203)

`mooncake-transfer-engine/src/transfer_engine.cpp`

```cpp
                requests_.push_back(TransferRequest{
                    .opcode = range.opcode,
                    .source =
                        static_cast<char*>(range.local_buffer) + local_offset,
                    .target_id = *segment_handle,
                    .target_offset = range.remote_base_offset + remote_offset,
                    .length = length,
                    .task_group_id = 1,
                });
                request_fragments_.emplace_back(range_index, fragment_index);
```

- 批量范围请求在 TENT 与传统后端之间的分流　`mooncake-transfer-engine/src/transfer_engine.cpp` [Mooncake · L1212–1224](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L1212-L1224)
- 带通知的适配分支　`mooncake-transfer-engine/src/transfer_engine.cpp` [Mooncake · L667–688](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transfer_engine.cpp#L667-L688)

**实验设计。** 路线 B 若继续使用原有 Store，至少要分别跟踪两次转换。第一次在每个范围或片段生成传统请求时，记录业务映射。第二次在适配层把该映射写入原生 Request。另一种方法是提供原生 TENT 实验入口，作为不经过适配器的对照，不能据此声称 Store 全链路已经通过。

## S05　逐层直传从哪里保留业务意图

- 先看 SendTask 和 TransferMeta 的结构　`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` [vllm-ascend · L133–154](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L133-L154)、[vllm-ascend · L157–162](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L157-L162)
- 当前层任务创建和进入发送队列的位置　`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` [vllm-ascend · L2001–2009](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L2001-L2009)、[vllm-ascend · L2039](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L2039)
- 发送线程取任务后进入传输逻辑　`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` [vllm-ascend · L284–290](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L284-L290)

**按会话合并地址时的关键循环**　[vllm-ascend · L527–538](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L527-L538)

`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py`

```python
            for layer_name in layer_names:
                src_list, dst_list, length_list = self.get_transfer_meta(
                    send_task,
                    req_id,
                    req_meta,
                    layer_name,
                    layer_group_idx,
                )
                session_meta[session_id].src.extend(src_list)
                session_meta[session_id].dst.extend(dst_list)
                session_meta[session_id].length.extend(length_list)
            session_meta[session_id].req_ids.append(req_id)
```

- 这段循环外面还按请求与会话归组　`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` [vllm-ascend · L518–526](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L518-L526)

**最终交给普通批写的参数**　[vllm-ascend · L554–559](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L554-L559)

`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py`

```python
        for session_id, transfer_meta in session_meta.items():
            if len(transfer_meta.src) > 0:
                req_start_time = time.perf_counter()
                ret = self.engine.batch_transfer_sync_write(
                    session_id, transfer_meta.src, transfer_meta.dst, transfer_meta.length
                )
```

一轮循环可以扩展多个地址，却只追加一次请求编号。示例中，若第一个请求贡献两对地址、第二个贡献一对，就形成三个描述符和两个请求编号。按位置一一配对会漏掉一项或错配。

**实验设计。** Connector 判断用途与消费依赖，Worker 在扩展地址数组前后记录起止下标。以会话、层、来源请求、描述符区间和尝试号关联，必要时先将紧急批和后台批分开。发送完成后仍按原来的来源汇总结果。

## S06　逐层 Store 为什么要在过滤、切批、展开三个位置保留关联

- 范围元数据、层任务和加载任务　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py` [vllm-ascend · L1305–1313](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py#L1305-L1313)、[vllm-ascend · L1338–1362](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/metadata.py#L1338-L1362)
- 按完整对象大小启动会话　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py` [vllm-ascend · L2517–2536](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2517-L2536)、[vllm-ascend · L2631](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L2631)

**写入前只保留有效键对应的条目**　[vllm-ascend · L1790–1796](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1790-L1796)

`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`

```python
        active_indices = [index for index, key in enumerate(req_meta.keys) if key in self._active_put_keys]
        active_keys = [req_meta.keys[index] for index in active_indices]
        if active_keys:
            self.sync_save_events[layer_id].synchronize()
            active_buffers = [req_meta.all_buffers[index] for index in active_indices]
            active_sizes = [req_meta.all_sizes[index] for index in active_indices]
            active_offsets = [req_meta.all_offsets[index] for index in active_indices]
```

**字节拆片和按键切批是两个动作**　[vllm-ascend · L780–799](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L780-L799)

`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py`

```python
                packet_size = max_transfer_bytes if max_transfer_bytes > 0 else size
                for packet_offset in range(0, size, packet_size):
                    split_buffers.append(buffer + packet_offset)
                    split_sizes.append(min(packet_size, size - packet_offset))
                    split_offsets.append(offset + packet_offset)
            normalized_buffers.append(split_buffers)
            normalized_sizes.append(split_sizes)
            normalized_offsets.append(split_offsets)

        rows_per_batch = max_transfer_blocks if max_transfer_blocks > 0 else max(1, row_count)
        return [
            (
                keys[start:end],
                normalized_buffers[start:end],
                normalized_sizes[start:end],
                normalized_offsets[start:end],
            )
            for start in range(0, row_count, rows_per_batch)
            for end in [min(start + rows_per_batch, row_count)]
        ]
```

用一个 8 MiB 键举例，把字节上限设为 4 MiB 可以把这个键的一段缓冲拆成两个片段，但两片仍可能在同一行、同一次调用里。要有两次独立的放行机会，需有两次独立调用或在更下层提供重排边界。

- 写入循环与组末提交　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` [vllm-ascend · L1798–1811](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1798-L1811)、[vllm-ascend · L1819–1825](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L1819-L1825)
- 读取循环、失败块与异常清理时设置事件　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py` [vllm-ascend · L2091–2114](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2091-L2114)、[vllm-ascend · L2151–2161](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/kv_transfer.py#L2151-L2161)
- 后端把层操作转换成会话 API　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` [vllm-ascend · L378–434](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L378-L434)
- Python 绑定的真实参数　`mooncake-integration/store/store_py.cpp` [Mooncake · L3030–3070](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3030-L3070)、[Mooncake · L3075–3131](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3075-L3131)
- 每个有效内存副本和片段展开为写范围，再整批提交和等待　`mooncake-store/src/client_service.cpp` [Mooncake · L4419–4428](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4419-L4428)、[Mooncake · L4442–4456](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4442-L4456)
- 读路径指定 READ，使用源偏移　`mooncake-store/src/client_service.cpp` [Mooncake · L4342–4345](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4342-L4345)、[Mooncake · L4354–4367](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4354-L4367)
- 传输后仍需检查租约　`mooncake-store/src/real_client.cpp` [Mooncake · L5581–5598](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L5581-L5598)

**实验设计。** 有效键过滤用原行号回溯。行内拆片保留键、层、偏移和长度，切批后记录本批的条目区间。再按副本展开时分别保留归属。写会话的发布、读租约和消费可用时刻独立核对。

## S07　路线 A 的调度位置，哪些地方仍能改变顺序

- 传统批与范围入口最后进入三参数提交，先选后端，再按实例提交　`mooncake-transfer-engine/src/multi_transport.cpp` [Mooncake · L125–132](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L125-L132)、[Mooncake · L144–147](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L144-L147)、[Mooncake · L155–163](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L155-L163)、[Mooncake · L177–184](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L177-L184)、[Mooncake · L199–209](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/multi_transport.cpp#L199-L209)

**默认分发器的一次入队**　[Mooncake · L71–78](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L71-L78)

`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp`

```cpp
    for (auto slice : slice_list) {
        seg_to_slices[{slice->target_id, slice->opcode}].push_back(slice);
    }
    auto *executor = transfer_executor_;
    auto contexts = local_engine_contexts_;
    auto *pool = thread_pool_.get();
    for (auto &[key, slices] : seg_to_slices) {
        pool->enqueue([executor, contexts, moved_slices = std::move(slices)] {
```

这个局部映射只在本次调用中按段和读写方向分组。已经进入队列的两个独立调用不会因此自动合并。只有一个组时，当前调用只产生一个池任务。

- 默认回调与按引擎队列的另一分支　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp` [Mooncake · L98–99](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L98-L99)、[Mooncake · L109–123](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L109-L123)、[Mooncake · L151–160](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/slice_dispatcher.cpp#L151-L160)
- 池任务内再按对端引擎名分组，逐组处理本地或远端路径　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` [Mooncake · L607–615](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L607-L615)、[Mooncake · L669–683](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L669-L683)

**传统 Direct 的同步执行器**　[Mooncake · L63–76](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp#L63-L76)

`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/sync_transfer_executor.cpp`

```cpp
    std::vector<adxl::TransferOpDesc> op_descs;
    op_descs.reserve(slice_list.size());
    for (const auto* slice : slice_list) {
        adxl::TransferOpDesc op_desc{};
        op_desc.local_addr = reinterpret_cast<uintptr_t>(slice->source_addr);
        op_desc.remote_addr =
            reinterpret_cast<uintptr_t>(slice->ascend_direct.dest_addr);
        op_desc.len = slice->length;
        op_descs.emplace_back(op_desc);
    }

    auto status =
        engine->TransferSync(target_adxl_engine_name.c_str(), operation,
                             op_descs, params_.transfer_timeout);
```

此处向 ADXL 下调时，描述符主要填本地地址、对端地址和长度。操作方向作为外层参数传入。只有选中同步执行器才适用。

**实验设计。** 首轮区分两个改造点。若下一批还未能提交，先在 Worker 排队和已就绪批之间选取。若两笔已经同时进入后端，才验证按有效业务类分组、重排尚未发出的任务。显式保留原先的完成计数、失败通知和缓冲生命周期。

## S08　路线 B 的合并、选路和截止期队列

### 先合并，再按合并结果选路

- 此版默认开启 merge_requests，prepareSubmit 先合并、后选路，再给原任务记录映射　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L347](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L347)、[Mooncake · L1551–1579](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1551-L1579)、[Mooncake · L1582–1595](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1582-L1595)

**相邻合并的第一部分条件**　[Mooncake · L1327–1343](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1327-L1343)

`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp`

```cpp
    auto can_merge = [](const Item& last, const Item& curr) {
        if (last.req.opcode != curr.req.opcode ||
            last.req.target_id != curr.req.target_id) {
            return false;
        }
        // Mixed transport_hint inside one batch must not be merged.
        if (last.req.transport_hint != curr.req.transport_hint) {
            return false;
        }
        if (!last.boundary.source_key || !curr.boundary.source_key ||
            !last.boundary.target_key || !curr.boundary.target_key) {
            return false;
        }
        if (last.boundary.source_key != curr.boundary.source_key ||
            last.boundary.target_key != curr.boundary.target_key) {
            return false;
        }
```

- 排序还参考目标偏移和源地址。合并还要求长度不溢出、源和目标地址均紧邻　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L1316–1325](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1316-L1325)、[Mooncake · L1344–1359](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1344-L1359)

**合并后保留的请求**　[Mooncake · L1364–1377](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1364-L1377)

`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp`

```cpp
    MergeResult result;
    for (const auto& item : items) {
        if (merged_items.empty() || !can_merge(merged_items.back(), item)) {
            merged_items.push_back(item);
        } else {
            merged_items.back().req.length += item.req.length;
        }
        result.task_lookup[item.orig_idx] = merged_items.size() - 1;
    }

    result.request_list.reserve(merged_items.size());
    for (const auto& item : merged_items) {
        result.request_list.push_back(item.req);
    }
```

**需要单独验证的风险。** 这段判断没有比较 priority、policy_name、deadline_ns 或 intent_type。若同批两笔请求满足其他全部条件，第二笔可能只增加排序后首项的长度，未以独立意图参与后续调度。原任务仍有查找映射，但这与独立排序是两件事。这里是静态分支判断，尚未测得运行中的合并结果。

**实验设计。** 在相同操作、相同目标段、相同提示、匹配的注册缓冲边界下，分别构造双端地址连续和不连续的请求。交换高低优先级所对应的地址，比较合并开启、关闭以及业务同类分批三种情况。记录合并前后条目数和有效意图。若后续需要同时保留各类的独立调度权，先同类分批，或将经授权的有效调度属性纳入合并条件。

### 指定策略名与按意图匹配是不同的判定

- 旧选路分支由 use_legacy_transport_selection 决定。选择器模式将请求语义放入选路上下文　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L404–412](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L404-L412)、[Mooncake · L1141–1144](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1141-L1144)、[Mooncake · L1189–1196](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1189-L1196)、[Mooncake · L1221–1222](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L1221-L1222)

**指定策略名时的提前返回**　[Mooncake · L390–397](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp#L390-L397)

`mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp`

```cpp
bool TransportSelector::matchesPolicy(const SelectionPolicy& policy,
                                      const SelectionContext& context) const {
    // If context specifies a policy_name, only match that exact policy with
    // matching segment type
    if (context.policy_name.has_value()) {
        return context.policy_name.value() == policy.name &&
               policy.segment_type == context.segment_type;
    }
```

**未提前返回时检查优先级和意图**　[Mooncake · L439–451](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp#L439-L451)

`mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp`

```cpp
    // Check priority constraint: exact match required
    if (policy.priority.has_value()) {
        if (context.priority_level != policy.priority.value()) {
            return false;
        }
    }

    // Policies without an intent filter retain the historical catch-all
    // behavior. Intent-specific policies require an exact match.
    if (policy.intent_type.has_value() &&
        context.intent_type != policy.intent_type.value()) {
        return false;
    }
```

- 按配置顺序取第一条匹配策略。注释说明选择结果中的 SL/TC 用于诊断，具体 QP 池还要由相应后端消费　`mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp` [Mooncake · L525–548](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transport_selector.cpp#L525-L548)

测试按意图选路时，先不指定 policy_name，并把具体意图规则排在通用规则之前。指定策略名时，此匹配函数直接检查名字和段类型，不能假设还会逐项检查下方的意图过滤条件。策略匹配本身也不等于队列已重新排序。

### 截止期排序需要入口、开关和可供选择的待发任务

- enable_runtime_queue 与 runtime_queue/deadline_aware 默认均为 false。还要检查 owner 类型、staging 和入队条件　`mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp` [Mooncake · L352–363](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L352-L363)、[Mooncake · L2004–2033](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/transfer_engine_impl.cpp#L2004-L2033)

**截止期排序和默认 FIFO 的实际分支**　[Mooncake · L193–208](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L193-L208)

`mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp`

```cpp
        if (limits_.deadline_aware) {
            const uint64_t key = deadlineKey(owner.request.deadline_ns);
            auto pos = std::upper_bound(
                fifo_.begin(), fifo_.end(), key,
                [this](uint64_t k, QueueOwnerId id) {
                    auto it = owners_.find(id);
                    uint64_t d =
                        (it == owners_.end())
                            ? std::numeric_limits<uint64_t>::max()
                            : deadlineKey(it->second.request.deadline_ns);
                    return k < d;
                });
            fifo_.insert(pos, owner_id);
        } else {
            fifo_.push_back(owner_id);
        }
```

- 预测丢弃和优先级提升有额外条件，第一轮只比较放行顺序　`mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp` [Mooncake · L234–247](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/runtime/admission_queue.cpp#L234-L247)
- TENT 原生 RDMA 工作线程可选的带宽仲裁，需要候选切片和可用的带宽估计　`mooncake-transfer-engine/tent/src/transport/rdma/workers.cpp` [Mooncake · L471–513](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/rdma/workers.cpp#L471-L513)

若所有任务一到达就能立即发出，队列没有重排机会。在相同资源上安排两个以上独立就绪单元，记录入队、获准、提交和完成，逐项比较。原生 RDMA 工作线程的策略不能直接作为下一节 Ascend 后端的证据。

## S09　TENT 已有 Ascend Direct，实现缺口落在哪一段

**TENT 的 Ascend 分支如何接住 Request**　[Mooncake · L261–278](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L261-L278)

`mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp`

```cpp
    std::map<SegmentID, std::map<Request::OpCode, std::vector<HixlTask *>>>
        seg_to_tasks;
    for (auto &request : request_list) {
        hixl_batch->task_list.push_back(HixlTask{});
        auto &task = hixl_batch->task_list[hixl_batch->task_list.size() - 1];
        uint64_t target_addr = request.target_offset;
        task.target_addr = target_addr;
        task.request = request;
        task.status_word = TransferStatusEnum::PENDING;
        task.transferred_bytes = 0;
        seg_to_tasks[task.request.target_id][task.request.opcode].push_back(
            &task);
    }
    for (auto &[seg_id, op_to_tasks] : seg_to_tasks) {
        for (auto &[opcode, tasks] : op_to_tasks) {
            startTransfer(seg_id, opcode, tasks);
        }
    }
```

此处复制了完整请求。若上游字段已正确设置并在 S08 的合并阶段得到保留，这里仍有机会读取。当前分组键取目标段和操作码。同一个组内有多笔请求时，仍须区分“保存了意图”和“按意图决定分组和执行”。

**HIXL 调用边界**　[Mooncake · L344–358](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L344-L358)

`mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp`

```cpp
    auto op = (opcode == Request::WRITE) ? hixl::WRITE : hixl::READ;
    std::vector<hixl::TransferOpDesc> op_descs;
    op_descs.reserve(tasks.size());
    for (auto &task : tasks) {
        hixl::TransferOpDesc op_desc{};
        op_desc.local_addr = reinterpret_cast<uintptr_t>(task->request.source);
        op_desc.remote_addr =
            reinterpret_cast<uintptr_t>(task->request.target_offset);
        op_desc.len = task->request.length;
        op_descs.emplace_back(op_desc);
    }
    hixl::Status hixl_ret;
    hixl::TransferReq req_handle;
    hixl_ret = hixl_->TransferAsync(hixl::AscendString(remote_hixl.c_str()), op,
                                    op_descs, hixl::TransferArgs(), req_handle);
```

传给 HIXL 的每个描述符只在此处填入地址和长度，方向由外层操作参数确定。这里走 TransferAsync。不能将 S07 同步执行器的线程等待机制直接搬过来，也不能仅由这一处调用推断硬件一定并发。

**实验设计。** 先在进入后端时记录请求的有效意图，验证 S08 的放行顺序。若在上层已经解决了关键层等待，可先保留原后端。若仍需要分通道，再在这里试验按有效类别拆组、选择经核验的通道，并维持原请求的完成对应关系。异步提交、实际完成和错误回收分别计时。

## S10　业务意图如何与网络服务分类核对

- P/D 初始化可写入进程资源配置　`vllm_ascend/distributed/kv_transfer/utils/utils.py` [vllm-ascend · L18–27](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/utils/utils.py#L18-L27)、[vllm-ascend · L41–42](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/utils/utils.py#L41-L42)
- 逐层直传先注入 QoS 再取得进程内引擎　`vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py` [vllm-ascend · L1247–1249](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_layerwise_connector.py#L1247-L1249)
- Store 也能写入配置，初始化分支还可能改变引擎复用　`vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py` [vllm-ascend · L160–177](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L160-L177)、[vllm-ascend · L196–206](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L196-L206)、[vllm-ascend · L263–288](https://github.com/vllm-project/vllm-ascend/blob/c09d3e20b9c45c80b34ae3781440d90904a44023/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L263-L288)
- C++ 收到已有 TE 时复用，否则由客户端自建　`mooncake-store/src/client_service.cpp` [Mooncake · L1114–1129](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L1114-L1129)
- 传统 Ascend Direct 按引擎角色解析资源配置　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp` [Mooncake · L159–182](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/utils.cpp#L159-L182)
- 传统 Direct 初始化 ADXL 时处理 RDMA 流量类别与服务等级　`mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp` [Mooncake · L192–212](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L192-L212)、[Mooncake · L248–252](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L248-L252)、[Mooncake · L272–277](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/src/transport/ascend_transport/ascend_direct_transport/transfer_executor_base.cpp#L272-L277)
- TENT Ascend 初始化 HIXL 时也处理这些选项　`mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp` [Mooncake · L170–207](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/tent/src/transport/ascend/ascend_direct_transport.cpp#L170-L207)

**HIXL 创建通道前的字段赋值**　[hixl · L1201–1208](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/hixl_cs_client.cc#L1201-L1208)

`src/hixl/cs/hixl_cs_client.cc`

```cpp
  ChannelDesc channel_desc{};
  channel_desc.remote_endpoint = remote_endpoint_;
  channel_desc.tc = tc_;
  channel_desc.sl = sl_;
  channel_desc.channel_type = ChannelType::kClient;
  channel_desc.channel_index = channel_index;
  channel_desc.qos = global_config_.Qos().value_or(kQosDefault);
  ret = local_endpoint_->CreateChannel(channel_desc, channel_handle, timeout_ms);
```

- 检查 RoCE 协议时填写 roceAttr.tc 和 roceAttr.sl，另有通用 qos　`src/hixl/cs/endpoint.cc` [hixl · L55–64](https://github.com/hicann/hixl/blob/c12f9a56ab66299f62adb7f1f3f34d92e725e856/src/hixl/cs/endpoint.cc#L55-L64)
- 非 V2 AICPU RoCE 分支把 TC、SL 放入机器参数并初始化传输对象　`src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc` [hcomm · L274–283](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L274-L283)、[hcomm · L303](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L303)、[hcomm · L327–329](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/base_comm/resources/endpoint_pairs/channels/aicpu/aicpu_ts_roce_channel.cc#L327-L329)
- 具体实现创建队列对后调用 SetQpAttrQos　`src/legacy/ascend910/platform/resource/transport/host/transport_ibverbs.cc` [hcomm · L666–680](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/resource/transport/host/transport_ibverbs.cc#L666-L680)
- 继续向下提交队列对的 TC、SL　`src/legacy/ascend910/platform/common/adapter/adapter_hccp.cc` [hcomm · L2441–2455](https://github.com/hicann/hcomm/blob/4ca1db912ce02a5f5075849a3fa3faaf731bdd60/src/legacy/ascend910/platform/common/adapter/adapter_hccp.cc#L2441-L2455)

**实验设计。** 按业务标签改变软件准入、初始化不同通道和证明物理端口实际分类，这三件事各自验收。切换配置时保持实例数、队列对数量和负载不变，避免把新增资源的收益计作标签收益。观察通道类型、QP 选择、分类计数和对应时窗的端口字节数。不要从 priority 或 qos 的数字直接推算硬件服务等级。

## S11　用什么工具验证每一段

**传统 tebench 的两个语义实参**　[Mooncake · L388–395](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/te_backend.cpp#L388-L395)

`mooncake-transfer-engine/benchmark/te_backend.cpp`

```cpp
double TEBenchRunner::runSingleTransfer(uint64_t local_addr, uint64_t target_id,
                                        uint64_t target_addr,
                                        uint64_t block_size,
                                        uint64_t batch_size, OpCode opcode,
                                        uint64_t deadline_ns,
                                        IntentType intent_type) {
    (void)deadline_ns;
    (void)intent_type;
```

**原生 TENT 基准中的请求赋值**　[Mooncake · L474–485](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/tent_backend.cpp#L474-L485)

`mooncake-transfer-engine/benchmark/tent_backend.cpp`

```cpp
        Request entry;
        entry.opcode = opcode == READ ? Request::READ : Request::WRITE;
        entry.length = block_size;
        entry.source = (void*)(local_addr + block_size * i);
        entry.target_id = target_id;
        entry.target_offset = target_addr + block_size * i;
        entry.transport_hint = transport_hint_;
        entry.deadline_ns = deadline_ns;
        entry.intent_type = intent_type == IntentType::INTENT_UNSPEC
                                ? intent_type_
                                : intent_type;
        requests.emplace_back(entry);
```

- 对非 TENT 模式使用截止时间或非默认分组意图的参数限制　`mooncake-transfer-engine/benchmark/main.cpp` [Mooncake · L335–361](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/main.cpp#L335-L361)
- DRAM 及不同设备内存分配分支。先核实测试工具能否使用目标 NPU 缓冲　`mooncake-transfer-engine/benchmark/tent_backend.cpp` [Mooncake · L121–160](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/benchmark/tent_backend.cpp#L121-L160)
- Direct 示例预分配、跳块、逐档提交、等待和计时　`mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp` [Mooncake · L153–164](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L153-L164)、[Mooncake · L227–270](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L227-L270)
- Store 的通用读写方式、缓存池与并发参数　`mooncake-store/benchmarks/store_kv_bench.py` [Mooncake · L53–84](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L53-L84)、[Mooncake · L558–580](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L558-L580)、[Mooncake · L667–688](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L667-L688)、[Mooncake · L835](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/benchmarks/store_kv_bench.py#L835)
- 放置偏好和实际副本描述　`mooncake-integration/store/store_py.cpp` [Mooncake · L1922–1934](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L1922-L1934)、[Mooncake · L1952–1991](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L1952-L1991)、[Mooncake · L3135–3146](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-integration/store/store_py.cpp#L3135-L3146)
- 读取可能优先本地副本。不贡献存储段与注册测试缓冲是不同操作　`mooncake-store/src/real_client.cpp` [Mooncake · L416–432](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L416-L432)、[Mooncake · L906](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L906)、[Mooncake · L974–982](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L974-L982)、[Mooncake · L1072](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/real_client.cpp#L1072)

- 裸 TE 单批带宽用 Direct 示例。每轮倍增单项大小，按给定批量只提交一次，超时或失败样本必须排除并单独统计。
- 普通对象读写可先用 Store 基准。逐层主实验要在 S06 的范围接口上补独立驱动，验证落点及层完成条件。
- 原生 TENT 的意图实验可按 S03、S08 对照。先核对后端实际收到什么，再验证字段是否改变服务顺序。保持操作、大小和放行窗口相同，另设错标与无策略对照。
