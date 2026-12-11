# 评论主题标注

[label.py](label.py)读取项目数据库或冻结样本，用同一份[提示词](prompt.txt)和[九标签词典](codebook.json)进行两轮独立乱序标注。默认模型为项目配置的 deepseek-flash，沿用服务端默认推理模式。每批最多 32 条，模型仅收到短 ID、当前正文和所属讨论串的顶层正文。

## 准备

从项目根目录运行：

```sh
conda run -n myenv python -m pip install -r requirements.txt
```

在根目录创建 .env 文件。将示例中的占位值换为自己的密钥；Git 已忽略此文件。

```dotenv
API_KEY=your_deepseek_key
BASE_URL=https://api.deepseek.com
MODEL=deepseek-flash
```

## 运行

从 SQLite 快照抽取每层最多 16 条非空正文。种子和数据库内容相同时抽样可复现。执行命令会产生 API 费用。

```sh
conda run -n myenv python annotation/label.py --per-group 16 --seed 9200 --output data/results/run01
```

也可以对已有样本重跑。输入为 JSON 数组，每项至少包含唯一字符串 id、字符串 comment、字符串或 null 的 thread_root；案件、阶段、视频和原始评论 ID 等元数据会随结果保留。

```sh
conda run -n myenv python annotation/label.py --sample data/results/run01/sample.json --output data/results/replay
```

中断后再次执行原命令即可从已校验批次继续。输出目录只供一个运行实例使用。样本、模型、种子或提示词变化时使用新目录。

## 输出

- sample.json 保存实际使用的样本和原序。manifest.json 记录样本与配置的指纹。
- round1_*.json 与 round2_*.json 保存各批原始分类、模型名和 token 用量。
- labeled.jsonl 每条评论一行，round1 和 round2 分别保留九项判断；themes 为分析用共识列。两轮均判阳性取 1，均判无明确主题证据取 0，有分歧或任一轮不确定取 null。

九列依次为 care（受害者关怀）、victim_scrutiny（受害者行为与责任审视）、justice（执法、司法与刑罚）、identity（族裔身份、歧视与族群关系）、attention（媒体报道与社会关注）、mobilization（集体行动与社会动员）、politics（政府、政治与制度）、safety（公共安全）、anger（愤怒）。标签允许共现；计算出现率时，以该列非缺失评论数为分母。
