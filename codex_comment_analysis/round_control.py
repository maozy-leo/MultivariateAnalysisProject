"""Blind round-local IO/validation only. Embedded verbatim in batch_manifest.json.
No classification, external APIs, case mapping, repository or other-round access.
"""

import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator

PACKAGE = Path(__file__).resolve().parents[2] / "annotation_package"
ALLOWED = {
    "codebook.md",
    "annotation_prompt.md",
    "annotation_schema.json",
    "boundary_examples.md",
    "anonymous_comments.jsonl",
    "batch_manifest.json",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def jsonl(p):
    return [json.loads(s) for s in p.read_text(encoding="utf-8").splitlines() if s.strip()]


def atomic(p, data):
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(p)


def jwrite(p, x):
    atomic(p, (json.dumps(x, ensure_ascii=False, indent=2) + "\n").encode())


def lwrite(p, rs):
    atomic(p, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rs).encode())


def inside(p, out):
    p = p.resolve()
    assert p.is_relative_to(out), "Only own output directory may be read/written"
    return p


class Run:
    def __init__(self, expected):
        self.out = Path(__file__).resolve().parent
        assert (
            self.out.name in {"round1", "round2"} and self.out.parent.name == "annotations"
        ), "Install helper only into own annotations/roundN directory"
        self.round = self.out.name
        manifest = PACKAGE / "batch_manifest.json"
        assert sha(manifest.read_bytes()) == expected, "Manifest SHA-256 mismatch"
        self.m = load(manifest)
        self.expected = expected
        assert {
            p.name for p in PACKAGE.iterdir()
        } == ALLOWED, "Unexpected annotation-package contents"
        for name, h in self.m["input_files_sha256"].items():
            assert name in ALLOWED and sha((PACKAGE / name).read_bytes()) == h, (
                "Frozen input changed",
                name,
            )
        assert sha(Path(__file__).read_bytes()) == self.m["runner_sha256"], "Helper source changed"
        self.samples = jsonl(PACKAGE / "anonymous_comments.jsonl")
        self.text = {r["id"]: r["text"] for r in self.samples}
        assert len(self.samples) == len(self.text) == self.m["sample_count"]
        assert all(set(r) == {"id", "text"} for r in self.samples)
        self.batches = self.m["batches"]
        flat = [i for b in self.batches for i in b["ids"]]
        assert flat == [r["id"] for r in self.samples]
        for b in self.batches:
            payload = "".join(
                json.dumps(
                    {"id": i, "text": self.text[i]}, ensure_ascii=False, separators=(",", ":")
                )
                + "\n"
                for i in b["ids"]
            ).encode()
            assert sha(payload) == b["input_sha256"], ("Batch payload changed", b["batch_id"])
        self.validator = Draft202012Validator(load(PACKAGE / "annotation_schema.json"))
        self.fingerprints = {**self.m["input_files_sha256"], "batch_manifest.json": expected}
        for name in ["batches", "raw"]:
            (self.out / name).mkdir(exist_ok=True)
        if (self.out / "run_metadata.json").exists():
            md = load(self.out / "run_metadata.json")
            assert (
                md["round"] == self.round and md["input_sha256"] == self.fingerprints
            ), "Existing run uses other inputs/round"

    def event(self, kind, **kw):
        with (self.out / "execution_log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at_utc": now(), "event": kind, **kw}, ensure_ascii=False) + "\n")

    def init(self, model, temp, session):
        p = self.out / "run_metadata.json"
        if p.exists():
            self.event("resume_existing_run")
        else:
            jwrite(
                p,
                {
                    "round": self.round,
                    "codebook_version": "3.1",
                    "started_at_utc": now(),
                    "model_identity": model,
                    "exact_model_version": "unknown",
                    "temperature": temp,
                    "session_independence": session,
                    "prior_other_round_labels_exposed": "no, per fresh-chat instruction; operator must correct if exposure occurred",
                    "input_sha256": self.fingerprints,
                    "method": "Direct semantic reading by Codex; helper validates and saves only",
                    "paid_api_authorized": False,
                    "batch_count": len(self.batches),
                    "sample_count": len(self.samples),
                },
            )
            self.event("run_initialized")
        self.refresh()

    def validate_record(self, r):
        self.validator.validate(r)
        assert r["id"] in self.text, ("Unknown ID", r.get("id"))
        for qs in r["evidence"].values():
            for q in qs:
                assert q in self.text[r["id"]], ("Evidence not verbatim", r["id"], q)

    def state(self):
        result = {}
        batchstate = []
        for b in self.batches:
            p = self.out / "batches" / (b["batch_id"] + ".jsonl")
            rr = jsonl(p) if p.exists() else []
            ids = [r["id"] for r in rr]
            assert len(ids) == len(set(ids)) and set(ids) <= set(b["ids"])
            assert ids == [i for i in b["ids"] if i in ids]
            for r in rr:
                self.validate_record(r)
                assert r["id"] not in result
                result[r["id"]] = r
            success = [r["id"] for r in rr if r["technical_status"] == "success"]
            failed = [r["id"] for r in rr if r["technical_status"] == "failure"]
            batchstate.append(
                {
                    "batch_id": b["batch_id"],
                    "expected_n": len(b["ids"]),
                    "success_n": len(success),
                    "technical_failure_n": len(failed),
                    "pending_ids": [i for i in b["ids"] if i not in success],
                    "status": (
                        "complete"
                        if len(success) == len(b["ids"])
                        else "partial" if rr else "not_started"
                    ),
                }
            )
        return result, batchstate

    def refresh(self, last_error=None):
        rs, bs = self.state()
        success = [r for r in rs.values() if r["technical_status"] == "success"]
        failures = [r for r in rs.values() if r["technical_status"] == "failure"]
        missing = [i for i in self.text if i not in rs]
        complete = len(success) == len(self.samples)
        progress = {
            "round": self.round,
            "updated_at_utc": now(),
            "expected_n": len(self.samples),
            "actual_semantic_success_n": len(success),
            "processed_valid_records_n": len(rs),
            "technical_failure_n": len(failures),
            "not_attempted_n": len(missing),
            "pending_ids": [
                i for i in self.text if i not in rs or rs[i]["technical_status"] != "success"
            ],
            "complete": complete,
            "input_sha256": self.fingerprints,
            "batches": bs,
        }
        jwrite(self.out / "progress.json", progress)
        report = {
            "round": self.round,
            "input_hashes_unchanged": True,
            "codebook_version": "3.1",
            "id_uniqueness_valid": True,
            "ids_cover_all_inputs": not missing,
            "all_ids_semantically_completed": complete,
            "expected_n": len(self.samples),
            "actual_semantic_success_n": len(success),
            "technical_failure_n": len(failures),
            "not_attempted_n": len(missing),
            "label_domains_and_schema_valid": True,
            "all_positive_labels_have_verbatim_evidence": True,
            "semantic_nulls_have_reasons": True,
            "semantic_null_cells": sum(v is None for r in success for v in r["labels"].values()),
            "needs_review_n": sum(r["needs_review"] for r in success),
            "input_sha256": self.fingerprints,
            "last_validation_error": last_error,
            "validation_scope": "format, ID coverage and literal evidence only; not semantic accuracy",
        }
        jwrite(self.out / "validation_report.json", report)
        lwrite(self.out / "labels.jsonl", [rs[i] for i in self.text if i in rs])
        if (self.out / "run_metadata.json").exists():
            md = load(self.out / "run_metadata.json")
            md.update(
                last_updated_at_utc=now(),
                actual_semantic_success_n=len(success),
                technical_failure_n=len(failures),
                not_attempted_n=len(missing),
                complete=complete,
            )
            jwrite(self.out / "run_metadata.json", md)
        return progress

    def next(self):
        self.refresh()
        rs, bs = self.state()
        for b, s in zip(self.batches, bs):
            if s["pending_ids"]:
                print(
                    json.dumps(
                        {
                            "batch_id": b["batch_id"],
                            "pending_n": len(s["pending_ids"]),
                            "original_batch_n": len(b["ids"]),
                        }
                    )
                )
                for i in s["pending_ids"]:
                    print(json.dumps({"id": i, "text": self.text[i]}, ensure_ascii=False))
                return
        print("All input IDs have successful records; run check for final coverage.")

    def accept(self, bid, candidate):
        assert (self.out / "run_metadata.json").exists(), "Run init first"
        b = next(x for x in self.batches if x["batch_id"] == bid)
        candidate = inside(Path(candidate), self.out)
        assert candidate.is_file()
        attempts = len(list((self.out / "raw").glob(bid + "_attempt*.jsonl"))) + 1
        raw = self.out / "raw" / f"{bid}_attempt{attempts:03}.jsonl"
        assert not raw.exists()
        raw.write_bytes(candidate.read_bytes())
        try:
            incoming = jsonl(candidate)
            ids = [r["id"] for r in incoming]
            assert incoming and len(ids) == len(set(ids))
            assert set(ids) <= set(b["ids"])
            assert ids == [i for i in b["ids"] if i in ids]
            allrs, _ = self.state()
            for r in incoming:
                self.validate_record(r)
                assert r["id"] not in allrs or allrs[r["id"]]["technical_status"] == "failure", (
                    "Do not regenerate already successful ID",
                    r["id"],
                )
            existing = {i: allrs[i] for i in b["ids"] if i in allrs}
            existing.update({r["id"]: r for r in incoming})
            lwrite(
                self.out / "batches" / (bid + ".jsonl"),
                [existing[i] for i in b["ids"] if i in existing],
            )
            self.event("accepted", batch_id=bid, accepted_ids=ids, raw_file=raw.name)
            self.refresh()
            print("Accepted", bid, len(incoming), "records; progress and merged output updated.")
        except Exception as e:
            self.event("validation_rejected", batch_id=bid, raw_file=raw.name, error=str(e))
            self.refresh(last_error=str(e))
            raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest-sha", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init")
    init.add_argument("--model", default="unknown")
    init.add_argument("--temperature", default="unknown")
    init.add_argument("--session-independence", default="self_reported_new_chat")
    sub.add_parser("next")
    sub.add_parser("check")
    ac = sub.add_parser("accept")
    ac.add_argument("--batch", required=True)
    ac.add_argument("--file", required=True)
    it = sub.add_parser("interrupt")
    it.add_argument("--reason", required=True)
    md = sub.add_parser("metadata")
    md.add_argument("--model")
    md.add_argument("--exact-version")
    md.add_argument("--temperature")
    md.add_argument("--exposure-note")
    args = ap.parse_args()
    run = Run(args.manifest_sha)
    if args.cmd == "init":
        run.init(args.model, args.temperature, args.session_independence)
    elif args.cmd == "next":
        run.next()
    elif args.cmd == "accept":
        run.accept(args.batch, args.file)
    elif args.cmd == "check":
        print(json.dumps(run.refresh(), ensure_ascii=False))
    elif args.cmd == "interrupt":
        run.event("execution_interrupted", reason=args.reason)
        run.refresh()
    elif args.cmd == "metadata":
        p = run.out / "run_metadata.json"
        data = load(p)
        for key, value in [
            ("model_identity", args.model),
            ("exact_model_version", args.exact_version),
            ("temperature", args.temperature),
            ("prior_other_round_labels_exposed", args.exposure_note),
        ]:
            if value is not None:
                data[key] = value
        jwrite(p, data)
        run.event("operator_metadata_updated")
        run.refresh()


if __name__ == "__main__":
    main()
