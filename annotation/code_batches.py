"""Project each shuffled batch and validate directly supplied Codex judgments."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

ANNOTATION = Path(__file__).resolve().parent
ROOT = ANNOTATION.parent
DATASET = os.environ.get("LABEL_DATASET", "transit")
SIZES = {"transit": 71781, "floyd": 32402, "expansion": 13479}
if DATASET not in SIZES:
    raise ValueError(f"Unknown LABEL_DATASET {DATASET!r}. Expected one of {list(SIZES)}.")
SOURCE = ROOT / "data" / ("transit" if DATASET == "expansion" else DATASET) / "comments.sqlite"
RESULTS = ROOT / "work/annotation" / DATASET
WORK = RESULTS / ".work"
INPUTS = WORK / "inputs"
BATCHES = WORK / "batches"
BOOK = json.loads((ANNOTATION / "codebook.json").read_text(encoding="utf-8"))
KEYS = list(BOOK)
SEED = 9201
SIZE = 32
BATCH_COUNT = (SIZES[DATASET] + SIZE - 1) // SIZE
Row = dict[str, Any]


def save(path: Path, value: Any) -> None:
    """Write validated JSON without overwriting other batches.

    Args:
        path: Destination JSON path.
        value: Serializable content.

    Returns:
        None. Previously written differing data are rejected.
    """
    raw = json.dumps(value, ensure_ascii=False)
    if path.exists():
        if path.read_text(encoding="utf-8") != raw:
            raise ValueError(f"Conflicting file {path.name}")
        return
    temp = path.with_suffix(".partial")
    temp.write_text(raw, encoding="utf-8")
    temp.replace(path)


def source_rows() -> list[Row]:
    """Reconstruct the original unfiltered rank IDs, then filter blank text.

    Returns:
        Current and root texts plus stable IDs in comment ID order.
    """
    query = """
        SELECT c.comment_id,c.video_id,c.content AS comment,p.content AS thread_root,
               c.parent_comment_id
          FROM comments c JOIN videos v ON v.video_id=c.video_id
          JOIN cases s ON s.case_code=v.case_code
          LEFT JOIN comments p
            ON p.comment_id=c.parent_comment_id AND p.video_id=c.video_id
         WHERE ? <> 'expansion' OR s.wave='expansion'
         ORDER BY c.comment_id
    """
    uri = f"{SOURCE.as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = [
            dict(row, id=f"C{i:06d}") for i, row in enumerate(db.execute(query, (DATASET,)), 1)
            if row["comment"].strip()
        ]
    if len(rows) != SIZES[DATASET] or len({r["comment_id"] for r in rows}) != len(rows):
        raise ValueError(f"Expected {SIZES[DATASET]} unique posts, got {len(rows)}.")
    if any((r["thread_root"] is None) != (r["parent_comment_id"] is None) for r in rows):
        raise ValueError("Unresolved reply context.")
    return rows


def prepare() -> None:
    """Freeze a single pass in shuffled groups of 32 without case metadata.

    Returns:
        None. Writes only inputs and a reproducibility fingerprint.
    """
    INPUTS.mkdir(parents=True, exist_ok=True)
    BATCHES.mkdir(parents=True, exist_ok=True)
    rows = source_rows()
    shuffled = random.Random(SEED).sample(rows, len(rows))
    fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    save(WORK / "fingerprint.json", {"seed": SEED, "snapshot": fingerprint})
    for start in range(0, len(shuffled), SIZE):
        items = [
            {k: row[k] for k in ("id", "comment", "thread_root")}
            for row in shuffled[start:start + SIZE]
        ]
        save(INPUTS / f"{start // SIZE}.json", items)
    print(f"{len(rows)} records / {(len(rows) + SIZE - 1) // SIZE} batches")


def batch(index: int) -> list[Row]:
    return json.loads((INPUTS / f"{index}.json").read_text(encoding="utf-8"))


def output(index: int) -> Path:
    return BATCHES / f"r1_{index * SIZE}.json"


def display(start: int, count: int) -> None:
    """Show short local IDs, the full current text and optional thread roots.

    Args:
        start: Zero-based batch number.
        count: Number of consecutive batches.

    Returns:
        None. Each line represents one logical row, escaped as JSON strings.
    """
    for index in range(start, min(BATCH_COUNT, start + count)):
        print(f"====== batch {index} ======")
        for n, item in enumerate(batch(index)):
            code = "ABCD"[n // 8] + str(n % 8 + 1)
            text = json.dumps(item["comment"], ensure_ascii=False)
            root = item["thread_root"]
            if root is not None:
                text += " | ROOT " + json.dumps(root, ensure_ascii=False)
            print(f"{code} {text}")


def decode(token: str) -> dict[str, list[str]]:
    """Decode the model's compact labels. No semantic inference occurs in code.

    Args:
        token: 0 for all absent, or positive digits followed by ? and uncertain
            digits. Both sets use one-based codebook order.

    Returns:
        Positive and uncertain label name lists in codebook order.
    """
    if token == "0":
        return {"positive": [], "uncertain": []}
    if not re.fullmatch(r"(?:[1-9]+(?:\?[1-9]+)?|\?[1-9]+)", token):
        raise ValueError(f"Invalid code {token!r}")
    pos, _, unsure = token.partition("?")
    if len(set(pos + unsure)) != len(pos + unsure):
        raise ValueError(f"Duplicate or contradictory digits {token!r}")
    return {
        "positive": [KEYS[int(c) - 1] for c in sorted(pos)],
        "uncertain": [KEYS[int(c) - 1] for c in sorted(unsure)],
    }


def encode_batch(index: int, answer: str) -> Row:
    """Map four explicit groups of eight judgments to frozen global short IDs.

    Args:
        index: Zero-based batch number.
        answer: Slash-separated lines A through D. The final batch may be shorter.

    Returns:
        Batch JSON with original keys. Native Codex exposes no per-batch usage.
    """
    items = batch(index)
    groups = [group.split() for group in answer.strip().split("/")]
    expected = [len(items[i:i + 8]) for i in range(0, len(items), 8)]
    lengths = [len(group) for group in groups]
    if lengths != expected:
        raise ValueError(f"Batch {index}: expected {expected}, got {lengths}.")
    codes = [decode(token) for group in groups for token in group]
    labels = {item["id"]: code for item, code in zip(items, codes)}
    return {"labels": labels, "usage": None, "seconds": None}


def main() -> None:
    """Prepare, view or submit a consecutive set of manually coded batches.

    Returns:
        None. The code never pre-populates or guesses a judgment.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "show", "put", "progress"])
    parser.add_argument(
        "start",
        type=int,
        nargs="?",
        default=0,
    )
    parser.add_argument("answers", nargs="*")
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument("--next", type=int, default=0)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    elif args.action == "show":
        display(args.start, args.count)
    elif args.action == "progress":
        end = min(BATCH_COUNT, args.start + args.count)
        todo = [k for k in range(args.start, end) if not output(k).exists()]
        print(f"{end - args.start - len(todo)}/{end - args.start}, next {todo[:5]}")
    else:
        if not args.answers:
            parser.error("Missing coded batches.")
        results = [
            encode_batch(args.start + i, code) for i, code in enumerate(args.answers)
        ]
        for i, result in enumerate(results):
            save(output(args.start + i), result)
        following = args.start + len(results)
        print(f"Saved {args.start}..{following - 1}")
        if args.next:
            display(following, args.next)


if __name__ == "__main__":
    main()
