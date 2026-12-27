# LLM · 大语言模型

[专题目录](../) · [阅读 Hugging Face 大语言模型中文课程](https://huggingface.co/learn/llm-course/zh-CN/chapter1/1)

## 模型怎样处理中文、英文和数字？

选用同一个分词器，依次输入“今天借了三本书”“今天借了 3 本书”和“I borrowed three books today.”。

记录每句的分词片段和数量，然后只改变空格或标点再观察。比较结果时写清分词器名称和版本，避免把一个模型的结果推广到所有模型。

## KV Cache 如何跨节点保存和读取？

[逐层保存与多流调度白盒分析](kv-coflow-whitebox/) 从聊天请求追到 Store 批操作和读端等待。含离线代码地图、时序图、技术报告、配套源码和可复核实验。

[CANN 通信专题](kv-coflow-whitebox/cann-topics/) 在原版地图的 S6C 下展开六张时序图，追踪 ADXL、RoCE、发送队列和完成等待，附多流竞争的对照实验建议。

[逐层读写调研页](kv-coflow-whitebox/wiki/) · [Draw.io 总图与离线资料包](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/wiki/KV-Wiki.zip) · [交互式读写时序与源码跟读](kv-coflow-whitebox/store-path/)
