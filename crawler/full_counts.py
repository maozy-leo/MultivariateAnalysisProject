"""Count public YouTube threads and replies without retaining any comment text."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, as_completed, wait
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit

import youtube as yt
from inventory import WORK, Row, video_rows
from collect import ENQUEUE, PROXY, SCHEMA, save_page

CACHE = WORK / ".count_cache"
DATABASE = CACHE / "pages.sqlite"
EXTRA = """
CREATE TABLE IF NOT EXISTS audit(
    video TEXT PRIMARY KEY, displayed INTEGER, started TEXT, checked TEXT
);
CREATE TABLE IF NOT EXISTS totals(
    comment TEXT PRIMARY KEY, video TEXT, replies INTEGER, english_cue INTEGER
);
CREATE INDEX IF NOT EXISTS top_by_video ON totals(video);
CREATE INDEX IF NOT EXISTS posts_by_video ON comments(video_id);
CREATE INDEX IF NOT EXISTS queue_by_video ON pages(video,done,parent);
"""
NETWORK_ERRORS = (OSError, HTTPException, ValueError, KeyError, StopIteration, TypeError)


class PageReader(threading.local):
    """Keep one connection per worker for the project's public YouTube feed."""

    def __init__(self) -> None:
        self.connection: HTTPSConnection | None = None

    def fetch(self, page: sqlite3.Row) -> dict[str, Any]:
        """Read one public page using the same endpoint and proxy as collect.py.

        Args:
            page: Version and continuation token from a public page.

        Returns:
            Parsed response. Connections are recycled only on success.
        """
        if self.connection is None:
            proxy = urlsplit(PROXY)
            if not proxy.hostname or not proxy.port:
                raise ValueError("Expected the project's HTTP proxy host and port.")
            self.connection = HTTPSConnection(proxy.hostname, proxy.port, timeout=20)
            self.connection.set_tunnel("www.youtube.com", 443)

        client = {"clientName": "WEB", "clientVersion": page["version"], "hl": "en"}
        payload = {"context": {"client": client}, "continuation": page["token"]}
        path = "/youtubei/v1/next"
        try:
            self.connection.request(
                "POST",
                path,
                body=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            response = self.connection.getresponse()
            content = response.read()
            if response.status != 200:
                raise HTTPError(
                    path,
                    response.status,
                    response.reason,
                    response.headers,
                    None,
                )
            return json.loads(content)
        except NETWORK_ERRORS:
            self.connection.close()
            self.connection = None
            raise


def inventory() -> list[Row]:
    """Gather the 16 original expansion videos from the transit snapshot.

    Returns:
        Unique records in the same order as the earlier report.
    """
    rows = video_rows("expansion")
    if len(set(r["video_id"] for r in rows)) != len(rows):
        raise ValueError("Duplicate video IDs in the inventory.")
    return rows


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def seed(video: str) -> tuple[str, str]:
    """Locate a public video's comment cursor.

    Args:
        video: ID from the previous report.

    Returns:
        Initial cursor and YouTube web client version.
    """
    html = yt.request_text(f"https://www.youtube.com/watch?v={video}&hl=en")
    player = yt.extract(html, "ytInitialPlayerResponse")
    if player.get("videoDetails", {}).get("videoId") != video:
        raise ValueError(f"Missing or incorrect video ID for {video}.")
    section, marker, _ = html.partition('"sectionIdentifier":"comment-item-section"')
    cursors = re.findall(r'"continuationCommand":\{"token":"([^"]+)"', section)
    version = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
    if not marker or not cursors or not version:
        raise ValueError(f"No public comment section on {video}.")
    return cursors[-1], version[1]


def initialize(db: sqlite3.Connection, pool: ThreadPoolExecutor) -> None:
    """Schedule uncached public pages for the selected videos.

    Args:
        db: Separate count-only checkpoint database.
        pool: Request worker pool.

    Returns:
        None. Successfully scheduled videos need no new watch request on resume.
    """
    seen = {r[0] for r in db.execute("SELECT video FROM audit")}
    pending = [
        r["video_id"] for r in inventory() if r["video_id"] not in seen
    ]
    pending.sort(key=lambda key: key != "B2uA4evo6JU")
    for start in range(0, len(pending), 3):
        tasks = {pool.submit(seed, k): k for k in pending[start:start + 3]}
        for future in as_completed(tasks):
            key = tasks[future]
            try:
                token, version = future.result()
            except NETWORK_ERRORS as exc:
                print(key, str(exc)[:100], flush=True)
                if isinstance(exc, HTTPError) and exc.code == 429:
                    raise
                continue
            with db:
                db.execute(ENQUEUE, (token, key, None, version, "seed"))
                db.execute(
                    "INSERT INTO audit(video,started) VALUES(?,?)",
                    (key, timestamp()),
                )
        print("Video pages", db.execute("SELECT count(*) FROM audit").fetchone()[0], flush=True)


def parse_header(data: dict[str, Any]) -> int:
    """Read an exact public count, rejecting abbreviated strings.

    Args:
        data: Response to the first comments request.

    Returns:
        Integer from the header, including replies.
    """
    header = next(yt.nodes(data, "commentsHeaderRenderer"))
    label = yt.label(header["countText"])
    match = re.fullmatch(r"([\d,]+) Comments?", label)
    if not match:
        raise ValueError(f"Expected an exact comment count, got {label!r}.")
    return int(match[1].replace(",", ""))


def redact(data: dict[str, Any], page: sqlite3.Row) -> list[tuple]:
    """Compute thread size and redact the fields consumed by the old collector.

    Args:
        data: Mutable in-memory YouTube response.
        page: Current cursor, including video and parent IDs.

    Returns:
        Root ID, video, per-thread reply counter and language cue per root.
        Only a nonempty marker is kept in the collector's content field.
    """
    entities = list(yt.nodes(data.get("frameworkUpdates", {}), "commentEntityPayload"))
    roots = []
    for entity in entities:
        props = entity["properties"]
        body = props.get("content", {}).get("content", "").strip()
        props["content"] = {"content": "1" if body else ""}
        props.pop("publishedTime", None)
        if page["parent"] is not None:
            continue
        toolbar = entity.get("toolbar", {})
        counter = toolbar.get("replyCount", "0") or "0"
        replies = int(str(counter).replace(",", ""))
        cue = int(len(yt.ENGLISH.findall(body)) >= 3)
        roots.append((props["commentId"], page["video"], replies, cue))
    if page["parent"] is None:
        threads = list(yt.nodes(data.get("onResponseReceivedEndpoints"), "commentThreadRenderer"))
        if len(threads) != len(roots):
            raise ValueError(f"Found {len(threads)} threads but {len(roots)} entities.")
    return roots


def process(db: sqlite3.Connection, page: sqlite3.Row, data: dict[str, Any]) -> None:
    """Save one redacted page and schedule its successor and reply pages.

    Args:
        db: Audit checkpoint database.
        page: Current pending page.
        data: Parsed response from the public comment feed.

    Returns:
        None. The project database is never opened.
    """
    if page["stage"] == "seed":
        displayed = parse_header(data)
        with db:
            db.execute(
                "UPDATE audit SET displayed=? WHERE video=?",
                (displayed, page["video"]),
            )
            if displayed == 0:
                db.execute("UPDATE pages SET done=1 WHERE token=?", (page["token"],))
            else:
                save_page(db, page, data)
        print("Header", page["video"], displayed, flush=True)
    else:
        roots = redact(data, page)
        with db:
            db.executemany("INSERT OR REPLACE INTO totals VALUES(?,?,?,?)", roots)
            save_page(db, page, data)
    with db:
        db.execute("UPDATE audit SET checked=? WHERE video=?", (timestamp(), page["video"]))


def retry(db: sqlite3.Connection, page: sqlite3.Row, exc: Exception) -> None:
    """Defer a failed cursor without losing already verified pages.

    Args:
        db: Count-only checkpoints.
        page: Failed request.
        exc: Error from reading or decoding the page.

    Returns:
        None. Exponential wait is stored in the queue.
    """
    delay = min(240, 4 * 2 ** page["attempts"])
    with db:
        db.execute(
            "UPDATE pages SET attempts=attempts+1,retry_at=?,error=? WHERE token=?",
            (int(time.time()) + delay, str(exc)[:100], page["token"]),
        )
    print("Deferred", page["video"], str(exc)[:100], flush=True)


def drain(
    db: sqlite3.Connection,
    pool: ThreadPoolExecutor,
    workers: int,
    include_replies: bool,
) -> None:
    """Exhaust comment pagination, prioritizing top-level records.

    Args:
        db: Count-only checkpoint database.
        pool: Concurrent request workers. Database operations stay on the main thread.
        workers: Maximum outstanding requests.
        include_replies: Read reply pages after newest-first roots.

    Returns:
        None. Failed pages remain pending for subsequent verification.
    """
    condition = "done=0 AND attempts<8"
    if not include_replies:
        condition += " AND parent IS NULL"
    query = f"""SELECT pages.rowid, pages.* FROM pages JOIN audit USING(video)
        WHERE {condition} AND retry_at<=?
        ORDER BY parent IS NOT NULL, stage='seed' DESC,
            displayed, pages.rowid LIMIT ?"""
    last = time.monotonic()
    refusals = 0
    reader = PageReader()
    futures: dict[Future, sqlite3.Row] = {}
    while True:
        pages = db.execute(query, (int(time.time()), workers * 2)).fetchall()
        busy = {row["rowid"] for row in futures.values()}
        for page in pages:
            if len(futures) >= workers:
                break
            if page["rowid"] not in busy:
                futures[pool.submit(reader.fetch, page)] = page
                time.sleep(0.65)
        if not futures:
            query_time = f"SELECT min(retry_at) FROM pages WHERE {condition}"
            waiting = db.execute(query_time).fetchone()[0]
            if waiting is None:
                break
            time.sleep(max(1, min(10, waiting - time.time())))
            continue
        completed, _ = wait(futures, return_when=FIRST_COMPLETED)
        for future in completed:
            page = futures.pop(future)
            try:
                process(db, page, future.result())
                refusals = 0
            except NETWORK_ERRORS as exc:
                retry(db, page, exc)
                if isinstance(exc, HTTPError) and exc.code == 403:
                    refusals += 1
                    if refusals >= 2:
                        print("Paused after successive HTTP 403 responses.", flush=True)
                        return
                if isinstance(exc, HTTPError) and exc.code == 429:
                    return
        if time.monotonic() - last > 30:
            size = db.execute("SELECT count(*) FROM comments").fetchone()[0]
            print("Unique posts", size, flush=True)
            last = time.monotonic()


def main() -> None:
    """Run or resume the count-only audit.

    Returns:
        None. Writes only an isolated queue and redacted counts.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--replies", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        raise ValueError("Use 1 to 8 request workers.")
    CACHE.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DATABASE)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA + EXTRA)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            initialize(db, pool)
            drain(
                db,
                pool,
                args.workers,
                args.replies,
            )


if __name__ == "__main__":
    main()
