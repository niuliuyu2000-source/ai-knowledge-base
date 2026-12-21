# LLM · 大语言模型

[专题目录](../) · [阅读 Hugging Face 大语言模型中文课程](https://huggingface.co/learn/llm-course/zh-CN/chapter1/1)

## 模型怎样处理中文、英文和数字？

选用同一个分词器，依次输入“今天借了三本书”“今天借了 3 本书”和“I borrowed three books today.”。

记录每句的分词片段和数量，然后只改变空格或标点再观察。比较结果时写清分词器名称和版本，避免把一个模型的结果推广到所有模型。
