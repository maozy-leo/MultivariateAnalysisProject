"""Rebuild aggregate PCA diagnostics for the 28 investigation videos in expanded."""
import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
L = "care victim_scrutiny justice identity attention mobilization politics safety".split()


def read_posts(root):
    inventory = (root / "视频清单.md").read_text(encoding="utf-8")
    videos = set(re.findall(r"watch\?v=([\w-]+)\) \| 案情调查", inventory))
    data = root / "data/transit"
    with closing(sqlite3.connect((data / "comments.sqlite").resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = pd.read_sql_query("""
            SELECT c.video_id AS video,c.comment_id AS id,c.parent_comment_id AS parent,
                   v.case_code AS cid, c.content
            FROM comments c JOIN videos v USING(video_id)
        """, db)
    rows = rows[rows.video.isin(videos)].copy()
    rows["reply"] = rows.parent.notna()
    rows["thread"] = rows.parent.fillna(rows.id)
    keys = ["video", "id"]
    roots = set(map(tuple, rows.loc[~rows.reply, keys].values))
    assert set(map(tuple, rows[["video","thread"]].values)) <= roots
    rows = rows[rows.content.fillna("").str.strip() != ""].drop(columns=["parent","content"])
    with np.load(data / "round1.npz", allow_pickle=False) as d:
        cols = d["label_names"].tolist()
        a = pd.DataFrame(d["themes"], columns=cols)[L].assign(video=d["video_id"], id=d["comment_id"])
    x = rows.merge(a[a.video.isin(rows.video)], how="outer", on=keys, validate="1:1", indicator=True)
    assert (x._merge == "both").all() and x[L].isin([0,1,-1]).all().all()
    assert (len(x), x.reply.sum(), x.video.nunique(), x.cid.nunique()) == (37297,13653,28,12)
    assert x[L].eq(-1).sum().sum() == 1358
    x[L] = x[L].replace(-1, np.nan)
    return x


def profiles(x, keys):
    group = x.groupby(keys, sort=True)
    return group[L].mean().assign(n=group.size(), replies=group.reply.sum()).reset_index()


def weights(df, balanced):
    w = 1/df.groupby("cid").cid.transform("size").to_numpy() if balanced else np.ones(len(df))
    return w/w.sum()


def fit(df, corr, balanced=True, center="global"):
    w = weights(df, balanced)
    raw = df[L].to_numpy()
    mu = w @ raw if center == "global" else df.groupby(center)[L].transform("mean").to_numpy()
    z = raw - mu
    sd = np.sqrt(w @ (z*z))
    scale = sd if corr else np.ones(len(L))
    z = z/scale
    S = (z.T*w) @ z
    eig, V = np.linalg.eigh(S)
    eig, V = eig[::-1], V[:,::-1]
    V *= np.where(V[L.index("identity")] < 0, -1, 1)
    score = z @ V
    assert np.allclose((score.T*w) @ score, np.diag(eig))
    assert np.allclose(np.linalg.svd(z*np.sqrt(w[:,None]), compute_uv=False)**2, eig)
    loading = V*np.sqrt(np.maximum(eig, 0))/(sd/scale)[:,None]
    return eig/eig.sum(), V, loading, score, mu, scale


def diagnostics(df, corr, balanced, base):
    """Entire cases held out. Each case has equal test weight under case balancing."""
    err, null, diag = 0., 0., []
    w = weights(df, balanced)
    for cid in sorted(df.cid.unique()):
        test = (df.cid == cid).to_numpy()
        e, V, _, _, mu, scale = fit(df.loc[~test], corr, balanced)
        T = (df.loc[test,L].to_numpy() - mu)/scale
        R = T - T @ V[:,:2] @ V[:,:2].T
        err += w[test] @ (R*R).sum(axis=1)
        null += w[test] @ (T*T).sum(axis=1)
        cos = np.abs(np.diag(V.T @ base))
        sub = np.linalg.svd(V[:,:2].T @ base[:,:2], compute_uv=False)
        diag.append(dict(excluded_case=cid, pc12=e[:2].sum(), cos1=cos[0], cos2=cos[1], subspace_min_cos=sub.min()))
    return 1-err/null, diag


def main(root, out):
    out.mkdir(parents=True, exist_ok=True)
    def save(df, name):
        df.to_csv(out/(name+".csv"), index=False, lineterminator="\n", float_format="%.8f", encoding="utf-8-sig")
    x = read_posts(root)
    c = x.dropna(subset=L)
    t = profiles(x, ["cid","video","thread"])
    th = t[t.replies >= 1].dropna(subset=L)
    v = profiles(x, ["cid","video"])
    a = v.groupby("cid")[L].mean().reset_index()
    assert (len(c),len(t),len(th)) == (35982,23645,2772)
    ref = root/"output/tables/case_profiles.csv"
    if ref.exists():
        rates = pd.read_csv(ref).set_index("case").loc[a.cid,L].values
        assert np.allclose(100*a[L].values, rates, atol=1e-6, rtol=0)
    s = c[L].sum(axis=1)
    count = pd.DataFrame({"topics":range(9),"posts":[int((s==i).sum()) for i in range(9)]})
    count["fraction"] = count.posts/len(c)
    count["case_equal_fraction"] = [weights(c,True)[s==i].sum() for i in range(9)]
    save(count,"topic_counts")
    print(count.to_string(index=False))
    summary, axes, checks = [], [], []

    def study(name, df, balanced=True, center="global", detail=False):
        for corr in (True,False):
            mode = "correlation" if corr else "covariance"
            e,V,loading,score,_,_ = fit(df,corr,balanced,center)
            tag = dict(sample=name, matrix=mode)
            row = dict(**tag,n=len(df),cases=df.cid.nunique(),pc1=e[0],pc12=e[:2].sum(),
                       pc123=e[:3].sum(),components80=np.searchsorted(e.cumsum(),.8)+1)
            for j in range(8):
                axes.append(dict(**tag,component=j+1,share=e[j],**dict(zip(L,V[:,j])),
                                 **{"r_"+k:b for k,b in zip(L,loading[:,j])}))
            if detail:
                cv, diag = diagnostics(df,corr,balanced,V)
                checks.extend([{**tag,**d} for d in diag])
                row.update(cv2=cv,min_cos1=min(d["cos1"] for d in diag),min_cos2=min(d["cos2"] for d in diag))
                if name in ("video","case"):
                    table = df.copy()
                    if name=="video":
                        table["video_no"] = df.groupby("cid").cumcount()+1
                        table = table.drop(columns="video")
                    table["weight"] = weights(df,balanced)
                    if name=="video":
                        mean_scores = pd.DataFrame(score).groupby(df.cid.to_numpy()).mean()
                        share = mean_scores.pow(2).mean().to_numpy() / (table.weight.to_numpy() @ (score*score))
                        row.update(pc1_between=share[0], pc2_between=share[1])
                    table[["PC1","PC2"]] = score[:,:2]
                    save(table, name+"_"+mode)
            summary.append(row)
    study("post", c)
    study("post_within_case", c, center="cid")
    study("post_within_video", c, center="video")
    for k in [1,2,3,5,10]:
        study("thread_"+str(k), t[t.replies>=k].dropna(subset=L))
    study("video", v, detail=True)
    study("video_equal", v, balanced=False, detail=True)
    study("video_top", profiles(x[~x.reply],["cid","video"]))
    study("video_n50", v[v.n>=50])
    study("case", a, detail=True)
    tab = pd.DataFrame(summary)
    save(tab,"summary")
    save(pd.DataFrame(axes),"axes")
    save(pd.DataFrame(checks),"leave_case_out")
    print(tab.round(4).to_string(index=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=HERE.parent)
    ap.add_argument("--out", type=Path, default=HERE.parent/"output/tables/pca")
    args = ap.parse_args()
    main(args.root.resolve(), args.out)
