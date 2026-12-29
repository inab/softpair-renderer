#!/usr/bin/env python3
"""
Consolidate the annotation rounds into one final label per pair.

    round1_confident   round 1 gave a label other than Unclear at High/Medium confidence, so the
                       pair was not re-annotated. The round-1 label stands.
    round2_consensus   the two round-2 annotators were unanimous. Their label stands.
    round3_majority    more than half of the three round-3 annotators agreed. Their label
                       replaces the earlier outcome.
    unresolved_soft    round-2 annotators split between a label and Unclear.
    unresolved_hard    one round-2 annotator said Same, the other Different.

Precedence: round-3 majority > round-2 consensus > round-1 confident > unresolved. Unresolved
pairs have an empty ``final_label``. Pairs round 3 left without a majority keep their earlier
outcome and are marked ``no_majority`` in ``round3_outcome``.

Outputs
    final_labels.csv     one row per pair, with the labels of every round; the state after
                         round 2 is called labels_after_round2.csv instead
    conflict_status.csv  rolled up to conflict_id -- the grain the upstream ETL acts on
    run_summary.json     input SHA-256s, git commit, counts
    REPORT.md            headline summary

Usage
    # state after round 2 (read by analyze_round3.py and the round-2 slides)
    python analysis/consolidate_rounds.py
    # final labels
    python analysis/consolidate_rounds.py \
        --round3 rounds/round_3/analysis/pair_consensus.csv --out-dir final_labels
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analyze_round import LOW_CONFIDENCE, git_commit, sha256_of  # noqa: E402

SCRIPT_VERSION = "2.0.0"
AFTER_ROUND2 = "rounds/round_2/consolidated"

UNCLEAR = "Unclear"
ROUND1_CONFIDENT = "round1_confident"
ROUND2_CONSENSUS = "round2_consensus"
UNRESOLVED_SOFT = "unresolved_soft"
UNRESOLVED_HARD = "unresolved_hard"
ROUND3_MAJORITY = "round3_majority"
RESOLVED = (ROUND1_CONFIDENT, ROUND2_CONSENSUS, ROUND3_MAJORITY)

RESOLUTION_ORDER = [ROUND1_CONFIDENT, ROUND2_CONSENSUS, UNRESOLVED_SOFT, UNRESOLVED_HARD]


def build_final_labels(r1, r2):
    """One row per pair. r1 is indexed by pair_uid; r2 may be empty."""
    r2_by_uid = {r["pair_uid"]: r for _, r in r2.iterrows()} if len(r2) else {}

    rows = []
    for _, a in r1.iterrows():
        pair_uid = a["pair_uid"]
        b = r2_by_uid.get(pair_uid)

        if b is None:
            resolution = ROUND1_CONFIDENT
            final_label = a["label"]
            source_round = "round_1"
        elif b["agreement_type"] == "agree":
            resolution = ROUND2_CONSENSUS
            final_label = b["consensus_label"]
            source_round = "round_2"
        else:
            resolution = (UNRESOLVED_HARD if b["agreement_type"] == "hard_disagree"
                          else UNRESOLVED_SOFT)
            final_label = ""
            source_round = ""

        rows.append({
            "pair_uid": pair_uid,
            "conflict_id": a["conflict_id"],
            "final_label": final_label,
            "resolution": resolution,
            "source_round": source_round,
            "reannotated": bool(b is not None),
            "round1_annotator": a["annotator"],
            "round1_label": a["label"],
            "round1_confidence": a["confidence"],
            "round1_notes": a["notes"],
            "round2_agreement_type": b["agreement_type"] if b is not None else "",
            "round2_annotator_a": b["annotator_a"] if b is not None else "",
            "round2_label_a": b["label_a"] if b is not None else "",
            "round2_confidence_a": b["confidence_a"] if b is not None else "",
            "round2_annotator_b": b["annotator_b"] if b is not None else "",
            "round2_label_b": b["label_b"] if b is not None else "",
            "round2_confidence_b": b["confidence_b"] if b is not None else "",
        })

    return pd.DataFrame(rows).sort_values("pair_uid").reset_index(drop=True)


def check_round1_confident(final):
    """
    The never-re-annotated pairs should be exactly the ones round 1 was confident about,
    since round 2's task set was built from 'Unclear or Low confidence'. Verify rather
    than assume: a violation means the round-2 task set and round-1 analysis disagree.
    """
    kept = final[final["resolution"] == ROUND1_CONFIDENT]
    bad = kept[(kept["round1_label"] == UNCLEAR) |
               (kept["round1_confidence"] == LOW_CONFIDENCE)]
    if len(bad):
        sys.exit(
            f"{len(bad)} pair(s) marked {ROUND1_CONFIDENT} are actually Unclear or Low "
            f"confidence in round 1 and should have been re-annotated, "
            f"e.g. {list(bad['pair_uid'][:5])}. Check the round-2 candidate set."
        )


def apply_round3(final, r3):
    """Replace the outcome of pairs with a round-3 majority, keeping what they replace."""
    unknown = sorted(set(r3["pair_uid"]) - set(final["pair_uid"]))
    if unknown:
        sys.exit(f"Round-3 pair(s) absent from the final labels: {unknown[:5]}")
    r3 = r3.set_index("pair_uid")
    if (r3["n_annotators"].astype(int) < 3).any():
        sys.exit("Round 3 is incomplete: some pairs have fewer than three annotators.")

    final = final.copy()
    maj = final["pair_uid"].map(r3["majority_label"])
    final["round3_outcome"] = ["" if pd.isna(m) else (m or "no_majority") for m in maj]
    final["round3_labels"] = final["pair_uid"].map(r3["all_labels"]).fillna("")
    hit = maj.fillna("") != ""
    final["pre_round3_label"] = final["final_label"].where(hit, "")
    final["pre_round3_resolution"] = final["resolution"].where(hit, "")
    final.loc[hit, "final_label"] = maj[hit]
    final.loc[hit, "resolution"] = ROUND3_MAJORITY
    final.loc[hit, "source_round"] = "round_3"
    return final


def conflict_status(final):
    """Roll up to conflict_id: a conflict is only actionable once all its pairs are settled."""
    rows = []
    for cid, g in final.groupby("conflict_id", sort=True):
        n_resolved = int(g["resolution"].isin(RESOLVED).sum())
        rows.append({
            "conflict_id": cid,
            "n_pairs": len(g),
            "n_resolved": n_resolved,
            "n_unresolved": len(g) - n_resolved,
            "fully_resolved": n_resolved == len(g),
            "n_same": int((g["final_label"] == "Same").sum()),
            "n_different": int((g["final_label"] == "Different").sum()),
            "n_unclear": int((g["final_label"] == UNCLEAR).sum()),
            "n_reannotated": int(g["reannotated"].sum()),
        })
    return pd.DataFrame(rows).sort_values(
        ["fully_resolved", "n_unresolved", "conflict_id"], ascending=[True, False, True]
    ).reset_index(drop=True)


def write_report(path, final, conflicts, metrics_path, rounds="round 1 + round 2"):
    res = final["resolution"].value_counts()
    lab = final.loc[final["final_label"] != "", "final_label"].value_counts()
    n_resolved = int(final["resolution"].isin(RESOLVED).sum())

    lines = [
        f"# Consolidated labels — {rounds}\n",
        f"- Pairs: **{len(final)}**",
        f"- Resolved with a final label: **{n_resolved}** ({round(100.0 * n_resolved / len(final), 1)}%)",
        f"- Still unresolved: **{len(final) - n_resolved}**",
        f"- Conflicts fully resolved: **{int(conflicts['fully_resolved'].sum())}** of {len(conflicts)}\n",
        "## How each pair was settled",
    ]
    for k in RESOLUTION_ORDER + [x for x in (ROUND3_MAJORITY,) if x in res]:
        lines.append(f"- {k}: {int(res.get(k, 0))}")
    lines.append("")

    lines.append("## Final label distribution (resolved pairs only)")
    for k in ("Same", "Different", UNCLEAR):
        n = int(lab.get(k, 0))
        lines.append(f"- {k}: {n} ({round(100.0 * n / n_resolved, 2)}%)")
    lines.append("")

    lines.append("## Unresolved")
    lines.append(f"- `{UNRESOLVED_HARD}` — one annotator said Same, the other Different: "
                 f"**{int(res.get(UNRESOLVED_HARD, 0))}**")
    lines.append(f"- `{UNRESOLVED_SOFT}` — a label against Unclear: "
                 f"**{int(res.get(UNRESOLVED_SOFT, 0))}**")
    lines.append(f"- Round-2 disagreements, with notes: `{metrics_path}`\n")

    lines.append("_Generated by `analysis/consolidate_rounds.py`. "
                 "See `run_summary.json` for provenance._")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="Consolidate rounds into final per-pair labels.")
    p.add_argument("--round1", default="rounds/round_1/analysis/annotations_long.csv")
    p.add_argument("--round2", default="rounds/round_2/analysis/pair_consensus.csv",
                   help="Written by analysis/analyze_agreement.py.")
    p.add_argument("--round3", default=None,
                   help="Round-3 pair_consensus.csv, written by analysis/analyze_round3.py. "
                        f"Requires an --out-dir other than {AFTER_ROUND2}.")
    p.add_argument("--out-dir", default=AFTER_ROUND2)
    args = p.parse_args()
    if args.round3 and Path(args.out_dir).resolve() == Path(AFTER_ROUND2).resolve():
        sys.exit(f"--round3 needs its own --out-dir (final_labels); {AFTER_ROUND2} is the "
                 "after-round-2 state other scripts read.")

    r1_path, r2_path = Path(args.round1), Path(args.round2)
    if not r1_path.exists():
        sys.exit(f"Missing {r1_path}. Run: python analysis/analyze_round.py --round round_1")
    if not r2_path.exists():
        sys.exit(f"Missing {r2_path}. Run: python analysis/analyze_agreement.py --round round_2")

    r1 = pd.read_csv(r1_path, keep_default_na=False)
    r2 = pd.read_csv(r2_path, keep_default_na=False)

    dup = r1["pair_uid"].duplicated().sum()
    if dup:
        sys.exit(f"{dup} duplicated pair_uid(s) in {r1_path}; round 1 must be single-coverage.")

    orphans = sorted(set(r2["pair_uid"]) - set(r1["pair_uid"]))
    if orphans:
        sys.exit(f"{len(orphans)} round-2 pair(s) absent from round 1, e.g. {orphans[:5]}")

    final = build_final_labels(r1, r2)
    check_round1_confident(final)
    if args.round3:
        final = apply_round3(final, pd.read_csv(args.round3, keep_default_na=False))
    conflicts = conflict_status(final)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    final.to_csv(out_dir / ("final_labels.csv" if args.round3 else "labels_after_round2.csv"), index=False)
    conflicts.to_csv(out_dir / "conflict_status.csv", index=False)

    res = final["resolution"].value_counts()
    summary = {
        "script": "analysis/consolidate_rounds.py",
        "script_version": SCRIPT_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "input_files": [
            {"name": str(pth), "sha256": sha256_of(pth)}
            for pth in (r1_path, r2_path,
                        *([Path(args.round3)] if args.round3 else []))
        ],
        "n_pairs": int(len(final)),
        "n_reannotated": int(final["reannotated"].sum()),
        "resolution_counts": {
            k: int(res.get(k, 0))
            for k in RESOLUTION_ORDER + ([ROUND3_MAJORITY] if args.round3 else [])},
        "final_label_counts": {
            k: int(v) for k, v in
            final.loc[final["final_label"] != "", "final_label"].value_counts().items()
        },
        "n_conflicts": int(len(conflicts)),
        "n_conflicts_fully_resolved": int(conflicts["fully_resolved"].sum()),
    }
    (out_dir / "run_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    write_report(out_dir / "REPORT.md", final, conflicts,
                 "rounds/round_2/analysis/adjudication_queue.csv",
                 "round 1 + round 2" + (" + round 3" if args.round3 else ""))

    print("Consolidated round 1 + round 2" + (" + round 3" if args.round3 else ""))
    print(f"  pairs: {len(final)} "
          f"({summary['n_reannotated']} re-annotated in round 2)")
    print(f"  resolution: {summary['resolution_counts']}")
    print(f"  final labels: {summary['final_label_counts']}")
    print(f"  conflicts fully resolved: {summary['n_conflicts_fully_resolved']}"
          f"/{summary['n_conflicts']}")
    print(f"  outputs -> {out_dir}")


if __name__ == "__main__":
    main()
