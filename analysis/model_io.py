"""Prepare the pooled comment sample and write aggregate CSV tables."""

from __future__ import annotations

import csv
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

TOPICS = (
    "care",
    "victim_scrutiny",
    "justice",
    "identity",
    "attention",
    "mobilization",
    "politics",
    "safety",
)
GROUPS = ("亚裔", "黑人", "白人")
Array = NDArray[np.float64]
Sample = NDArray[np.int32]  # [comments, group + case + video + 8 topics]
CommentKey = tuple[str, str]
Membership = tuple[str, str, str | None]


def load_rows(project: Path) -> dict[CommentKey, Membership]:
    """Select nonempty transit posts on investigation videos, including replies.

    Args:
        project: Project root with the video inventory and source database.

    Returns:
        Mapping from (video ID, comment ID) to (group, case, parent ID or None).
    """
    inventory = (project / "视频清单.md").read_text(encoding="utf-8")
    video_ids = set(re.findall(r"watch\?v=([\w-]+)\) \| 案情调查", inventory))
    database = (project / "data/transit/comments.sqlite").resolve()
    query = """
        SELECT p.video_id, p.comment_id, background, p.case_code, p.content,
               p.parent_comment_id, root.comment_id
        FROM posts p JOIN cases USING(case_code)
        LEFT JOIN comments root ON root.video_id=p.video_id
            AND root.comment_id=p.parent_comment_id AND root.parent_comment_id IS NULL
    """
    rows: dict[CommentKey, Membership] = {}
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
        for video, comment, group, case, content, parent, root in db.execute(query):
            if video not in video_ids or not content.strip():
                continue
            if parent != root:
                raise ValueError(f"Invalid root for a reply on video {video}.")
            rows[video, comment] = (group, case, parent)
    return rows


def match_topics(project: Path) -> tuple[Sample, list[str]]:
    """Join the eight topic labels by video and comment, keeping partial rows.

    Args:
        project: Project root containing the source database and label archive.

    Returns:
        Int32 observations [posts, 3 IDs + 8 topics] and ordered case codes.
        Missing components remain -1. Thread and reply status only order the rows.
    """
    rows = load_rows(project)
    cases = sorted({case for _, case, _ in rows.values()})
    videos = sorted({video for video, _ in rows})
    if len(cases) != 12 or len(videos) != 28:
        raise ValueError(
            f"Expected 12 cases and 28 videos, got {len(cases)} and {len(videos)}."
        )

    threads: dict[CommentKey, int] = {}
    sample: list[tuple[int, ...]] = []
    with np.load(project / "data/transit/round1.npz", allow_pickle=False) as labels:
        names = labels["label_names"].tolist()
        columns = [names.index(name) for name in TOPICS]
        themes: NDArray[np.int8] = labels["themes"][:, columns]  # [all transit posts, 8]
        keys = zip(labels["video_id"], labels["comment_id"], strict=True)
        for key, values in zip(keys, themes, strict=True):
            if key not in rows:
                continue
            group, case, parent = rows.pop(key)
            ids = (GROUPS.index(group), cases.index(case), videos.index(key[0]))
            thread = threads.setdefault((key[0], parent or key[1]), len(threads))
            sample.append((*ids, thread, int(parent is not None), *values.tolist()))

    if rows or not sample:
        raise ValueError(f"Matched {len(sample)} comments with {len(rows)} unmatched.")
    # Keep the original fit's row order for seeded bootstrap replicates.
    # Int32 [posts, 3 IDs + thread ID + reply indicator + 8 topics].
    ordered: NDArray[np.int32] = np.asarray(sorted(sample), dtype=np.int32)
    topics = ordered[:, 5:]
    if not np.isin(topics, [-1, 0, 1]).all():
        raise ValueError("Expected only -1, 0 and 1 in the eight theme columns.")
    replies = int(ordered[:, 4].sum())
    print(
        f"{len(cases)} cases, {len(videos)} videos, "
        f"{len(ordered)} posts ({replies} replies)"
    )
    print(f"Unknown components: {np.count_nonzero(topics == -1)}")
    return np.delete(ordered, [3, 4], axis=1), cases


def prepare_input(project: Path) -> tuple[Sample, list[str]]:
    """Write the two numeric model inputs in the external working directory.

    Args:
        project: Project root containing the video inventory and data.

    Returns:
        Int32 matrix [posts, 3 IDs + 8 topics] and case codes in index order.
    """
    if Path.cwd().is_relative_to(project.resolve()):
        raise ValueError("Run from an external working directory via run.sh.")
    observations, codes = match_topics(project)
    np.savetxt("input.txt", observations, fmt="%d")
    Path("case_order.txt").write_text("\n".join(codes), encoding="utf-8")
    return observations, codes


def omit_case(data: Sample, case_id: int) -> Sample:
    """Omit an entire case and renumber both nested grouping variables.

    Args:
        data: Int32 matrix [posts, 11] starting with group, case and video.
        case_id: Index of the case to remove.

    Returns:
        Int32 matrix [retained posts, 11] with unchanged groups.
    """
    retained = data[data[:, 1] != case_id].copy()
    if len(retained) == len(data) or len(np.unique(retained[:, 0])) != len(GROUPS):
        raise ValueError(f"Case {case_id} cannot be removed while keeping all groups.")
    for index in (1, 2):
        retained[:, index] = np.unique(retained[:, index], return_inverse=True)[1]
    return retained


def write_table(path: Path, rows: list[dict]) -> None:
    """Write a CSV table with a UTF-8 signature for spreadsheet readers.

    Args:
        path: Destination CSV file.
        rows: Nonempty list of dictionaries sharing the same keys.

    Returns:
        None. Field order follows the first row.
    """
    if not rows:
        raise ValueError(f"Expected at least one data row for {path.name}.")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
