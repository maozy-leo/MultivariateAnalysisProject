"""Package and audit the one-pass labels using the five-case storage contract."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import random
import tarfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Iterator

import numpy as np
from numpy.typing import NDArray

import code_batches as cb

from label import BOOK, PROMPT, validate

RESULTS = cb.RESULTS
FULL = RESULTS / "full"
BASELINE = cb.SOURCE.with_name("round1.npz")
MATRIX = "round1.npz"
ARCHIVE = "batches.tar.gz"
Record = dict[str, Any]
Label = dict[str, list[str]]
Decisions = dict[str, Label]


def sha256_file(path: Path) -> str:
    """Compute the SHA-256 digest of an input or output file.

    Args:
        path: Local data file.

    Returns:
        Hexadecimal digest.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_object(pairs: list[tuple[str, Any]]) -> Record:
    """Reject duplicated JSON keys rather than keeping only the last value.

    Args:
        pairs: Key-value pairs passed by the JSON decoder.

    Returns:
        A dictionary with unique object keys.
    """
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON key in a batch.")
    return fields


@dataclass
class Snapshot:
    """Hold stable SQLite ordering separately from the shuffled presentation order."""

    rows: list[Record]
    shuffled: list[Record]

    @classmethod
    def load(cls) -> Snapshot:
        """Cross-check comment IDs and video assignments against the frozen NPZ.

        Returns:
            Source rows and their fixed, single-pass permutation.
        """
        rows = cb.source_rows()
        with np.load(BASELINE, allow_pickle=False) as source:
            keep = np.isin(source["video_id"], list({row["video_id"] for row in rows}))
            for field in ("comment_id", "video_id"):
                if not np.array_equal(source[field][keep], [r[field] for r in rows]):
                    raise ValueError(f"Snapshot mismatch in {field} for {cb.DATASET}.")
        return cls(rows, random.Random(cb.SEED).sample(rows, len(rows)))

    def batches(self) -> Iterator[tuple[int, list[Record]]]:
        """Generate expected frozen batches without presentation metadata.

        Returns:
            Pairs of zero-based batch number and exact semantic inputs.
        """
        for start in range(0, len(self.rows), cb.SIZE):
            batch = [
                {key: row[key] for key in ("id", "comment", "thread_root")}
                for row in self.shuffled[start:start + cb.SIZE]
            ]
            yield start // cb.SIZE, batch

    def from_work(self, allow_partial: bool) -> Decisions:
        """Check every submitted mapping against its corresponding input batch.

        Args:
            allow_partial: Skip batches not yet submitted when monitoring.

        Returns:
            Decision map indexed by source short ID.
        """
        cb.prepare()
        expected = set()
        decisions: Decisions = {}
        for number, inputs in self.batches():
            path = cb.output(number)
            expected.add(path.name)
            if cb.batch(number) != inputs:
                raise ValueError(f"Unexpected context in batch {number}.")
            if not path.exists() and allow_partial:
                continue
            decoded = validated_labels(path.read_bytes(), inputs)
            if decisions.keys() & decoded.keys():
                raise ValueError(f"Repeated ID in batch {number}.")
            decisions.update(decoded)
        actual = {p.name for p in cb.BATCHES.glob("*.json")}
        if actual - expected:
            raise ValueError("Unexpected batch files in output directory.")
        return decisions

    def from_archive(self, path: Path) -> Decisions:
        """Validate compressed batches independently from the working directory.

        Args:
            path: Complete tar.gz of raw label batches.

        Returns:
            All labels in the original short-ID space.
        """
        decisions: Decisions = {}
        with tarfile.open(path, "r:gz") as archive:
            files = [m.name for m in archive if m.isfile()]
            expected = {f"batches/r1_{n * cb.SIZE}.json" for n, _ in self.batches()}
            if set(files) != expected or len(files) != len(expected):
                raise ValueError(f"Expected {len(expected)} distinct batch files.")
            for number, inputs in self.batches():
                member = archive.extractfile(f"batches/r1_{number * cb.SIZE}.json")
                if member is None:
                    raise ValueError(f"Missing archive member for batch {number}.")
                with member:
                    decisions.update(validated_labels(member.read(), inputs))
        if len(decisions) != len(self.rows):
            raise ValueError("Missing or repeated decisions in archive.")
        return decisions

    def make_arrays(self, decisions: Decisions) -> dict[str, np.ndarray]:
        """Restore the row order and the four arrays of the prior NPZ.

        Args:
            decisions: One tri-state label map per short ID.

        Returns:
            String vectors comment_id and video_id [posts], label_names [9],
            and int8 themes [posts, 9] in the project's dictionary order.
        """
        codes: NDArray[np.int8] = np.empty((len(self.rows), len(BOOK)), dtype=np.int8)
        for i, row in enumerate(self.rows):
            label = decisions[row["id"]]
            for j, name in enumerate(BOOK):
                if name in label["uncertain"]:
                    codes[i, j] = -1
                else:
                    codes[i, j] = int(name in label["positive"])
        return {
            "comment_id": np.array([r["comment_id"] for r in self.rows]),
            "video_id": np.array([r["video_id"] for r in self.rows]),
            "label_names": np.array(list(BOOK)),
            "themes": codes,
        }


def validated_labels(raw: bytes, inputs: list[Record]) -> Decisions:
    """Apply the project validator plus legacy full-run structure checks.

    Args:
        raw: One JSON batch read from disk or the compressed archive.
        inputs: The matching shuffled input records, in their exact order.

    Returns:
        ID-to-label dictionary for this one batch.
    """
    result = json.loads(raw, object_pairs_hook=unique_object)
    if set(result) != {"labels", "usage", "seconds"}:
        raise ValueError("Unexpected legacy batch keys.")
    labels = result["labels"]
    ids = [r["id"] for r in inputs]
    if list(labels) != ids or any(set(y) != {"positive", "uncertain"} for y in labels.values()):
        raise ValueError(f"Malformed batch or incorrect ID order near {ids[0]}.")
    validate(labels, ids)
    return labels


def write_archive(path: Path, snapshot: Snapshot) -> None:
    """Archive the original per-batch decisions with unpadded offsets.

    Args:
        path: Temporary output file.
        snapshot: Expected batch order and inventory.

    Returns:
        None. The archive includes no comment text or unpublished metadata.
    """
    with path.open("wb") as stream:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            fileobj=stream,
            mtime=0,
        ) as zipped:
            with tarfile.open(mode="w", fileobj=zipped) as archive:
                directory = tarfile.TarInfo("batches")
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o755
                archive.addfile(directory)
                for number, _ in snapshot.batches():
                    batch = cb.output(number)
                    info = tarfile.TarInfo(f"batches/{batch.name}")
                    info.size = batch.stat().st_size
                    with batch.open("rb") as source:
                        archive.addfile(info, source)


def check_delivery(folder: Path, snapshot: Snapshot) -> None:
    """Compare the archived raw judgments to the stored arrays element by element.

    Args:
        folder: Path containing the two output files.
        snapshot: Expected identified rows and semantic input order.

    Returns:
        None. Validates data types, order, and all topic values.
    """
    decisions = snapshot.from_archive(folder / ARCHIVE)
    with (
        np.load(BASELINE, allow_pickle=False) as old,
        np.load(folder / MATRIX, allow_pickle=False) as new,
    ):
        if old.files != new.files or not np.array_equal(old["label_names"], new["label_names"]):
            raise ValueError("Keys or labels differ from the original NPZ.")
        for name in old.files:
            if old[name].dtype != new[name].dtype:
                raise ValueError(f"Changed dtype for {name}.")
        if not np.array_equal(new["comment_id"], [r["comment_id"] for r in snapshot.rows]):
            raise ValueError("Comment ID ordering mismatch.")
        if not np.array_equal(new["video_id"], [r["video_id"] for r in snapshot.rows]):
            raise ValueError("Video ID ordering mismatch.")
        matrix: NDArray[np.int8] = new["themes"]  # [posts, 9 themes]
        if matrix.shape != (len(snapshot.rows), 9) or not np.isin(matrix, [-1, 0, 1]).all():
            raise ValueError(f"Invalid label matrix {matrix.shape}.")
        for row, vector in zip(snapshot.rows, matrix):
            raw = decisions[row["id"]]
            for value, field in ((1, "positive"), (-1, "uncertain")):
                found = {key for key, state in zip(BOOK, vector) if state == value}
                if found != set(raw[field]):
                    raise ValueError(f"Mismatch at {row['id']} for {field}.")
    print(f"Checked {len(decisions)} mapped posts and {matrix.size} tri-state values.")


def write_summary(snapshot: Snapshot, matrix: NDArray[np.int8]) -> None:
    """Summarize coverage without changing any decisions.

    Args:
        snapshot: Source rows in stable order.
        matrix: int8 [posts, 9 themes], coded -1, 0, 1.

    Returns:
        None. Writes counts only, partitioned by post type and theme.
    """
    replies = np.array([r["parent_comment_id"] is not None for r in snapshot.rows])
    groups = {"all": matrix, "top_level": matrix[~replies], "reply": matrix[replies]}
    with (RESULTS / "label_counts.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["scope", "label", "n", "positive", "absent", "uncertain"])
        for key, values in groups.items():
            for name, column in zip(BOOK, values.T):
                counts = [int(np.count_nonzero(column == state)) for state in (1, 0, -1)]
                writer.writerow([key, name, len(column), *counts])
        print({k: len(v) for k, v in groups.items()})
    print(
        "Unknown fields",
        int((matrix == -1).sum()),
        "rows",
        int((matrix == -1).any(axis=1).sum()),
    )


def repeated_inputs(snapshot: Snapshot, matrix: NDArray[np.int8]) -> dict[str, int]:
    """Count repeated inputs and list disagreements separately for review.

    Args:
        snapshot: Real posts, with no duplication added for testing.
        matrix: int8 [posts, 9 themes] in source order.

    Returns:
        Counts of repeated input groups, posts in them and differing groups.
        Writes ID-only review references and states, leaving the labels intact.
    """
    groups: dict[tuple[str, str | None], list[int]] = defaultdict(list)
    for i, row in enumerate(snapshot.rows):
        groups[(row["comment"], row["thread_root"])].append(i)
    repeats = [indices for indices in groups.values() if len(indices) > 1]
    conflicts = 0
    review_rows = 0
    path = RESULTS / "review.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["group", "short_id", "comment_id", "video_id", "differing_labels", *BOOK])
        for indices in repeats:
            # Compare all records with the first in the same exact text/context group.
            differing = (matrix[indices] != matrix[indices[0]]).any(axis=0)  # bool [9]
            if not differing.any():
                continue
            conflicts += 1
            fields = " ".join(name for name, flag in zip(BOOK, differing) if flag)
            for i in indices:
                row = snapshot.rows[i]
                writer.writerow([
                    conflicts, row["id"], row["comment_id"], row["video_id"], fields, *matrix[i]
                ])
                review_rows += 1
    return {
        "groups": len(repeats),
        "posts": sum(map(len, repeats)),
        "differing_groups": conflicts,
        "differing_posts": review_rows,
    }


def fingerprints() -> Record:
    """Fingerprint the source comments, rules and delivered data files.

    Returns:
        Dictionary of SHA-256 digests used for independent integrity checks.
    """
    return {
        "source_sqlite_sha256": sha256_file(cb.SOURCE),
        "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
        "codebook_sha256": sha256_file(cb.ANNOTATION / "codebook.json"),
        "outputs": {name: sha256_file(FULL / name) for name in (MATRIX, ARCHIVE)},
    }


def publish(snapshot: Snapshot) -> None:
    """Publish only a complete, validated one-round label set.

    Args:
        snapshot: The source snapshot to annotate.

    Returns:
        None. Writes the old-format pair and a separate provenance manifest.
    """
    decisions = snapshot.from_work(allow_partial=False)
    arrays = snapshot.make_arrays(decisions)
    FULL.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cb.WORK) as work:
        staging = Path(work)
        np.savez_compressed(staging / MATRIX, **arrays)
        write_archive(staging / ARCHIVE, snapshot)
        check_delivery(staging, snapshot)
        for name in (MATRIX, ARCHIVE):
            (staging / name).replace(FULL / name)
    write_summary(snapshot, arrays["themes"])
    meta = {
        "dataset": cb.DATASET,
        "rounds": 1,
        "seed": cb.SEED,
        "batch_size": cb.SIZE,
        "batches": len(list(snapshot.batches())),
        "posts": len(snapshot.rows),
        "naturally_repeated_inputs": repeated_inputs(snapshot, arrays["themes"]),
        **fingerprints(),
    }
    (RESULTS / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    """Run progress checks, final package generation, or independent verification.

    Returns:
        None. Check mode uses the raw archive and does not need the work cache.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["progress", "publish", "check"])
    args = parser.parse_args()
    snapshot = Snapshot.load()
    if args.action == "progress":
        print(f"Validated decisions: {len(snapshot.from_work(allow_partial=True))}")
    elif args.action == "check":
        metadata = json.loads((RESULTS / "manifest.json").read_text(encoding="utf-8"))
        if any(metadata[k] != value for k, value in fingerprints().items()):
            raise ValueError("Source, codebook, prompt or output has changed.")
        check_delivery(FULL, snapshot)
    else:
        publish(snapshot)


if __name__ == "__main__":
    main()
