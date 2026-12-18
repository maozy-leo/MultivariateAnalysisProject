"""Benchmark prompt and batch size on a frozen, stratified holdout."""

import hashlib
import json
import random
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import dotenv_values

from broad_test import BOOK, OUT, PROMPT, broad_batch
from label import PILOT, PROJECT, RULES, Record, pilot_database

DEST = PILOT / "tuning"
NEW = (RULES / "tuning/prompt.txt").read_text().replace("{book}", json.dumps(BOOK, ensure_ascii=False))


def sample() -> list[Record]:
    """Return eight new comments per case and reply-status stratum."""
    path = DEST / "sample.json"
    if path.exists():
        return json.loads(path.read_text())
    previous = json.loads((OUT / "sample.json").read_text())
    previous.extend(json.loads(line) for line in (PILOT / "labels.jsonl").read_text().splitlines())
    excluded = {row["comment_id"] for row in previous}
    DEST.mkdir(parents=True, exist_ok=True)
    with pilot_database() as connection:
        connection.row_factory = sqlite3.Row
        connection.create_function("eligible", 1, lambda key: key not in excluded)
        connection.create_function("rank_id", 1, lambda key: hashlib.sha256(("tune2" + key).encode()).hexdigest())
        query = """
        WITH ranked AS (
          SELECT c.*,case_code,row_number() OVER (
            PARTITION BY case_code,parent_comment_id IS NOT NULL ORDER BY rank_id(comment_id)
          ) AS n FROM comments c JOIN videos USING(video_id)
          WHERE eligible(comment_id) AND trim(content)!=''
        )
        SELECT r.comment_id,r.case_code,r.video_id,r.parent_comment_id,
               r.content AS comment,p.content AS thread_root
        FROM ranked r LEFT JOIN comments p ON p.comment_id=r.parent_comment_id
        WHERE n<=8 ORDER BY case_code,r.parent_comment_id IS NOT NULL,n
        """
        rows = [dict(row, id=f"T{i:02}") for i, row in enumerate(connection.execute(query), 1)]
    if len(rows) != 64:
        raise ValueError(f"Expected 64 new records, got {len(rows)}")
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    return rows


def process(job: tuple[str, Path, list[Record]]) -> None:
    """Submit one timed request and checkpoint it after validation.

    Args:
        job: Prompt version, output path and ordered batch.
    """
    version, path, batch = job
    if path.exists():
        return
    config = dotenv_values(PROJECT / ".env")
    if config["BASE_URL"].rstrip("/") != "https://api.deepseek.com":
        raise ValueError("Unexpected endpoint")
    started = time.monotonic()
    result = broad_batch(
        batch,
        config,
        PROMPT if version == "old" else NEW,
        disable_thinking=version == "fast",
    )
    result["seconds"] = time.monotonic() - started
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False))
    temporary.replace(path)


def main(fast_only: bool = False) -> None:
    """Interleave paired trials at five parallel requests with two order seeds."""
    rows = sample()
    jobs = []
    configurations = (("old", 8), ("new", 4), ("new", 8), ("new", 16), ("new", 32))
    if fast_only:
        configurations = (("fast", 8), ("fast", 16), ("fast", 32))
    for repeat in (1, 2):
        ordered = random.Random(2400 + repeat).sample(rows, len(rows))
        for version, size in configurations:
            for offset in range(0, len(rows), size):
                path = DEST / f"{version}_{size}_{repeat}_{offset:02}.json"
                batch = [{key: row[key] for key in ("id", "comment", "thread_root")}
                         for row in ordered[offset:offset + size]]
                jobs.append((version, path, batch))
    random.Random(974).shuffle(jobs)
    with ThreadPoolExecutor(max_workers=5) as executor:
        list(executor.map(process, jobs))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast-only", action="store_true")
    main(parser.parse_args().fast_only)
