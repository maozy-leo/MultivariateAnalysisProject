# YouTube 新闻评论与主题标注

应用多元统计分析课程项目。公共交通案件与 George Floyd 案分开存放。每组只有一份原始评论库和一份单轮标注矩阵。[视频清单](视频清单.md)列出全部 46 条新闻、案情来源和逐视频评论数。

| 数据集 | 视频 | 原始顶层评论 | 原始回复 | 原始记录 | 标注记录 |
|---|---:|---:|---:|---:|---:|
| 公共交通 12 案 | 39 | 45,534 | 26,268 | [71,802](data/transit/comments.sqlite) | [71,781](data/transit/round1.npz) |
| George Floyd 案 | 7 | 21,042 | 11,360 | [32,402](data/floyd/comments.sqlite) | [32,402](data/floyd/round1.npz) |
| 合计 | 46 | 66,576 | 37,628 | 104,204 | 104,183 |

公共交通组有 21 条空正文，含 12 条顶层评论和 9 条回复。原始库保留这些记录，标注矩阵只包含非空发言。同文不同 ID 的评论均保留。两组的评论 ID 和视频 ID 互不重叠。

## 原始评论

两份 comments.sqlite 的结构相同。

- comments 原样保留 video_id、comment_id、parent_comment_id、content、published_time_display、observed_at_utc。顶层评论的 parent_comment_id 为空，回复指向同一视频下的顶层原帖。相对时间不能当作精确发布时间。
- videos 按 video_id 提供案件代码、频道、标题、发布时间、链接及选片时可用的视频元数据。
- cases 按 case_code 提供姓名、年份、城市、背景资料链接与采集批次 wave。original 和 expansion 分别表示原采集批次和新增批次。背景粗分沿用公开资料，不能据此推断案发动机或评论者身份。
- posts 是便于查询的视图，包含原始评论字段、案件代码和频道，不重复存储正文。

## 标注矩阵

round1.npz 的每一行与一条非空评论或回复对应，按 comment_id 升序排列。使用 comment_id 与 video_id 联查，不能按数据库行号拼接。

| 键 | 内容 |
|---|---|
| comment_id、video_id | 两个长度为 $N$ 的字符串数组 |
| label_names | [九标签词典](annotation/codebook.json)中的列名，按原顺序排列 |
| themes | $N\times9$ 的 int8 数组。1 表示命中，0 表示未见证据，−1 表示不确定 |

各标签可以共存。计算某主题出现率时单独排除该列的 −1，保留全零评论。原批次使用项目原有模型标注，扩样批次使用 Codex 的 gpt-6.3-astra 单轮标注。两批沿用同一套规则，未做同一批文本的跨模型复标。

## 代码

- [爬虫](crawler/)保留检索、计数、分页采集、回查和校验代码。从项目根目录运行 `python3 crawler/collect.py --help` 查看选项。采集时选择 `--dataset transit` 或 `--dataset floyd`，也可传入自定义的 Markdown TSV 清单。默认使用本机代理 127.0.0.1 的 7897 端口。
- [八案采集器](crawler/crawl.py)只读公共交通库的扩样视频清单，配套 recheck.py 和 verify.py 处理复查与核对。youtube.py 用于搜索，full_counts.py 与 summarize_counts.py 用于计数。
- [标注工具](annotation/README.md)包含 API 标注、Codex 分批录入、校验和封装。运行依赖见 [requirements.txt](requirements.txt)。

爬虫和 Codex 分批工具将新任务写到 work/，不会覆盖 data/ 的正式文件。

## 独立的四案重复编码实验

[实验说明](codex_comment_analysis/README.md)涵盖抽样、匿名化、独立编码、校验和多元分析，另有[公开汇总](codex_comment_analysis/results/codex_smoke_v3/REPORT.md)。实验采用单独冻结的 v3.1 词典。跨模型比较前需统一标签定义、样本和上下文。

实验的审计和抽样命令依赖旧版 SQLite 与 JSONL 文件。要复现历史结果，请使用[整理前的完整仓库版本](https://github.com/maozy-leo/MultivariateAnalysisProject/tree/344265f99f5291331155090b2da90db90c7a7582)。本页列出的两套正式数据采用新的目录和表结构。
