# 五起恶性案件的 YouTube 评论主题分析

应用多元统计分析课程项目。研究比较 Jacky Liang、George Floyd、Iryna Zarutska、Nia Wilson 和 Michelle Go 五起案件下，公众如何讨论受害者、司法、族裔、媒体、集体行动与政治。案件、视频选题和阶段都会影响讨论；五案之间的差异只能解释为本样本中的案件差异。

## 数据

[五案评论快照](data/comments/)收录 30 条视频的 90,725 条评论与回复，提供 SQLite 数据库和等价的 JSONL 导出。视频表把每条视频映射到案件以及 A（初期案情与调查）、B（公众集会与悼念）两个阶段。顶层评论和回复各占一行，回复可关联到所属讨论串的顶层正文。字段定义、采集范围与时间信息见[数据说明](data/comments/README.md)。

## 标注与分析

本次全量标注采用单轮。剔除 21 条空正文后，[round1.npz](data/results/full/round1.npz) 保存了 90,704 条评论。每行对应一条评论，保留原结果顺序，可用 `comment_id` 关联评论正文，用 `video_id` 关联视频、案件和阶段。

| 数组 | 类型与形状 | 含义 |
| --- | --- | --- |
| `comment_id` | Unicode 字符串，`(90704,)` | 评论 ID |
| `video_id` | Unicode 字符串，`(90704,)` | 所属视频 ID |
| `label_names` | Unicode 字符串，`(9,)` | 标签矩阵的列名 |
| `themes` | `int8`，`(90704, 9)` | 行为评论，列为标签 |

列顺序为 `care`、`victim_scrutiny`、`justice`、`identity`、`attention`、`mobilization`、`politics`、`safety`、`anger`。编码 **1** 表示命中，**0** 表示未命中，**−1** 表示该标签不确定（原 JSONL 中的 `null`）。计算出现率时按列排除 −1。九列全为 0 的有效评论仍保留。各标签判定标准见[标注词典](annotation/codebook.json)。

从项目根目录使用 NumPy 读取，例如提取 `care` 标签命中的评论 ID：

```python
import numpy as np

with np.load("data/results/full/round1.npz", allow_pickle=False) as labels:
    care_column = labels["label_names"].tolist().index("care")
    care_ids = labels["comment_id"][labels["themes"][:, care_column] == 1]
```

[原始批次压缩包](data/results/full/batches.tar.gz)包含全部 2,835 个批次 JSON，在目标目录运行 `tar -xzf /path/to/batches.tar.gz` 可还原 `batches/`。分层抽样及双轮标注工具另见[标注工具说明](annotation/README.md)。

依赖见 [requirements.txt](requirements.txt)。本地 pilot/ 用于保存历次实验和探索性分析，Git 忽略该目录。正式标注的提示词、变量定义和执行入口均在 annotation/。

## 可复现的重复编码实验

[codex_comment_analysis/](codex_comment_analysis/README.md)按功能提供只读数据审计、固定种子抽样与语言核查、匿名包、独立会话续跑校验、重复一致性和多元描述分析，并保留四案Codex Smoke Test的[公开汇总](codex_comment_analysis/results/codex_smoke_v3/REPORT.md)。LLM独立编码及人工复核仍需实际执行，不是全自动流程。

该实验使用单独冻结的v3.1九维规范，与`annotation/`中的词典范围不完全相同；比较Codex与DeepSeek前需对齐版本、样本和上下文。它不替换现有标注工具或全量数据。原文、私有映射、逐条标注和运行缓存只保存在被忽略的本地工作目录。
