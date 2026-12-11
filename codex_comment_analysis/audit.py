"""Audit existing SQLite/JSONL snapshots read-only; never collect or fetch data."""

import argparse, collections, sqlite3
from contextlib import closing
from pathlib import Path
import pandas as pd
from .common import jl, sha, write_json, new_directory


def audit(database, comments, out):
    out = new_directory(out)
    database = Path(database).resolve()
    comments = Path(comments).resolve()
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        videos = [dict(r) for r in db.execute("select * from videos")]
        sql = [
            dict(r)
            for r in db.execute(
                "select video_id,comment_id,parent_comment_id,content,published_time_display,observed_at_utc from comments"
            )
        ]
        integrity = db.execute("pragma integrity_check").fetchone()[0]
    import json

    rows = []
    parse_errors = []
    for number, line in enumerate(comments.read_text(encoding="utf-8-sig").splitlines(), 1):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as error:
            parse_errors.append({"line": number, "error": str(error)})
    ids = collections.Counter(r["comment_id"] for r in rows)
    vm = {v["video_id"]: v for v in videos}
    idvideo = {r["comment_id"]: r["video_id"] for r in rows}
    by = collections.defaultdict(list)
    for r in rows:
        by[r["video_id"]].append(r)
    inv = []
    for v in videos:
        rr = by[v["video_id"]]
        pool = {
            r["comment_id"]
            for r in rr
            if r["parent_comment_id"] is None and (r["content"] or "").strip()
        }
        texts = [r["content"] for r in rr if (r["content"] or "").strip()]
        inv.append(
            {
                **v,
                "comments_total": len(rr),
                "top_level_total": sum(r["parent_comment_id"] is None for r in rr),
                "nonempty_unique_top_level": len(pool),
                "empty_text": sum(not (r["content"] or "").strip() for r in rr),
                "duplicate_id_excess": len(rr) - len({r["comment_id"] for r in rr}),
                "duplicate_nonempty_text_excess": len(texts) - len(set(texts)),
                "description_available": False,
                "language_available": False,
                "exact_comment_publication_time_available": False,
                "relevance_review": "pending title/content review; do not exclude by label distribution",
            }
        )
    vi = pd.DataFrame(inv)
    vi.to_csv(out / "video_inventory.csv", index=False, encoding="utf-8-sig")
    vi.groupby("case_code").agg(
        videos=("video_id", "size"),
        comments_total=("comments_total", "sum"),
        top_level=("top_level_total", "sum"),
        nonempty_unique_top_level=("nonempty_unique_top_level", "sum"),
    ).to_csv(out / "data_inventory.csv", encoding="utf-8-sig")
    key = lambda r: tuple(
        r.get(k)
        for k in [
            "video_id",
            "comment_id",
            "parent_comment_id",
            "content",
            "published_time_display",
            "observed_at_utc",
        ]
    )
    result = {
        "records": len(rows),
        "videos": len(videos),
        "sqlite_integrity": integrity,
        "sqlite_jsonl_equal": collections.Counter(map(key, rows))
        == collections.Counter(map(key, sql)),
        "duplicate_id_excess": sum(n - 1 for n in ids.values()),
        "unknown_video": sum(r["video_id"] not in vm for r in rows),
        "missing_parent": sum(
            r["parent_comment_id"] is not None and r["parent_comment_id"] not in idvideo
            for r in rows
        ),
        "parent_video_mismatch": sum(
            r["parent_comment_id"] in idvideo and idvideo[r["parent_comment_id"]] != r["video_id"]
            for r in rows
        ),
        "field_missing_or_empty": (
            {k: sum(r.get(k) is None or r.get(k) == "" for r in rows) for k in rows[0]}
            if rows
            else {}
        ),
        "source_sha256": {"comments.sqlite": sha(database), "comments.jsonl": sha(comments)},
        "time_note": "observed_at_utc is collection time; published_time_display is relative, not exact publication time",
        "language_note": "No original language field. Audit does not infer English or sample comments.",
    }
    result["parse_errors"] = parse_errors
    write_json(out / "audit.json", result)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--database", type=Path, default=Path("data/comments/comments.sqlite"))
    p.add_argument("--comments", type=Path, default=Path("data/comments/comments.jsonl"))
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(audit(a.database, a.comments, a.output))


if __name__ == "__main__":
    main()
