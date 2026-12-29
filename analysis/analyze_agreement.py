#!/usr/bin/env python3
"""
Inter-annotator agreement analysis for a multi-coverage round.

``analyze_round.py`` describes a round one annotation at a time. This script describes it one
*pair* at a time, which is only meaningful once a pair carries more than one annotator. Round 2
is the first such round: the 294 pairs round 1 could not settle (Unclear, or Low confidence)
were re-annotated by two people each, neither of them the round-1 annotator.

It answers three questions:

  1. How often do two independent annotators land on the same label, and how much of that is
     better than chance (Krippendorff alpha, Gwet AC1)?
  2. Did re-annotation actually move the pairs round 1 found hard?
  3. Which pairs are still unsettled, and what did each annotator say about them?

No tie-break is applied. A pair gets a ``consensus_label`` only when the annotators are
unanimous; everything else lands in ``adjudication_queue.csv`` for a human pass.

Disagreements are split, because the two kinds mean different things:

    hard_disagree  -- one said Same, the other Different. A real conflict.
    soft_disagree  -- one committed to a label, the other said Unclear. A confidence gap.

Outputs (into ``rounds/<round>/analysis/``)
    pair_consensus.csv          one row per pair, both annotators side by side
    agreement_metrics.json      percent agreement, alpha and AC1, under three label treatments
    label_confusion.csv         symmetrized label x label matrix over pairs
    per_annotator_agreement.csv per annotator: match rate with partners, Unclear/Low rates
    round1_vs_round2.csv        round-1 label x round-2 outcome
    adjudication_queue.csv      the unsettled pairs, hard first
    05_label_confusion.png, 06_per_annotator_agreement.png, 07_agreement_by_reason.png

Usage
    python analysis/analyze_agreement.py --round round_2
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analyze_round import (  # noqa: E402  (path set above)
    CANONICAL_LABELS,
    LOW_CONFIDENCE,
    git_commit,
    load_annotations,
    sha256_of,
)
from metrics import (  # noqa: E402
    gwet_ac1_nominal,
    krippendorff_alpha_nominal,
    percent_agreement,
)

SCRIPT_VERSION = "1.0.0"

UNCLEAR = "Unclear"
DECISIVE_LABELS = ("Same", "Different")

AGREE = "agree"
SOFT = "soft_disagree"
HARD = "hard_disagree"


def classify(labels):
    """Label multiset for one pair -> AGREE / SOFT / HARD."""
    distinct = set(labels)
    if len(distinct) == 1:
        return AGREE
    # Both decisive labels present means the annotators genuinely contradict each other.
    if len(distinct & set(DECISIVE_LABELS)) == 2:
        return HARD
    return SOFT


def build_pair_table(df, manifest):
    """One row per pair: annotators side by side, agreement type, round-1 provenance."""
    rows = []
    for pair_uid, g in df.groupby("pair_uid", sort=True):
        g = g.sort_values("annotator")
        labels = list(g["label"])
        kind = classify(labels)

        row = {
            "pair_uid": pair_uid,
            "conflict_id": g["conflict_id"].iloc[0],
            "n_annotators": len(g),
            "agreement_type": kind,
            "consensus_label": labels[0] if kind == AGREE else "",
            "all_labels": "|".join(sorted(labels)),
            "n_unclear": sum(l == UNCLEAR for l in labels),
            "n_low_confidence": int((g["confidence"] == LOW_CONFIDENCE).sum()),
            "max_lead_time_s": float(g["lead_time_s"].max()),
        }

        # Side-by-side columns only make sense at exactly two annotators, which is the
        # round-2 design. Higher coverage still gets everything else; read all_labels there.
        for slot, (_, r) in zip(("a", "b"), g.iterrows()):
            row[f"annotator_{slot}"] = r["annotator"]
            row[f"label_{slot}"] = r["label"]
            row[f"confidence_{slot}"] = r["confidence"]
            row[f"notes_{slot}"] = r["notes"]

        meta = manifest.get(pair_uid, {})
        row["round1_annotator"] = meta.get("round1_annotator", "")
        row["round1_label"] = meta.get("round1_label", "")
        row["round1_confidence"] = meta.get("round1_confidence", "")
        row["round1_reason"] = meta.get("reason", "")
        rows.append(row)

    out = pd.DataFrame(rows)
    lead = ["pair_uid", "conflict_id", "agreement_type", "consensus_label",
            "annotator_a", "label_a", "confidence_a",
            "annotator_b", "label_b", "confidence_b"]
    cols = [c for c in lead if c in out.columns]
    cols += [c for c in out.columns if c not in cols]
    return out[cols].sort_values("pair_uid").reset_index(drop=True)


def label_matrix(df, mapping):
    """items x raters integer matrix; 0 for a label the mapping excludes."""
    wide = df.pivot_table(
        index="pair_uid", columns="annotator", values="label",
        aggfunc=lambda s: s.iloc[0],
    )
    return wide.map(lambda x: mapping.get(x, 0))


def agreement_metrics(df):
    """
    Metrics under three treatments of Unclear, which behaves very differently from a label.

        three_label   -- Same / Different / Unclear, all distinct
        unclear_out   -- Unclear treated as missing; only pairs where both committed count
        unclear_merged-- Unclear folded into Different, i.e. "not established as the same tool"
    """
    treatments = {
        "three_label": {"Same": 1, "Different": 2, "Unclear": 3},
        "unclear_out": {"Same": 1, "Different": 2},
        "unclear_merged": {"Same": 1, "Different": 2, "Unclear": 2},
    }

    out = {}
    for name, mapping in treatments.items():
        M = label_matrix(df, mapping)
        arr = np.asarray(M, dtype=int)
        n_items = int((( arr > 0).sum(axis=1) >= 2).sum())
        out[name] = {
            "n_pairs_scored": n_items,
            "percent_agreement": round(float(percent_agreement(M)), 4),
            "krippendorff_alpha": round(float(krippendorff_alpha_nominal(M)), 4),
            "gwet_ac1": round(float(gwet_ac1_nominal(M)), 4),
        }
    return out


def label_confusion(pairs):
    """
    Symmetrized label x label counts over pairs.

    The two annotators on a pair are interchangeable, so a Same/Unclear pair is not evidence
    about an ordered (A, B); each unordered pair contributes to both off-diagonal cells.
    """
    mat = pd.DataFrame(0, index=CANONICAL_LABELS, columns=CANONICAL_LABELS, dtype=int)
    for _, r in pairs.iterrows():
        a, b = r["label_a"], r["label_b"]
        if a == b:
            mat.loc[a, b] += 1
        else:
            mat.loc[a, b] += 1
            mat.loc[b, a] += 1
    mat.index.name = "label"
    return mat


def per_annotator_agreement(df, pairs):
    """How often each annotator's label matched the other annotator on the same pair."""
    long = pd.concat([
        pairs[["pair_uid", "annotator_a", "label_a", "confidence_a", "agreement_type"]]
        .rename(columns={"annotator_a": "annotator", "label_a": "label",
                         "confidence_a": "confidence"}),
        pairs[["pair_uid", "annotator_b", "label_b", "confidence_b", "agreement_type"]]
        .rename(columns={"annotator_b": "annotator", "label_b": "label",
                         "confidence_b": "confidence"}),
    ])

    rows = []
    for annotator, g in long.groupby("annotator", sort=True):
        n = len(g)
        rows.append({
            "annotator": annotator,
            "n_pairs": n,
            "n_agree": int((g["agreement_type"] == AGREE).sum()),
            "pct_agree": round(100.0 * (g["agreement_type"] == AGREE).mean(), 2),
            "n_soft_disagree": int((g["agreement_type"] == SOFT).sum()),
            "n_hard_disagree": int((g["agreement_type"] == HARD).sum()),
            "pct_unclear": round(100.0 * (g["label"] == UNCLEAR).mean(), 2),
            "pct_low_confidence": round(
                100.0 * (g["confidence"] == LOW_CONFIDENCE).mean(), 2),
        })
    return pd.DataFrame(rows).sort_values("pct_agree").reset_index(drop=True)


def outcome_of(row):
    """Round-2 outcome for a pair: the consensus label, or the kind of disagreement."""
    return row["consensus_label"] if row["agreement_type"] == AGREE else row["agreement_type"]


def round1_vs_round2(pairs):
    """Did re-annotation move the pairs round 1 found hard?"""
    tmp = pairs.copy()
    tmp["round2_outcome"] = tmp.apply(outcome_of, axis=1)
    order = CANONICAL_LABELS + [SOFT, HARD]
    ct = pd.crosstab(tmp["round1_label"], tmp["round2_outcome"])
    ct = ct.reindex(index=[l for l in CANONICAL_LABELS if l in ct.index],
                    columns=[c for c in order if c in ct.columns], fill_value=0)
    ct.index.name = "round1_label"
    return ct


def adjudication_queue(pairs):
    """The unsettled pairs, hard conflicts first, with both annotators' reasoning."""
    q = pairs[pairs["agreement_type"] != AGREE].copy()
    q["priority"] = (q["agreement_type"] == SOFT).astype(int)  # hard sorts first
    cols = ["pair_uid", "conflict_id", "agreement_type",
            "annotator_a", "label_a", "confidence_a", "notes_a",
            "annotator_b", "label_b", "confidence_b", "notes_b",
            "round1_annotator", "round1_label", "round1_confidence", "round1_reason"]
    return (q.sort_values(["priority", "conflict_id", "pair_uid"])[cols]
             .reset_index(drop=True))


def make_plots(pairs, confusion, per_annotator, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # 05 label confusion heatmap
    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    im = ax.imshow(confusion.values, cmap="Blues")
    ax.set_xticks(range(len(confusion.columns)), confusion.columns)
    ax.set_yticks(range(len(confusion.index)), confusion.index)
    for i in range(confusion.shape[0]):
        for j in range(confusion.shape[1]):
            v = confusion.values[i, j]
            ax.text(j, i, str(v), ha="center", va="center",
                    color="white" if v > confusion.values.max() / 2 else "black")
    ax.set_title("Round-2 label agreement (symmetrized)")
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout(); fig.savefig(out_dir / "05_label_confusion.png", dpi=150); plt.close(fig)

    # 06 per-annotator agreement
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(per_annotator["annotator"], per_annotator["pct_agree"], color="#4C78A8")
    ax.axhline(100.0 * (pairs["agreement_type"] == AGREE).mean(),
               color="#E45756", linestyle="--", label="round mean")
    ax.set_ylabel("% of pairs matching the other annotator")
    ax.set_title("Agreement with partner, per annotator")
    ax.legend()
    plt.xticks(rotation=75, ha="right", fontsize=8)
    fig.tight_layout(); fig.savefig(out_dir / "06_per_annotator_agreement.png", dpi=150); plt.close(fig)

    # 07 agreement by the reason round 1 flagged the pair
    mix = (pairs.groupby(["round1_reason", "agreement_type"]).size()
                .unstack(fill_value=0).reindex(columns=[AGREE, SOFT, HARD], fill_value=0))
    fig, ax = plt.subplots(figsize=(7, 4.5))
    bottom = np.zeros(len(mix))
    colors = {AGREE: "#54A24B", SOFT: "#F58518", HARD: "#E45756"}
    for kind in (AGREE, SOFT, HARD):
        ax.bar(mix.index, mix[kind], bottom=bottom, label=kind, color=colors[kind])
        bottom += mix[kind].values
    ax.set_ylabel("pairs")
    ax.set_title("Round-2 outcome by round-1 reason")
    ax.legend()
    plt.xticks(rotation=20, ha="right")
    fig.tight_layout(); fig.savefig(out_dir / "07_agreement_by_reason.png", dpi=150); plt.close(fig)


def main():
    p = argparse.ArgumentParser(description="Agreement analysis for a multi-coverage round.")
    p.add_argument("--round", default="round_2",
                   help="Round name; reads rounds/<round>/annotations, writes rounds/<round>/analysis.")
    p.add_argument("--manifest", default=None,
                   help="Round manifest for round-1 provenance (default rounds/<round>/manifest.json).")
    p.add_argument("--no-plots", action="store_true")
    args = p.parse_args()

    round_dir = Path("rounds") / args.round
    out_dir = round_dir / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)

    df, provenance = load_annotations(round_dir / "annotations")

    coverage = df.groupby("pair_uid")["annotator"].nunique()
    if int(coverage.max()) < 2:
        sys.exit(
            f"Round '{args.round}' is single-coverage; agreement is undefined. "
            f"Use analysis/analyze_round.py instead."
        )
    under = coverage[coverage < 2]
    if len(under):
        print(f"  warning: {len(under)} pair(s) have a single annotator and are excluded "
              f"from the pair tables, e.g. {list(under.index[:3])}")
        df = df[df["pair_uid"].isin(coverage[coverage >= 2].index)].reset_index(drop=True)

    manifest_path = Path(args.manifest) if args.manifest else round_dir / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = {m["pair_uid"]: m for m in json.loads(
            manifest_path.read_text(encoding="utf-8"))}
    else:
        print(f"  warning: no manifest at {manifest_path}; round-1 provenance left blank")

    pairs = build_pair_table(df, manifest)
    metrics = agreement_metrics(df)
    confusion = label_confusion(pairs)
    per_annotator = per_annotator_agreement(df, pairs)
    r1_r2 = round1_vs_round2(pairs)
    queue = adjudication_queue(pairs)

    pairs.to_csv(out_dir / "pair_consensus.csv", index=False)
    confusion.to_csv(out_dir / "label_confusion.csv")
    per_annotator.to_csv(out_dir / "per_annotator_agreement.csv", index=False)
    r1_r2.to_csv(out_dir / "round1_vs_round2.csv")
    queue.to_csv(out_dir / "adjudication_queue.csv", index=False)

    counts = pairs["agreement_type"].value_counts().to_dict()
    summary = {
        "script": "analysis/analyze_agreement.py",
        "script_version": SCRIPT_VERSION,
        "round": args.round,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "input_files": provenance,
        "n_pairs_analyzed": int(len(pairs)),
        "n_annotations": int(len(df)),
        "n_annotators": int(df["annotator"].nunique()),
        "outcome_counts": {k: int(counts.get(k, 0)) for k in (AGREE, SOFT, HARD)},
        "consensus_label_counts": {
            k: int(v) for k, v in
            pairs.loc[pairs["agreement_type"] == AGREE, "consensus_label"]
                 .value_counts().items()
        },
        "agreement_metrics": metrics,
        "n_adjudication_queue": int(len(queue)),
    }
    (out_dir / "agreement_metrics.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    if not args.no_plots:
        make_plots(pairs, confusion, per_annotator, out_dir)

    print(f"Round: {args.round} (agreement)")
    print(f"  pairs: {len(pairs)} "
          f"| annotations: {len(df)} | annotators: {df['annotator'].nunique()}")
    print(f"  outcomes: {summary['outcome_counts']}")
    print(f"  consensus labels: {summary['consensus_label_counts']}")
    for name, m in metrics.items():
        print(f"  {name:<15} n={m['n_pairs_scored']:<4} "
              f"agreement={m['percent_agreement']:.3f} "
              f"alpha={m['krippendorff_alpha']:.3f} AC1={m['gwet_ac1']:.3f}")
    print(f"  adjudication queue: {len(queue)} pairs -> {out_dir/'adjudication_queue.csv'}")


if __name__ == "__main__":
    main()
