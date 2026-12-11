"""Read-only inputs; reproducible paired reliability and descriptive multivariate analysis."""

import json, hashlib, math, sys, platform
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.decomposition import PCA
from .common import F, read, jl, sha
import argparse

O = T = FIG = E = None
C = ["JL", "MG", "NW", "IZ"]
CN = {"JL": "Liang", "MG": "Michelle Go", "NW": "Nia Wilson", "IZ": "Iryna Zarutska"}
LABEL = [
    "Care",
    "Victim scrutiny",
    "Justice",
    "Identity",
    "Attention",
    "Mobilization",
    "Politics",
    "Safety",
    "Anger",
]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "figure.dpi": 150})


def csv(d, name, index=True):
    d.to_csv(T / (name + ".csv"), index=index, encoding="utf-8-sig")


def save(n):
    plt.savefig(FIG / (n + ".png"), bbox_inches="tight")
    plt.close()


def heat(d, name, title, limit=1, positive=False, annot=False):
    fig, ax = plt.subplots(figsize=(10, 6 if len(d) < 15 else 8))
    cm = plt.get_cmap("YlGnBu" if positive else "RdBu_r").copy()
    cm.set_bad("#dddddd")
    im = ax.imshow(d, aspect="auto", cmap=cm, vmin=0 if positive else -limit, vmax=limit)
    ax.set_xticks(
        range(len(d.columns)),
        [LABEL[F.index(f)] if f in F else str(f) for f in d.columns],
        rotation=50,
        ha="right",
    )
    ax.set_yticks(range(len(d.index)), [LABEL[F.index(f)] if f in F else str(f) for f in d.index])
    ax.set_title(title)
    fig.colorbar(im, ax=ax)
    if annot:
        for i in range(len(d)):
            for j in range(len(d.columns)):
                val = d.iloc[i, j]
                ax.text(
                    j,
                    i,
                    "NA" if pd.isna(val) else f"{val:.2f}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if pd.notna(val) and abs(val) > 0.65 * limit else "black",
                )
    save(name)


def matrix_diagnostics(x, level, round_, group):
    cc = x.dropna()
    cov = cc.cov()
    eig = np.linalg.eigvalsh(cov) if len(cc) > 1 else np.full(len(F), np.nan)
    rank = int(np.linalg.matrix_rank(cov)) if len(cc) > 1 else 0
    return {
        "level": level,
        "round": round_,
        "group": group,
        "n": len(x),
        "complete_n": len(cc),
        "dimensions": len(x.columns),
        "raw_data_matrix_rank": int(np.linalg.matrix_rank(cc.values)) if len(cc) else 0,
        "centered_data_matrix_rank": (
            int(np.linalg.matrix_rank((cc - cc.mean()).values)) if len(cc) else 0
        ),
        "rank": rank,
        "max_possible_rank": min(len(x.columns), max(0, len(cc) - 1)),
        "condition_number": float(np.linalg.cond(cov)) if rank == len(x.columns) else None,
        "smallest_eigenvalue": float(np.nanmin(eig)) if len(cc) > 1 else None,
        "largest_eigenvalue": float(np.nanmax(eig)) if len(cc) > 1 else None,
        "constant_columns": ",".join(cc.columns[cc.nunique(dropna=True) <= 1]),
        "covariance_trace": float(np.trace(cov)) if len(cc) > 1 else None,
    }


def agreement(x, y):
    ok = x.notna() & y.notna()
    a = x[ok]
    b = y[ok]
    n11 = int((a.eq(1) & b.eq(1)).sum())
    n00 = int((a.eq(0) & b.eq(0)).sum())
    n10 = int((a.eq(1) & b.eq(0)).sum())
    n01 = int((a.eq(0) & b.eq(1)).sum())
    n = len(a)
    dis = n10 + n01
    po = (n11 + n00) / n if n else np.nan
    pe = ((n11 + n10) * (n11 + n01) + (n00 + n01) * (n00 + n10)) / n**2 if n else np.nan
    return {
        "n_total": len(x),
        "paired_valid_n": n,
        "both_null_n": int((x.isna() & y.isna()).sum()),
        "one_null_n": int((x.isna() ^ y.isna()).sum()),
        "n11": n11,
        "n00": n00,
        "r1_only_positive_n10": n10,
        "r2_only_positive_n01": n01,
        "agreement": po,
        "positive_agreement": 2 * n11 / (2 * n11 + dis) if 2 * n11 + dis else np.nan,
        "negative_agreement": 2 * n00 / (2 * n00 + dis) if 2 * n00 + dis else np.nan,
        "kappa": (po - pe) / (1 - pe) if n and pe < 1 else np.nan,
        "paired_r1_prevalence": a.mean(),
        "paired_r2_prevalence": b.mean(),
        "paired_prevalence_change_r2_minus_r1": b.mean() - a.mean(),
    }


def run_pca(X1, X2, meta, level):
    common = X1.notna().all(axis=1) & X2.notna().all(axis=1)
    XX = {1: X1.loc[common], 2: X2.loc[common]}
    mm = meta.loc[common]
    stack = pd.concat([XX[1], XX[2]], ignore_index=True)
    result = {}
    if common.sum() < 2:
        return {"status": "skipped", "reason": "fewer than two shared complete observations"}
    for mode in ["covariance", "correlation"]:
        active = stack.columns[stack.var() > 1e-12]
        if len(active) < 2:
            result[mode] = {"status": "skipped", "reason": "fewer than two nonconstant features"}
            continue
        mu = stack[active].mean()
        sd = stack[active].std(ddof=1) if mode == "correlation" else pd.Series(1.0, index=active)
        pooled = (stack[active] - mu) / sd
        ref = PCA(svd_solver="full").fit(pooled)
        cols = [f"PC{i+1}" for i in range(len(active))]
        csv(
            pd.DataFrame(ref.components_.T, index=active, columns=cols),
            f"{level}_{mode}_reference_loadings",
        )
        csv(
            pd.DataFrame(
                {
                    "eigenvalue": ref.explained_variance_,
                    "explained_ratio": ref.explained_variance_ratio_,
                    "cumulative": ref.explained_variance_ratio_.cumsum(),
                },
                index=cols,
            ),
            f"{level}_{mode}_reference_variance",
        )
        fig, ax = plt.subplots(figsize=(6, 3))
        ax.plot(
            range(1, len(active) + 1), ref.explained_variance_ratio_, "o-", label="Shared reference"
        )
        ax.set(xlabel="PC", ylabel="Explained variance ratio")
        save(f"{level}_{mode}_reference_scree")
        heat(
            pd.DataFrame(ref.components_[:3], index=cols[:3], columns=active),
            f"{level}_{mode}_reference_loadings",
            "Shared-reference eigenvector coefficients",
            1,
        )
        scores = {}
        ownratios = {}
        ownloads = {}
        allscores = []
        for k in [1, 2]:
            z = (XX[k][active] - mu) / sd
            scores[k] = ref.transform(z)
            sc = pd.DataFrame(scores[k], index=XX[k].index, columns=cols)
            csv(pd.concat([mm, sc], axis=1), f"{level}_{mode}_r{k}_common_reference_scores")
            allscores.append(scores[k])
            # Own covariance/correlation PCA is supplementary, while all comparison plots use reference axes.
            active_own = XX[k].columns[XX[k].var() > 1e-12]
            zz = XX[k][active_own]
            zz = zz - zz.mean()
            zz = zz / XX[k][active_own].std(ddof=1) if mode == "correlation" else zz
            p = PCA(svd_solver="full").fit(zz)
            ownratios[k] = p.explained_variance_ratio_.tolist()
            ownloads[k] = pd.DataFrame(
                p.components_.T,
                index=active_own,
                columns=[f"PC{i+1}" for i in range(len(active_own))],
            )
            csv(ownloads[k], f"{level}_{mode}_r{k}_own_loadings")
            csv(
                pd.DataFrame(
                    {
                        "eigenvalue": p.explained_variance_,
                        "explained_ratio": p.explained_variance_ratio_,
                        "cumulative": p.explained_variance_ratio_.cumsum(),
                    }
                ),
                f"{level}_{mode}_r{k}_own_variance",
            )
            csv(
                pd.concat(
                    [
                        mm,
                        pd.DataFrame(p.transform(zz), index=zz.index, columns=ownloads[k].columns),
                    ],
                    axis=1,
                ),
                f"{level}_{mode}_r{k}_own_scores",
            )
            fig, ax = plt.subplots(figsize=(5, 3))
            ax.plot(range(1, len(active_own) + 1), p.explained_variance_ratio_, "o-")
            ax.set(
                xlabel="PC", ylabel="Explained variance ratio", title=f"Round {k}: own {mode} PCA"
            )
            save(f"{level}_{mode}_r{k}_own_scree")
        bounds = np.concatenate(allscores)
        pad = 0.1
        fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharex=True, sharey=True)
        colors = ["#2878b5", "#ed7d31", "#40a578", "#aa66aa"]
        for k, ax in zip([1, 2], axes):
            for c, color in zip(C, colors):
                mask = mm["case_code"].eq(c).values
                ax.scatter(
                    scores[k][mask, 0],
                    scores[k][mask, 1],
                    s=38 if level == "video" else 17,
                    alpha=0.8 if level == "video" else 0.4,
                    c=color,
                    label=CN[c],
                )
            ax.set(xlabel="Reference PC1", ylabel="Reference PC2", title=f"Round {k}")
            ax.set_xlim(bounds[:, 0].min() - 0.1, bounds[:, 0].max() + 0.1)
            ax.set_ylim(bounds[:, 1].min() - 0.1, bounds[:, 1].max() + 0.1)
        axes[1].legend(fontsize=7)
        fig.suptitle(f"{level} {mode}: same reference axes; overlapping scores are not jittered")
        save(f"{level}_{mode}_paired_scores")
        displacement = np.linalg.norm(scores[2][:, :2] - scores[1][:, :2], axis=1)
        csv(
            pd.concat(
                [mm, pd.Series(displacement, index=mm.index, name="reference_pc1_pc2_distance")],
                axis=1,
            ),
            f"{level}_{mode}_score_displacements",
        )
        result[mode] = {
            "shared_n": int(common.sum()),
            "excluded_constant": list(set(F) - set(active)),
            "reference_explained_ratio": ref.explained_variance_ratio_.tolist(),
            "own_explained_ratio": ownratios,
            "reference_pc1_top": ref.components_[0].tolist(),
            "reference_pc2_top": ref.components_[1].tolist(),
            "pc1_features": list(active),
            "median_reference_score_change": float(np.median(displacement)),
        }
    return result


def main():
    global O, T, FIG, E
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    E = args.experiment.resolve()
    O = args.output.resolve()
    T = O / "tables"
    FIG = O / "figures"
    assert T.exists(), "Run codex_comment_analysis.validate into this output first"
    FIG.mkdir(exist_ok=True)
    audit = read(T / "phase3c_input_audit.json")
    assert all(
        sha(E / p) == h for p, h in audit["protected_file_sha256"].items()
    ), "Inputs changed after validation: validate first"
    mapping = pd.read_csv(
        E / "private_mapping/sampled_comments.csv", keep_default_na=False
    ).set_index("id")
    order = [r["id"] for r in jl(E / "annotation_package/anonymous_comments.jsonl")]
    mapping = mapping.loc[order]
    rows = {k: {r["id"]: r for r in jl(E / f"annotations/round{k}/labels.jsonl")} for k in [1, 2]}
    X = {
        k: pd.DataFrame(
            {i: r["labels"] for i, r in rows[k].items() if r["technical_status"] == "success"}
        )
        .T.reindex(order)
        .astype(float)[F]
        for k in [1, 2]
    }
    metadata = mapping[["case_code", "video_id", "stage_code", "channel"]]
    summary = []
    stability = []
    differences = []
    diagnostics = []
    mats = {}
    V = {}
    shared = X[1].notna().all(axis=1) & X[2].notna().all(axis=1)
    for k in [1, 2]:
        csv(
            pd.concat(
                [
                    mapping[
                        [
                            "comment_id",
                            "video_id",
                            "case_code",
                            "stage_code",
                            "published_time_display",
                            "observed_at_utc",
                        ]
                    ],
                    X[k],
                ],
                axis=1,
            ),
            f"r{k}_comment_features",
        )
        V[k] = X[k].groupby(mapping.video_id).mean()
        N = X[k].groupby(mapping.video_id).count()
        csv(V[k], f"r{k}_video_features")
        csv(N, f"r{k}_video_feature_denominators")
        vm = (
            mapping.groupby("video_id")[["case_code", "stage_code", "channel"]]
            .first()
            .reindex(V[k].index)
        )
        csv(pd.concat([vm, V[k]], axis=1), f"r{k}_video_features_with_metadata")
        for c in ["ALL"] + C:
            idx = mapping.index if c == "ALL" else mapping.index[mapping.case_code.eq(c)]
            g = X[k].loc[idx]
            v = V[k] if c == "ALL" else V[k].loc[vm.case_code.eq(c)]
            for f in F:
                summary.append(
                    {
                        "round": k,
                        "case": c,
                        "feature": f,
                        "n": len(g),
                        "valid_n": g[f].count(),
                        "positive_n": int(g[f].eq(1).sum()),
                        "mean": g[f].mean(),
                        "variance_ddof1": g[f].var(),
                        "missing_n": int(g[f].isna().sum()),
                        "missing_prop": g[f].isna().mean(),
                        "video_equal_mean": v[f].mean(),
                        "video_n_valid": v[f].count(),
                        "video_sd": v[f].std(),
                    }
                )
            own = g.dropna()
            primary = g.loc[shared.loc[idx]]
            cov = primary.cov()
            corr = primary.corr()
            mats[k, c] = (cov, corr)
            for metric, mat in [("covariance", cov), ("correlation", corr)]:
                csv(mat, f"r{k}_{c}_{metric}_shared_complete")
            csv(own.cov(), f"r{k}_{c}_covariance_own_complete")
            csv(own.corr(), f"r{k}_{c}_correlation_own_complete")
            csv(g.notna().astype(int).T @ g.notna().astype(int), f"r{k}_{c}_pairwise_n")
            csv(g.cov(), f"r{k}_{c}_covariance_pairwise")
            csv(g.corr(), f"r{k}_{c}_correlation_pairwise")
            diagnostics.append(matrix_diagnostics(primary, "comment_shared_complete", k, c))
            diagnostics.append(matrix_diagnostics(v, "video_available_means", k, c))
            for metric, mat in [("covariance", cov), ("correlation", corr)]:
                if metric == "correlation":
                    heat(
                        mat,
                        f"r{k}_{c}_correlation",
                        f"{CN.get(c,c)} round {k} Pearson correlation; common complete n={len(primary)}",
                        1,
                    )
            if c == "ALL":
                heat(
                    cov, f"r{k}_ALL_covariance", f"Round {k} covariance; shared complete cases", 0.3
                )
        heat(
            V[k].reindex(vm.sort_values(["case_code", "stage_code"]).index),
            f"r{k}_video_features",
            f"Round {k} video positive proportions; available denominators",
            1,
            True,
        )
        for case, g in X[k].groupby(mapping.case_code):
            csv(
                (g.eq(1).astype(int).T @ g.eq(1).astype(int))
                / (g.notna().astype(int).T @ g.notna().astype(int)),
                f"r{k}_{case}_joint_positive_proportions",
            )
        csv(
            X[k]
            .ne(0)
            .where(X[k].notna(), False)
            .sum(axis=1)
            .value_counts()
            .sort_index()
            .rename("n"),
            f"r{k}_observed_nonzero_count",
        )
    s = pd.DataFrame(summary)
    csv(s, "label_summary", False)
    for k in [1, 2]:
        for weighting in ["mean", "video_equal_mean"]:
            csv(
                s[s["round"].eq(k) & s.case.ne("ALL")]
                .pivot(index="case", columns="feature", values=weighting)
                .reindex(index=C, columns=F),
                f"r{k}_case_{weighting}_vectors",
            )
        own = X[k].dropna()
        for mode in ["covariance", "correlation"]:
            active = own.columns[own.var() > 1e-12]
            if len(own) < 2 or len(active) < 2:
                continue
            zz = own[active] - own[active].mean()
            zz = zz / own[active].std(ddof=1) if mode == "correlation" else zz
            p = PCA(svd_solver="full").fit(zz)
            csv(
                pd.DataFrame(
                    {
                        "eigenvalue": p.explained_variance_,
                        "explained_ratio": p.explained_variance_ratio_,
                    }
                ),
                f"comment_{mode}_r{k}_own_complete_sensitivity_variance",
            )
            csv(
                pd.DataFrame(
                    p.components_.T, index=active, columns=[f"PC{i+1}" for i in range(len(active))]
                ),
                f"comment_{mode}_r{k}_own_complete_sensitivity_loadings",
            )
    for case in ["ALL"] + C:
        idx = mapping.index if case == "ALL" else mapping.index[mapping.case_code.eq(case)]
        for f in F:
            stability.append(
                {"case": case, "feature": f, **agreement(X[1].loc[idx, f], X[2].loc[idx, f])}
            )
    stable = pd.DataFrame(stability)
    csv(stable, "label_stability", False)
    for metric in ["agreement", "positive_agreement", "negative_agreement", "kappa"]:
        heat(
            stable.pivot(index="case", columns="feature", values=metric).reindex(
                index=["ALL"] + C, columns=F
            ),
            f"stability_{metric}",
            metric + "; pairwise nonmissing only",
            1,
            metric != "kappa",
            True,
        )
    # The missing-state table distinguishes observed value disagreements from null changes.
    changed = {}
    disrows = []
    for sid in order:
        r1 = X[1].loc[sid]
        r2 = X[2].loc[sid]
        different = [
            f
            for f in F
            if not (
                (pd.isna(r1[f]) and pd.isna(r2[f]))
                or (pd.notna(r1[f]) and pd.notna(r2[f]) and r1[f] == r2[f])
            )
        ]
        binary = [f for f in different if pd.notna(r1[f]) and pd.notna(r2[f])]
        changed[sid] = different
        if different:
            disrows.append(
                {
                    "id": sid,
                    "case_code": mapping.loc[sid, "case_code"],
                    "video_id": mapping.loc[sid, "video_id"],
                    "changed_features": ",".join(different),
                    "binary_disagreements": ",".join(binary),
                    "changed_feature_n": len(different),
                    "binary_disagreement_n": len(binary),
                    "content": mapping.loc[sid, "content"],
                    "round1_labels": json.dumps(rows[1][sid]["labels"]),
                    "round2_labels": json.dumps(rows[2][sid]["labels"]),
                    "round1_evidence": json.dumps(rows[1][sid]["evidence"], ensure_ascii=False),
                    "round2_evidence": json.dumps(rows[2][sid]["evidence"], ensure_ascii=False),
                    "round1_ambiguities": json.dumps(
                        rows[1][sid]["ambiguities"], ensure_ascii=False
                    ),
                    "round2_ambiguities": json.dumps(
                        rows[2][sid]["ambiguities"], ensure_ascii=False
                    ),
                }
            )
    dis = pd.DataFrame(
        disrows,
        columns=[
            "id",
            "case_code",
            "video_id",
            "changed_features",
            "binary_disagreements",
            "changed_feature_n",
            "binary_disagreement_n",
            "content",
            "round1_labels",
            "round2_labels",
            "round1_evidence",
            "round2_evidence",
            "round1_ambiguities",
            "round2_ambiguities",
        ],
    )
    csv(dis, "disagreements", False)
    csv(
        dis[dis.changed_features.str.contains("victim_scrutiny")],
        "victim_scrutiny_disagreements",
        False,
    )
    allvs = []
    for sid in order:
        if (
            X[1].loc[sid, "victim_scrutiny"] == 1
            or X[2].loc[sid, "victim_scrutiny"] == 1
            or pd.isna(X[1].loc[sid, "victim_scrutiny"])
            or pd.isna(X[2].loc[sid, "victim_scrutiny"])
        ):
            allvs.append(
                {
                    "id": sid,
                    "case_code": mapping.loc[sid, "case_code"],
                    "video_id": mapping.loc[sid, "video_id"],
                    "content": mapping.loc[sid, "content"],
                    "round1": X[1].loc[sid, "victim_scrutiny"],
                    "round2": X[2].loc[sid, "victim_scrutiny"],
                    "round1_evidence": json.dumps(
                        rows[1][sid]["evidence"].get("victim_scrutiny", []), ensure_ascii=False
                    ),
                    "round2_evidence": json.dumps(
                        rows[2][sid]["evidence"].get("victim_scrutiny", []), ensure_ascii=False
                    ),
                    "round1_ambiguity": json.dumps(
                        rows[1][sid]["ambiguities"].get("victim_scrutiny"), ensure_ascii=False
                    ),
                    "round2_ambiguity": json.dumps(
                        rows[2][sid]["ambiguities"].get("victim_scrutiny"), ensure_ascii=False
                    ),
                }
            )
    csv(pd.DataFrame(allvs), "victim_scrutiny_candidates", False)
    # Prevalence panels: same [0,1] scale, numeric labels. No hypothesis testing.
    for weighting in ["mean", "video_equal_mean"]:
        fig, axes = plt.subplots(3, 3, figsize=(12, 10), sharey=True)
        for f, ax, title in zip(F, axes.flat, LABEL):
            xx = np.arange(4)
            for k, color in [(1, "#2878b5"), (2, "#ed7d31")]:
                vals = s[s["round"].eq(k) & s.feature.eq(f)].set_index("case").loc[C, weighting]
                bars = ax.bar(
                    xx + (0.18 if k == 2 else -0.18), vals, 0.36, label=f"Round {k}", color=color
                )
                ax.bar_label(
                    bars, labels=[f"{v*100:.1f}" for v in vals], fontsize=6, padding=2, rotation=60
                )
            ax.set_ylim(0, 1.04)
            ax.set_xticks(xx, C)
            ax.set_title(title)
            ax.set_ylabel("Positive proportion")
        axes[0, 0].legend(fontsize=7)
        fig.suptitle(
            "Comment-weighted"
            if weighting == "mean"
            else "Equal-video mean of positive proportions"
        )
        fig.tight_layout()
        save("case_prevalence_" + weighting)
    for k in [1, 2]:
        stage = X[k].groupby([mapping.case_code, mapping.stage_code]).mean()
        counts = X[k].groupby([mapping.case_code, mapping.stage_code]).count()
        csv(stage, f"r{k}_stage_means")
        csv(counts, f"r{k}_stage_denominators")
        heat(
            stage,
            f"r{k}_stage_means",
            "Case x stage proportions (A/B from source metadata)",
            1,
            True,
        )
    # Within-case video SD, case mean gaps and repeated-label measurement shifts, same proportion units.
    measurement = []
    contrasts = []
    for f in F:
        for c in C:
            ss = s[s.feature.eq(f) & s.case.eq(c)].set_index("round")
            vids = vm.index[vm.case_code.eq(c)]
            delta = V[2].loc[vids, f] - V[1].loc[vids, f]
            measurement.append(
                {
                    "feature": f,
                    "case": c,
                    "r1_comment_mean": ss.loc[1, "mean"],
                    "r2_comment_mean": ss.loc[2, "mean"],
                    "comment_mean_shift": ss.loc[2, "mean"] - ss.loc[1, "mean"],
                    "r1_equal_video_mean": ss.loc[1, "video_equal_mean"],
                    "r2_equal_video_mean": ss.loc[2, "video_equal_mean"],
                    "r1_within_video_sd": ss.loc[1, "video_sd"],
                    "r2_within_video_sd": ss.loc[2, "video_sd"],
                    "video_shift_mean_absolute": delta.abs().mean(),
                    "video_shift_max_absolute": delta.abs().max(),
                }
            )
        for ia, a in enumerate(C):
            for b in C[ia + 1 :]:
                for weighting in ["mean", "video_equal_mean"]:
                    vals = {
                        k: s[s["round"].eq(k) & s.feature.eq(f)].set_index("case")[weighting]
                        for k in [1, 2]
                    }
                    d1 = vals[1][a] - vals[1][b]
                    d2 = vals[2][a] - vals[2][b]
                    contrasts.append(
                        {
                            "feature": f,
                            "case_a": a,
                            "case_b": b,
                            "weighting": weighting,
                            "round1_difference": d1,
                            "round2_difference": d2,
                            "difference_change": d2 - d1,
                            "minimum_over_two_rounds": min(d1, d2),
                            "maximum_over_two_rounds": max(d1, d2),
                            "same_strict_direction": d1 * d2 > 0,
                        }
                    )
    csv(pd.DataFrame(measurement), "case_within_between_repeat_comparison", False)
    contrast = pd.DataFrame(contrasts)
    csv(contrast, "case_contrasts_across_rounds", False)
    fig, axes = plt.subplots(3, 3, figsize=(12, 11), sharey=True)
    for f, ax, title in zip(F, axes.flat, LABEL):
        cc = contrast[contrast.feature.eq(f) & contrast.weighting.eq("mean")]
        xx = np.arange(len(cc))
        ax.vlines(xx, cc.minimum_over_two_rounds, cc.maximum_over_two_rounds, color="#555555", lw=3)
        ax.scatter(xx - 0.07, cc.round1_difference, label="R1", s=15)
        ax.scatter(xx + 0.07, cc.round2_difference, label="R2", s=15)
        ax.axhline(0, color="gray", lw=0.5)
        ax.set_xticks(xx, [a + "-" + b for a, b in zip(cc.case_a, cc.case_b)], rotation=60)
        ax.set_ylim(-1, 1)
        ax.set_title(title)
    axes[0, 0].legend()
    fig.suptitle("Pairwise case mean differences: range across two rounds (not CI)")
    fig.tight_layout()
    save("case_difference_repeat_range")
    dv = V[2] - V[1]
    csv(dv, "video_feature_change_r2_minus_r1")
    heat(
        dv.reindex(vm.sort_values(["case_code", "stage_code"]).index),
        "video_feature_round_change",
        "Video proportion difference R2 - R1",
        1,
    )
    changes = []
    for c in ["ALL"] + C:
        for idx, metric in [(0, "covariance"), (1, "correlation")]:
            a, b = mats[1, c][idx], mats[2, c][idx]
            diff = b - a
            csv(diff, f"{c}_{metric}_change_r2_minus_r1")
            valid = np.isfinite(a) & np.isfinite(b)
            changes.append(
                {
                    "case": c,
                    "matrix": metric,
                    "common_valid_cells": int(valid.to_numpy().sum()),
                    "frobenius_difference_valid_cells": float(
                        np.sqrt((diff.where(valid) ** 2).sum().sum())
                    ),
                    "max_abs_difference": float(diff.abs().max().max()),
                }
            )
            if metric == "correlation":
                heat(diff, f"{c}_correlation_round_change", f"{CN.get(c,c)} correlation R2 - R1", 1)
    csv(pd.DataFrame(changes), "matrix_round_change", False)
    # Between-case correlation contrasts are descriptive and include missing/constant columns as NA.
    for k in [1, 2]:
        for a, b in [("JL", "IZ"), ("MG", "NW")]:
            heat(
                mats[k, a][1] - mats[k, b][1],
                f"r{k}_{a}_{b}_correlation_case_difference",
                f"Round {k}: correlation {a} - {b}",
                1,
            )
    csv(pd.DataFrame(diagnostics), "matrix_diagnostics", False)
    pooled = []
    for k in [1, 2]:
        W = np.zeros((9, 9))
        df = 0
        for c in C:
            g = V[k].loc[vm.case_code.eq(c)].dropna()
            if len(g) > 1:
                W += (len(g) - 1) * g.cov().values
                df += len(g) - 1
        if df:
            W /= df
            rank = np.linalg.matrix_rank(W)
            eig = np.linalg.eigvalsh(W)
            pooled.append(
                {
                    "round": k,
                    "residual_df": df,
                    "rank": int(rank),
                    "condition_number": float(np.linalg.cond(W)) if rank == 9 else None,
                    "min_eigenvalue": eig.min(),
                    "max_eigenvalue": eig.max(),
                }
            )
        else:
            W[:] = np.nan
            pooled.append(
                {
                    "round": k,
                    "residual_df": 0,
                    "rank": None,
                    "condition_number": None,
                    "min_eigenvalue": None,
                    "max_eigenvalue": None,
                }
            )
        csv(pd.DataFrame(W, index=F, columns=F), f"r{k}_video_pooled_within_case_covariance")
    csv(pd.DataFrame(pooled), "video_pooled_within_case_diagnostics", False)
    # Common reference PCA for both rounds, no cross-round axis ambiguity.
    pca_comment = run_pca(X[1], X[2], metadata, "comment")
    pca_video = run_pca(V[1], V[2], vm, "video")
    # Balanced 32 random + 28 targeted disagreement comments; sampling strata remain explicit.
    rng = np.random.default_rng(42)
    selection = []
    for c in C:
        ids = mapping.index[mapping.case_code.eq(c)].tolist()
        randomids = rng.choice(ids, min(8, len(ids)), replace=False).tolist()
        selection.extend((i, "random", c) for i in randomids)
        pool = [i for i in ids if i not in randomids and changed[i]]
        rng.shuffle(pool)
        pool.sort(key=lambda i: (-int("victim_scrutiny" in changed[i]), -len(changed[i])))
        selection.extend((i, "disagreement_targeted", c) for i in pool[:7])
    manual = []
    for sid, stratum, c in selection:
        row = {
            "id": sid,
            "case_code": c,
            "video_id": mapping.loc[sid, "video_id"],
            "selection": stratum,
            "content": mapping.loc[sid, "content"],
            "changed_features": ",".join(changed[sid]),
        }
        for k in [1, 2]:
            r = rows[k][sid]
            row.update({f"round{k}_{f}": r["labels"][f] for f in F})
            row[f"round{k}_evidence"] = json.dumps(r["evidence"], ensure_ascii=False)
            row[f"round{k}_ambiguities"] = json.dumps(r["ambiguities"], ensure_ascii=False)
        row.update({"human_" + f: "" for f in F})
        row["human_notes"] = ""
        manual.append(row)
    assert len({r["id"] for r in manual}) == len(manual)
    pd.DataFrame(manual).to_csv(O / "manual_review.csv", index=False, encoding="utf-8-sig")
    # Agreement by fixed batch for context/continuation diagnostics, not extra independent replicates.
    bm = read(E / "annotation_package/batch_manifest.json")
    bs = []
    for b in bm["batches"]:
        for f in F:
            bs.append(
                {
                    "batch": b["batch_id"],
                    "feature": f,
                    **agreement(X[1].loc[b["ids"], f], X[2].loc[b["ids"], f]),
                }
            )
    csv(pd.DataFrame(bs), "batch_agreement", False)
    own_cases = {}
    for k in [1, 2]:
        zz = []
        for c in C:
            g = X[k].loc[mapping.case_code.eq(c)]
            zz.append(g.mean())
        own_cases[k] = int(np.linalg.matrix_rank(pd.DataFrame(zz).cov()))
    result = {
        "n": len(mapping),
        "case_sizes": mapping.case_code.value_counts().to_dict(),
        "video_sizes": vm.case_code.value_counts().to_dict(),
        "shared_complete_n": int(shared.sum()),
        "own_complete_n": {k: int(X[k].notna().all(axis=1).sum()) for k in [1, 2]},
        "comments_with_any_value_or_missingness_disagreement": len(dis),
        "comments_with_any_binary_disagreement": int(dis.binary_disagreement_n.gt(0).sum()),
        "exact_vector_match_including_same_null_n": len(mapping) - len(dis),
        "pca_comment": pca_comment,
        "pca_video": pca_video,
        "pooled_video_within_case": pooled,
        "case_mean_covariance_rank": own_cases,
        "all_zero_complete_vectors": {k: int(X[k].eq(0).all(axis=1).sum()) for k in [1, 2]},
        "manual_review_counts": pd.DataFrame(manual)
        .groupby(["case_code", "selection"])
        .size()
        .unstack(fill_value=0)
        .to_dict(),
        "outputs_are_descriptive_no_formal_tests": True,
    }
    (T / "phase3c_analysis_summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    import sklearn, scipy

    versions = {
        "python": sys.version,
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "matplotlib": matplotlib.__version__,
        "sklearn": sklearn.__version__,
        "scipy": scipy.__version__,
    }
    (T / "phase3c_environment.json").write_text(json.dumps(versions, indent=2), encoding="utf-8")
    assert all(
        sha(E / p) == h for p, h in audit["protected_file_sha256"].items()
    ), "Frozen input or original annotation mutated"
    print(
        stable[stable.case.eq("ALL")][
            [
                "feature",
                "paired_valid_n",
                "n11",
                "r1_only_positive_n10",
                "r2_only_positive_n01",
                "agreement",
                "positive_agreement",
                "negative_agreement",
                "kappa",
            ]
        ]
        .round(4)
        .to_string(index=False)
    )
    print(
        "Shared complete",
        shared.sum(),
        "vector disagreements",
        len(dis),
        "manual review",
        len(manual),
    )


if __name__ == "__main__":
    main()
