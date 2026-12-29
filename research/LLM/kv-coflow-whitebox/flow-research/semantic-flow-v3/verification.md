# 源码一致性核验记录

## 已发布的原始包

从 [GitHub Release 的原始包](https://github.com/niuliuyu2000-source/ai-knowledge-base/releases/download/kv-coflow-whitebox-r1/source-review-r1.zip) 重新读取了 143,122,725 字节。下载内容、本地 source-review-r1.zip 与 Release 资产摘要完全一致。

资产 ID 为 `928917885`。SHA-256 为 `0bba5575c609e9699a872aa04ea69b33b3441e1524cef7e41fccc6a9ff03806a`。

## 与上游固定提交比对

逐个核验六个上游仓库归档的 SHA-256，再对各自 Git 树的 26,443 个 blob 条目（普通文件内容或符号链接目标）逐一核验 Git 对象标识。结果为 0 项不匹配、0 项缺失。这里比对的是固定提交内容，不包括子模块指向的其他仓库内部、未跟踪文件或已安装二进制。

| 仓库与参考版本 | 固定提交 | Git 树匹配条目 | 代码文档引用文件 |
|---|---|---:|---:|
| vllm-project/vllm v0.30.0 | [ced6857afa0e](https://github.com/vllm-project/vllm/tree/ced6857afa0ea7b2e3f0846a62e1394e90f15607) | 7159 | 0 |
| vllm-project/vllm-ascend v0.30.0 | [c09d3e20b9c4](https://github.com/vllm-project/vllm-ascend/tree/c09d3e20b9c45c80b34ae3781440d90904a44023) | 4460 | 6 |
| kvcache-ai/Mooncake v0.3.13 | [e5598b0992cc](https://github.com/kvcache-ai/Mooncake/tree/e5598b0992cc258b06d22f24d875480e8931a28e) | 1731 | 27 |
| hicann/hixl v9.1.0 | [c12f9a56ab66](https://github.com/hicann/hixl/tree/c12f9a56ab66299f62adb7f1f3f34d92e725e856) | 640 | 2 |
| hicann/hcomm v9.1.0 | [4ca1db912ce0](https://github.com/hicann/hcomm/tree/4ca1db912ce02a5f5075849a3fa3faaf731bdd60) | 6687 | 3 |
| hicann/runtime v9.1.0 | [0b4af8a31c75](https://github.com/hicann/runtime/tree/0b4af8a31c75a1f1f43638a8f75b9e3c6182e031) | 5766 | 0 |

Mooncake R1 归档文件名保留 rc1。GitHub 的 [v0.3.13](https://api.github.com/repos/kvcache-ai/Mooncake/git/ref/tags/v0.3.13) 与 [rc1 注解标签解引用结果](https://api.github.com/repos/kvcache-ai/Mooncake/git/tags/5f0d8cafbcc1d8d9915e1a8c37176c531c1592d7) 都指向 `e5598b0992cc258b06d22f24d875480e8931a28e`。本版按正式版号引用，没有更改原始包。

## 文档引用与证据边界

- 《源码定位》11 节，38 个不同文件、111 个源码区间及 23 段可复制摘录。按提交、路径、行号反查，每段按源码文本逐行比对。源码核验清单.csv 列出完整提交、Git blob 标识、文件 SHA-256 和引用行。
- 链接指向固定版本源码，打开网页需要联网。断网时可直接读摘录或定位到配套原始包。该核验不意味着每个外部网页都进行了浏览器访问。
- 业务规则、带版本的上下文、旁表、合并保护、端口对照为拟议设计。回放脚本是独立的教学模型，不属于 Mooncake。它的结果只能用于验证实验对照。
- 实验配置是可调整的假设，不来自源码。运行时开关、二进制与现场网络仍需单独核实。没有执行上机测试，没有变更线上代码。

## 自行复核

保留同目录的《源码定位》和《源码核验清单》，用 Python 3.10 以上执行 `python verify_sources.py "source-review-r1.zip 的实际路径"`。脚本只读本地包，核对发布包摘要、六份归档摘要、引用文件的哈希与 Git blob 标识、所有引用区间与逐字摘录。完整 Git 树的在线比对仅在本次制作时完成。
