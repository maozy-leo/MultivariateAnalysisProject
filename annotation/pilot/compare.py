"""Compare batch passes to each other and to the frozen single-comment results."""

import json
from collections import Counter
from typing import Any

from label import PILOT, RULES


def canonical(value: Any) -> Any:
    """Return order-insensitive label sets, preserving null and target wording.

    Args:
        value: One substantive field from a label record.

    Returns:
        Comparable scalar, null or sorted unique serialized options.
    """
    if isinstance(value, list):
        return sorted({json.dumps(item, sort_keys=True, ensure_ascii=False) for item in value})
    return value


def selected(value: Any, code: str) -> bool | None:
    """Determine whether a category occurs, preserving unknown values.

    Args:
        value: One field value.
        code: Codebook category to check.

    Returns:
        Presence flag or None for a missing judgement.
    """
    if value is None:
        return None
    if isinstance(value, list):
        return any((item["type"] if isinstance(item, dict) else item) == code for item in value)
    return str(value) == code


def main() -> None:
    """Write field agreement, category counts and item-level differences to JSON."""
    book = json.loads((RULES / "codebook.json").read_text())
    rows = [json.loads(line) for line in (PILOT / "labels.jsonl").read_text().splitlines()]
    passes = [{f"C{i:02}": row["labels"] for i, row in enumerate(rows, 1)}]
    for number in (1, 2):
        current = {}
        for batch in (1, 2):
            path = PILOT / "batch_results" / f"round{number}_batch{batch}.json"
            current.update(json.loads(path.read_text())["labels"])
        if current.keys() != passes[0].keys():
            raise ValueError(f"Incomplete round {number}")
        passes.append(current)

    comparisons = {}
    for left, right in ((1, 2), (0, 1), (0, 2)):
        agreement = Counter(dict.fromkeys(book, 0))
        differences = {}
        categories = {}
        for key in passes[0]:
            first, second = passes[left][key], passes[right][key]
            differences[key] = []
            for field, codes in book.items():
                if canonical(first[field]) == canonical(second[field]):
                    agreement[field] += 1
                else:
                    differences[key].append(field)
                for code in codes:
                    name = f"{field}.{code}"
                    counts = categories.setdefault(name, dict.fromkeys(("11", "10", "01", "00", "missing"), 0))
                    a, b = selected(first[field], code), selected(second[field], code)
                    cell = "missing" if None in (a, b) else f"{int(a)}{int(b)}"
                    counts[cell] += 1
        comparisons[f"{left}-{right}"] = dict(agreement=agreement, differences=differences, categories=categories)

    path = PILOT / "batch_results" / "comparison.json"
    path.write_text(json.dumps(comparisons, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
