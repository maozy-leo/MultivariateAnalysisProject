"""Label the frozen exploratory sample with the validated DeepSeek configuration."""

import json
import random
from concurrent.futures import ThreadPoolExecutor

from tune import PILOT, process

OUT = PILOT / "explore"


def main() -> None:
    """Submit two independently shuffled passes and retain the batch checkpoints."""
    rows = json.loads((OUT / "sample.json").read_text())
    if len({row["comment_id"] for row in rows}) != 256 or len(rows) != 256:
        raise ValueError("Expected 256 distinct sampled comments")

    jobs = []
    for repeat in (1, 2):
        ordered = random.Random(9200 + repeat).sample(rows, len(rows))
        for start in range(0, len(rows), 32):
            batch = [
                {key: row[key] for key in ("id", "comment", "thread_root")}
                for row in ordered[start:start + 32]
            ]
            jobs.append(("new", OUT / f"round{repeat}_{start:03}.json", batch))
    with ThreadPoolExecutor(max_workers=5) as executor:
        list(executor.map(process, jobs))


if __name__ == "__main__":
    main()
