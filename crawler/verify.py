"""Check a two-format transcript and generate a legacy-compatible video inventory."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from itertools import zip_longest
from pathlib import Path
from typing import Any

from crawl import DATABASE, HERE, JSONL, collect, validate_inventory
from inventory import video_rows

COUNTS = """
WITH records AS (
    SELECT video_id, count(*) AS total,
        sum(parent_comment_id IS NULL) AS top_level,
        count(parent_comment_id) AS replies,
        sum(content='') AS blanks,
        min(observed_at_utc) AS first_seen, max(observed_at_utc) AS last_seen
    FROM comments GROUP BY video_id
), checkpoints AS (
    SELECT video AS video_id, sum(done) AS pages_done, sum(1-done) AS pending,
        sum(stage='seed' AND done) AS seeds,
        sum(stage='list' AND parent IS NULL AND done) AS roots_read
    FROM pages GROUP BY video
)
SELECT v.video_id, coalesce(top_level,0) AS top_level,
    coalesce(replies,0) AS replies, coalesce(total,0) AS total,
    coalesce(blanks,0) AS blanks, first_seen, last_seen, pages_done, pending,
    seeds, roots_read
FROM videos v LEFT JOIN records USING(video_id)
LEFT JOIN checkpoints USING(video_id)
"""
ORPHANS = """
SELECT count(*) FROM comments r LEFT JOIN comments t ON r.parent_comment_id=t.comment_id
WHERE r.parent_comment_id IS NOT NULL
  AND (t.comment_id IS NULL OR t.video_id<>r.video_id OR t.parent_comment_id IS NOT NULL)
"""
FIELDS = [
    "case_code", "video_id", "channel", "title", "published_at",
    "duration_seconds", "views_snapshot", "top_level", "replies", "total", "url",
]
Row = dict[str, Any]


def check_export(db: sqlite3.Connection, path: Path) -> int:
    """Compare every JSONL record with SQLite in the original export order.

    Args:
        db: Read-only snapshot of the original schema, using sqlite3.Row.
        path: UTF-8 JSONL file to verify.

    Returns:
        Number of rows checked, including posts with an empty body.
    """
    count = 0
    records = db.execute("SELECT * FROM comments ORDER BY video_id,comment_id")
    with path.open(encoding="utf-8") as handle:
        for count, pair in enumerate(zip_longest(records, handle), 1):
            row, line = pair
            if row is None or line is None or dict(row) != json.loads(line):
                raise ValueError(f"SQLite and JSONL differ at record {count}.")
            if not row["comment_id"] or not isinstance(row["content"], str):
                raise ValueError(f"Invalid ID or content at record {count}.")
            observed = datetime.fromisoformat(row["observed_at_utc"].replace("Z", "+00:00"))
            if observed.utcoffset() is None or observed.utcoffset().total_seconds() != 0:
                raise ValueError(f"Expected UTC at record {count}.")
    return count


def check_database(db: sqlite3.Connection) -> None:
    """Check the three original tables, primary keys, and parent joins.

    Args:
        db: Source database with its schema already created.

    Returns:
        None. Raises if any essential property differs.
    """
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("SQLite integrity_check failed.")
    if db.execute(ORPHANS).fetchone()[0]:
        raise ValueError("Orphaned, cross-video, or nested reply link.")
    with closing(sqlite3.connect(":memory:")) as expected:
        expected.executescript(collect.SCHEMA)
        for table in ("comments", "videos", "pages"):
            query = f"PRAGMA table_info({table})"
            if [tuple(r) for r in db.execute(query)] != expected.execute(query).fetchall():
                raise ValueError(f"Unexpected column layout for {table}.")


def inventory(db: sqlite3.Connection) -> list[Row]:
    """Join the original metadata, displayed counts, and measured collection state.

    Args:
        db: SQLite snapshot opened with sqlite3.Row.

    Returns:
        Sixteen video status records in the selection order.
    """
    counts = {r["video_id"]: dict(r) for r in db.execute(COUNTS)}
    metadata = {r["video_id"]: dict(r) for r in db.execute("SELECT * FROM videos")}
    rows = []
    for item in video_rows("expansion"):
        key = item["video_id"]
        if key not in metadata or any(metadata[key][k] != item[k] for k in metadata[key]):
            raise ValueError(f"Missing or incorrect video metadata for {key}.")
        entry = {**item, **counts[key]}
        entry["displayed_at_screening"] = int(item["displayed_comments"])
        entry["displayed_minus_local"] = entry["displayed_at_screening"] - entry["total"]
        entry["complete"] = bool(
            entry["seeds"] and entry["roots_read"] and entry["pending"] == 0
        )
        rows.append(entry)
    return rows


def write_inventory(rows: list[Row]) -> str:
    """Save per-video progress and build a fenced TSV using the existing columns.

    Args:
        rows: Selection metadata plus database counts.

    Returns:
        Original project manifest in Markdown, with local counts as integers.
    """
    with (HERE / "status.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    buffer = io.StringIO()
    table = csv.DictWriter(
        buffer,
        FIELDS,
        delimiter="\t",
        quoting=csv.QUOTE_NONE,
        lineterminator="\n",
        extrasaction="ignore",
    )
    table.writeheader()
    table.writerows(rows)
    return f"```tsv\n{buffer.getvalue()}```"


def case_table(rows: list[Row]) -> str:
    """Provide a human-readable total for each of the eight cases.

    Args:
        rows: Verified per-video counts, in manifest order.

    Returns:
        Markdown table with case names and raw local counts including empty rows.
    """
    names = {row["case_code"]: row["victim"] for row in rows}
    output = [
        "| 案件 | 受害者 | 顶层评论 | 回复 | 合计 |",
        "|---|---|---:|---:|---:|",
    ]
    for code, name in names.items():
        items = [row for row in rows if row["case_code"] == code]
        roots = sum(r["top_level"] for r in items)
        replies = sum(r["replies"] for r in items)
        output.append(f"| {code} | {name} | {roots:,} | {replies:,} | {roots + replies:,} |")
    return "\n".join(output)


def write_summary(rows: list[Row], checked: int) -> None:
    """Document measured coverage, field definitions, and reproducibility steps.

    Args:
        rows: All selected videos, including incomplete ones.
        checked: Number of posts checked against the JSONL file.

    Returns:
        None. Saves the study-specific README and video inventory in this folder.
    """
    sums = Counter()
    for row in rows:
        for name in ("top_level", "replies", "total", "blanks", "displayed_at_screening"):
            sums[name] += row[name]
    if sums["total"] != checked or sums["top_level"] + sums["replies"] != checked:
        raise ValueError("Counts in the manifest and JSONL do not match.")
    completed = sum(r["complete"] for r in rows)
    status = "所有已发现的公开分页均已读完。" if completed == 16 else "快照尚不完整。"
    matches = sum(row["displayed_minus_local"] == 0 for row in rows)
    status += f"其中 {matches} 条视频的本地记录数与选片时页面总数相符。"
    if not checked:
        status += "尚未采集到评论正文，目录中仅有视频信息和采集断点。"
    else:
        status += " [SQLite](comments.sqlite) · [JSONL](comments.jsonl)"
    review = ""
    if (HERE / "reply_check.csv").exists():
        review = (
            "对实读量低于页面总数的视频，重新核对每个讨论串，并再次读取存在差额的回复列表。"
            "复查前后的数量见[回复复查表](reply_check.csv)。"
        )
    summary = f"""# 八案案情报道 YouTube 公开评论快照

8 起案件，16 条视频，已完成 {completed} 条视频。{status}

本地共有 {checked:,} 条记录，含顶层评论 {sums['top_level']:,} 条和回复 {sums['replies']:,} 条。其中空字符串 {sums['blanks']:,} 条。选片时页面合计显示 {sums['displayed_at_screening']:,} 条，页面量与实读量可因删除、隐藏或更新而不同。详见[逐视频核对](status.csv)。未纳入集会与备选视频。

{case_table(rows)}

## 视频表和评论表

视频清单取自[公共交通库](../../../data/transit/comments.sqlite)中的扩样子集。视频表以 video_id 连接评论表。published_at 含时区。

每条记录的 comment_id 唯一。顶层评论的 parent_comment_id 为 null，回复关联同一视频的顶层讨论串，不能据此还原回复之间的直接对话。content 原样保留语言、表情和换行。published_time_display 是页面显示的相对时间。observed_at_utc 是实际读取时间。未采集作者姓名或账户字段。

## 采集与检查

按最新排序读取顶层评论并遍历各条讨论串的回复，保存分页断点。无语言筛选或标注。采集时保留空正文。检查数据库完整性、跨视频关联、回复所属顶层评论与 JSONL 的逐行一致性。{review}

在项目根目录运行 `python3 -B crawler/crawl.py` 可从断点继续，再用 `python3 -B crawler/verify.py` 核对并更新此清单。正式快照保持不变。

## 视频清单

views_snapshot 为选片时的播放量。top_level、replies 和 total 均为本地实际保存数量，仍有待采分页时只代表当前进度。

{write_inventory(rows)}
"""
    (HERE / "README.md").write_text(summary, encoding="utf-8")
    print(f"Verified {checked} records and {completed}/16 completed videos.")


def main() -> None:
    """Validate the isolated data files and write their inventory.

    Returns:
        None. Incomplete but internally consistent snapshots are marked as such.
    """
    with closing(sqlite3.connect(f"file:{DATABASE}?mode=rw", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        validate_inventory(db)
        check_database(db)
        rows = inventory(db)
        checked = check_export(db, JSONL) if JSONL.exists() else 0
        write_summary(rows, checked)


if __name__ == "__main__":
    main()
