# 第四轮核对 · P/D 直传与 Store 是否共用 TE，RDMA 在哪一层执行？

> **只读查阅，只在收到任务的内部对话里回复。** 不要向 GitHub 或其他外部平台写入答案、提交文件、评论、创建 Issue 或 PR，或上传附件。由提问人审核后自行转述允许分享的结论。
>
> 请只依据已有且获准查阅的资料。无需改代码、改配置、安装、重启或压测。不要复制内部代码、原始配置、日志、实例地址、设备标识或业务数据。可用“相同 / 不同 / 未知 / 无法披露”回答。只能读源码时请明确标记，保留运行状态为未知。

## 优先回答的三个问题

1. **如何组合？** 普通直传、逐层直传和 Store 是同一进程装配的三个子连接器，还是“普通直传 + Store”和“逐层直传 + Store”两种方案？P（预填充端）和 D（解码端）是否不同？
2. **谁共享引擎？** 在同一个 Worker 进程内，直传与 Store 最终拿到的底层 Transfer Engine（TE）是否为同一实例？请特别核对 Store 创建时实际走了哪个分支。
3. **谁执行 RDMA？** 各路径最终选中哪种 Transport？若为 Ascend Direct，能否继续确认具体通信引擎、端点、通道与 RDMA 实现？

每项请注明依据是公开源码、构建记录、有效配置还是已有运行观察。以下为公开版本中的候选路径，请独立核查。若版本不同，优先指出影响判断的差异。

## A　连接器装配与一次请求的实际执行

- **A1** 顶层是否解析为 `AscendMultiConnector`？请分 P、D 列出实际启用的子连接器及创建顺序。普通名称 `MooncakeConnector` 对应 vLLM 原生类、Ascend V1、V2/Pull，还是其他实现？有无模块覆盖？只给允许分享的公开类名或类别。
- **A2** 同一请求中，两种直传能否都执行？哪端发出控制消息，哪端发起 TE 的 READ 或 WRITE？Store 写、Store 读、直传分别由什么条件触发？若已装配但没有提交，请说明停在哪个条件。
- **A3** 是否存在共享缓存槽的等待？请区分 Store 的 `block_key` 与 `gva`。另请区分顺序调用保存钩子和实际传输时间重叠。

公开源码可查 vLLM `multi_connector.py` L185–190、227–250、411–430，Ascend `ascend_multi_connector.py` L73–99、153–165、179–224。Ascend V1 `mooncake_connector.py` L1957–1976、逐层 `mooncake_layerwise_connector.py` L1011–1026 均有清除 `do_remote_prefill` 的逻辑。请核对它们是否处理同一个请求状态。

## B　进程内 global_te 与 Store 的真实选择

- **B1** 每种直传调用的是模块级 `global_te`，还是自行创建 TE？请在同一进程内比较底层引擎身份，只报相同或不同。跨进程分别判断，不需要任何原始指针、端口或进程编号。
- **B2** 创建 Store 后端时，FabricMem 条件是否生效？全局资源配置此时为空还是非空？是否由直传默认 QoS、Store 的 QoS 或其他初始化步骤写入？请核查生效顺序，不能只看启动前配置。
- **B3** `store.setup` 是否传入已有引擎？C++ 的 `Client::Create` 最终复用还是新建？若只确认了 Python 调用，请把 C++ 实例身份标为待证。若引擎独立，两侧协议是否也分别配置？

公开源码可查 Ascend `mooncake_transfer_engine.py` L11–43，V1 L2196–2197、V2/Pull `base_worker.py` L153、逐层 L1247–1248。vLLM 原生 `mooncake_connector.py` L948–971 则自行创建 TE。Ascend `kv_transfer/utils/utils.py` L18–42 和 `mooncake_backend.py` L132–177、196–206、263–288 可核对 QoS 写入与 Store 选路。Mooncake `store_py.cpp` L2215–2225、`client_service.cpp` L1115–1129 可核对底层实例。

## C　Transport、线程与等待

- **C1** 对普通直传、逐层直传、Store 读写分别判断是否启用传统 TE 或 TENT，最终选中 `AscendDirectTransport`、`HeterogeneousRdmaTransport`、`RdmaTransport`、`HcclTransport` 或其他实现。是否有本地拷贝旁路？
- **C2** 若走 Ascend Direct，实际用默认线程池还是按引擎排队？是否使用 Buffer Pool？同步还是异步执行器？请区分 `ASCEND_USE_ASYNC_TRANSFER` 未设置和已设置为 0，公开版本的这处判断检查变量是否存在。
- **C3** 两类工作是否共享后端实例、线程池、客户端锁、连接和物理端口？请逐项判断。若有运行观察，能否区分同时就绪、同时在途、同时有字节进度？若无法重叠，最早阻塞在哪一步？

公开源码可查 Mooncake `multi_transport.cpp` L421–432、459–471、581–588，`ascend_direct_transport.cpp` L156–161，`slice_dispatcher.cpp` L34–78、109–160，`transfer_executor_base.cpp` L97–104、135–138。

## D　ADXL 以下的通信实现

- **D1** 可披露的版本或代际是否与公开参考一致？分别确认设备系列、CANN、HIXL、HCOMM。若不便给出型号，只说明是否适用下列分支。
- **D2** 若经 ADXL，具体使用 HixlEngine、CommEngine、FabricMemEngine 还是其他实现？端点为 Host 还是 Device？底层协议是否确认是 RoCE？请分直传与 Store 作答。
- **D3** 若称“自有 RDMA 实现”，具体指 Mooncake 的 RDMA 后端、HCOMM 的设备侧实现、HNS 扩展库，还是另有实现？能确认到通道创建、QP 选择、工作请求投递、门铃或哪一处完成信号？请给出最后可核验的一步。只有源码分支时，无需猜测实际活跃 QP 数或物理网络流数。

公开源码可查 HIXL `engine_factory.cc` L41–61、`endpoint.cc` L203–221，HCOMM `src/base_comm/resources/endpoint_pairs/channels/channel.cc` L40–70。请区分 Host RoCE、AICPU RoCE 与 V2。仅匹配 `TransportDeviceIbverbs` 的路径再查 `transport_device_ibverbs.cc` L767–796、837–861、1392–1404 以及 `dlhns_function.cc` L39–55。

## 内部对话简答模板

公开参考版本为 vLLM 与 vLLM-Ascend v0.30.0、Mooncake v0.3.13-rc1、HIXL 与 HCOMM v9.1.0。请先答 A1、B3、C1，其他项可按证据补充。

```text
依据范围与版本差异 =
A　P / D 子连接器及顺序、同一请求实际执行的路径 =
B　同一 Worker 内哪些 TE 相同、Store 复用或新建、QoS 对顺序的影响 =
C　各路径的后端、分发方式、同步方式、最早等待点 =
D　实际引擎、端点、协议、RDMA 实现及最后可确认的一步 =
仍缺的最小证据 =
```

**请在原内部对话结束回复，不要将答案或任何内部信息写回 GitHub。**
