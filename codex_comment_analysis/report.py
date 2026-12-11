"""Render a portable aggregate-only report. Never read or quote comment text."""

import argparse
from pathlib import Path
import pandas as pd
import markdown
from .common import read


def table(cols, rows):
    return (
        "| "
        + " | ".join(cols)
        + " |\n|"
        + "|".join(["---"] * len(cols))
        + "|\n"
        + "".join("| " + " | ".join(str(x) for x in r) + " |\n" for r in rows)
    )


def generate(analysis):
    output = Path(analysis).resolve()
    t = output / "tables"
    summary = read(t / "phase3c_analysis_summary.json")
    audit = read(t / "phase3c_input_audit.json")
    st = pd.read_csv(t / "label_stability.csv")
    s = pd.read_csv(t / "label_summary.csv")
    g = st[st.case.eq("ALL")]
    stability = table(
        ["标签", "配对有效n", "共同阳性", "总体一致率", "阳性一致率", "阴性一致率", "Kappa"],
        [
            [
                r.feature,
                int(r.paired_valid_n),
                int(r.n11),
                f"{r.agreement:.3f}",
                f"{r.positive_agreement:.3f}",
                f"{r.negative_agreement:.3f}",
                f"{r.kappa:.3f}",
            ]
            for _, r in g.iterrows()
        ],
    )
    means = s[s.case.ne("ALL")].pivot(index=["case", "feature"], columns="round", values="mean")
    prevalence = table(
        ["案件", "标签", "R1比例", "R2比例"],
        [[c, f, f"{row[1]:.3f}", f"{row[2]:.3f}"] for (c, f), row in means.iterrows()],
    )
    text = f"""# 九维重复编码：汇总报告

Codebook v3.1。实际样本{summary['n']}条，案件样本数{summary['case_sizes']}；视频数{summary['video_sizes']}。原文、逐条标签、私有映射及模型输出不嵌入本汇总报告。独立性与模型版本以本地运行元信息为准，不因高一致率宣称准确率。

## 完成与重复一致性

两轮成功数分别为{audit['rounds']['round1']['success_n']}/{audit['rounds']['round2']['success_n']}；语义null单元格{audit['rounds']['round1']['semantic_null_cells']}/{audit['rounds']['round2']['semantic_null_cells']}。输入哈希、ID、Schema、逐字证据及raw/批次/合并一致性已检查。技术失败不当作语义null，null不填0。

{stability}

配对只用两轮均有0/1的评论。a、d为共同阳性/阴性，b、c为两种分歧：阳性一致率2a/(2a+b+c)，阴性一致率2d/(2d+b+c)。零分母保留缺失。Kappa受边际分布影响；低频标签应同时看共同阳性数，而非只看总体一致率。

![Kappa](figures/stability_kappa.png)

## 案件分布与汇总权重

以下为各轮逐标签有效数分母的评论样本加权比例，不代表独立用户或全网舆论。视频等权结果另见case_within_between_repeat_comparison.csv，表示先求各视频比例后取等权平均。两种统计量回答不同问题，小视频可放大比例波动。

![案件出现率](figures/case_prevalence_mean.png)

{prevalence}

## 协方差与PCA

共同九维完整评论{summary['shared_complete_n']}条；各轮自身完整数为{summary['own_complete_n']}。主协方差及PCA使用共同完整样本，另存各轮自身完整、pairwise矩阵和分母；完整案例删除可能有选择性。PCA比较图共用两轮堆叠数据拟合的参考中心、尺度与轴，堆叠不增加独立观测数。各轮自身PCA仅作补充。

![评论共同参考PCA](figures/comment_covariance_paired_scores.png)
![视频共同参考PCA](figures/video_covariance_paired_scores.png)

矩阵秩、恒定列、条件数和组内合并协方差见matrix_diagnostics.csv及video_pooled_within_case_diagnostics.csv。满秩不等于稳定可推断，视频之间/同一活动报道也未必独立。未强行运行MANOVA、CCA或显著性检验，案件差异不是族裔效应。身份标签涵盖国籍、宗教、移民/难民等，不等于种族动机判定。

## 人工复核与范围限制

本地manual_review.csv按案件分层抽取随机样本，并额外选取不重叠的分歧样本；样本不足时如实减少，不能伪造。两类selection不能混算总体错误率。该表含原文/逐条标签，应留在忽略的工作目录，不公开上传。

完整标注依赖独立LLM会话，语言待核与人工金标准依赖人工/研究者判定，流程不是完全自动化。精确模型版本、temperature或后端连续性未知时必须写unknown。同名标签不同版本/不同提供商规范不能直接合并；DeepSeek格式转换不能补造原本没有的逐条证据。
"""
    import re

    text = re.sub(
        r"!\[[^\]]*\]\(([^)]+)\)",
        lambda m: m.group(0) if (output / m.group(1)).exists() else "（数据不足，未生成该PCA图）",
        text,
    )
    (output / "report.md").write_text(text, encoding="utf-8")
    html = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>重复编码汇总</title><style>@page{size:A4;margin:15mm}body{font:10pt/1.5 sans-serif}table{border-collapse:collapse;width:100%;font-size:8pt}td,th{border:1px solid #aaa;padding:4px}img{width:100%;max-height:230mm;object-fit:contain}tr,p:has(img){break-inside:avoid}h2{break-after:avoid}</style><body>'
        + markdown.markdown(text, extensions=["tables"])
        + "</body></html>"
    )
    (output / "report.html").write_text(html, encoding="utf-8")
    return output / "report.md"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--analysis", type=Path, required=True)
    a = p.parse_args()
    print(generate(a.analysis))


if __name__ == "__main__":
    main()
