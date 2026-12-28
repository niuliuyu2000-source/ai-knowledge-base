# Mooncake 实机基准 · 先量一条 NPU 传输路径

**先回答一个问题。** 如果两端已经有数据和接收空间，去掉模型计算的间隔，一批数据通过传输引擎（TE）需要多久？Mooncake 自带的 `transfer_engine_ascend_direct_perf` 可以先测这件事。下面按公开源码说明用法，数值是示例和内存预算，尚无设备实测结果。

## 1　它和 KV 传输有什么关系

```text
业务直传    模型产生 KV → 连接器组织地址 ┐
                                        ├→ TE 提交 → 后端搬运 → 查询批状态
基准测试    预先填充 NPU 缓冲区 → 构造请求 ┘
```

基准程序自己创建 TE，跳过推理、连接器和 Store。发起端与目标端都用 NPU 设备内存。选用同一后端和实际链路时，它最接近 F1 直传的数据搬运部分。它无法复现业务中的 TE 共享、连接器排队、缓存发布或首个 token 的等待时间。

| 想回答的问题 | 用什么测 |
|---|---|
| 一批数据增大时，TE 的有效吞吐量怎样变化？ | 先用原生 Direct 示例做大小扫描 |
| 固定大小能否持续跑满？ | 增加预热和持续循环，按稳定时间窗统计 |
| 两笔独立作业能否同时传？ | 增加可独立跟踪的作业，分别记录提交、进度和完成 |
| F2 写入远端主机内存会怎样？ | 改用已注册的远端主机缓冲，或运行真正的 Store 写入作对照 |

## 2　准备两端，先选对程序

以下命令供已配置昇腾驱动、兼容 CANN 环境及 Mooncake 的 Linux 测试机使用。两端需要可用的 NPU、能互相到达的通信地址、足够的可用显存和主机内存。使用同一版本的程序与运行库，无需加载模型。

- **确认构建目标。** Mooncake v0.3.13-rc1 须启用 TE、`BUILD_EXAMPLES` 和 `USE_ASCEND_DIRECT` 才会生成本例的 Direct 目标。若已有对应的 CMake 构建目录，可在构建目录中运行 `cmake --build . --target transfer_engine_ascend_direct_perf`，随后进入生成的可执行文件所在目录。只有 Python 包时先确认是否另有该程序。
- **区分名称。** `transfer_engine_ascend_perf` 对应另一条 `USE_ASCEND` 构建路径。通用 `tebench` 和 `transfer_engine_bench` 也有各自的参数。本版 Direct 示例定义了 `protocol` 参数，但程序没有读取 `FLAGS_protocol`。仅修改该参数无法切换实际后端。
- **确认测量边界。** 使用两台测试机可以考察跨机传输。只有核实了实际通道和物理端口，才能把结果归到指定的 RoCE 路径上。

## 3　最小写入示例

下面先由 A 写到 B。两端各选一张可用的 NPU，示例使用逻辑编号 0。将 `TARGET_IPV4`、`INITIATOR_IPV4` 分别替换为 B、A 的可达地址，将 `ACTUAL_RPC_PORT` 替换为本次 B 实际监听的数字端口。示例中的本地端口仅作占位。两端的块长、批大小和轮数保持一致，便于按相同下标访问已注册缓冲区。

### 第一步，在 B 启动目标端

```bash
./transfer_engine_ascend_direct_perf \
  --mode=target --metadata_server=P2PHANDSHAKE \
  --local_server_name='TARGET_IPV4:25040' --device_logicid=0 \
  --operation=write --block_size=1048576 --batch_size=4 --block_iteration=4
```

确认 B 初始化和内存注册成功，保持此进程运行。查看目标端这次启动时的 TE RPC 监听地址。`P2PHANDSHAKE` 会选择可用端口，实际端口可能与 25040 不同。重新启动目标端后需要重新确认。该地址用于发现对端，不能由此判定数据从哪个网口发出。

### 第二步，在 A 启动发起端

```bash
./transfer_engine_ascend_direct_perf \
  --mode=initiator --metadata_server=P2PHANDSHAKE \
  --local_server_name='INITIATOR_IPV4:25041' --device_logicid=0 \
  --segment_id='TARGET_IPV4:ACTUAL_RPC_PORT' \
  --operation=write --block_size=1048576 --batch_size=4 --block_iteration=4 \
  --report_unit=Gb
```

A 根据目标端的实际监听地址打开段，先预热，再逐轮提交。等 A 全部结束后可重复执行或结束 B 的目标进程。若要在相同角色下让数据从 B 流向 A，将发起端改为 `--operation=read`。READ 的发起者在 A，字节从 B 返回 A。

## 4　一轮有多少数据，会占多少显存

`block_size` 的单位是字节，表示单个 TE 请求的起始长度。随后每轮长度翻倍。`batch_size` 是每批的请求数。`block_iteration` 是测试的大小档数。独立预热后，每档只传一批。

| 计时轮次 | 单请求 | 每批请求数 | 有效传输量 | 每端为本档分配的设备缓冲 |
|---|---:|---:|---:|---:|
| 1 | 1 MiB | 4 | 4 MiB | 8 MiB |
| 2 | 2 MiB | 4 | 8 MiB | 16 MiB |
| 3 | 4 MiB | 4 | 16 MiB | 32 MiB |
| 4 | 8 MiB | 4 | 32 MiB | 64 MiB |

**本例每端申请约 121 MiB 的设备缓冲。** 程序先申请所有档次的内存。请求的起始地址间隔两个块长，中间留空一块，所以每档申请量是有效字节的两倍。四档加上 1 MiB 预热，共 8 + 16 + 32 + 64 + 1 = 121 MiB。初始化时还逐次使用主机临时缓冲，最大一块为 64 MiB。实际预算要另留运行时、通信库和内存分配开销。

若起始块长为 B、批大小为 N、大小档数为 R，每端设备缓冲申请量为 `B + 2 × N × B × (2^R − 1)`。增加档数会迅速扩大内存需求。想重复测同一个大小，应把档数设为 1 并重复测试，或另加循环。

## 5　什么时候可以相信带宽数字

1. **先看状态。** 排除初始化、注册、提交、预热或查询报错的运行。源码中 `FAILED` 和 `TIMEOUT` 也会结束等待，并可能继续打印吞吐。只统计明确成功、耗时大于零的批次。两端使用相同固定值填充缓冲，原例没有逐字节回读校验，若要验证内容，需另做不同填充值和回读比对。
2. **看计时区间。** 计时从分配批号前开始，到等待批状态结束为止，包含准备请求、提交和等待。有效吞吐量等于成功传输字节数除以这段耗时。示例选 `Gb`，输出为十进制 Gbit/s。默认 `GB` 对应 GB/s，两种数值相差 8 倍。
3. **核对实际路径。** 分别确认 TE 安装并选中了哪个后端、通信端点使用了什么通道。若要认定经过 RoCE，在隔离背景流量后，对齐采样窗口，检查 A 发、B 收的相应物理端口字节增量。端口可能包含协议开销、预热或其他业务。只看模式开关、RPC 端口或程序吞吐都不足以判定真实链路。
4. **看重复性。** 原例每档只有一笔批测量。保持条件一致重复运行，记录中位数和波动。某一档的最高值只能作为候选参照。评估持续带宽需要更长的稳定窗口。

## 6　从单批测量走到流竞争

原例的两个限制很重要。**地址上**，请求跨块留空。**时间上**，提交一批后等待结束，才交下一批。一次提交四个请求也无法证明有四条独立网络流。

| 下一步 | 每次改变一个条件 | 需要留下的证据 |
|---|---|---|
| 固定块长持续发送 | 复用已注册的缓冲，先预热，再固定大小循环一段时间 | 成功总字节、实际时间窗、分时段吞吐及提交空隙 |
| 研究地址布局 | 固定有效字节和批大小，对照原有跨块步长与紧邻排列 | 比较相同传输量下的耗时 |
| 研究提交深度 | 对照一次只有一批在途和允许多批在途。不同在途写使用不重叠的目标区，完成前不复用缓冲 | 在途批数、每批完成时刻、是否减少空隙 |
| 研究多流竞争 | 分别单测 A 流、B 流，再令两者同时发送。每条流单独标识与计量 | 两笔是否同时有进度、合计速率是否接近单路稳定上限、各自完成是否变慢 |

例如两笔工作都已就绪，第二笔却始终等到第一笔结束才提交，应先查软件队列或同步调用。若两笔同时推进、合计速率接近共用端口的可持续上限，并且改变共享路径后干扰减弱，再比较带宽分配策略。这几项是后续实验设计，原生示例没有提供全部控制项。

## 7　源码复核

固定版本为 Mooncake v0.3.13-rc1，提交 `e5598b0992cc258b06d22f24d875480e8931a28e`。下列相对路径以 `mooncake-transfer-engine/` 为根目录。

| 要查的行为 | 源码位置 |
|---|---|
| 是否构建示例、Direct 与 HCCL 两个目标 | `CMakeLists.txt` L95–96、`example/CMakeLists.txt` L41–55 |
| 参数、单位、内存申请和初始化 | `example/transfer_engine_ascend_direct_perf.cpp` L32–78、82–119 |
| 发起端注册、开段与预热 | 同文件 L122–225 |
| 大小翻倍、非连续地址、提交、轮询、计时 | 同文件 L227–271 |
| 目标端注册与等待、角色选择 | 同文件 L283–370 |
| 握手端口与 Ascend 后端选择 | `src/transfer_engine_impl.cpp` L121–155、206–234 和 `src/multi_transport.cpp` L459–471 |
| Direct 的执行器、分发器与通信调用 | `src/transport/ascend_transport/ascend_direct_transport/` 下的 `ascend_direct_transport.cpp` L140–161、`transfer_executor_base.cpp` L97–104、272–285、`sync_transfer_executor.cpp` L74–95 |

公开原文可查 [Direct 使用说明](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/docs/source/design/transfer-engine/ascend_direct_transport.md#L17-L43) 和 [测试循环](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-transfer-engine/example/transfer_engine_ascend_direct_perf.cpp#L227-L271)。
