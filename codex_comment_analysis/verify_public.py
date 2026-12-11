"""Verify published aggregate fingerprints without needing private experiments."""

import argparse
from pathlib import Path
from .common import read, sha


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    root = args.result.resolve()
    manifest = read(root / "provenance.json")
    for name, expected in manifest["sha256"].items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file() or sha(path) != expected:
            raise ValueError("Published fingerprint mismatch: " + name)
    print("Published aggregate fingerprints valid:", len(manifest["sha256"]))


if __name__ == "__main__":
    main()
