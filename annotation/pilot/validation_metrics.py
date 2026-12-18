"""Quantify validation uncertainty and the yield from reviewing disagreements."""

import json

import numpy as np

from broad_summary import state
from validate_holdout import BOOK, OUT, load_reference


def main() -> None:
    """Bootstrap comments within strata, retaining both predictions per draw."""
    rows = json.loads((OUT / "sample.json").read_text())
    references = load_reference(rows)
    labels = [{}, {}]
    for repeat, records in enumerate(labels, 1):
        for path in OUT.glob(f"new_32_{repeat}_*.json"):
            records.update(json.loads(path.read_text())["labels"])

    # Axes: comment, repeat, theme. Both repeats travel with the sampled comment.
    predictions = np.array([[[state(records[row["id"]], field) for field in BOOK]
                              for records in labels] for row in rows])
    truth = np.array([[state(references[row["id"]], field) for field in BOOK] for row in rows])[:, None, :]
    correct = predictions == truth
    exact = correct.all(axis=2)
    stable = (predictions[:, 0] == predictions[:, 1]).all(axis=1)
    generator = np.random.default_rng(786)
    draws = []
    for _ in range(3000):
        indices = (generator.integers(0, 12, size=(16, 12)) + 12 * np.arange(16)[:, None]).ravel()
        predicted = predictions[indices] == "1"
        actual = truth[indices] == "1"
        numerator = 2 * (predicted & actual).sum(axis=(0, 1))
        denominator = predicted.sum(axis=(0, 1)) + 2 * actual.sum(axis=(0, 1))
        if np.all(denominator):
            draws.append((correct[indices].mean(), exact[indices].mean(), (numerator / denominator).mean()))

    bounds = np.quantile(draws, [0.025, 0.975], axis=0).T.tolist()
    report = dict(intervals=dict(zip(("accuracy", "exact", "macro_f1"), bounds)),
                  stable_count=int(stable.sum()), stable_wrong=int((stable & ~exact[:, 0]).sum()),
                  per_pass_exact=exact.sum(axis=0).tolist(),
                  by_layer={})
    for name, is_reply in (("top", False), ("reply", True)):
        selected = [bool(row["parent_comment_id"]) == is_reply for row in rows]
        report["by_layer"][name] = float(exact[selected].mean())
    (OUT / "uncertainty.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
