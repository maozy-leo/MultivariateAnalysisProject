"""Collect public YouTube comment threads using the project's SQLite checkpoints."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.request import ProxyHandler, Request, build_opener

from inventory import WORK, video_rows

PROXY = "http://127.0.0.1:7897"
WORKERS = 16
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS videos(
    video_id TEXT PRIMARY KEY, case_code TEXT NOT NULL,
    channel TEXT, title TEXT, published_at TEXT, url TEXT
);
CREATE TABLE IF NOT EXISTS comments(
    video_id TEXT, comment_id TEXT PRIMARY KEY, parent_comment_id TEXT,
    content TEXT, published_time_display TEXT, observed_at_utc TEXT
);
CREATE TABLE IF NOT EXISTS pages(
    token TEXT PRIMARY KEY, video TEXT, parent TEXT, version TEXT, stage TEXT,
    done INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, retry_at INTEGER DEFAULT 0,
    error TEXT
);
CREATE INDEX IF NOT EXISTS pending_pages ON pages(done,retry_at);
"""
ENQUEUE = """INSERT OR IGNORE INTO pages(token, video, parent, version, stage)
             VALUES (?, ?, ?, ?, ?)"""


def read_manifest(path: Path) -> list[dict[str, str]]:
    """Read the fenced TSV inventory.

    Args:
        path: UTF-8 README containing the inventory.

    Returns:
        Video metadata indexed by column name within each row.
    """
    block = re.search(r"^```tsv\n(.*?)\n```", path.read_text(encoding="utf-8"), re.M | re.S)
    if not block:
        raise ValueError(f"Missing TSV video inventory in {path}")
    reader = csv.DictReader(io.StringIO(block[1]), delimiter="\t", quoting=csv.QUOTE_NONE)
    fields = {"video_id", "channel", "title", "case_code", "published_at", "url"}
    if not fields.issubset(reader.fieldnames or ()):
        raise ValueError(f"Missing inventory columns in {path}")
    return list(reader)


def request_text(url: str, payload: dict[str, Any] | None = None) -> str:
    """Request a UTF-8 page through the local Clash proxy.

    Args:
        url: YouTube watch or continuation URL.
        payload: JSON request body for continuation pages.

    Returns:
        Decoded HTTP response body.
    """
    opener = build_opener(ProxyHandler({"https": PROXY}))
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/json"})
    with opener.open(request, timeout=45) as response:
        return response.read().decode("utf-8")


def seed_videos(db: sqlite3.Connection, manifest: Path | list[dict[str, str]]) -> None:
    """Queue initial cursors for videos without existing checkpoints.

    Args:
        db: Writable project database.
        manifest: Path to a fenced TSV inventory or metadata from a snapshot.

    Returns:
        None. Each newly discovered seed is committed separately.
    """
    videos = read_manifest(manifest) if isinstance(manifest, Path) else manifest
    for video in videos:
        video_id = video["video_id"]
        with db:
            db.execute(
                """INSERT OR IGNORE INTO videos VALUES
                   (:video_id,:case_code,:channel,:title,:published_at,:url)""",
                video,
            )
        if db.execute("SELECT 1 FROM pages WHERE video=? LIMIT 1", (video_id,)).fetchone():
            continue

        for attempt in range(3):
            try:
                html = request_text(f"https://www.youtube.com/watch?v={video_id}&hl=en")
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        section = html.partition('"sectionIdentifier":"comment-item-section"')[0]
        seeds = re.findall(r'"continuationCommand":\{"token":"([^"]+)"', section)
        version = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
        if not seeds or not version:
            raise ValueError(f"Missing comment cursor or client version for {video_id}")
        with db:
            db.execute(ENQUEUE, (seeds[-1], video_id, None, version[1], "seed"))


def tokens(value: Any) -> Iterator[str]:
    """Yield continuation tokens from a nested YouTube navigation object.

    Args:
        value: JSON fragment containing commands.

    Returns:
        Iterator over discovered tokens.
    """
    if isinstance(value, dict):
        token = value.get("continuationCommand", {}).get("token")
        if token:
            yield token
        for child in value.values():
            yield from tokens(child)
    elif isinstance(value, list):
        for child in value:
            yield from tokens(child)


def fetch_page(page: sqlite3.Row) -> dict[str, Any]:
    """Fetch a queued page.

    Args:
        page: SQLite checkpoint containing the token and client version.

    Returns:
        Decoded YouTube response.
    """
    client = {"clientName": "WEB", "clientVersion": page["version"], "hl": "en"}
    payload = {"context": {"client": client}, "continuation": page["token"]}
    return json.loads(request_text("https://www.youtube.com/youtubei/v1/next", payload))


def save_page(db: sqlite3.Connection, page: sqlite3.Row, data: dict[str, Any]) -> None:
    """Atomically save comments, enqueue subsequent pages and complete this cursor.

    Args:
        db: Writable database.
        page: Current thread or reply checkpoint.
        data: Decoded continuation response.

    Returns:
        None. An invalid response leaves the checkpoint unfinished.
    """
    commands = [
        command
        for endpoint in data.get("onResponseReceivedEndpoints", [])
        for key in ("reloadContinuationItemsCommand", "appendContinuationItemsAction")
        if (command := endpoint.get(key))
    ]
    if not commands:
        raise ValueError("Missing continuation response")
    items = [item for command in commands for item in command.get("continuationItems", [])]
    cursors: list[tuple[str, str | None]] = []
    with db:
        if page["stage"] == "seed":
            header = next(item["commentsHeaderRenderer"] for item in items if "commentsHeaderRenderer" in item)
            options = header["sortMenu"]["sortFilterSubMenuRenderer"]["subMenuItems"]
            newest = next(option for option in options if "newest" in option["title"].lower())
            cursors.extend((token, None) for token in tokens(newest))
            if not cursors:
                raise ValueError("Missing newest-comments cursor")
        else:
            now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            mutations = data.get("frameworkUpdates", {}).get("entityBatchUpdate", {}).get("mutations", [])
            for mutation in mutations:
                props = mutation.get("payload", {}).get("commentEntityPayload", {}).get("properties")
                if props:
                    db.execute(
                        "INSERT OR IGNORE INTO comments VALUES (?,?,?,?,?,?)",
                        (page["video"], props["commentId"], page["parent"],
                         props.get("content", {}).get("content", ""), props.get("publishedTime"), now),
                    )
            for item in items:
                replies = item.get("commentThreadRenderer", {}).get("replies", {}).get("commentRepliesRenderer")
                if replies:
                    parent = replies["targetId"].removeprefix("comment-replies-item-")
                    cursors.extend((token, parent) for token in tokens(replies.get("contents")))
                cursors.extend((token, page["parent"]) for token in tokens(item.get("continuationItemRenderer")))

        db.executemany(ENQUEUE, ((t, page["video"], p, page["version"], "list") for t, p in cursors))
        db.execute("UPDATE pages SET done=1,error=NULL WHERE token=?", (page["token"],))


def drain_queue(db: sqlite3.Connection) -> None:
    """Fetch pages concurrently and serialize commits through one connection.

    Args:
        db: Initialized database with durable retry timestamps in milliseconds.

    Returns:
        None when all pages have completed.
    """
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        while db.execute("SELECT 1 FROM pages WHERE done=0 LIMIT 1").fetchone():
            pages = db.execute(
                "SELECT * FROM pages WHERE done=0 AND retry_at<=? ORDER BY rowid LIMIT ?",
                (int(time.time() * 1000), WORKERS),
            ).fetchall()
            if not pages:
                time.sleep(0.9)
                continue
            pending = {pool.submit(fetch_page, page): page for page in pages}
            for future in as_completed(pending):
                page = pending[future]
                try:
                    save_page(db, page, future.result())
                except (OSError, ValueError, KeyError, StopIteration, TypeError) as error:
                    delay_ms = min(300_000, 2000 * 2 ** min(page["attempts"], 8))
                    with db:
                        db.execute(
                            "UPDATE pages SET attempts=attempts+1,retry_at=?,error=? WHERE token=?",
                            (int(time.time() * 1000) + delay_ms, str(error)[:120], page["token"]),
                        )


def export_comments(db: sqlite3.Connection, target: Path) -> None:
    """Stream comments in deterministic order and atomically replace the export.

    Args:
        db: Completed project database.
        target: Destination UTF-8 JSONL file.

    Returns:
        None.
    """
    partial = target.with_suffix(".jsonl.partial")
    with partial.open("w", encoding="utf-8", newline="\n") as stream:
        for row in db.execute("SELECT * FROM comments ORDER BY video_id,comment_id"):
            stream.write(json.dumps(dict(row), ensure_ascii=False, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    partial.replace(target)


def main() -> None:
    """Resume a separate crawl, keeping the source snapshot read-only.

    Returns:
        None. Writes checkpoints and exports only to the work directory.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--dataset", choices=["transit", "floyd"], default="transit")
    source.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    items = read_manifest(args.manifest) if args.manifest else video_rows(args.dataset)
    target = WORK / ("custom" if args.manifest else args.dataset)
    target.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target / "comments.sqlite")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        existing = {row[0] for row in db.execute("SELECT video_id FROM videos")}
        if not existing.issubset({item["video_id"] for item in items}):
            raise ValueError(f"Unrelated video IDs in {target}.")
        seed_videos(db, items)
        drain_queue(db)
        export_comments(db, target / "comments.jsonl")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main()
