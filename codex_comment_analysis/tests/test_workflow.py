"""End-to-end synthetic audit/sample/freeze/two-round/analysis/public-export checks."""

import contextlib, hashlib, io, json, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score
from codex_comment_analysis.common import F, jl, read, sha, write_jsonl
from codex_comment_analysis.audit import audit
from codex_comment_analysis.sample import prepare
from codex_comment_analysis.package import build
from codex_comment_analysis.validate import validate
from codex_comment_analysis import round_control as rc, analyze
from codex_comment_analysis.report import generate
from codex_comment_analysis.export_public import export


class WorkflowTest(unittest.TestCase):
    def test_synthetic_end_to_end(self):
        workspace = Path(__file__).resolve().parents[1] / "work"
        workspace.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="synthetic-", dir=workspace) as temp:
            root = Path(temp).resolve()
            self.assertTrue(root.is_relative_to(workspace.resolve()))
            dbfile = root / "comments.sqlite"
            rawfile = root / "comments.jsonl"
            rows = []
            videos = []
            for c in ["JL", "MG", "NW", "IZ"]:
                for v in range(3):
                    vid = f"FAKE_{c}_{v}"
                    videos.append(
                        (
                            vid,
                            c,
                            "A" if v == 0 else "B",
                            "Synthetic channel",
                            "Constructed fixture video",
                            "2020-01-01T00:00:00+00:00",
                            "https://example.invalid",
                        )
                    )
                    for i in range(6):
                        rows.append(
                            {
                                "video_id": vid,
                                "comment_id": f"FIXTURE_{c}_{v}_{i}",
                                "parent_comment_id": None,
                                "content": (
                                    "RIP"
                                    if i == 0
                                    else f"This is constructed English fixture number {i} for software verification only."
                                ),
                                "published_time_display": "1 day ago",
                                "observed_at_utc": "2020-01-02T00:00:00Z",
                            }
                        )
            with contextlib.closing(sqlite3.connect(dbfile)) as db:
                db.execute(
                    "create table videos(video_id text,case_code text,stage_code text,channel text,title text,published_at text,url text)"
                )
                db.executemany("insert into videos values(?,?,?,?,?,?,?)", videos)
                db.execute(
                    "create table comments(video_id text,comment_id text,parent_comment_id text,content text,published_time_display text,observed_at_utc text)"
                )
                db.executemany(
                    "insert into comments values(?,?,?,?,?,?)", [tuple(r.values()) for r in rows]
                )
                db.commit()
            write_jsonl(rawfile, rows)
            result = audit(dbfile, rawfile, root / "audit")
            self.assertTrue(result["sqlite_jsonl_equal"])
            self.assertEqual(result["records"], 72)
            works = []
            for n in [1, 2]:
                work = root / f"work{n}"
                works.append(work)
                for _ in range(10):
                    state = prepare(dbfile, rawfile, work, 42, 4)
                    if state["frozen"]:
                        break
                    queue = jl(work / "private_mapping/language_review_queue.jsonl")
                    p = work / "private_mapping/language_decisions.jsonl"
                    dec = jl(p) if p.exists() else []
                    # All fixture comments are constructed English, including conventional RIP.
                    dec += [
                        {
                            "review_id": r["review_id"],
                            "text_sha256": r["text_sha256"],
                            "decision": "include",
                            "reason": "Constructed English fixture; not research data",
                        }
                        for r in queue
                    ]
                    write_jsonl(p, dec)
                self.assertTrue(state["frozen"])
            self.assertEqual(
                (works[0] / "private_mapping/anonymous_staging.jsonl").read_bytes(),
                (works[1] / "private_mapping/anonymous_staging.jsonl").read_bytes(),
            )
            work = works[0]
            info = build(work)
            self.assertEqual(info["sample_n"], 48)
            with self.assertRaises(FileExistsError):
                build(work)
            pack = work / "annotation_package"
            manifest = read(pack / "batch_manifest.json")
            mh = sha(pack / "batch_manifest.json")
            samples = {r["id"]: r["text"] for r in jl(pack / "anonymous_comments.jsonl")}
            original_package = {p.name: sha(p) for p in pack.iterdir()}
            oldpackage, oldfile = rc.PACKAGE, rc.__file__
            try:
                for k in [1, 2]:
                    out = work / f"annotations/round{k}"
                    helper = out / "run_control.py"
                    helper.write_bytes(manifest["runner_source"].encode())
                    rc.PACKAGE = pack
                    rc.__file__ = str(helper)
                    run = rc.Run(mh)
                    run.init("synthetic_test_only", "unknown", "synthetic_fixture")
                    for bi, b in enumerate(manifest["batches"]):
                        records = []
                        for ident in b["ids"]:
                            i = int(ident[1:])
                            labels = {f: int((i * 7 + j * 3) % 11 < 4) for j, f in enumerate(F)}
                            if k == 2 and i % 5 == 0:
                                labels["anger"] = 1 - labels["anger"]
                            r = {
                                "id": ident,
                                "codebook_version": "3.1",
                                "technical_status": "success",
                                "labels": labels,
                                "evidence": {
                                    f: [samples[ident]] for f, v in labels.items() if v == 1
                                },
                                "ambiguities": {},
                                "needs_review": False,
                                "technical_error": None,
                            }
                            records.append(r)
                        p = out / "candidate.jsonl"
                        # Verify legitimate half-batch continuation is accepted by downstream audit.
                        for chunk in [records[:1], records[1:]]:
                            if not chunk:
                                continue
                            write_jsonl(p, chunk)
                            with contextlib.redirect_stdout(io.StringIO()):
                                run.accept(b["batch_id"], p)
                        if bi == 0:
                            write_jsonl(p, [records[0]])
                            with self.assertRaises(AssertionError), contextlib.redirect_stdout(
                                io.StringIO()
                            ):
                                run.accept(b["batch_id"], p)
                    self.assertTrue(run.refresh()["complete"])
                self.assertEqual({p.name: sha(p) for p in pack.iterdir()}, original_package)
            finally:
                rc.PACKAGE, rc.__file__ = oldpackage, oldfile
            output = root / "analysis"
            vr = validate(work, output)
            self.assertEqual(vr["expected_n"], 48)
            with patch.object(
                sys, "argv", ["analyze", "--experiment", str(work), "--output", str(output)]
            ), contextlib.redirect_stdout(io.StringIO()):
                analyze.main()
            stable = pd.read_csv(output / "tables/label_stability.csv")
            self.assertEqual(len(stable), 45)
            allanger = stable[stable.case.eq("ALL") & stable.feature.eq("anger")].iloc[0]
            self.assertLess(allanger.agreement, 1)
            r1 = {r["id"]: r for r in jl(work / "annotations/round1/labels.jsonl")}
            r2 = {r["id"]: r for r in jl(work / "annotations/round2/labels.jsonl")}
            expected = cohen_kappa_score(
                [r1[i]["labels"]["anger"] for i in samples],
                [r2[i]["labels"]["anger"] for i in samples],
            )
            self.assertAlmostEqual(allanger.kappa, expected)
            generate(output)
            public = export(output, root / "public")
            self.assertFalse(any(p.suffix == ".jsonl" for p in public.rglob("*")))
            self.assertFalse(
                "Constructed fixture comment" in (public / "REPORT.md").read_text(encoding="utf-8")
            )
            for p in (public / "tables").glob("*.csv"):
                self.assertNotIn("content", pd.read_csv(p, nrows=0).columns)
            unsafe = pd.read_csv(output / "tables/label_summary.csv")
            unsafe["content"] = "Synthetic forbidden text column"
            unsafe.to_csv(output / "tables/label_summary.csv", index=False)
            with self.assertRaises(ValueError):
                export(output, root / "unsafe_public")
            self.assertFalse((root / "unsafe_public").exists())
            self.assertEqual({p.name: sha(p) for p in pack.iterdir()}, original_package)
            self.assertTrue(
                root.is_relative_to(workspace.resolve())
            )  # checked target before tempfile recursive cleanup

    def test_agreement_missing_and_rare(self):
        x = pd.Series([1, 0, 0, np.nan])
        y = pd.Series([0, 0, 0, 1])
        r = analyze.agreement(x, y)
        self.assertEqual(r["paired_valid_n"], 3)
        self.assertEqual(r["positive_agreement"], 0)
        self.assertEqual(r["one_null_n"], 1)
        self.assertAlmostEqual(r["negative_agreement"], 0.8)
        allzero = analyze.agreement(pd.Series([0, 0]), pd.Series([0, 0]))
        self.assertTrue(np.isnan(allzero["positive_agreement"]))
        self.assertTrue(np.isnan(allzero["kappa"]))
        zero = pd.DataFrame(0.0, index=range(3), columns=F)
        meta = pd.DataFrame({"case_code": ["JL"] * 3}, index=zero.index)
        self.assertEqual(
            analyze.run_pca(zero, zero, meta, "synthetic_constant")["covariance"]["status"],
            "skipped",
        )


if __name__ == "__main__":
    unittest.main()
