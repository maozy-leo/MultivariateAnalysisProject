"""Run the locked 32-comment configuration on the independent validation set."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from broad_test import BOOK
from tune import PILOT, process
from tune_score import summarize

OUT = PILOT / "validation"


def load_reference(rows: list[dict]) -> dict:
    """Expand frozen field-wise ID lists into per-comment reference records.

    Args:
        rows: The complete frozen sample with V-prefixed IDs.

    Returns:
        Positive and uncertain field lists for each sampled ID.
    """
    reference = {row["id"]: {"positive": [], "uncertain": []} for row in rows}
    for line in (OUT / "reference.txt").read_text().splitlines():
        code, *numbers = line.split()
        field = code.lstrip("?")
        if field not in BOOK:
            raise ValueError(f"Unknown field {code}")
        for number in numbers:
            record = reference[f"V{int(number):03}"]
            if field in record["positive"] + record["uncertain"]:
                raise ValueError(f"Duplicate {code} for {number}")
            record["uncertain" if code.startswith("?") else "positive"].append(field)
    return reference


def main() -> None:
    """Run two shuffled passes and save scores against the frozen reference."""
    rows = json.loads((OUT / "sample.json").read_text())
    reference = load_reference(rows)
    if len(reference) != len(rows) or len(rows) != 192:
        raise ValueError("Expected 192 different comments")
    jobs = []
    for repeat in (1, 2):
        ordered = random.Random(5310 + repeat).sample(rows, len(rows))
        for start in range(0, len(rows), 32):
            path = OUT / f"new_32_{repeat}_{start:02}.json"
            batch = [{key: row[key] for key in ("id", "comment", "thread_root")}
                     for row in ordered[start:start + 32]]
            jobs.append(("new", path, batch))
    with ThreadPoolExecutor(max_workers=5) as executor:
        list(executor.map(process, jobs))

    report = summarize(
        "new",
        32,
        reference,
        directory=OUT,
    )
    (OUT / "scores.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
