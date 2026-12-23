# AI 基础设施入门 · 互动课

[知识库首页](../../) · [第 1 课源文件](lesson-01.html) · [进阶实验](../../demos/kv-coflow/)

## 第 1 课　按下发送后，AI 怎样回答？

**零基础，约 15 分钟。** 试着问一句“今天下雨了，出门带什么？”。从这条消息出发，看看模型如何选出“带上雨伞。”，再试试哪种改动能让回答更早出现。

**[下载第 1 课](https://github.com/niuliuyu2000-source/ai-knowledge-base/raw/refs/heads/main/courses/ai-infra/lesson-01.html)** 后，双击 `lesson-01.html`，用浏览器打开即可。若看到源码，打开[文件页](lesson-01.html)，点击右上方的 **Download raw file**。只需要这一个文件，无需安装 Python、下载模型或登录服务。

![第 1 课实际画面。请求从手机到达服务器，回答按词元返回。](lesson-01-preview.png)

### 先猜，再点一下

1. **跟踪消息**　按“发送消息”，看到第一个词元就暂停。它在哪一步出现？
2. **文字变成数字**　切换两套分词规则。原文不变，输入长度会变吗？
3. **预测下一步**　把雨天换成雪天，观察候选词元，点四次按钮完成回答。
4. **认识 GPU**　点选 CPU、GPU 和显存，区分调度、计算与存储。
5. **复用计算结果**　走到第 4 轮，比较复用 KV 和每轮重算时，多少位置要重新计算。
6. **测量等待时间**　让第 3 个词元晚到 100 毫秒，看看首词元延迟和平均间隔分别怎样变化。
7. **分工与传输**　先把预填充和解码分开，再给三条网络流中的一条加速。哪种做法能让解码更早开始？
8. **课后挑战**　完成 5 道题。答错时可以回看对应实验，再返回原题。

页顶提供 26 个中英文词条和分节资料。答题记录只保留在当前页面，刷新会清空。所有交互在本地完成，只有打开资料链接时才需要联网。

<details>
<summary>做完实验后，核对三个容易混淆的结果</summary>

- 8 个输入词元续写 4 个词元。只统计同一层新算键和值的位置，每轮重算合计 38 次，复用缓存合计 11 次。这些数字不能直接换算成性能提升倍数。
- 默认例子里，第一个词元在 96 毫秒到达。给第 3 个词元额外增加 100 毫秒等待后，首词元时间不变，总时间从 186 变为 286 毫秒。此时三个间隔是 30、130、30 毫秒。
- 三份数据同时开始传，用时 10、20、30 毫秒，必须收齐。只把第三条流的带宽翻倍，三份分别用时 10、20、15 毫秒。最后轮到第二条流决定整组何时完成。

</details>

### 接着学什么

当前已发布第 1 课。建议后续依次学习注意力与上下文、GPU 与显存、连续批处理与分页管理、PD 分离、设备间通信、Coflow 调度和系统优化。已经熟悉基础概念的读者可以直接进入[共享端口上的 KV Cache 多流调度实验](../../demos/kv-coflow/)。

### 资料与适用范围

课程讲解常见的自回归文字生成过程。词元切分、编号、向量、候选概率、设备分工和计时均为教学示例。课件不执行真实推理，也没有测试硬件。不同系统的分词规则、输出分块、缓存策略与通信重叠方式会改变结果。

- [Google 大语言模型课程](https://developers.google.com/machine-learning/crash-course/llm/transformers?hl=zh-CN)和 [Hugging Face 分词课程](https://huggingface.co/learn/llm-course/zh-CN/chapter2/4)讲解模型和输入表示。
- [Hugging Face 缓存原理](https://huggingface.co/docs/transformers/en/cache_explanation)和 [NVIDIA 推理优化指南](https://developer.nvidia.com/blog/mastering-llm-techniques-inference-optimization/)讲解预填充、解码和缓存复用。
- [NVIDIA 计时口径](https://docs.nvidia.com/nim/benchmarking/llm/metrics)解释首词元等待与流式输出指标。
- [DistServe](https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin) 和 [Coflow 原始论文](https://www.mosharaf.com/wp-content/uploads/coflow-hotnets2012.pdf)分别介绍阶段分离和相关传输的组织方式。
