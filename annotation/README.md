# 评论主题标注工具

[词典](codebook.json)和[提示词](prompt.txt)用于判定当前发言。回复可参考顶层正文以消解指代。两组已完成的单轮标注见[数据说明](../README.md)。读取现有结果无需调用模型。

## Codex 分批标注

[code_batches.py](code_batches.py)负责抽取正文、分批、展示和录入判读。[pack_labels.py](pack_labels.py)负责核对、封装和检查。程序不会自行推断标签。以下命令从项目根目录执行，使用安装了项目依赖的 Python。

~~~sh
export LABEL_DATASET=transit
python annotation/code_batches.py prepare
python annotation/code_batches.py show 0 --count 1
python annotation/code_batches.py progress 0 --count 10
python annotation/pack_labels.py progress
~~~

LABEL_DATASET 可选 transit（默认，12 案）、floyd（独立案件）或 expansion（仅复现新增八案分批）。三者各自使用 work/annotation/ 下的独立目录。短 ID 只在本次输入内有效。

每批最多 32 条，随机种子 9201。使用 put、批号和带引号的判读串提交。每八条用斜线分隔，条目用空格分开。0 表示全零，数字对应词典中从 1 起算的主题序号，问号后列不确定项。例如 14?7 表示第 1、4 项命中，第 7 项不确定。全部提交后运行以下命令。

~~~sh
python annotation/pack_labels.py publish
python annotation/pack_labels.py check
~~~

check 校验新任务生成的原始批次与矩阵，不会修改正式数据。

## API 抽样标注

[label.py](label.py)按案件和顶层或回复分层抽样，也可用已有的 JSON 样本。该工具执行两轮独立乱序标注，会产生 API 费用。项目根目录的 .env 提供 API_KEY、BASE_URL 和 MODEL，不要提交密钥。

~~~sh
python annotation/label.py --database data/transit/comments.sqlite --per-group 16 --seed 9200 --output work/api/transit
python annotation/label.py --database data/floyd/comments.sqlite --per-group 16 --seed 9200 --output work/api/floyd
~~~

每个输出目录只用于一组配置。样本、模型、词典或种子变化后应换新目录。可传入 --sample 替代 --database，样本每项应有唯一 id、comment 和可为空的 thread_root。

[pilot/](pilot/)保留早期试标、提示词调整和一致性检查代码，以及这些脚本所需的历史词典与提示词。仅用于追溯旧方法，历史样本、人工对照文件及运行结果已清理。需要固定样本或对照文件的脚本须在 work/pilot/ 下提供相应输入。
