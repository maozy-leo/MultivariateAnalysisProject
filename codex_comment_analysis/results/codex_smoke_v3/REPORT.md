# 九维重复编码：汇总报告

Codebook v3.1。实际样本1002条，案件样本数{'JL': 500, 'MG': 200, 'IZ': 180, 'NW': 122}；视频数{'JL': 10, 'IZ': 5, 'NW': 4, 'MG': 4}。原文、逐条标签、私有映射及模型输出不嵌入本汇总报告。独立性与模型版本以本地运行元信息为准，不因高一致率宣称准确率。

## 完成与重复一致性

两轮成功数分别为1002/1002；语义null单元格202/182。输入哈希、ID、Schema、逐字证据及raw/批次/合并一致性已检查。技术失败不当作语义null，null不填0。

| 标签 | 配对有效n | 共同阳性 | 总体一致率 | 阳性一致率 | 阴性一致率 | Kappa |
|---|---|---|---|---|---|---|
| care | 984 | 153 | 0.987 | 0.959 | 0.992 | 0.951 |
| victim_scrutiny | 1000 | 9 | 0.999 | 0.947 | 0.999 | 0.947 |
| justice | 965 | 285 | 0.981 | 0.969 | 0.987 | 0.956 |
| identity | 919 | 270 | 0.998 | 0.996 | 0.998 | 0.995 |
| attention | 991 | 119 | 0.988 | 0.952 | 0.993 | 0.945 |
| mobilization | 973 | 106 | 0.996 | 0.981 | 0.998 | 0.979 |
| politics | 986 | 175 | 0.984 | 0.956 | 0.990 | 0.946 |
| safety | 992 | 204 | 0.975 | 0.942 | 0.984 | 0.926 |
| anger | 978 | 245 | 0.921 | 0.864 | 0.945 | 0.810 |


配对只用两轮均有0/1的评论。a、d为共同阳性/阴性，b、c为两种分歧：阳性一致率2a/(2a+b+c)，阴性一致率2d/(2d+b+c)。零分母保留缺失。Kappa受边际分布影响；低频标签应同时看共同阳性数，而非只看总体一致率。

![Kappa](figures/stability_kappa.png)

## 案件分布与汇总权重

以下为各轮逐标签有效数分母的评论样本加权比例，不代表独立用户或全网舆论。视频等权结果另见case_within_between_repeat_comparison.csv，表示先求各视频比例后取等权平均。两种统计量回答不同问题，小视频可放大比例波动。

![案件出现率](figures/case_prevalence_mean.png)

| 案件 | 标签 | R1比例 | R2比例 |
|---|---|---|---|
| IZ | anger | 0.345 | 0.278 |
| IZ | attention | 0.153 | 0.145 |
| IZ | care | 0.275 | 0.279 |
| IZ | identity | 0.315 | 0.319 |
| IZ | justice | 0.261 | 0.253 |
| IZ | mobilization | 0.096 | 0.095 |
| IZ | politics | 0.219 | 0.208 |
| IZ | safety | 0.202 | 0.197 |
| IZ | victim_scrutiny | 0.017 | 0.017 |
| JL | anger | 0.342 | 0.267 |
| JL | attention | 0.103 | 0.101 |
| JL | care | 0.112 | 0.117 |
| JL | identity | 0.279 | 0.279 |
| JL | justice | 0.418 | 0.410 |
| JL | mobilization | 0.107 | 0.109 |
| JL | politics | 0.181 | 0.174 |
| JL | safety | 0.157 | 0.153 |
| JL | victim_scrutiny | 0.008 | 0.008 |
| MG | anger | 0.263 | 0.225 |
| MG | attention | 0.126 | 0.136 |
| MG | care | 0.202 | 0.206 |
| MG | identity | 0.277 | 0.275 |
| MG | justice | 0.176 | 0.172 |
| MG | mobilization | 0.112 | 0.107 |
| MG | politics | 0.255 | 0.256 |
| MG | safety | 0.429 | 0.416 |
| MG | victim_scrutiny | 0.005 | 0.005 |
| NW | anger | 0.322 | 0.235 |
| NW | attention | 0.190 | 0.198 |
| NW | care | 0.144 | 0.142 |
| NW | identity | 0.357 | 0.350 |
| NW | justice | 0.168 | 0.160 |
| NW | mobilization | 0.154 | 0.158 |
| NW | politics | 0.050 | 0.074 |
| NW | safety | 0.180 | 0.180 |
| NW | victim_scrutiny | 0.016 | 0.016 |


## 协方差与PCA

共同九维完整评论794条；各轮自身完整数为{'1': 816, '2': 829}。主协方差及PCA使用共同完整样本，另存各轮自身完整、pairwise矩阵和分母；完整案例删除可能有选择性。PCA比较图共用两轮堆叠数据拟合的参考中心、尺度与轴，堆叠不增加独立观测数。各轮自身PCA仅作补充。

![评论共同参考PCA](figures/comment_covariance_paired_scores.png)
![视频共同参考PCA](figures/video_covariance_paired_scores.png)

矩阵秩、恒定列、条件数和组内合并协方差见matrix_diagnostics.csv及video_pooled_within_case_diagnostics.csv。满秩不等于稳定可推断，视频之间/同一活动报道也未必独立。未强行运行MANOVA、CCA或显著性检验，案件差异不是族裔效应。身份标签涵盖国籍、宗教、移民/难民等，不等于种族动机判定。

## 人工复核与范围限制

本地manual_review.csv按案件分层抽取随机样本，并额外选取不重叠的分歧样本；样本不足时如实减少，不能伪造。两类selection不能混算总体错误率。该表含原文/逐条标签，应留在忽略的工作目录，不公开上传。

完整标注依赖独立LLM会话，语言待核与人工金标准依赖人工/研究者判定，流程不是完全自动化。精确模型版本、temperature或后端连续性未知时必须写unknown。同名标签不同版本/不同提供商规范不能直接合并；DeepSeek格式转换不能补造原本没有的逐条证据。
