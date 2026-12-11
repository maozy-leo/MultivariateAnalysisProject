# 评论重复编码与多元分析

此目录按实验功能组织，供Codex及其他标注方式共用审计、抽样、校验和统计流程。当前附带的是**四案Codex九维v3.1试验**的可公开汇总，不是整个研究的唯一规范，不替换队友的`annotation/`或全量DeepSeek结果。

三个步骤必须分清：**脚本自动完成数据处理和校验；独立LLM会话逐条语义编码；研究者核查语言边界、视频相关性及人工金标准。流程并未完全自动化。** 程序没有模型API调用，不需要API Key，也不训练模型。任何LLM工具/API的费用和授权须另行确认。

## 目录

```text
codex_comment_analysis/
  common.py                   格式、哈希、原子写入
  audit.py                    只读SQLite/JSONL审计
  sample.py                   分视频随机排列、语言核查与抽样
  package.py                  匿名包、固定批次、两轮独立Chat指令
  round_control.py            断点保存、Schema/证据/哈希校验；不生成标签
  validate.py                 独立核查两轮实际输出
  analyze.py                  重复一致性、矩阵、共同参考PCA、绘图、复核表
  report.py                   只用汇总表生成报告/HTML，不摘录原文
  export_pdf.py               可配置本地浏览器导出PDF（可选）
  export_public.py            显式允许清单导出汇总，禁止整目录复制
  verify_public.py            不读取私有数据的公开汇总指纹校验
  specs/v3.1/                 最终Codebook、Prompt、Schema和边界例句
  tests/                      构造数据端到端测试，不调用模型
  results/codex_smoke_v3/      已审核的公开汇总表、图和报告
  work/                       本地运行数据（Git忽略，不公开）
```

所有命令从**仓库根目录**执行。路径使用相对路径或CLI参数；可以把整个`--work`/`--experiment`目录放到仓库外，但不要把它提交到公开GitHub。

## 环境

Python 3.10+；本次实测Python 3.13.9。推荐新建虚拟环境：

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv/Scripts/Activate.ps1
python -m pip install -r codex_comment_analysis/requirements.txt
python -m unittest codex_comment_analysis.tests.test_workflow -v
```

`requirements-tested.txt`记录此次实验实际库版本，**不是所有平台的完整锁文件**。PDF导出另需本机Chromium/Chrome/Edge，浏览器路径由参数给出；权限不足时保留HTML，不自动修改系统或禁用浏览器安全配置。

本目录`.gitattributes`保留冻结规范和公开结果的原始字节，避免Windows自动换行转换破坏已记录的SHA-256；普通Python源码使用LF。

## 1. 审计已有快照（自动）

最新仓库数据位于`data/comments/`。只读数据库使用immutable模式，不创建SQLite WAL/SHM。新输出目录必须尚不存在，避免覆盖旧审计。

```sh
python -m codex_comment_analysis.audit --database data/comments/comments.sqlite --comments data/comments/comments.jsonl --output codex_comment_analysis/work/audit01
```

逐视频/逐案计数、重复ID、空正文、父子匹配、SQLite/JSONL对应及源文件哈希均落盘。相关性、报道类型和阶段仍需研究者阅读标题/内容核查；不能按标签分布排除视频。`observed_at_utc`是采集时间，`published_time_display`只是相对显示，不能伪装成精确评论发布日期。此精简审计工具不联网核实事件日期、不爬新评论。

## 2. 英文筛选及固定抽样（自动+语言核查）

```sh
python -m codex_comment_analysis.sample --database data/comments/comments.sqlite --comments data/comments/comments.jsonl --work codex_comment_analysis/work/run01 --seed 42 --per-video 50
```

默认JL/MG/NW/IZ，排除GF。每视频按comment_id排序后，用固定随机种子依video_id顺序打乱；保留非空一级、ID去重。依随机排列检查语言，接受前50条合格评论，不足全部纳入；不根据观点、标签或预期选样。不限制时间，原始时间等元数据保留在本地。

自动语言检测仅作筛选线索：langdetect 1.0.9、seed=42，英文分数≥.9、前两候选差≥.2、至少20字母且无非拉丁字母才自动接受。其余有语言内容的候选进入本地`private_mapping/language_review_queue.jsonl`，每视频每次返回首个待核项。纯表情/数字不作英文。

**必须实际阅读待核文本的语言**，不能机械删除RIP、惯用缩写和有明确英文含义的短句；不能因冒犯性或观点而排除。统一规则是主体语义可直接用英文理解；具有独立实质非英文句子且需翻译才能完整理解的混合文本不纳入主分析；只有姓名或不能辨认语言的字符串不猜成英文。把决定追加到本地`language_decisions.jsonl`，例如下列**构造格式**（必须使用真实待核ID及其text_sha256，不照抄占位值）：

```json
{"review_id":"L00001","text_sha256":"待核记录给出的真实SHA256","decision":"include","reason":"实际阅读后确认是英文惯用短语"}
```

再次运行相同sample命令，继续未决语言项。所有待核资格解决后才冻结抽样；`sampled_comments.csv`、`id_mapping.csv`、`sample_allocation.csv`、语言日志及匿名暂存文件留在private_mapping。不回填主题标签。改变seed、源数据或配额须新建work目录，不能覆盖已冻结包。

## 3. 固定匿名包与独立编码（脚本+两个新Chat）

```sh
python -m codex_comment_analysis.package --work codex_comment_analysis/work/run01
```

得到六文件匿名包、固定批次及`prompts/round1_prompt.md`和`round2_prompt.md`；两个Prompt仅轮次/输出路径不同。匿名输入只有id/text，原文中的人名和身份词不改。批次约25条；文件、规则、逐批payload与清单均有SHA-256。

分别把两份Prompt交给两个**全新独立Chat**。不提供private_mapping、原始仓库、其他轮结果或统计结论。新Chat先读取四份冻结规则，再直接逐条语义编码；输出本轮raw、batches、labels、progress、validation_report、run_metadata及日志。辅助器源码嵌于batch_manifest供新Chat写入自己的round目录，它只校验/保存，不分类。

辅助器的`init → next → accept → next`循环支持半批和中断续跑，禁止覆盖已成功ID，技术失败只重试相应项。以各Prompt生成的manifest hash为准。成功语义null有原因；技术失败另记；未完成不填占位。模型精确版本/temperature不能核实就记录unknown。新Chat/同一可见对话续跑的访问独立性是自报信息，不是由文件自动证明。

## 4. 两轮结束后的校验与分析（自动）

```sh
python -m codex_comment_analysis.validate --experiment codex_comment_analysis/work/run01 --output codex_comment_analysis/work/analysis01
python -m codex_comment_analysis.analyze --experiment codex_comment_analysis/work/run01 --output codex_comment_analysis/work/analysis01
python -m codex_comment_analysis.report --analysis codex_comment_analysis/work/analysis01
```

也可把`--experiment`指向既有的完整Smoke Test v3目录；要求其布局包含annotation_package、private_mapping/sampled_comments.csv、annotations/round1和round2。**先validate成功再analyze**；当前分析入口要求四案都存在、两轮完整，失败/缺失样本不静默删成“完整试验”，须先明确未完成数据方案。输出与experiment分开，脚本不改输入。

核查输入/模型元信息、ID覆盖唯一、九维Schema、每个正例逐字证据、语义null原因、逐批raw与合并对应，保存只读输入指纹。校验不是语义准确率验证。

统计采用：逐标签配对非缺失算总体/阳性/阴性一致率及Kappa；各轮逐标签有效分母求均值/方差/缺失；共同九维完整评论作主协方差和PCA，另存自身完整/pairwise敏感性结果。不将null填0，零分母保留缺失。案件汇总同时给评论样本加权与视频等权；视频分母、案内SD和轮间变化单列。

PCA图用共同参考中心/尺度/轴比较两轮，堆叠不增加独立观测数；自身PCA另存。恒定/数据不足时跳过不可识别的PCA，而非编造坐标。相关图统一[-1,1]；病例/视频少、条件数大、比例分布及聚类依赖限制推断。没有强行运行MANOVA、CCA、普通逆矩阵或显著性检验。表名保留`phase3c_*`前缀以兼容既有最终结果。

## 5. 人工复核与PDF（人工+可选自动导出）

分析在本地生成manual_review.csv：每案最多8条随机+最多7条额外分歧，共最多60条，互不重叠；不足如实减少。分歧部分优先victim_scrutiny和多项变化。human_*留空，由研究者依据v3.1填写。随机部分为案件内等额样本，估总体错误率时要考虑抽样权重；不能把定向分歧与随机样本混算。没有人工金标准不能声称准确率。

PDF可选命令（把浏览器参数替换为本机实际可执行文件，路径仅作配置，不写进源码）：

```sh
python -m codex_comment_analysis.export_pdf --analysis codex_comment_analysis/work/analysis01 --browser /path/to/chromium
```

## 6. 公开分享与可复现范围

```sh
python -m codex_comment_analysis.export_public --analysis codex_comment_analysis/work/analysis01 --destination codex_comment_analysis/results/new_reviewed_run
python -m codex_comment_analysis.verify_public --result codex_comment_analysis/results/codex_smoke_v3
```

导出器只复制**显式允许的汇总CSV/图/汇总报告**，目的地须新建；不复制整个analysis目录。必须人工审核报告正文及导出清单再显式git add选定路径。不要提交原文、匿名输入、private_mapping、逐条JSONL、manual_review、模型raw、API Key/令牌、环境变量、个人路径或缓存。`.gitignore`不是安全边界，公开前仍需逐文件审查。

本目录`results/codex_smoke_v3`保留审核后的汇总；完整1002条精确重现需要研究者私下提供**原冻结匿名包、抽样/语言决定与两轮原始标注**，这些不随公共代码发布。只有公开代码与源评论时，可以重做同设计，但人工语言决定/LLM输出可能不同，不能保证同一标签或同一子集。已公开的列联计数、均值、矩阵诊断和视频汇总可用于数值复核，不是人工金标准。

**与DeepSeek比较**：当前队友`annotation/codebook.json`与此冻结v3.1同名九维仍有范围差别，例如此处identity含国籍/宗教/移民难民身份、mobilization含明确集体报复。其NPZ以−1表示不确定，本流程JSON用null；不能按标签同名直接拼接或把−1当0。必须先对齐Codebook版本、采样/回复语境/语言/时间和模型设置，记录转换；缺少证据的输出不能补造证据通过严格Schema。现有`annotation/`及全量结果未被覆盖。
