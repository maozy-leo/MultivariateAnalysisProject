"""Sample four-case YouTube comments and label six themes in two shuffled passes."""

import argparse
import hashlib
import json
import random
import sqlite3
from pathlib import Path
from typing import Any

import requests
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATABASE = ROOT / "comments/four-case-comments/comments.sqlite"
BOOK = json.loads((HERE / "codebook.json").read_text())
PROMPT = (HERE / "prompt.txt").read_text().replace("{book}", json.dumps(BOOK, ensure_ascii=False))
Record = dict[str, Any]


def sample_database(database: Path, per_group: int, seed: int) -> list[Record]:
    """Select reproducible samples from case × stage × reply-status strata.

    Args:
        database: Path to the four-case SQLite snapshot.
        per_group: Maximum number of non-empty comments from each stratum.
        seed: Salt for deterministic ranking by comment ID.

    Returns:
        Sample rows containing short IDs, metadata, text and thread context.
    """
    if per_group < 1:
        raise ValueError(f"Expected positive per_group, got {per_group}")
    query = """
        WITH ranked AS (
            SELECT c.*, case_code, stage_code, row_number() OVER (
                PARTITION BY case_code, stage_code, parent_comment_id IS NOT NULL
                ORDER BY sample_key(comment_id), comment_id
            ) AS n FROM comments c JOIN videos USING(video_id) WHERE trim(content) != ''
        )
        SELECT r.comment_id,r.video_id,r.case_code,r.stage_code,r.parent_comment_id,
               r.content AS comment,p.content AS thread_root
        FROM ranked r LEFT JOIN comments p ON p.comment_id=r.parent_comment_id
        WHERE n<=? ORDER BY case_code,stage_code,r.parent_comment_id IS NOT NULL,n
    """
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        connection.create_function(
            "sample_key",
            1,
            lambda key: hashlib.sha256(f"{seed}/{key}".encode()).hexdigest(),
        )
        return [dict(row, id=f"C{i:05}") for i, row in enumerate(connection.execute(query, (per_group,)), 1)]


def validate(labels: dict, ids: list[str]) -> None:
    """Validate ID coverage and mutually exclusive theme states.

    Args:
        labels: Model classifications keyed by sample ID.
        ids: Expected short IDs in this batch.

    Raises:
        ValueError: If IDs or theme assignments are invalid.
    """
    if set(labels) != set(ids):
        raise ValueError("Returned IDs do not match this batch")
    for key, record in labels.items():
        groups = [record[field] for field in ("positive", "uncertain")]
        for group in groups:
            if not isinstance(group, list) or not set(group) <= BOOK.keys() or len(set(group)) != len(group):
                raise ValueError(f"Invalid theme codes for {key}: {group!r}")
        if set(groups[0]) & set(groups[1]):
            raise ValueError(f"Conflicting labels for {key}")


def request_batch(batch: list[Record], config: Record) -> Record:
    """Request the validated coding configuration from DeepSeek.

    Args:
        batch: Short IDs, comment bodies and thread roots.
        config: Credentials and model settings from the project .env.

    Returns:
        Validated labels, provider model name and token usage.
    """
    response = requests.post(
        config["BASE_URL"].rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {config['API_KEY']}"},
        json={
            "model": config["MODEL"],
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": json.dumps(batch, ensure_ascii=False)},
            ],
        },
        timeout=240,
        allow_redirects=False,
    )
    response.raise_for_status()
    result = response.json()
    items = json.loads(result["choices"][0]["message"]["content"])["records"]
    labels = {item["id"]: item["labels"] for item in items}
    if len(items) != len(batch):
        raise ValueError("Unexpected number of returned records")
    validate(labels, [row["id"] for row in batch])
    return dict(labels=labels, model=result["model"], usage=result["usage"])


def save(path: Path, content: str) -> None:
    """Publish a complete UTF-8 output via atomic replacement."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def run(rows: list[Record], output: Path, seed: int) -> None:
    """Resume validated batches and write both rounds and their consensus.

    Args:
        rows: Frozen sample with distinct IDs and comment/thread_root fields.
        output: Directory dedicated to this sample and configuration.
        seed: Base seed for round-specific shuffles.
    """
    ids = [row["id"] for row in rows]
    if not rows or len(set(ids)) != len(rows):
        raise ValueError("Sample must be non-empty with unique IDs")
    config = dotenv_values(ROOT / ".env")
    if not config.get("API_KEY") or not config.get("MODEL") or (
        (config.get("BASE_URL") or "").rstrip("/") != "https://api.deepseek.com"
    ):
        raise ValueError("Check API_KEY, MODEL and BASE_URL in the project .env")

    output.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(json.dumps([rows, PROMPT, config["MODEL"], seed, 32]).encode()).hexdigest()
    manifest = output / "manifest.json"
    if manifest.exists():
        if json.loads(manifest.read_text())["fingerprint"] != fingerprint:
            raise ValueError("Sample or settings changed; choose a new output directory")
    elif any(output.iterdir()):
        raise ValueError("Expected an empty directory or matching manifest")

    save(manifest, json.dumps(dict(fingerprint=fingerprint, model=config["MODEL"], seed=seed, batch_size=32)))
    save(output / "sample.json", json.dumps(rows, ensure_ascii=False))
    rounds = []
    for repeat in (1, 2):
        ordered = random.Random(seed + repeat).sample(rows, len(rows))
        labels = {}
        for start in range(0, len(rows), 32):
            batch = [
                {key: row[key] for key in ("id", "comment", "thread_root")}
                for row in ordered[start:start + 32]
            ]
            path = output / f"round{repeat}_{start:05}.json"
            if path.exists():
                result = json.loads(path.read_text())
            else:
                result = request_batch(batch, config)
                save(path, json.dumps(result, ensure_ascii=False))
            validate(result["labels"], [row["id"] for row in batch])
            labels.update(result["labels"])
        rounds.append(labels)

    lines = []
    for row in rows:
        states = []
        for labels in rounds:
            record = labels[row["id"]]
            states.append({key: "?" if key in record["uncertain"] else str(int(key in record["positive"]))
                           for key in BOOK})
        first, second = states
        themes = {key: int(value) if value == second[key] and value != "?" else None
                  for key, value in first.items()}
        lines.append(json.dumps(dict(**row, round1=first, round2=second, themes=themes), ensure_ascii=False))
    save(output / "labeled.jsonl", "\n".join(lines) + "\n")


def main() -> None:
    """Load a frozen sample or draw a new one, then run two-pass labeling."""
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--database", type=Path, default=DATABASE)
    source.add_argument("--sample", type=Path, help="Existing sample JSON array")
    parser.add_argument("--per-group", type=int, default=16)
    parser.add_argument("--seed", type=int, default=9200)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = (json.loads(args.sample.read_text()) if args.sample
            else sample_database(args.database, args.per_group, args.seed))
    run(rows, args.output, args.seed)


if __name__ == "__main__":
    main()
