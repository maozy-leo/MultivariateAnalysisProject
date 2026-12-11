# 四起恶性案件的 YouTube 评论主题分析

应用多元统计分析课程项目。研究比较 Jacky Liang、George Floyd、Iryna Zarutska 和 Nia Wilson 四起案件下，公众如何讨论受害者、司法、族裔、媒体、集体行动与政治。案件、视频选题和阶段都会影响讨论；四案之间的差异只能解释为本样本中的案件差异。

## 数据

[四案评论快照](comments/four-case-comments/)提供 SQLite 数据库和等价的 JSONL 导出。视频表把每条视频映射到案件以及 A（初期案情与调查）、B（公众集会与悼念）两个阶段。顶层评论和回复各占一行，回复可关联到所属讨论串的顶层正文。字段定义、采集范围与时间信息见[数据说明](comments/four-case-comments/README.txt)。

## 标注与分析

[评论标注工具](annotation/README.md)从四案、两阶段、顶层或回复构成的 16 个分层等量抽样，使用 DeepSeek 双轮标注并生成逐评论结果。默认每层 16 条，共 256 条；每批 32 条。分析时从结果的 themes 字段取六列二元变量，按字段排除缺失值。按层等量抽样的总体结果反映各层等权构成。

依赖见 [requirements.txt](requirements.txt)。本地 pilot/ 用于保存历次实验和探索性分析，Git 忽略该目录。正式标注的提示词、变量定义和执行入口均在 annotation/。
