"""Run two balanced, shuffled batch passes on the frozen single-comment pilot."""

import json
import random
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

import requests
from dotenv import dotenv_values

RULES = Path(__file__).resolve().parent
PROJECT = RULES.parents[1]
PILOT = PROJECT / "work/pilot"
RESULTS = PILOT / "batch_results"
SEED = 20261211
Record = dict[str, Any]


@contextmanager
def pilot_database() -> Iterator[sqlite3.Connection]:
    """Expose the original four pilot cases as read-only temporary views.

    Returns:
        A context manager yielding a connection with comments and videos.
    """
    with closing(sqlite3.connect(":memory:", uri=True)) as db:
        for dataset in ("transit", "floyd"):
            path = PROJECT / "data" / dataset / "comments.sqlite"
            db.execute(f"ATTACH DATABASE ? AS {dataset}", (f"{path.as_uri()}?mode=ro",))
        db.executescript("""
            CREATE TEMP VIEW videos AS
                SELECT * FROM transit.videos WHERE case_code IN ('JL','NW','IZ')
                UNION ALL SELECT * FROM floyd.videos;
            CREATE TEMP VIEW comments AS
                SELECT c.* FROM transit.comments c JOIN videos USING (video_id)
                UNION ALL SELECT * FROM floyd.comments;
            PRAGMA query_only = ON;
        """)
        yield db


def make_schedule(ids: list[str]) -> list[list[str]]:
    """Create four eight-item batches for two rounds.

    Args:
        ids: Sixteen distinct short comment IDs.

    Returns:
        Ordered batches; each second-round batch takes four from each first batch.
    """
    if len(ids) != 16 or len(set(ids)) != 16:
        raise ValueError("Expected 16 unique IDs for the balanced crossover.")

    rng = random.Random(SEED)
    shuffled = rng.sample(ids, len(ids))
    first, second = shuffled[:8], shuffled[8:]
    partitions = [first, second, first[:4] + second[:4], first[4:] + second[4:]]
    return [rng.sample(batch, len(batch)) for batch in partitions]


def validate_labels(labels: Record, book: Record, content: str) -> None:
    """Check schema and retain only verbatim evidence.

    Args:
        labels: Model fields, updated in place for unverifiable quotes.
        book: Allowed substantive codes by field.
        content: Current comment, excluding the thread root.

    Returns:
        None. Invalid substantive values raise ValueError.
    """
    for field, codes in book.items():
        value = labels[field]
        if value is None:
            continue
        if field == "party_politics":
            valid = type(value) is int and value in (0, 1)
        elif field == "race_case":
            valid = isinstance(value, str) and value in codes
        elif field in {"group_expression", "double_standard", "collective_action"}:
            valid = isinstance(value, list) and all(
                isinstance(item, dict) and item.get("type") in codes and (
                    item.get("stance") in {"support", "oppose", "mixed", "unclear"}
                    if field == "collective_action"
                    else isinstance(item.get("target"), str) and item["target"].strip()
                )
                for item in value
            )
        else:
            valid = isinstance(value, list) and all(code in codes for code in value)
        if not valid:
            raise ValueError(f"Invalid code in {field}: {value!r}")

    if labels["context"] not in {"independent", "parent", "unclear"} or not labels["language"]:
        raise ValueError("Missing context or language code.")
    quote = labels["evidence"]
    if not isinstance(quote, str) or not quote.strip() or quote not in content:
        labels["evidence"] = None


def run_batch(
    batch: list[Record],
    config: Record,
    prompt: str,
    book: Record,
) -> Record:
    """Label and validate one batch.

    Args:
        batch: Independent records with short IDs, comment and thread root.
        config: DeepSeek configuration loaded from the project environment file.
        prompt: Frozen coding rules with batch output instructions.
        book: Codebook for validation.

    Returns:
        Provider model, usage, input order and ID-keyed labels.
    """
    response = requests.post(
        config["BASE_URL"].rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {config['API_KEY']}"},
        json={
            "model": config["MODEL"],
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(batch, ensure_ascii=False)},
            ],
        },
        timeout=180,
        allow_redirects=False,
    )
    response.raise_for_status()
    result = response.json()
    items = json.loads(result["choices"][0]["message"]["content"])["records"]
    labels = {item["id"]: item["labels"] for item in items}
    order = [row["id"] for row in batch]
    if len(items) != len(order) or set(labels) != set(order):
        raise ValueError("Missing, duplicated or unexpected comment ID.")
    for row in batch:
        validate_labels(labels[row["id"]], book, row["comment"])

    return dict(model=result["model"], usage=result["usage"], order=order, labels=labels)


def main() -> None:
    """Load the fixed pilot and save one validated JSON checkpoint per batch."""
    config = dotenv_values(PROJECT / ".env")
    if config["BASE_URL"].rstrip("/") != "https://api.deepseek.com":
        raise ValueError("Expected the official DeepSeek API endpoint.")

    book = json.loads((RULES / "codebook.json").read_text())
    prompt = (RULES / "prompt.txt").read_text().replace("{codebook}", json.dumps(book, ensure_ascii=False))
    prompt += '\n每条独立编码，仅参考同一id的thread_root。输出 {"records":[{"id":"输入id","labels":{全部字段}}]}。'
    rows = [json.loads(line) for line in (PILOT / "labels.jsonl").read_text().splitlines()]
    records = {f"C{i:02}": row for i, row in enumerate(rows, 1)}
    RESULTS.mkdir(exist_ok=True, parents=True)
    for index, ids in enumerate(make_schedule(list(records))):
        path = RESULTS / f"round{index // 2 + 1}_batch{index % 2 + 1}.json"
        batch = [
            {"id": key, "comment": records[key]["content"], "thread_root": records[key]["parent"]}
            for key in ids
        ]
        if path.exists():
            saved = json.loads(path.read_text())
            if saved["order"] != ids or saved["source_ids"] != [records[key]["comment_id"] for key in ids]:
                raise ValueError(f"Checkpoint sample mismatch in {path.name}")
            continue

        result = run_batch(
            batch,
            config,
            prompt,
            book,
        )
        result["source_ids"] = [records[key]["comment_id"] for key in ids]
        checkpoint = path.with_suffix(".tmp")
        checkpoint.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        checkpoint.replace(path)


if __name__ == "__main__":
    main()
