# AI 技术知识库

用中文记录 AI 技术调研、代码示例和实验。每篇笔记从一个具体问题出发，列出参考来源、验证方法和仍然存在的疑问。

**快速入口**　[AI 基础设施互动课](courses/ai-infra/) · [基础知识速查](courses/ai-infra/reference.md) · [每日调研](daily/) · [专题研究](research/) · [代码示例](examples/) · [学习资料](resources/)

## 从一个问题开始

| 我想了解 | 阅读入口 |
| --- | --- |
| 从一条提问到多卡推理，GPU 和网络怎样协作？ | [大模型推理与网络调度 · 8 课离线互动](courses/ai-infra/) |
| 在哪里查 KV Cache、PD 分离、RDMA 和 Coflow？ | [288 个中英文词条](courses/ai-infra/reference.md) · [26 条公式与算例](courses/ai-infra/reference.md#equations) |
| 哪些任务适合让模型自己决定下一步？ | [AI Agent · 智能体](research/AI-Agent/) |
| 怎样判断一个回答有可靠的原文依据？ | [RAG · 检索增强生成](research/RAG/) |
| AI 应用怎样发现和调用外部工具？ | [MCP · 模型上下文协议](research/MCP/) |
| 模型怎样处理中文、英文和数字？ | [LLM · 大语言模型](research/LLM/) |

## 动手实践

**[单线程如何调度多条 KV Cache 数据流](demos/kv-coflow/)**　用 48 组离线仿真，比较端口忙碌比例、请求等待时间和数据依赖。附交互网页、Python 代码和结果表。

- [代码示例](examples/) 按 Python、Java 和 JavaScript 分类。
- [实验项目](demos/) 记录实验步骤、预期结果和实际观察。
- [实用工具](tools/) 收录可重复使用的小工具及使用说明。
- [提示词](prompts/) 提供可以直接复制的调研和复核提示词。

写第一篇笔记时，可以复制[每日调研模板](daily/template.md)。浏览资料时，可以从[四个主题的原始资料](resources/)开始。
