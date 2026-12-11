"""Fixed random-order English screening followed by sampling. No topic classification."""

import argparse, hashlib, random, sqlite3, unicodedata
from contextlib import closing
from pathlib import Path
import pandas as pd
from .common import CASES, jl, read, sha, write_json, write_jsonl


def prepare(database, comments, work, seed=42, per_video=50, cases=CASES):
    if per_video < 1:
        raise ValueError("per-video must be positive")
    work = Path(work).resolve()
    private = work / "private_mapping"
    if (work / "annotation_package").exists() or (private / "sampled_comments.csv").exists():
        raise ValueError("Already frozen: use a new work directory")
    private.mkdir(parents=True, exist_ok=True)
    source_hash = {"database": sha(database), "comments": sha(comments)}
    request = {
        "source_sha256": source_hash,
        "seed": seed,
        "per_video": per_video,
        "cases": list(cases),
        "language_detector": "langdetect 1.0.9",
        "automatic_english": "en, probability>=0.9, top2 margin>=0.2, >=20 letters, no non-Latin alphabetic characters",
        "review_policy": "read language only; include meaningful English short forms/RIP; exclude substantive foreign-language clauses requiring translation; names alone/unidentifiable strings/emoji-only excluded",
    }
    previous = private / "sampling_request.json"
    if previous.exists() and read(previous) != request:
        raise ValueError("Changed sampling request: use a new work directory")
    write_json(previous, request)
    with closing(
        sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.row_factory = sqlite3.Row
        videos = [
            dict(r)
            for r in db.execute("select * from videos order by video_id")
            if r["case_code"] in cases
        ]
    if set(cases) - {r["case_code"] for r in videos}:
        raise ValueError("Requested cases absent")
    vm = {r["video_id"]: r for r in videos}
    seen = set()
    pools = {v: [] for v in vm}
    for r in jl(comments):
        if r["comment_id"] in seen:
            continue
        seen.add(r["comment_id"])
        if (
            r["video_id"] in pools
            and r["parent_comment_id"] is None
            and (r["content"] or "").strip()
        ):
            pools[r["video_id"]].append(r)
    from langdetect import detect_langs, DetectorFactory, LangDetectException

    DetectorFactory.seed = 42
    cachepath = private / "language_cache.json"
    cache = read(cachepath) if cachepath.exists() else {}
    decision_rows = (
        jl(private / "language_decisions.jsonl")
        if (private / "language_decisions.jsonl").exists()
        else []
    )
    decisions = {r["review_id"]: r for r in decision_rows}
    if len(decisions) != len(decision_rows):
        raise ValueError("Duplicate language decisions")
    rng = random.Random(seed)
    selected = []
    queue = []
    logs = []
    allocation = []
    ordinal = 0
    for vid in sorted(pools):
        pool = sorted(pools[vid], key=lambda r: r["comment_id"])
        rng.shuffle(pool)
        ordered = [(f"L{ordinal+i+1:05}", r) for i, r in enumerate(pool)]
        ordinal += len(pool)
        accepted = []
        pending = False
        for rank, (rid, r) in enumerate(ordered, 1):
            if len(accepted) >= per_video:
                break
            t = r["content"]
            h = hashlib.sha256(t.encode()).hexdigest()
            letters = [c for c in t if c.isalpha()]
            if h not in cache:
                try:
                    ans = detect_langs(t)
                    score = ans[0].prob
                    cache[h] = {
                        "language": ans[0].lang,
                        "score": score,
                        "margin": score - (ans[1].prob if len(ans) > 1 else 0),
                    }
                except LangDetectException:
                    cache[h] = {"language": "und", "score": 0, "margin": 0}
            q = cache[h]
            auto = (
                q["language"] == "en"
                and q["score"] >= 0.9
                and q["margin"] >= 0.2
                and len(letters) >= 20
                and all("LATIN" in unicodedata.name(c, "") for c in letters)
            )
            if auto:
                include = True
                method = "automatic_english"
                reason = "fixed confidence/script/length criteria"
            elif not letters:
                include = False
                method = "nonlinguistic"
                reason = "no alphabetic language"
            elif rid in decisions:
                d = decisions[rid]
                if (
                    d.get("text_sha256") != h
                    or d.get("decision") not in ["include", "exclude"]
                    or not d.get("reason")
                ):
                    raise ValueError("Invalid/stale language decision: " + rid)
                include = d["decision"] == "include"
                method = "language_review"
                reason = d["reason"]
            else:
                queue.append({"review_id": rid, "text": t, "text_sha256": h})
                pending = True
                break
            logs.append(
                {
                    "review_id": rid,
                    "comment_id": r["comment_id"],
                    "video_id": vid,
                    "rank": rank,
                    "include": include,
                    "method": method,
                    "reason": reason,
                }
            )
            if include:
                accepted.append(
                    {**r, **vm[vid], "random_rank_in_video": rank, "language_method": method}
                )
        selected += accepted
        allocation.append(
            {
                "case_code": vm[vid]["case_code"],
                "video_id": vid,
                "pool_n": len(pool),
                "sample_n": len(accepted),
                "pending_review": pending,
            }
        )
    write_json(cachepath, cache)
    write_jsonl(private / "language_review_queue.jsonl", queue)
    pd.DataFrame(logs).to_csv(
        private / "language_screening_log.csv", index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(allocation).to_csv(
        private / "sample_allocation.csv", index=False, encoding="utf-8-sig"
    )
    if queue:
        return {
            "frozen": False,
            "pending_language_reviews": len(queue),
            "selected_so_far": len(selected),
        }
    rng = random.Random(seed)
    rng.shuffle(selected)
    for i, r in enumerate(selected, 1):
        r["id"] = f"C{i:05}"
    pd.DataFrame(selected).to_csv(
        private / "sampled_comments.csv", index=False, encoding="utf-8-sig"
    )
    pd.DataFrame([{k: v for k, v in r.items() if k != "content"} for r in selected]).to_csv(
        private / "id_mapping.csv", index=False, encoding="utf-8-sig"
    )
    write_jsonl(
        private / "anonymous_staging.jsonl",
        [{"id": r["id"], "text": r["content"]} for r in selected],
    )
    write_json(
        private / "sample_freeze.json",
        {
            "sampling_request": request,
            "sample_n": len(selected),
            "sample_sha256": sha(private / "sampled_comments.csv"),
            "stage": "sample_frozen; independent topic coding not started",
        },
    )
    return {"frozen": True, "n": len(selected), "videos": len(videos)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--database", type=Path, default=Path("data/comments/comments.sqlite"))
    p.add_argument("--comments", type=Path, default=Path("data/comments/comments.jsonl"))
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--per-video", type=int, default=50)
    p.add_argument("--cases", nargs="+", default=CASES)
    a = p.parse_args()
    print(prepare(a.database, a.comments, a.work, a.seed, a.per_video, a.cases))


if __name__ == "__main__":
    main()
