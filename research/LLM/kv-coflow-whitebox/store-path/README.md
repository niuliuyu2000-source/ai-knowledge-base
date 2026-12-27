# KV Cache 读写时序与源码跟读

[下载离线版 ZIP](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/store-path/KV-path.zip)　·　[单页文件](KV-path.html)　·　[Wiki 调研页与 Draw.io 总图](../wiki/)　·　[源码包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip)

解压后本地打开 KV-path.html。网页内置源码片段和行号，无需联网。点击外部原文或资料链接时才访问网络。

| 入口 | 阅读重点 |
|---|---|
| 全程简图 | 比较副本在 P、D 或独立节点时的流量方向 |
| 一轮计算 | 用三个块和两个模型层观察分批与按层写入 |
| P 写入、D 读取 | 按阶段核对传输、等待、锁和实际分支条件 |
| 源码跟读 | 先读每个方向的 15 个关键位置，再展开本路径中的源码交接 |
| 概念讲解 | 区分 key、对象、副本和范围。切换队列对数量，比较逻辑流和队列 |
| Coflow | 用单端口示例理解数据依赖与并发条件 |

示例采用 vLLM 和 vLLM-Ascend v0.30.0、Mooncake v0.3.13-rc1、HIXL 和 HCOMM v9.1.0。用例、缓冲大小和时间为教学设定，未对特定硬件作性能归因。具体行号与提交见 [evidence.json](evidence.json)。
