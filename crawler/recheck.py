"""Re-read missing public reply lists, keeping aggregate evidence of the outcome."""

from __future__ import annotations

import csv
import sqlite3
import time
from contextlib import closing

from crawl import DATABASE, HERE, PageReader, collect, export_progress, validate_inventory
from verify import inventory
from youtube import nodes


def reply_counts(db: sqlite3.Connection, video: str) -> dict[str, int]:
    """Count local replies by their root IDs.

    Args:
        db: The isolated collection database.
        video: Public video ID.

    Returns:
        Mapping from each parent ID with visible replies to its local count.
    """
    return dict(db.execute(
        """SELECT parent_comment_id,count(*) FROM comments
           WHERE video_id=? AND parent_comment_id IS NOT NULL GROUP BY 1""",
        (video,),
    ))


def fetch_counters(
    db: sqlite3.Connection,
    video: str,
    reader: PageReader,
) -> dict[str, int]:
    """Re-read thread counters only for a video with a discrepancy.

    Args:
        db: Isolated snapshot and public continuation tokens.
        video: Video ID with counts to double-check.
        reader: Same public web client used for collection.

    Returns:
        A reply counter for each root visible in the checked pages.
    """
    counts = {}
    pages = db.execute(
        """SELECT * FROM pages WHERE video=? AND stage='list'
           AND parent IS NULL ORDER BY rowid""",
        (video,),
    ).fetchall()
    for page in pages:
        time.sleep(1.5)
        data = reader.fetch(page)
        entities = nodes(data.get("frameworkUpdates", {}), "commentEntityPayload")
        for item in entities:
            key = item["properties"]["commentId"]
            displayed = item.get("toolbar", {}).get("replyCount", "0") or "0"
            counts[key] = int(str(displayed).replace(",", ""))
    return counts


def recheck(
    db: sqlite3.Connection,
    video: str,
    reader: PageReader,
) -> dict[str, str | int]:
    """Compare each displayed count with public replies and revisit shortfalls.

    Args:
        db: Isolated snapshot.
        video: One video with fewer visible records than the earlier header.
        reader: Public page reader shared by the check.

    Returns:
        Aggregate evidence without author IDs or comment text. New public comments
        are saved by the original parser if present.
    """
    reference = fetch_counters(db, video, reader)
    local = reply_counts(db, video)
    roots = {
        row[0] for row in db.execute(
            "SELECT comment_id FROM comments WHERE video_id=? AND parent_comment_id IS NULL",
            (video,),
        )
    }
    short = {k: n for k, n in reference.items() if k in roots and n > local.get(k, 0)}
    pages_read = 0
    pages_empty = 0
    for parent in short:
        pages = db.execute(
            "SELECT * FROM pages WHERE video=? AND parent=? ORDER BY rowid",
            (video, parent),
        ).fetchall()
        for page in pages:
            time.sleep(1.5)
            data = reader.fetch(page)
            pages_read += 1
            if not list(nodes(data.get("frameworkUpdates", {}), "commentEntityPayload")):
                pages_empty += 1
            collect.save_page(db, page, data)

    after = reply_counts(db, video)
    deficit = sum(max(0, n - after.get(k, 0)) for k, n in short.items())
    return {
        "video_id": video,
        "root_ids_only_local": len(roots - reference.keys()),
        "root_ids_only_recheck": len(reference.keys() - roots),
        "roots_rechecked": len(reference),
        "displayed_thread_replies": sum(reference.values()),
        "replies_before": sum(local.values()),
        "short_threads": len(short),
        "reply_pages_rechecked": pages_read,
        "empty_reply_pages": pages_empty,
        "replies_after": sum(after.values()),
        "still_missing": deficit,
    }


def main() -> None:
    """Verify reported shortfalls after initial pagination has completed.

    Returns:
        None. Writes a discrepancy table and refreshes the JSONL if applicable.
    """
    with closing(sqlite3.connect(f"file:{DATABASE}?mode=rw", uri=True)) as db:
        db.row_factory = sqlite3.Row
        validate_inventory(db)
        rows = inventory(db)
        if not all(item["complete"] for item in rows):
            raise ValueError("Finish all top-level and reply pages before rechecking.")
        reader = PageReader()
        results = []
        for item in rows:
            if item["displayed_minus_local"] > 0:
                result = recheck(db, item["video_id"], reader)
                print(result, flush=True)
                results.append(result)
        if results:
            path = HERE / "reply_check.csv"
            with path.open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.DictWriter(handle, list(results[0]))
                writer.writeheader()
                writer.writerows(results)
        export_progress(db)
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main()
