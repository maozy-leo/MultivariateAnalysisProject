"""Copy an explicit aggregate-only allowlist for publication; never copy whole outputs."""

import argparse, shutil
from pathlib import Path
import pandas as pd
from .common import read, sha, write_json, new_directory

TABLES = [
    "label_stability",
    "label_summary",
    "matrix_diagnostics",
    "video_pooled_within_case_diagnostics",
    "case_within_between_repeat_comparison",
    "case_contrasts_across_rounds",
    "matrix_round_change",
    "r1_video_features",
    "r2_video_features",
    "comment_covariance_reference_variance",
    "video_covariance_reference_variance",
]
FIGURES = [
    "stability_kappa",
    "stability_positive_agreement",
    "case_prevalence_mean",
    "case_prevalence_video_equal_mean",
    "case_difference_repeat_range",
    "r1_video_features",
    "r2_video_features",
    "comment_covariance_paired_scores",
    "video_covariance_paired_scores",
    "video_correlation_paired_scores",
]


def export(analysis, destination):
    analysis = Path(analysis).resolve()
    destination = Path(destination).resolve()
    # Validate all source columns before creating any destination or copying.
    for n in TABLES:
        cols = pd.read_csv(analysis / "tables" / (n + ".csv"), nrows=0).columns.str.lower()
        if any(
            c in {"id", "comment_id", "content", "text", "evidence", "ambiguities", "raw_text"}
            or c.endswith("_evidence")
            for c in cols
        ):
            raise ValueError("Unexpected potentially private column: " + n)
    destination = new_directory(destination)
    for sub in ["tables", "figures"]:
        (destination / sub).mkdir()
    for n in TABLES:
        shutil.copyfile(analysis / "tables" / (n + ".csv"), destination / "tables" / (n + ".csv"))
    for n in FIGURES:
        shutil.copyfile(analysis / "figures" / (n + ".png"), destination / "figures" / (n + ".png"))
    shutil.copyfile(analysis / "report.md", destination / "REPORT.md")
    audit = read(analysis / "tables/phase3c_input_audit.json")
    summary = read(analysis / "tables/phase3c_analysis_summary.json")
    provenance = {
        "codebook_version": "3.1",
        "sample_count": summary["n"],
        "case_sizes": summary["case_sizes"],
        "video_sizes": summary["video_sizes"],
        "shared_complete_n": summary["shared_complete_n"],
        "input_sha256": audit["frozen_input_sha256"],
        "models": {
            k: {
                n: v.get(n, "unknown")
                for n in ["model_identity", "exact_model_version", "temperature", "independence"]
            }
            for k, v in audit["rounds"].items()
        },
        "scope": "Aggregate tables/figures only; no raw comments, per-comment labels, mappings or manual review. Manually review report prose before staging.",
        "sha256": {
            str(p.relative_to(destination)): sha(p) for p in destination.rglob("*") if p.is_file()
        },
    }
    write_json(destination / "provenance.json", provenance)
    return destination


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--analysis", type=Path, required=True)
    p.add_argument("--destination", type=Path, required=True)
    a = p.parse_args()
    print(export(a.analysis, a.destination))


if __name__ == "__main__":
    main()
