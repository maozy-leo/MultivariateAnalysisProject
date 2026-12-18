"""Score fixed references, API usage and latency for the prompt/batch benchmark."""

import json
from collections import Counter
from statistics import mean
from pathlib import Path

from broad_summary import state
from tune import BOOK, DEST, Record


def score(confusion: Counter) -> Record:
    """Calculate three-state accuracy and positive precision, recall and F1.

    Args:
        confusion: Counts keyed by reference and prediction states in that order.

    Returns:
        Rates and counts pooled over supplied observations.
    """
    matches = sum(confusion[x + x] for x in "01?")
    tp = confusion["11"]
    predicted = sum(confusion[x + "1"] for x in "01?")
    actual = sum(confusion["1" + x] for x in "01?")
    return dict(accuracy=matches / confusion.total(), precision=tp / max(1, predicted),
                recall=tp / max(1, actual), f1=2 * tp / max(1, predicted + actual),
                actual=actual, confusion=dict(confusion))


def summarize(
    version: str,
    size: int,
    reference: Record,
    directory: Path = DEST,
) -> Record:
    """Aggregate both repeats, checking each ID appears once per repeat.

    Args:
        version: Prompt variant.
        size: Number of comments per request.
        reference: Six-theme reference labels by comment ID.
        directory: Location of completed batch files.

    Returns:
        Accuracy, positive F1, usage, latency and qualitative discrepancies.
    """
    by_theme = {field: Counter() for field in BOOK}
    usage = Counter()
    times = []
    complete = []
    repetitions = []
    discrepancies = {}
    for repeat in (1, 2):
        labels = {}
        for offset in range(0, len(reference), size):
            path = directory / f"{version}_{size}_{repeat}_{offset:02}.json"
            result = json.loads(path.read_text())
            labels.update(result["labels"])
            times.append(result["seconds"])
            usage.update({key: value for key, value in result["usage"].items() if isinstance(value, int)})
        if labels.keys() != reference.keys():
            raise ValueError("Wrong coverage")
        repetitions.append(labels)
        for key, record in labels.items():
            errors = []
            for field in BOOK:
                pair = state(reference[key], field) + state(record, field)
                by_theme[field][pair] += 1
                if pair[0] != pair[1]:
                    errors.append(field + "=" + pair)
            complete.append(not errors)
            if errors:
                discrepancies[f"{repeat}-{key}"] = errors

    estimates = {key: score(counts) for key, counts in by_theme.items()}
    cost = (usage["prompt_cache_hit_tokens"] * 0.003 + usage["prompt_cache_miss_tokens"] * 0.15
            + usage["completion_tokens"] * 0.6) / 1e6
    n = len(complete)
    stable = sum(all(state(repetitions[0][key], field) == state(repetitions[1][key], field)
                     for field in BOOK) for key in reference)
    return dict(pooled=score(sum(by_theme.values(), Counter())), per_theme=estimates,
                macro_f1=mean(entry["f1"] for entry in estimates.values()), exact=mean(complete),
                repeat_exact=stable / len(reference), tokens_per_item=usage["total_tokens"] / n,
                seconds_per_item=sum(times) / n, seconds_per_request=mean(times),
                usd_offpeak_per_1k=1000 * cost / n, usage=dict(usage), discrepancies=discrepancies)


def main() -> None:
    """Write a JSON report for all five configurations."""
    reference = {}
    for line in (DEST / "reference.txt").read_text().splitlines():
        key, *codes = line.split()
        reference[key] = dict(positive=[code for code in codes if not code.startswith("?")],
                              uncertain=[code[1:] for code in codes if code.startswith("?")])
    report = {f"{version}-{size}": summarize(version, size, reference)
              for version, size in (("old", 8), ("new", 4), ("new", 8), ("new", 16), ("new", 32),
                                    ("fast", 8), ("fast", 16), ("fast", 32))}
    (DEST / "scores.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
