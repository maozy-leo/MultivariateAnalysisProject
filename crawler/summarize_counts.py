"""Cross-check page counts against each thread and the optional reply census."""

import sqlite3
from contextlib import closing

from inventory import Row, export, strongest_scans
from full_counts import DATABASE, inventory

COUNTS = """
WITH posts AS (
    SELECT video_id AS video,
           SUM(parent_comment_id IS NULL) AS roots,
           SUM(parent_comment_id IS NULL AND content='1') AS nonempty,
           SUM(parent_comment_id IS NOT NULL) AS replies_read,
           SUM(parent_comment_id IS NOT NULL AND content='1') AS replies_nonempty
      FROM comments GROUP BY video_id
), threads AS (
    SELECT video, COUNT(*) AS threads, SUM(replies) AS counters,
           SUM(english_cue) AS cues
      FROM totals GROUP BY video
), progress AS (
    SELECT video,
           SUM(stage='list' AND parent IS NULL AND done) AS top_pages,
           SUM(parent IS NULL AND NOT done) AS pending_roots,
           SUM(parent IS NOT NULL AND done) AS reply_pages,
           SUM(parent IS NOT NULL AND NOT done) AS pending_replies
      FROM pages GROUP BY video
)
SELECT a.*, p.top_pages, p.pending_roots, p.reply_pages, p.pending_replies,
       COALESCE(c.roots,0) AS roots, COALESCE(c.nonempty,0) AS nonempty,
       COALESCE(c.replies_read,0) AS replies_read,
       COALESCE(c.replies_nonempty,0) AS replies_nonempty,
       COALESCE(t.threads,0) AS threads, COALESCE(t.counters,0) AS counters,
       COALESCE(t.cues,0) AS cues
  FROM audit a JOIN progress p USING(video)
  LEFT JOIN posts c USING(video) LEFT JOIN threads t USING(video)
"""


def summarize(item: Row, row: sqlite3.Row, previous: Row) -> Row:
    """Assemble the precise count fields, leaving unfinished totals blank.

    Args:
        item: One video in the published inventory.
        row: Counts from the same consistent SQLite snapshot.
        previous: Best earlier observation of the same video, possibly empty.

    Returns:
        Auditable video counts. Root and reply completion are distinct.
    """
    if row["displayed"] is None:
        raise ValueError(f"Missing exact video header for {row['video']}.")
    if row["threads"] != row["roots"]:
        raise ValueError(f"Unexpected thread/record mismatch for {row['video']}.")
    has_roots = row["pending_roots"] == 0
    if has_roots and row["displayed"] and not row["top_pages"]:
        raise ValueError(f"Missing top-level records for {row['video']}.")

    is_complete = has_roots and row["pending_replies"] == 0
    verified = row["nonempty"]
    cues = row["cues"]
    pages = row["top_pages"]
    measured = row["checked"]
    if not has_roots and int(previous.get("top") or 0) > verified:
        # Repeated newest-first reads overlap. Never add their partial counts.
        verified = int(previous["top"])
        cues = int(previous["english_cues"])
        pages = int(previous["pages"])
        measured = previous["observed_utc"]
        has_roots = previous["status"] == "end"
    is_current = row["pending_roots"] == 0
    counted = row["roots"] + row["counters"]
    retrieved = row["roots"] + row["replies_read"]

    return {
        "case_code": item["case_code"],
        "victim": item["victim"],
        "video_id": item["video_id"],
        "channel": item["channel"],
        "url": item["url"],
        "displayed_comments": str(row["displayed"]),
        "top_level": str(row["roots"]) if is_current else "",
        "top_level_nonempty": str(verified) if has_roots else "",
        "top_level_min": str(verified),
        "is_complete": str(has_roots).lower(),
        "thread_replies": str(row["counters"]) if is_current else "",
        "thread_total": str(counted) if is_current else "",
        "displayed_minus_threads": str(row["displayed"] - counted) if is_current else "",
        "reply_scan_complete": str(is_complete).lower(),
        "replies_read": str(row["replies_read"]) if is_complete else "",
        "replies_nonempty": str(row["replies_nonempty"]) if is_complete else "",
        "retrieved_total": str(retrieved) if is_complete else "",
        "top_pages": str(pages),
        "reply_pages": str(row["reply_pages"]),
        "english_cues": str(cues),
        "top_observed_utc": measured,
        "started_utc": row["started"],
        "checked_utc": row["checked"],
    }


def main() -> None:
    """Write one row per video, preserving the original inventory order.

    Returns:
        None. Missing headers fail validation. Partial reads provide minima only.
    """
    with closing(sqlite3.connect(f"file:{DATABASE}?mode=rw", uri=True)) as db:
        db.execute("PRAGMA query_only = ON")
        db.row_factory = sqlite3.Row
        records = {row["video"]: row for row in db.execute(COUNTS)}
    earlier = strongest_scans()
    rows = [
        summarize(v, records[v["video_id"]], earlier.get(v["video_id"], {}))
        for v in inventory()
    ]
    export("full_counts.csv", rows)
    metrics = [
        "displayed_comments", "top_level", "top_level_min", "top_level_nonempty",
        "thread_replies", "thread_total", "displayed_minus_threads",
    ]
    totals = {
        k: sum(int(r[k]) for r in rows) for k in metrics if all(r[k] for r in rows)
    }
    print(totals, "complete", sum(r["is_complete"] == "true" for r in rows))


if __name__ == "__main__":
    main()
