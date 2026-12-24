# 受害者族裔与评论议题结构

应用多元统计分析课程项目。受害者族裔不同，评论中各议题的提及率是否有差异？同一族裔组内的案件之间又相差多少？

[期末汇报](slides/slides.pdf) · [幻灯片源码包](slides/slide-source.zip) · [课程报告](report/report.pdf) · [报告源码](report/report.tex)

[混合模型报告与方法附录](output/pdf/linear_mixed_model.pdf) · [英文分析结果](output/linear_mixed_model.md) · [R Markdown 源文件](analysis/linear_mixed_model.Rmd)

## 样本与结果

- **模型选择**　12 起公共交通案件涉及 28 条案情调查视频。亚裔、黑人和白人受害者各 4 案。将 23,644 条非空顶层评论与 13,653 条回复同等纳入，保留 297,018 个已知议题标签。用 `lme4` 拟合九种协方差结构，限制 AIC 最低的 DU 模型采用对角案件协方差、非结构化视频协方差和各族裔组独立估计的非结构化评论协方差。
- **族裔组间差异**　第一项 Wald 检验比较三组的八项平均提及率是否逐项相同。第二项检验比较议题轮廓是否平行，允许各组的提及率整体升高或降低。每项用 9,999 次参数自助模拟校准，均未在 5% 水平上拒绝零假设。每组仅 4 案，未检出差异不能证明三组相同。
- **样本变异**　35,982 条评论的八项标签全部已知。评论等权和案件等权时，案件间差异分别占总变异的 2.06% 和 4.48%。若仅比较组内案件间与族裔组间两项，案件份额分别为 72.93% 和 86.96%。每个族裔组均有 4 案，案件等权自然保证族裔等权。该分解是样本描述，不对份额做显著性检验。

| 检验对象 | 对比矩阵的秩 | Wald 统计量 | 参数自助法 $p$ 值 |
|---|---:|---:|---:|
| 平均提及率相等（Mean Equality） | 16 | 17.77 | 0.5432 |
| 议题轮廓平行（Profile Parallelism） | 14 | 11.97 | 0.7208 |

[幻灯片附录 F](slides/appendix.tex) 用第八项议题作参照，分别计算前七项与它的差。R 脚本使用同一对比空间的 Helmert 标准正交基。两种写法得到相同的 Wald 统计量和 $p$ 值。

## 复现分析

[分析脚本](analysis/linear_mixed_model.Rmd)需要 R 和 `lme4`、`knitr`、`rmarkdown`，以及 Pandoc。内嵌的数据读取代码使用 Python 3.10 及以上和 NumPy，只读连接 SQLite 并匹配 NPZ 标签。拟合、优化、Wald 统计量、自助法和样本分解均使用 R。运行脚本只更新英文分析结果和统计输出，无需安装 TeX。

在项目根目录启动 R 并运行以下代码。设置 `CODEX_WORK_DIR` 可指定项目外的临时目录，`PYTHON` 可指定 Python 解释器，`LME4_WORKERS` 控制并行进程数，默认值为 4。

```r
work <- path.expand(Sys.getenv("CODEX_WORK_DIR", "~/.codex/analysis"))
dir.create(work, recursive = TRUE, showWarnings = FALSE)
rmarkdown::render(
    "analysis/linear_mixed_model.Rmd",
    output_dir = "output",
    intermediates_dir = normalizePath(work),
    params = list(rerun_bootstrap = FALSE)
)
```

默认重新拟合九个候选模型和两个受限 DU 模型，核对样本、观测统计量及受限似然后，用保存的每次模拟统计量重新计算超越次数。每个零假设有 9,999 次模拟。将 `rerun_bootstrap` 设为 `TRUE` 会用 R 的随机数流重新模拟并逐次拟合，运行时间较长，所得数值会有蒙特卡洛波动。

| 输出 | 内容 |
|---|---|
| [comparison.csv](output/tables/comparison.csv) | 九个模型的协方差参数个数、REML 对数似然、限制 AIC 和差值 |
| [du_wald.csv](output/tables/du_wald.csv) | 两项 Wald 统计量、自由度、模拟次数、超越次数和自助法概率 |
| [du_bootstrap.rds](output/tables/du_bootstrap.rds) | 两列模拟统计量及核对样本和模型所需的信息 |
| [variance.csv](output/tables/variance.csv) | 两种权重下的样本离差矩阵迹和百分比 |

## 编译期末汇报与课程报告

[幻灯片](slides/slides.tex)和[课程报告](report/report.tex)均使用 XeLaTeX。解压幻灯片源码包后，以 `slides.tex` 为主文件。在项目根目录可用以下命令更新两份 PDF，编译中间文件保留在 `work/` 下。

```sh
for name in slides report; do
    (
        cd "$name" &&
        latexmk -norc -xelatex -no-shell-escape -halt-on-error \
            -outdir="../work/build/$name" "$name.tex" &&
        cp "../work/build/$name/$name.pdf" .
    ) || break
done
```

## 单独编译混合模型报告

[LaTeX 源文件](output/pdf/linear_mixed_model.tex)包含正文、结果表和方法附录，可直接用 LuaLaTeX 编译，需要 ctex 和 Fandol 字体。报告中的数值独立保存在源文件中。如果重新分析后数值有变，需同步修改正文与表格。在项目根目录运行以下命令，编译中间文件保留在项目外。

```sh
base=${CODEX_WORK_DIR:-"$HOME/.codex/analysis"}
mkdir -p "$base"
build=$(mktemp -d "$base/report.XXXXXXXX")
tex=output/pdf/linear_mixed_model.tex
lualatex -halt-on-error -output-directory="$build" "$tex" &&
    lualatex -halt-on-error -output-directory="$build" "$tex" &&
    cp "$build/linear_mixed_model.pdf" output/pdf/
```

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

## 案件层次聚类

在相同的 12 起案件、28 条案情调查视频和 37,297 条非空发言中，逐案汇总八项议题。主分析让案内每条发言等权，各议题单独排除不确定标签。每案作为一个叶节点，采用 $1-\operatorname{cor}(x_i,x_j)$ 比较两案的议题侧重，用平均连接法合并。受害者族裔只用于事后比较。

JV、NT、TB 和 MG、RH、TH 在 45 棵树中分别有 40 次和 36 次独立成支。两组的公共安全提及率接近，前一组更常讨论执法司法与政治制度，后一组更常讨论族裔。主树切成六类时的完整分组只在 13 棵树中出现，视频内重抽评论串的复现率为 43.5%。六类切线用于读图，结果更支持局部的案件相似性。

[中文 PDF 报告](output/pdf/case_clustering.pdf) · [LaTeX 源文件](output/pdf/case_clustering.tex) · [分析脚本](analysis/case_clustering.py) · [完整树状图](output/tables/clustering/dendrogram.svg)

| 输出 | 内容 |
|---|---|
| [profiles.csv](output/tables/clustering/profiles.csv) | 逐项用视频内可判定发言数 $n$ 构造权重。video、sqrt、post 分别取 $1$、$\sqrt n$、$n$，提及率范围为 0 到 1 |
| [cuts.csv](output/tables/clustering/cuts.csv) | 三种权重、五种相异度、三种连接方式，各切为 2 至 6 类。列出分组、单案类数、轮廓系数、树距离相关和族裔分组 ARI |
| [branches.csv](output/tables/clustering/branches.csv) | 主树除根之外的每个内部节点。按完整成员集合统计复现次数，允许组内合并顺序改变 |
| [main_cuts.csv](output/tables/clustering/main_cuts.csv) | 主分析各类数的诊断及全部 12 案分组完全一致的次数，忽略类别编号 |

后两表中，threads 为按视频内原串数整串有放回重抽 1,000 次（随机种子 20261222），omit_video 为逐条删视频，one_per_case 为每案只留一条视频的全部 12,288 种选法。各列对应的 runs 列给出分母。这些检查衡量方法和样本敏感性，不能解释为显著性检验。

在仓库根目录运行以下命令。脚本复用 PCA 的样本读取逻辑，生成表格、矢量图和 LaTeX 数值，再调用 LuaLaTeX 编译报告。需要 Python 3.10 及以上、LuaLaTeX、ctex 和 Fandol。图中文字默认使用 macOS 黑体，其他系统可将环境变量 `CLUSTER_FONT_LIGHT` 和 `CLUSTER_FONT_MEDIUM` 分别设为常规、粗体中文 TrueType 文件路径。

```sh
python -m pip install "numpy>=1.24,<3" "pandas>=2,<4" scipy scikit-learn "reportlab>=4"
python analysis/case_clustering.py
```

只调整报告文字时，可在根目录单独编译。请保留 [图形文件](output/tables/clustering/dendrogram.pdf)和[数值文件](output/tables/clustering/results.tex)，数据变动后需同步复核正文解读。

```sh
build=$(mktemp -d)
lualatex -halt-on-error -output-directory="$build" output/pdf/case_clustering.tex &&
    cp "$build/case_clustering.pdf" output/pdf/
```
