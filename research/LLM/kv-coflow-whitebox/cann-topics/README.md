# CANN 通信路径与并发观察

**[下载 CANN 扩展版 ZIP](https://raw.githubusercontent.com/niuliuyu2000-source/ai-knowledge-base/main/research/LLM/kv-coflow-whitebox/cann-topics/KV-CANN.zip)**　[单页 HTML](index.html)　[六张时序图](maps/)　[原版 R1](../)

[配套源码包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip)仅在离线核验时需要。

本版新增 6 张时序图、72 个步骤和 41 个源码位置，共 317 个源码位置。

解压后打开 index.html。进入「调用时序」下的「S6C 通信库参考实现」，在图左上角切换总览和六个专题。原图、原有编号、搜索及跳转保留。新增源码位置以 T 开头。右侧先读本步说明，再点编号核对源码。

| 专题 | 读完应能回答 |
| --- | --- |
| S6C-1 | Mooncake 怎样选后端，ADXL 又怎样选择具体引擎？ |
| S6C-2 | 为什么同一通道的两次提交可能互相等待？ |
| S6C-3 | 如何选择 RoCE 或 IPC，一条描述符怎样拆分？ |
| S6C-4 | QP、WR 和 WQE 各表示什么，怎样区分主机和设备代码？ |
| S6C-5 | 门铃、流同步、传输完成和键提交有何差别？ |
| S6C-6 | 如何用对照实验区分数据未就绪、软件排队和带宽竞争？ |

## 适用范围

这里对照 Mooncake v0.3.13-rc1 及 HIXL、HCOMM、Runtime v9.1.0 的公开源码。每个位置都有固定提交和行号。图中包含互斥分支、初始化和运行阶段，不能将图上所有行拼成一次真实调用。WR 数量、软件线程数、硬件在途数及端口流数需分别统计。

要核实部署情况，先确认 CANN 版本与设备型号，再核对实际传输后端、ADXL 的引擎类型、目标连接的通信方式和是否由 AICPU 展开。只需记录版本号、类型和判断结果。运行时证据不足时保留未知。

## 离线核验

source-index.json 记录全图的源码范围和版本。maps 与 CANN.drawio 只包含六张新增图。原版的图仍嵌在网页里。

使用 Python 3.10 或更高版本，在解压目录执行 `python recheck.py 路径/source-review-r1.zip`，可对照原先的 R1 源码包校验片段和高亮位置。可选参数 `--batch-test` 另外执行分批算例。
