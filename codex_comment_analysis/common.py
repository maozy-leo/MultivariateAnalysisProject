"""Shared format and path helpers. No filesystem mutations at import time."""

import hashlib, json, os, tempfile
from pathlib import Path

F = [
    "care",
    "victim_scrutiny",
    "justice",
    "identity",
    "attention",
    "mobilization",
    "politics",
    "safety",
    "anger",
]
CASES = ["JL", "MG", "NW", "IZ"]
SPEC = Path(__file__).resolve().parent / "specs/v3.1"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def jl(p):
    return [
        json.loads(s) for s in Path(p).read_text(encoding="utf-8-sig").splitlines() if s.strip()
    ]


def atomic(p, b):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".write-", dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(b)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(p, x):
    atomic(p, (json.dumps(x, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def write_jsonl(p, rs):
    atomic(
        p, "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in rs).encode()
    )


def new_directory(p):
    p = Path(p).resolve()
    p.mkdir(parents=True, exist_ok=False)
    return p


def fingerprint_tree(p):
    p = Path(p)
    return {
        str(f.relative_to(p)): sha(f)
        for f in p.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    }
