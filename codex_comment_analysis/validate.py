"""Independent read-only verification of two rounds, before any statistical analysis."""

import argparse, collections, json
from pathlib import Path
import pandas as pd
from jsonschema import Draft202012Validator
from .common import F, CASES, SPEC, read, jl, sha, write_json, fingerprint_tree


def validate(experiment, output):
    experiment = Path(experiment).resolve()
    output = Path(output).resolve()
    if (
        output == experiment
        or experiment.is_relative_to(output)
        or output.is_relative_to(experiment)
    ):
        raise ValueError("Use a separate analysis output directory")
    t = output / "tables"
    t.mkdir(parents=True, exist_ok=True)
    pack = experiment / "annotation_package"
    m = read(pack / "batch_manifest.json")
    samples = jl(pack / "anonymous_comments.jsonl")
    order = [r["id"] for r in samples]
    texts = {r["id"]: r["text"] for r in samples}
    schema = Draft202012Validator(read(pack / "annotation_schema.json"))
    if (
        len(samples) != len(texts)
        or len(samples) != m["sample_count"]
        or any(set(r) != {"id", "text"} for r in samples)
    ):
        raise ValueError("Invalid anonymous input")
    hashes = {n: sha(pack / n) for n in m["input_files_sha256"]}
    assert hashes == m["input_files_sha256"]
    hashes["batch_manifest.json"] = sha(pack / "batch_manifest.json")
    assert m["codebook_version"] == "3.1"
    release = read(SPEC / "release.json")
    for n in [
        "codebook.md",
        "annotation_prompt.md",
        "annotation_schema.json",
        "boundary_examples.md",
    ]:
        assert hashes[n] == release["sha256"][n], (
            "Different specification; do not pool as v3.1",
            n,
        )
    assert [i for b in m["batches"] for i in b["ids"]] == order
    for b in m["batches"]:
        payload = "".join(
            json.dumps({"id": i, "text": texts[i]}, ensure_ascii=False, separators=(",", ":"))
            + "\n"
            for i in b["ids"]
        ).encode()
        assert __import__("hashlib").sha256(payload).hexdigest() == b["input_sha256"]
    mapping = pd.read_csv(
        experiment / "private_mapping/sampled_comments.csv", keep_default_na=False
    ).set_index("id")
    assert mapping.index.is_unique and set(mapping.index) == set(order)
    assert set(mapping.case_code) == set(CASES)
    assert all(mapping.loc[i, "content"] == texts[i] for i in order)
    previous = t / "phase3c_input_audit.json"
    if previous.exists() and read(previous)["frozen_input_sha256"] != hashes:
        raise ValueError("Analysis output belongs to other inputs; choose a new output directory")
    protected = {}
    results = {}
    for directory in [
        "annotation_package",
        "private_mapping",
        "annotations/round1",
        "annotations/round2",
    ]:
        protected.update(
            {
                str(Path(directory) / n): h
                for n, h in fingerprint_tree(experiment / directory).items()
            }
        )

    def record(r):
        schema.validate(r)
        assert r["id"] in texts
        for snippets in r["evidence"].values():
            for q in snippets:
                assert q in texts[r["id"]], ("Evidence not verbatim", r["id"])

    for k in [1, 2]:
        folder = experiment / f"annotations/round{k}"
        meta = read(folder / "run_metadata.json")
        progress = read(folder / "progress.json")
        report = read(folder / "validation_report.json")
        rows = jl(folder / "labels.jsonl")
        assert meta["input_sha256"] == progress["input_sha256"] == report["input_sha256"] == hashes
        assert [r["id"] for r in rows] == order and len(rows) == len({r["id"] for r in rows})
        for r in rows:
            record(r)
        merged = []
        raw_count = 0
        rejected = []
        for b in m["batches"]:
            rr = jl(folder / "batches" / (b["batch_id"] + ".jsonl"))
            assert [r["id"] for r in rr] == b["ids"]
            merged += rr
            raws = list((folder / "raw").glob(b["batch_id"] + "_attempt*.jsonl"))
            raw_count += len(raws)
            raw_records = [r for p in raws for r in jl(p)]
            assert all(any(r == q for q in raw_records) for r in rr)
            for p in raws:
                try:
                    for r in jl(p):
                        record(r)
                except Exception:
                    rejected.append(p.name)
        assert merged == rows
        success = sum(r["technical_status"] == "success" for r in rows)
        failed = len(rows) - success
        assert (
            success
            == meta["actual_semantic_success_n"]
            == progress["actual_semantic_success_n"]
            == report["actual_semantic_success_n"]
        )
        assert (
            failed
            == meta["technical_failure_n"]
            == progress["technical_failure_n"]
            == report["technical_failure_n"]
        )
        assert meta.get("not_attempted_n", 0) == progress.get("not_attempted_n", 0) == 0
        # Partial/failure runs are retained for repair, but not silently analyzed as complete.
        if failed:
            raise ValueError(
                "Technical failures present; resolve or predefine an incomplete-data protocol before analysis"
            )
        assert meta["codebook_version"] == "3.1" and meta["complete"] and progress["complete"]
        results[f"round{k}"] = {
            "success_n": success,
            "technical_failure_n": failed,
            "semantic_null_cells": sum(v is None for r in rows for v in r["labels"].values()),
            "raw_attempts": raw_count,
            "rejected_raw_files": rejected,
            "model_identity": meta.get("model_identity", "unknown"),
            "exact_model_version": meta.get("exact_model_version", "unknown"),
            "temperature": meta.get("temperature", "unknown"),
            "independence": meta.get("session_independence", "unknown"),
            "exposure_note": meta.get("prior_other_round_labels_exposed", "unknown"),
        }
    result = {
        "codebook_version": "3.1",
        "expected_n": len(order),
        "frozen_input_sha256": hashes,
        "rounds": results,
        "protected_file_sha256": protected,
        "independence_limit": "Model identity/independence are operator metadata, not independently verified access history. Unknown version/temperature remain unknown.",
    }
    write_json(t / "phase3c_input_audit.json", result)
    return {k: v for k, v in result.items() if k != "protected_file_sha256"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--experiment", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(validate(a.experiment, a.output))


if __name__ == "__main__":
    main()
