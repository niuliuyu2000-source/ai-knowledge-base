# 一次 KV 写入如何影响推理等待

[项目组 TE 时序与核心代码](team-wiki/)　·　[三分钟讲稿](speaker-notes/TE-brief.md)　·　[Flow 方案与实机基准](flow-research/)　·　[参考资料目录](flow-research/references.md)

当一个请求在取队、等 NPU、写入范围或发布对象时，其他请求能不能前进？本研究从 vLLM 的聊天接口出发，对照 vLLM-Ascend 和 Mooncake 的公开实现，追踪到传输后端与读端恢复。

**先看 B06。** 在使用普通 RealClient、有效非空范围且提交成功的路径上，[Store 等待当前批操作](https://github.com/kvcache-ai/Mooncake/blob/e5598b0992cc258b06d22f24d875480e8931a28e/mooncake-store/src/client_service.cpp#L4438-L4462)。同一发送线程随后才能执行下一次范围调用。批内任务、其他 Worker 和计算线程仍可能推进。单线程现象不足以证明网卡无法并行。

[下载离线学习包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/KV-study-r1.zip)　[下载配套源码包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip)　[发布版本与校验值](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/tag/kv-coflow-whitebox-r1)

## 从这里开始

| 想做什么 | 打开 | 读法 |
| --- | --- | --- |
| 第一次接触系统 | [离线源码地图](index.html) | 下载后用浏览器打开，先点“学习路线”。网页不需要服务和依赖。GitHub 文件预览只显示源码 |
| 做一次短汇报 | [15 页汇报 PDF](KV-brief.pdf) | 第 6 页讲批次等待，第 10 页讲锁，第 11 至 13 页讲对照实验 |
| 系统学习与评审 | [51 页报告 PDF](KV-analysis.pdf) 或 [可编辑 Word](KV-analysis.docx) | 第 2 页有目录，第 18 至 19 页追踪 Store 到 TE，第 34 至 38 页核对 20 处锁及同步机制 |
| 修改图或单独引用 | [Draw.io 图源](KV-flow.drawio) 或 [SVG 与图源压缩包](KV-maps.zip) | 12 张调用时序图和 4 张专题关系图，均可在离线网页中查看 |
| 复算分批行为 | [320 组分批记录](batch-cases.csv) 与 [离线复核工具](recheck.py) | 这是隔离函数结果，不代表硬件性能 |

![F1 系统边界与候选数据路径](maps/F1.svg)

## 建议的两条阅读路线

**跟一次请求。** 先读 [S1](maps/S1.svg) 的请求接入与输出，再看 [S2](maps/S2.svg) 如何计算命中和分配块。用 [S0](maps/S0.svg) 补充初始化条件。沿 [S3](maps/S3.svg)、[S4](maps/S4.svg)、[S5](maps/S5.svg) 追踪层事件、Store 会话和批操作。最后看 [S7](maps/S7.svg) 的读端和 [S9](maps/S9.svg) 的异常收尾。保存到 Store 与后续命中可以发生在不同请求中。

**研究流竞争。** 先读 [F2 数据位置](maps/F2.svg) 和 [F3 执行与等待](maps/F3.svg)，再看 [S8 并发交错](maps/S8.svg)。选定后端后，分别核对 [S6 Ascend Direct](maps/S6.svg)、[S6R 标准 RDMA](maps/S6R.svg) 或 [S6C 通信库对照](maps/S6C.svg)。最后读 [F4 优化实验](maps/F4.svg)，按相同输入与目标对照同线程分批、同批多片和独立 Worker。

![S5 Store 提交与等待](maps/S5.svg)

在网页中按 `/` 搜索函数、文件或编号。可以从 B02 跟到 B06 和 B10，查看同一线程在哪里等，再看 M21 的目标分组和 B15 的消费端事件。实线、虚线和颜色区分调用、交接、等待、返回及条件。图中纵向间距不表示实测耗时。

## 独立复核

[可机读的源码位置、路径关系与图示步骤](source-index.json) 可直接交给独立复核者。编号关联到固定提交和行号。相邻关系可能是直接调用、队列交接、条件路径或参考库对照，不能全部当成直接调用。建议先独立检查线程选择、批次等待、锁的持有范围和读取完成条件，再读报告核对。需要反馈时请只在原对话中回复，不在公开仓库填写环境数据。

将学习包解压，保持 `index.html`、`recheck.py` 和 `batch-cases.csv` 同目录。把另行下载的 `source-review-r1.zip` 放在它们旁边，在该目录打开 PowerShell。用 Python 3.10 及以上版本运行，无需安装第三方库。

```powershell
python -B -X utf8 recheck.py source-review-r1.zip
python -B -X utf8 recheck.py source-review-r1.zip --batch-test
```

默认命令比对 77 个文件中的 276 处行段摘要、定位词和固定提交链接。第二条命令另外核对源文件摘要，只执行原始分批静态方法，复算 320 组输入和 4 个边界检查。它不会加载推理框架。完整源码包自带的 `verify.py` 另做 9 个 Git 目录树和首批 59 处位置的检查。摘要相符不能代替独立审阅。

## 结论的适用范围

- 研究基线是 [vLLM v0.30.0](https://github.com/vllm-project/vllm/tree/ced6857afa0ea7b2e3f0846a62e1394e90f15607)、[vLLM-Ascend v0.30.0](https://github.com/vllm-project/vllm-ascend/tree/c09d3e20b9c45c80b34ae3781440d90904a44023) 与 [Mooncake v0.3.13-rc1](https://github.com/kvcache-ai/Mooncake/tree/e5598b0992cc258b06d22f24d875480e8931a28e)。该 RC 与正式标签指向同一提交。相同源码可以构建出不同后端。
- HIXL、HCOMM、Runtime v9.1.0 仅供对照。没有将任何特定设备、驱动、端口、D2H 或 RoCE 路径当作已观测事实。
- 两发两收的收益是理想模型推演。七组优化实验没有在目标设备执行。研究背景可查 [Varys](https://www.mosharaf.com/wp-content/uploads/varys-sigcomm14.pdf) 与 [CoflowSim](https://github.com/coflow/coflowsim)。
- 源码归档保持上游内容。各组件遵循原许可及声明，见 [许可文件](licenses/) 和各上游仓库。昇腾组件用于相应平台的软件开发与对照研究。
