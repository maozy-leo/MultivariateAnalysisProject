"""Check case similarity directly from observed video-level topic rates."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from model_io import GROUPS, TOPICS, Array, write_table

K = len(TOPICS)
Indices = NDArray[np.int32]


@dataclass
class Videos:
    """Observed topic percentages, with one row per video and no model adjustments."""

    codes: list[str]
    groups: Indices  # [cases]
    cases: Indices  # [videos]
    counts: Indices  # [videos], number of posts
    rates: Array  # [videos, topics], percentage points

    @classmethod
    def read(cls, folder: Path) -> Videos:
        """Calculate rates by video, omitting unknowns one topic at a time.

        Args:
            folder: External directory with the model input and case order.

        Returns:
            Aligned video arrays and metadata for the twelve cases.
        """
        codes = (folder / "case_order.txt").read_text(encoding="utf-8").splitlines()
        data: Indices = np.loadtxt(folder / "input.txt", dtype=np.int32, ndmin=2)
        if len(codes) != 12 or data.shape[1] != 3 + K:
            raise ValueError(
                f"Expected 12 cases with 3 IDs and {K} labels, got {data.shape}."
            )

        groups = np.full(len(codes), -1, dtype=np.int32)
        cases, counts, rates = [], [], []
        for video in np.unique(data[:, 2]):
            rows = data[data[:, 2] == video]
            group, case = rows[0, :2]
            if np.any(rows[:, :2] != rows[0, :2]) or groups[case] not in (-1, group):
                raise ValueError(f"Video {video} violates case nesting.")
            groups[case] = group
            labels = rows[:, 3:]
            valid = (labels >= 0).sum(axis=0)
            if np.any(valid == 0):
                raise ValueError(f"Video {video} has an unobserved topic.")
            cases.append(case)
            counts.append(len(rows))
            rates.append(100 * (labels == 1).sum(axis=0) / valid)

        if np.any(groups < 0) or not np.all(np.bincount(groups) == 4):
            raise ValueError("Expected four cases per group.")
        return cls(
            codes=codes,
            groups=groups,
            cases=np.asarray(cases, dtype=np.int32),
            counts=np.asarray(counts, dtype=np.int32),
            rates=np.stack(rates),
        )

    def profiles(self) -> list[dict]:
        """Average video percentages within each case, giving videos equal weight.

        Returns:
            One row per case with sample sizes and eight percentages.
        """
        rows = []
        for i in np.argsort(self.groups, kind="stable"):
            mask = self.cases == i
            rates = self.rates[mask].mean(axis=0)
            rows.append({
                "case": self.codes[i],
                "group": GROUPS[self.groups[i]],
                "videos": int(mask.sum()),
                "posts": self.counts[mask].sum(),
                "min_video_posts": self.counts[mask].min(),
                **dict(zip(TOPICS, np.round(rates, 6), strict=True)),
            })
        return rows

    def compare(self, relative: bool) -> dict:
        """Measure distances within cases, between cases and across groups.

        Args:
            relative: Subtract each video's average over the eight topics first.

        Returns:
            Root mean square differences in percentage points and the exact
            within-group permutation reference for the within-case distance.
        """
        rates = self.rates
        if relative:
            rates = rates - rates.mean(axis=1, keepdims=True)
        # [videos, videos], mean squared difference over eight topic rates.
        distances = np.square(rates[:, None] - rates[None, :]).mean(axis=-1)
        blocks = [np.flatnonzero(self.cases == i) for i in range(len(self.codes))]
        within, same, different = [], [], []
        for ids in blocks:
            local = distances[np.ix_(ids, ids)]
            within.append(local[np.triu_indices(len(ids), 1)].mean())
        for i, j in combinations(range(len(blocks)), 2):
            cell = distances[np.ix_(blocks[i], blocks[j])]
            target = same if self.groups[i] == self.groups[j] else different
            target.append(cell.mean())

        # Repartition videos only within each group, preserving all case sizes.
        scores = []
        for group in range(len(GROUPS)):
            ids = np.flatnonzero(self.groups[self.cases] == group)
            sizes = tuple(
                sorted(np.unique(self.cases[ids], return_counts=True)[1], reverse=True)
            )
            scores.append(group_scores(distances[np.ix_(ids, ids)], sizes))
        hits, total = count_lower_tail(scores, sum(within))
        return {
            "target": "profile" if relative else "levels",
            "same_case_pp": round(np.sqrt(np.mean(within)), 6),
            "same_group_other_case_pp": round(np.sqrt(np.mean(same)), 6),
            "other_group_pp": round(np.sqrt(np.mean(different)), 6),
            "partitions": total,
            "at_most_observed": hits,
            "permutation_p": hits / total,
        }


def pairings(ids: tuple[int, ...]) -> Iterator[tuple[tuple[int, int], ...]]:
    """Generate unordered pairings without permuting the order of pairs.

    Args:
        ids: Even-length tuple of remaining video indices.

    Yields:
        Each partition into pairs once.
    """
    if not ids:
        yield ()
        return
    for j in range(1, len(ids)):
        for rest in pairings(ids[1:j] + ids[j + 1:]):
            yield ((ids[0], ids[j]), *rest)


def group_scores(distances: Array, sizes: tuple[int, ...]) -> Array:
    """Enumerate sums of within-case mean squared distances for one group.

    Args:
        distances: Float matrix [videos, videos] of squared topic distances.
        sizes: Sorted case sizes, either (6, 2, 2, 2) or (2, 2, 2, 2).

    Returns:
        Float vector [partitions] with 13,860 or 105 entries.
    """
    if sizes not in ((6, 2, 2, 2), (2, 2, 2, 2)):
        raise ValueError(f"Unsupported case video counts for exact enumeration: {sizes}.")
    # If all cases have two videos, use the pairing generator alone.
    large = sizes[0] if sizes[0] > 2 else 0
    ids = tuple(range(len(distances)))
    scores = []
    for block in combinations(ids, large):
        value = 0.0
        if block:
            value = np.mean([distances[i, j] for i, j in combinations(block, 2)])
        remaining = tuple(i for i in ids if i not in block)
        for pairs in pairings(remaining):
            scores.append(value + sum(distances[i, j] for i, j in pairs))
    return np.asarray(scores, dtype=float)


def count_lower_tail(scores: list[Array], observed: float) -> tuple[int, int]:
    """Count partitions at least as internally similar as the observed cases.

    Args:
        scores: Three float arrays [partitions within one group].
        observed: Sum of the twelve observed within-case mean squared distances.

    Returns:
        Exact lower-tail and total counts, including ties.
    """
    small, middle, large = sorted(scores, key=len)
    paired = np.sort(np.add.outer(small, middle).ravel())
    # Binary search avoids materializing over 150 million three-group sums.
    tolerance = 1e-12 * max(1.0, abs(observed))
    counts = np.searchsorted(paired, observed + tolerance - large, side="right")
    return int(counts.sum()), int(len(large) * len(paired))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    videos = Videos.read(Path.cwd())
    write_table(output / "case_profiles.csv", videos.profiles())
    write_table(
        output / "video_distances.csv",
        [videos.compare(False), videos.compare(True)],
    )
