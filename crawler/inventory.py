"""Read video metadata without mixing new crawler output with frozen data."""

import csv
import sqlite3
from contextlib import closing
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
WORK = PROJECT / "work/crawler"
Row = dict[str, str]


def video_rows(dataset: str) -> list[Row]:
    """Retrieve crawler inputs from the appropriate frozen SQLite file.

    Args:
        dataset: Either transit, floyd, or expansion (the eight-case subset).

    Returns:
        One text-valued record per video, compatible with the TSV reader.
    """
    if dataset not in {"transit", "floyd", "expansion"}:
        raise ValueError(f"Unknown dataset {dataset!r}.")
    source = "transit" if dataset == "expansion" else dataset
    path = PROJECT / "data" / source / "comments.sqlite"
    query = """
        SELECT v.*, c.victim
        FROM videos v JOIN cases c USING(case_code)
        WHERE ? <> 'expansion' OR c.wave = 'expansion'
        ORDER BY v.rowid
    """
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [
            {k: str(row[k]) if row[k] is not None else "" for k in row.keys()}
            for row in db.execute(query, (dataset,))
        ]


def read_table(name: str) -> list[Row]:
    """Read a local inventory.

    Args:
        name: CSV filename relative to the crawler work directory.

    Returns:
        List of records with text values, in input order.
    """
    with (WORK / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def export(name: str, rows: list[Row]) -> None:
    """Write one UTF-8 table with the first record's field order.

    Args:
        name: Output filename.
        rows: Nonempty list with identical fields across records.

    Returns:
        None. Replaces the associated derived table.
    """
    with (WORK / name).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def strongest_scans() -> dict[str, Row]:
    """Find the most informative single observation of each video.

    Returns:
        Rows keyed by video ID. Never sum repeated scans, since they overlap.
        Prefer a completed scan, then larger observed minima, then recency.
    """
    def priority(row: Row) -> tuple[bool, int, str]:
        return row["status"] == "end", int(row["top"]), row["observed_utc"]

    selected: dict[str, Row] = {}
    if not (WORK / "counts.csv").exists():
        return selected
    for row in read_table("counts.csv"):
        if not row["top"] or not row["published"] or not row["title"]:
            continue
        key = row["id"]
        if key not in selected or priority(row) > priority(selected[key]):
            selected[key] = row
    return selected
