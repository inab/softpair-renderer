#!/usr/bin/env python3
"""
Analyze the annotation results of one round.

Reads every Label Studio export under ``rounds/<round>/annotations/`` (one export per
annotator in round 1, but any number is supported), normalizes the labels, and writes a
set of auditable, reproducible artifacts under ``rounds/<round>/analysis/``:

Tables (CSV)
    annotations_long.csv      one row per (pair, annotator) annotation
    label_distribution.csv    overall Same / Different / Unclear counts and shares
    confidence_distribution.csv
    label_by_confidence.csv   label x confidence crosstab (counts)
    per_annotator_summary.csv counts, label mix, confidence mix, lead-time per annotator
    lead_time_by_label.csv    lead-time stats grouped by label
    conflict_summary.csv      per conflict_id: number of pairs and label breakdown
    reannotate_candidates.csv  pairs to re-annotate next round (Unclear and/or Low conf)

Provenance / reporting
    run_summary.json          machine-readable provenance: input files + SHA-256, counts,
                              distributions, git commit, UTC timestamp, script version
    REPORT.md                 human-readable headline summary

Plots (PNG, unless --no-plots)
    01_label_distribution.png
    02_confidence_distribution.png
    03_per_annotator_label_mix.png
    04_lead_time_by_label.png

Design notes
    - Label vocabularies are normalized to a single canonical set so the pilot
      (Yes / No / Unsure) and round 1 (Same / Different / Unclear) are comparable.
    - Inter-annotator agreement is only meaningful when a pair is annotated by more than
      one annotator. Round 1 is single-coverage (each pair -> exactly one annotator), so
      this script reports coverage/overlap and computes percent agreement *only* when
      overlap exists; detailed agreement (Krippendorff/Gwet/confusion) lives in
      ``agreement.py`` for multi-coverage rounds with adjudications.
    - Outputs are deterministic: rows are sorted and the run is idempotent, so rerunning
      on the same inputs reproduces byte-identical CSVs (only the timestamp in the
      provenance files changes).

Usage
    python analysis/analyze_round.py --round round_1
    python analysis/analyze_round.py --round pilot --no-plots
"""

import argparse
import glob
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_VERSION = "1.0.0"

# Canonical label set and normalization of both vocabularies used so far.
CANONICAL_LABELS = ["Same", "Different", "Unclear"]
LABEL_NORMALIZE = {
    "same": "Same", "yes": "Same", "true": "Same",
    "different": "Different", "no": "Different", "false": "Different",
    "unclear": "Unclear", "unsure": "Unclear", "maybe": "Unclear", "unknown": "Unclear",
}
CONFIDENCE_ORDER = ["High", "Medium", "Low"]
LOW_CONFIDENCE = "Low"

# Label Studio field names in the labeling config (see labelstudio_config.html).
LABEL_FIELD = "same_software"
CONFIDENCE_FIELD = "confidence"
NOTES_FIELD = "notes"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def normalize_label(raw: str):
    if raw is None:
        return None
    return LABEL_NORMALIZE.get(str(raw).strip().lower())


def extract_result(result_list):
    """Pull (raw_label, confidence, notes) out of an annotation's ``result`` list."""
    raw_label = confidence = notes = None
    for r in result_list or []:
        fn = r.get("from_name")
        val = r.get("value", {})
        if fn == LABEL_FIELD and val.get("choices"):
            raw_label = val["choices"][0]
        elif fn == CONFIDENCE_FIELD and val.get("choices"):
            confidence = val["choices"][0]
        elif fn == NOTES_FIELD and val.get("text"):
            text = val["text"]
            notes = text[0] if isinstance(text, list) else text
    return raw_label, confidence, notes


def load_annotations(annotations_dir: Path):
    """Return (annotations_long DataFrame, provenance list of per-file dicts)."""
    files = sorted(annotations_dir.glob("*.json"))
    if not files:
        sys.exit(f"No annotation exports found in {annotations_dir}")

    rows = []
    provenance = []
    for f in files:
        tasks = json.loads(f.read_text(encoding="utf-8"))
        n_labeled = 0
        for t in tasks:
            data = t.get("data", {})
            pair_uid = data.get("pair_uid")
            conflict_id = data.get("conflict_id")
            assigned = data.get("annotator")
            # One row per non-cancelled annotation. In round 1 each export holds a single
            # annotator with one annotation per task; the pilot has many annotators per task
            # (distinguished by completed_by), so we keep them all and let downstream code
            # detect multi-coverage. Annotator identity falls back to the LS user id when the
            # task's assigned annotator field is absent (as in the pilot export).
            for a in t.get("annotations", []):
                if a.get("was_cancelled"):
                    continue
                raw_label, confidence, notes = extract_result(a.get("result"))
                label = normalize_label(raw_label)
                if label is None:
                    continue
                annotator = assigned or (
                    f"user_{a.get('completed_by')}" if a.get("completed_by") is not None else None
                )
                rows.append({
                    "pair_uid": pair_uid,
                    "conflict_id": conflict_id,
                    "annotator": annotator,
                    "label": label,
                    "label_raw": raw_label,
                    "confidence": confidence,
                    "lead_time_s": a.get("lead_time"),
                    "created_at": a.get("created_at"),
                    "updated_at": a.get("updated_at"),
                    "completed_by": a.get("completed_by"),
                    "notes": (notes or "").replace("\n", " ").strip(),
                    "source_file": f.name,
                })
                n_labeled += 1
        provenance.append({
            "name": f.name,
            "sha256": sha256_of(f),
            "n_tasks": len(tasks),
            "n_labeled": n_labeled,
        })

    df = pd.DataFrame(rows)
    if df.empty:
        sys.exit("No labeled annotations found across the exports.")

    # This script targets the current export schema (a pair_uid per task and one Label
    # Studio project per annotator), i.e. round 1 onward. The pilot export predates that
    # convention (no pair_uid, placeholder annotator, Yes/No/Unsure, many annotators per
    # task) and is analyzed by the pilot-specific scripts instead.
    if df["pair_uid"].isna().any() or df["annotator"].isna().any():
        sys.exit(
            "Exports are missing 'pair_uid' and/or annotator identity. This analyzer targets "
            "the round-1+ schema. For the pilot use the pilot-specific scripts "
            "(analysis/parse_annotations.py, analysis/plots.py, analysis/agreement.py)."
        )

    # Keep the latest annotation per (pair, annotator) in case a pair was re-labeled.
    df = (df.sort_values("updated_at")
            .drop_duplicates(subset=["pair_uid", "annotator"], keep="last"))
    df = df.sort_values(["conflict_id", "pair_uid", "annotator"]).reset_index(drop=True)
    return df, provenance


def dist_frame(series, order):
    counts = series.value_counts()
    rows = []
    total = int(counts.sum())
    keys = [k for k in order if k in counts.index] + \
           [k for k in counts.index if k not in order and pd.notna(k)]
    for k in keys:
        n = int(counts[k])
        rows.append({"value": k, "n": n, "pct": round(100.0 * n / total, 2)})
    return pd.DataFrame(rows)


def per_annotator_summary(df):
    out = []
    for annotator, g in df.groupby("annotator", sort=True):
        lead = g["lead_time_s"].dropna().astype(float)
        row = {
            "annotator": annotator,
            "n_pairs": len(g),
            "n_same": int((g["label"] == "Same").sum()),
            "n_different": int((g["label"] == "Different").sum()),
            "n_unclear": int((g["label"] == "Unclear").sum()),
            "pct_unclear": round(100.0 * (g["label"] == "Unclear").mean(), 2),
            "n_high": int((g["confidence"] == "High").sum()),
            "n_medium": int((g["confidence"] == "Medium").sum()),
            "n_low": int((g["confidence"] == "Low").sum()),
            "pct_low_conf": round(100.0 * (g["confidence"] == LOW_CONFIDENCE).mean(), 2)
            if g["confidence"].notna().any() else None,
            "median_lead_time_s": round(float(lead.median()), 1) if len(lead) else None,
            "total_lead_time_min": round(float(lead.sum()) / 60.0, 1) if len(lead) else None,
        }
        out.append(row)
    return pd.DataFrame(out).sort_values("annotator").reset_index(drop=True)


def lead_time_by_label(df):
    out = []
    for label in CANONICAL_LABELS:
        lead = df.loc[df["label"] == label, "lead_time_s"].dropna().astype(float)
        if not len(lead):
            continue
        out.append({
            "label": label,
            "n": int(len(lead)),
            "median_s": round(float(lead.median()), 1),
            "mean_s": round(float(lead.mean()), 1),
            "p25_s": round(float(np.percentile(lead, 25)), 1),
            "p75_s": round(float(np.percentile(lead, 75)), 1),
        })
    return pd.DataFrame(out)


def conflict_summary(df):
    out = []
    for cid, g in df.groupby("conflict_id", sort=True):
        out.append({
            "conflict_id": cid,
            "n_pairs": len(g),
            "n_same": int((g["label"] == "Same").sum()),
            "n_different": int((g["label"] == "Different").sum()),
            "n_unclear": int((g["label"] == "Unclear").sum()),
            "has_unclear": bool((g["label"] == "Unclear").any()),
        })
    return pd.DataFrame(out).sort_values(
        ["has_unclear", "n_unclear", "conflict_id"], ascending=[False, False, True]
    ).reset_index(drop=True)


def reannotate_candidates(df):
    """Pairs to carry into the next round: Unclear label OR Low confidence."""
    is_unclear = df["label"] == "Unclear"
    is_low = df["confidence"] == LOW_CONFIDENCE
    cand = df[is_unclear | is_low].copy()

    def reason(row):
        rs = []
        if row["label"] == "Unclear":
            rs.append("unclear")
        if row["confidence"] == LOW_CONFIDENCE:
            rs.append("low_confidence")
        return ";".join(rs)

    cand["reason"] = cand.apply(reason, axis=1)
    cols = ["pair_uid", "conflict_id", "annotator", "label", "confidence", "reason", "notes"]
    return cand[cols].sort_values(["reason", "conflict_id", "pair_uid"]).reset_index(drop=True)


def coverage_report(df):
    """Coverage / overlap stats; percent agreement only where a pair has >1 annotator."""
    per_pair = df.groupby("pair_uid")["annotator"].nunique()
    overlapped = per_pair[per_pair > 1]
    report = {
        "n_pairs": int(per_pair.shape[0]),
        "n_annotations": int(len(df)),
        "max_annotators_per_pair": int(per_pair.max()),
        "n_pairs_multi_annotator": int(overlapped.shape[0]),
        "agreement_applicable": bool(overlapped.shape[0] > 0),
    }
    if overlapped.shape[0] > 0:
        agree = []
        for pu in overlapped.index:
            labels = df.loc[df["pair_uid"] == pu, "label"]
            top = labels.value_counts().iloc[0]
            agree.append(top / len(labels))
        report["mean_percent_agreement"] = round(float(np.mean(agree)), 4)
    return report


def make_plots(df, label_dist, conf_dist, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # 01 label distribution
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(label_dist["value"], label_dist["n"], color="#4C78A8")
    ax.set_title("Round label distribution")
    ax.set_ylabel("pairs")
    fig.tight_layout(); fig.savefig(out_dir / "01_label_distribution.png", dpi=150); plt.close(fig)

    # 02 confidence distribution
    if not conf_dist.empty:
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.bar(conf_dist["value"], conf_dist["n"], color="#F58518")
        ax.set_title("Confidence distribution")
        ax.set_ylabel("pairs")
        fig.tight_layout(); fig.savefig(out_dir / "02_confidence_distribution.png", dpi=150); plt.close(fig)

    # 03 per-annotator label mix (stacked)
    mix = (df.groupby(["annotator", "label"]).size().unstack(fill_value=0)
             .reindex(columns=CANONICAL_LABELS, fill_value=0).sort_index())
    fig, ax = plt.subplots(figsize=(10, 5))
    bottom = np.zeros(len(mix))
    colors = {"Same": "#54A24B", "Different": "#E45756", "Unclear": "#B279A2"}
    for label in CANONICAL_LABELS:
        ax.bar(mix.index, mix[label], bottom=bottom, label=label, color=colors[label])
        bottom += mix[label].values
    ax.set_title("Per-annotator label mix")
    ax.set_ylabel("pairs")
    ax.legend()
    plt.xticks(rotation=75, ha="right", fontsize=8)
    fig.tight_layout(); fig.savefig(out_dir / "03_per_annotator_label_mix.png", dpi=150); plt.close(fig)

    # 04 lead time by label (box)
    data = [df.loc[df["label"] == l, "lead_time_s"].dropna().astype(float) for l in CANONICAL_LABELS]
    if any(len(d) for d in data):
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.boxplot(data, labels=CANONICAL_LABELS, showfliers=False)
        ax.set_title("Lead time by label")
        ax.set_ylabel("seconds")
        fig.tight_layout(); fig.savefig(out_dir / "04_lead_time_by_label.png", dpi=150); plt.close(fig)


def write_report_md(path, rnd, df, label_dist, conf_dist, coverage, n_candidates, prov):
    lines = []
    lines.append(f"# Round `{rnd}` — annotation results\n")
    lines.append(f"- Exports analyzed: **{len(prov)}**")
    lines.append(f"- Pairs annotated: **{coverage['n_pairs']}**  (annotations: {coverage['n_annotations']})")
    lines.append(f"- Annotators: **{df['annotator'].nunique()}**")
    lines.append(f"- Agreement applicable (multi-annotator pairs): "
                 f"**{'yes' if coverage['agreement_applicable'] else 'no (single coverage)'}**\n")

    lines.append("## Label distribution")
    for _, r in label_dist.iterrows():
        lines.append(f"- {r['value']}: {r['n']} ({r['pct']}%)")
    lines.append("")

    if not conf_dist.empty:
        lines.append("## Confidence distribution")
        for _, r in conf_dist.iterrows():
            lines.append(f"- {r['value']}: {r['n']} ({r['pct']}%)")
        lines.append("")

    lines.append("## Re-annotation set for next round")
    lines.append(f"- Candidates (Unclear or Low confidence): **{n_candidates}** "
                 f"→ see `reannotate_candidates.csv`\n")

    lines.append("_Generated by `analysis/analyze_round.py`. See `run_summary.json` for provenance._")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Analyze one annotation round.")
    parser.add_argument("--round", default="round_1",
                        help="Round name; reads rounds/<round>/annotations, writes rounds/<round>/analysis.")
    parser.add_argument("--no-plots", action="store_true", help="Skip PNG plot generation.")
    args = parser.parse_args()

    round_dir = Path("rounds") / args.round
    annotations_dir = round_dir / "annotations"
    out_dir = round_dir / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)

    df, provenance = load_annotations(annotations_dir)

    label_dist = dist_frame(df["label"], CANONICAL_LABELS)
    conf_dist = dist_frame(df["confidence"].dropna(), CONFIDENCE_ORDER) \
        if df["confidence"].notna().any() else pd.DataFrame(columns=["value", "n", "pct"])
    label_by_conf = pd.crosstab(df["label"], df["confidence"]) if df["confidence"].notna().any() \
        else pd.DataFrame()
    ann_summary = per_annotator_summary(df)
    lead_label = lead_time_by_label(df)
    conf_summary = conflict_summary(df)
    candidates = reannotate_candidates(df)
    coverage = coverage_report(df)

    # ---- write tables ----
    df.to_csv(out_dir / "annotations_long.csv", index=False)
    label_dist.to_csv(out_dir / "label_distribution.csv", index=False)
    conf_dist.to_csv(out_dir / "confidence_distribution.csv", index=False)
    if not label_by_conf.empty:
        label_by_conf.to_csv(out_dir / "label_by_confidence.csv")
    ann_summary.to_csv(out_dir / "per_annotator_summary.csv", index=False)
    lead_label.to_csv(out_dir / "lead_time_by_label.csv", index=False)
    conf_summary.to_csv(out_dir / "conflict_summary.csv", index=False)
    candidates.to_csv(out_dir / "reannotate_candidates.csv", index=False)

    # ---- provenance ----
    run_summary = {
        "script": "analysis/analyze_round.py",
        "script_version": SCRIPT_VERSION,
        "round": args.round,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "n_input_files": len(provenance),
        "input_files": provenance,
        "n_annotations": int(len(df)),
        "n_pairs": coverage["n_pairs"],
        "n_annotators": int(df["annotator"].nunique()),
        "label_distribution": {r["value"]: r["n"] for _, r in label_dist.iterrows()},
        "confidence_distribution": {r["value"]: r["n"] for _, r in conf_dist.iterrows()},
        "coverage": coverage,
        "reannotate_candidates": {
            "total": int(len(candidates)),
            "unclear": int((df["label"] == "Unclear").sum()),
            "low_confidence": int((df["confidence"] == LOW_CONFIDENCE).sum()),
        },
    }
    (out_dir / "run_summary.json").write_text(
        json.dumps(run_summary, indent=2, ensure_ascii=False), encoding="utf-8")

    write_report_md(out_dir / "REPORT.md", args.round, df, label_dist, conf_dist,
                    coverage, len(candidates), provenance)

    if not args.no_plots:
        make_plots(df, label_dist, conf_dist, out_dir)

    # ---- console summary ----
    print(f"Round: {args.round}")
    print(f"  exports: {len(provenance)} | annotations: {len(df)} | pairs: {coverage['n_pairs']} "
          f"| annotators: {df['annotator'].nunique()}")
    print(f"  labels: {run_summary['label_distribution']}")
    print(f"  confidence: {run_summary['confidence_distribution']}")
    print(f"  agreement applicable: {coverage['agreement_applicable']}")
    print(f"  re-annotate candidates: {len(candidates)} "
          f"(unclear={run_summary['reannotate_candidates']['unclear']}, "
          f"low_conf={run_summary['reannotate_candidates']['low_confidence']})")
    print(f"  outputs -> {out_dir}")


if __name__ == "__main__":
    main()
