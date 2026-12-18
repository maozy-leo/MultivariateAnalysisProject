"""Download the sixteen selected public threads in the existing SQLite format."""

from __future__ import annotations

import argparse
import sqlite3
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import closing
from typing import Any
from urllib.error import HTTPError

import collect
from inventory import WORK, video_rows
from full_counts import NETWORK_ERRORS, PageReader
from youtube import nodes

HERE = WORK / "expansion"
DATABASE = HERE / "comments.sqlite"
JSONL = HERE / "comments.jsonl"


def validate_inventory(db: sqlite3.Connection) -> None:
    """Reject any overlap with a different study or the count-only scratch DB.

    Args:
        db: SQLite connection opened in the eight-case work directory.

    Returns:
        None. The original manifest reader checks the video metadata columns.
    """
    items = video_rows("expansion")
    keys = {item["video_id"] for item in items}
    codes = {item["case_code"] for item in items}
    if len(items) != 16 or len(keys) != 16 or len(codes) != 8:
        raise ValueError("Expected sixteen distinct videos for eight cases.")
    if any(sum(v["case_code"] == code for v in items) != 2 for code in codes):
        raise ValueError("Expected two videos per case.")
    for table, column in (("videos", "video_id"), ("comments", "video_id"), ("pages", "video")):
        found = {r[0] for r in db.execute(f"SELECT DISTINCT {column} FROM {table}")}
        if not found.issubset(keys):
            raise ValueError(f"Unexpected IDs in {table}, check the output directory.")


def check_payload(page: sqlite3.Row, data: dict[str, Any]) -> None:
    """Reject missing comment entities before committing a top-level cursor.

    Args:
        page: Existing seed, top-level or reply checkpoint.
        data: In-memory public page response, unmodified.

    Returns:
        None. Comments, including blank and non-English ones, remain unfiltered.
    """
    if page["stage"] == "seed" or page["parent"] is not None:
        return
    responses = data.get("onResponseReceivedEndpoints", [])
    threads = list(nodes(responses, "commentThreadRenderer"))
    updates = data.get("frameworkUpdates", {})
    entities = list(nodes(updates, "commentEntityPayload"))
    if len(threads) != len(entities):
        raise ValueError(f"{len(threads)} threads but {len(entities)} comment records.")


def schedule_retry(db: sqlite3.Connection, page: sqlite3.Row, error: Exception) -> None:
    """Preserve a failed cursor, in the millisecond units of the earlier crawler.

    Args:
        db: Local SQLite checkpoint and data store.
        page: Failed request.
        error: Error raised before a page could be committed.

    Returns:
        None. Leaves the cursor pending, never counted as a finished page.
    """
    seconds = min(300, 5 * 2 ** min(page["attempts"], 6))
    retry_at = int(1000 * (time.time() + seconds))
    with db:
        db.execute(
            "UPDATE pages SET attempts=attempts+1,retry_at=?,error=? WHERE token=?",
            (retry_at, str(error)[:120], page["token"]),
        )


def export_progress(db: sqlite3.Connection) -> None:
    """Write a consistent snapshot and print aggregate counts, never raw text.

    Args:
        db: SQLite connection holding the committed comment rows.

    Returns:
        None. Replaces the JSONL export atomically.
    """
    roots, replies = db.execute(
        "SELECT count(*)-count(parent_comment_id),count(parent_comment_id) FROM comments"
    ).fetchone()
    done, pending = db.execute("SELECT sum(done),sum(1-done) FROM pages").fetchone()
    print(
        f"{time.strftime('%H:%M:%S')} roots={roots} replies={replies} "
        f"pages={done} pending={pending}",
        flush=True,
    )
    if roots or replies:
        collect.export_comments(db, JSONL)


class Queue:
    """Coordinate public page reads and serialize commits in a single thread."""

    def __init__(self, db: sqlite3.Connection, workers: int, interval: float) -> None:
        self.db = db
        self.workers = workers
        self.interval = interval
        self.reader = PageReader()
        self.pending: dict[Future, sqlite3.Row] = {}
        self.consecutive_blocks = 0
        self.cooldowns = 0
        self.has_connection = False
        self.last_export = time.monotonic()
        self.recent_pages = 0
        self.db.execute("CREATE TEMP TABLE workload(id TEXT PRIMARY KEY, size INTEGER)")
        self.db.executemany(
            "INSERT INTO workload VALUES(?,?)",
            [(r["video_id"], int(r["displayed_comments"])) for r in video_rows("expansion")],
        )

    def schedule(self, pool: ThreadPoolExecutor) -> None:
        """Finish small videos first, always reading their root pages before replies.

        Args:
            pool: Request worker pool. Only the coordinator writes to SQLite.

        Returns:
            None. Start with a single request after each cooldown.
        """
        limit = self.workers if self.has_connection else 1
        active = {item["rowid"] for item in self.pending.values()}
        pages = self.db.execute(
            """SELECT pages.rowid,pages.* FROM pages LEFT JOIN workload ON pages.video=workload.id
               WHERE done=0 AND retry_at<=?
               ORDER BY size,parent IS NOT NULL,stage='seed' DESC,pages.rowid LIMIT ?""",
            (int(time.time() * 1000), 2 * limit),
        ).fetchall()
        for page in pages:
            if len(self.pending) >= limit:
                break
            if page["rowid"] in active:
                continue
            self.pending[pool.submit(self.reader.fetch, page)] = page
            time.sleep(self.interval)

    def receive(self) -> None:
        """Commit a set of completed reads using the existing project's parser.

        Returns:
            None. Failed requests remain queued for a delayed retry.
        """
        ready, _ = wait(self.pending, return_when=FIRST_COMPLETED)
        for future in ready:
            page = self.pending.pop(future)
            try:
                data = future.result()
                check_payload(page, data)
                collect.save_page(self.db, page, data)
                self.consecutive_blocks = 0
                self.cooldowns = 0
                self.has_connection = True
                self.recent_pages += 1
            except NETWORK_ERRORS as exc:
                schedule_retry(self.db, page, exc)
                if isinstance(exc, HTTPError) and exc.code in (403, 429):
                    self.consecutive_blocks += 1
                    if exc.code == 429 or not self.has_connection:
                        self.consecutive_blocks = 3
                else:
                    print(f"Deferred {page['video']} · {str(exc)[:120]}", flush=True)

    def pause(self) -> bool:
        """Back off the entire queue on repeated platform refusals.

        Returns:
            True when the current run should stop and retain all checkpoints.
        """
        while self.pending:
            self.receive()
        if not self.consecutive_blocks:
            return False
        delays = (120, 300, 600, 900, 1200)
        if self.cooldowns >= len(delays):
            print("Still temporarily blocked. Checkpoints retained.", flush=True)
            return True
        seconds = delays[self.cooldowns]
        self.cooldowns += 1
        self.consecutive_blocks = 0
        self.has_connection = False
        if self.recent_pages >= 10:
            self.interval = min(5.0, self.interval * 1.4)
        self.recent_pages = 0
        export_progress(self.db)
        print(f"Platform temporarily refused requests. Pausing {seconds}s.", flush=True)
        time.sleep(seconds)
        return False

    def run(self) -> None:
        """Drain the queue, writing periodic exports for interruption safety.

        Returns:
            None. A nonempty queue at exit means the snapshot is incomplete.
        """
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            while True:
                if self.consecutive_blocks >= 2 and self.pause():
                    break
                self.schedule(pool)
                if self.pending:
                    self.receive()
                else:
                    next_time = self.db.execute(
                        "SELECT min(retry_at) FROM pages WHERE done=0"
                    ).fetchone()[0]
                    if next_time is None:
                        break
                    time.sleep(max(0.5, min(20, next_time / 1000 - time.time())))
                if time.monotonic() - self.last_export > 60:
                    export_progress(self.db)
                    self.last_export = time.monotonic()


def main() -> None:
    """Resume collection of the eight cases without modifying the original DB.

    Returns:
        None. Exits with code 2 if requests are still outstanding.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--interval", type=float, default=1.5)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        raise ValueError("Use between 1 and 8 request workers.")
    if args.interval <= 0:
        raise ValueError("Expected a positive interval in seconds.")
    HERE.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(collect.SCHEMA)
        validate_inventory(db)
        try:
            collect.seed_videos(db, video_rows("expansion"))
            Queue(db, args.workers, args.interval).run()
        finally:
            export_progress(db)
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if db.execute("SELECT 1 FROM pages WHERE done=0 LIMIT 1").fetchone():
            raise SystemExit(2)


if __name__ == "__main__":
    main()
