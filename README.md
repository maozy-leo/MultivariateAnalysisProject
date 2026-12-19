# 受害者族裔、案件特异性与评论议题结构

应用多元统计分析课程项目。不同受害者族裔的案件中，公众关注的议题有何差异？同一族裔组内，不同案件的评论有多相似？

[阅读报告与数学附录](output/pdf/comment_mixed_model.pdf) · [LaTeX 源文件](output/pdf/comment_mixed_model.tex) · [分析代码](analysis/) · [结果表](output/tables/)

## 样本与结论

分析选取 12 起公共交通案件的 28 条案情调查视频，亚裔、黑人和白人受害者各 4 案。将 23,644 条非空顶层评论和 13,653 条非空回复同等纳入，共 37,297 条发言。每条发言可以涉及多个议题。原标注中的愤怒属于情绪，其余八项进入模型。每个不确定标签单独按缺失处理。

多元线性混合模型以受害者族裔组为固定效应，案件和案内视频各有一个八维随机截距。三组分别估计评论层残差协方差。使用最大似然估计（MLE），各似然比检验在相应零模型下用 1,999 次参数自助模拟校准。

- 三组的平均议题提及率和相对侧重均未检出显著差异（$p=0.8905$、$0.8335$）。控制案件和视频后，议题间的残差相关结构存在组间差异（$p=0.0005$）。
- 同组案件间的变异大于族裔组间变异。只比较这两项时，案件占 **85.8%**。若分母还包括视频和评论层变异，案件占 **3.63%**。
- 只有 12 起独立案件。结论描述样本中的关联，不能据此推断受害者族裔的因果效应。

## 复现分析

需要 Python 3.10 及以上、NumPy、SciPy、支持 C++17 的编译器和 Eigen 头文件。在仓库根目录运行

```sh
python3 -m pip install -r requirements.txt
sh analysis/run.sh
```

脚本在常见系统路径或 RcppEigen 中查找 Eigen。可用 `EIGEN_INCLUDE` 指定包含 `Eigen/Dense` 的目录，用 `PYTHON` 和 `CXX` 指定解释器及编译器。中间矩阵、动态库和模拟统计量默认写入 `~/.codex/analysis/` 下的独立目录。可用 `CODEX_WORK_DIR` 指定项目外的工作目录。

运行时只读现有数据库、标注矩阵和视频清单，不调用采集或标注服务。脚本完成后更新以下六张表。PDF 由 LaTeX 源文件单独编译，文中的数值不会随脚本运行自动替换。

| 结果表 | 内容 |
|---|---|
| [rates.csv](output/tables/rates.csv) | 三组的八项提及率估计，单位为百分比 |
| [covariances.csv](output/tables/covariances.csv) | 各层协方差与相关矩阵的上三角，含对角线 |
| [tests.csv](output/tables/tests.csv) | 五项检验的对数似然、似然比统计量、模拟临界值、超越次数及 $p$ 值 |
| [variance.csv](output/tables/variance.csv) | 第一行为全样本方差分解，其余 12 行按案件逐一剔除后重拟合 |
| [case_profiles.csv](output/tables/case_profiles.csv) | 各案样本量与按视频等权计算的原始提及率 |
| [video_distances.csv](output/tables/video_distances.csv) | 同案和异案视频的均方根差及组内精确置换检验 |

[样本匹配](analysis/model_io.py)按视频 ID 和评论 ID 联查。[似然计算](analysis/ml.cpp)按视频和缺失模式汇总，逐层积分消去随机效应。[估计与检验](analysis/ml_fit.py)执行多起点拟合、逐案剔除和参数自助法，基础随机种子为 `20261218`。[视频相似性检验](analysis/case_similarity.py)直接使用原始提及率，穷举 152,806,500 种组内划分。

## 数据与标注

原始资料的范围大于上述分析样本。公共交通案件与 George Floyd 案分开存放。[视频清单](视频清单.md)列出全部 46 条新闻、案情来源和逐视频评论数。

| 数据集 | 视频 | 原始顶层评论 | 原始回复 | 原始记录 | 标注记录 |
|---|---:|---:|---:|---:|---:|
| 公共交通 12 案 | 39 | 45,534 | 26,268 | [71,802](data/transit/comments.sqlite) | [71,781](data/transit/round1.npz) |
| George Floyd 案 | 7 | 21,042 | 11,360 | [32,402](data/floyd/comments.sqlite) | [32,402](data/floyd/round1.npz) |
| 合计 | 46 | 66,576 | 37,628 | 104,204 | 104,183 |

公共交通组有 21 条空正文，含 12 条顶层评论和 9 条回复。原始库保留这些记录，标注矩阵只包含非空发言。同文不同 ID 的评论均保留。两组的评论 ID 和视频 ID 互不重叠。

### 原始评论

两份 comments.sqlite 的结构相同。

- comments 原样保留 video_id、comment_id、parent_comment_id、content、published_time_display、observed_at_utc。顶层评论的 parent_comment_id 为空，回复指向同一视频下的顶层原帖。相对时间不能当作精确发布时间。
- videos 按 video_id 提供案件代码、频道、标题、发布时间、链接及选片时可用的视频元数据。
- cases 按 case_code 提供姓名、年份、城市、背景资料链接与采集批次 wave。original 和 expansion 分别表示原采集批次和新增批次。背景粗分沿用公开资料，不能据此推断案发动机或评论者身份。
- posts 是便于查询的视图，包含原始评论字段、案件代码和频道，不重复存储正文。

### 标注矩阵

round1.npz 的每一行与一条非空评论或回复对应，按 comment_id 升序排列。使用 comment_id 与 video_id 联查，不能按数据库行号拼接。

| 键 | 内容 |
|---|---|
| comment_id、video_id | 两个长度为 $N$ 的字符串数组 |
| label_names | [九标签词典](annotation/codebook.json)中的列名，按原顺序排列 |
| themes | $N\times9$ 的 int8 数组。1 表示命中，0 表示未见证据，−1 表示不确定 |

各标签可以共存。计算某主题出现率时单独排除该列的 −1，保留全零评论。原批次使用项目原有模型标注，扩样批次使用 Codex 的 gpt-6.3-astra 单轮标注。两批沿用同一套规则，未做同一批文本的跨模型复标。

### 采集与标注工具

- [爬虫](crawler/)保留检索、计数、分页采集、回查和校验代码。从项目根目录运行 `python3 crawler/collect.py --help` 查看选项。采集时选择 `--dataset transit` 或 `--dataset floyd`，也可传入自定义的 Markdown TSV 清单。默认使用本机代理 127.0.0.1 的 7897 端口。
- [八案采集器](crawler/crawl.py)只读公共交通库的扩样视频清单，配套 recheck.py 和 verify.py 处理复查与核对。youtube.py 用于搜索，full_counts.py 与 summarize_counts.py 用于计数。
- [标注工具](annotation/README.md)包含 API 标注、Codex 分批录入、校验和封装。运行依赖见 [requirements.txt](requirements.txt)。

爬虫和 Codex 分批工具将新任务写到 work/，不会覆盖 data/ 的正式文件。

## 多层级主成分分析（PCA）

在相同的 12 案、28 条案情调查视频和 37,297 条发言中，比较单条发言、评论串、视频及案件层级的八项议题共变结构。各层级采用案件等权，并分别进行协方差与相关矩阵 PCA。

发言级和有回复评论串的相关矩阵 PCA 前两维分别解释 33.8% 和 35.0%，二维压缩效果有限。视频层协方差 PCA 前两维解释 69.0%，相关矩阵方案为 54.7%；第一轴主要区分族裔、媒体关注与执法司法、政治制度的相对侧重。不同层级的方差来源不同，解释率不能直接作为优劣比较，也不能据此推断个人立场或族裔效应。

[中文 PDF 报告](output/pdf/comment_pca.pdf) · [详细 README](output/tables/pca/README.md) · [分析代码](analysis/pca.py) · [结果汇总表](output/tables/pca/summary.csv) · [PCA 可视化](output/tables/pca/video.svg)
