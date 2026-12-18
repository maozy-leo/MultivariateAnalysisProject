"""Summarize repeated classifications and paired qualitative reference checks."""

import json
from collections import Counter

from broad_test import BOOK, OLD, OUT, Record
from compare import canonical


def read_pass(scheme: str, repeat: int) -> Record:
    """Load all batches for one pass and check coverage.

    Args:
        scheme: broad or old.
        repeat: Pass number, 1 or 2.

    Returns:
        Mapping from short comment ID to labels.
    """
    result = {}
    for path in sorted(OUT.glob(f"{scheme}_{repeat}_*.json")):
        labels = json.loads(path.read_text())["labels"]
        if result.keys() & labels.keys():
            raise ValueError(f"Duplicate IDs in {path.name}")
        result.update(labels)
    expected = 128 if scheme == "broad" else 32
    if len(result) != expected:
        raise ValueError(f"Expected {expected} records, got {len(result)}")
    return result


def state(record: Record, field: str) -> str:
    """Encode presence, uncertainty or absence for one broad theme."""
    if field in record["positive"]:
        return "1"
    return "?" if field in record["uncertain"] else "0"


def main() -> None:
    """Save per-theme confusion counts, disagreement IDs and paired comparisons."""
    first, second = (read_pass("broad", index) for index in (1, 2))
    old_first, old_second = (read_pass("old", index) for index in (1, 2))
    reference = {}
    for line in (OUT / "reference.txt").read_text().splitlines():
        key, *codes = line.split()
        reference[key] = {"positive": [code for code in codes if not code.startswith("?")],
                          "uncertain": [code[1:] for code in codes if code.startswith("?")]}
    if reference.keys() != old_first.keys():
        raise ValueError("Reference subset mismatch")

    themes, differences, reference_diffs = {}, {}, {}
    for field in BOOK:
        pairs = {key: state(first[key], field) + state(second[key], field) for key in first}
        counts = Counter(pairs.values())
        differences[field] = [key for key, pair in pairs.items() if pair[0] != pair[1]]
        reference_diffs[field] = {
            key: [state(source[key], field) for source in (reference, first, second)]
            for key in reference if any(state(reference[key], field) != state(source[key], field)
                                        for source in (first, second))
        }
        positives = sum(pair.count("1") * count for pair, count in counts.items())
        themes[field] = dict(counts=counts, positive_agreement=2 * counts["11"] / positives if positives else None)

    broad_changed = set().union(*differences.values())
    old_changes = {key: [field for field in OLD if canonical(old_first[key][field]) !=
                         canonical(old_second[key][field])] for key in old_first}
    summary = dict(themes=themes, disagreements=differences, reference_differences=reference_diffs,
                   broad_all_equal=128 - len(broad_changed), paired_broad_equal=len(reference.keys() - broad_changed),
                   paired_old_equal=sum(not fields for fields in old_changes.values()), old_changes=old_changes)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
