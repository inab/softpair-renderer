#!/usr/bin/env python3
"""
Agreement analysis for round 3: a random sample of pairs, three annotators each.

``analyze_agreement.py`` is built around round 2 (exactly two annotators per pair, round-1
label in the manifest). Round 3 differs in design and in what it can answer:

  * Coverage is three by design, and lower while exports are missing. Every metric uses pairs
    with >= 2 ratings; the coefficients handle uneven coverage. Missing exports are reported.
  * The sample is random over the dataset, not only the hard ones, so its
    agreement estimates the dataset as a whole, and it is an independent check on the
    single-annotator labels accepted from round 1.

Confidence intervals are percentile bootstraps over pairs (fixed seed).

"Majority" means strictly more than half of a pair's round-3 ratings, so a two-rating pair
needs both. No existing label is changed; the after-round-2 labels are only read.

Outputs (into ``rounds/<round>/analysis/``)
    agreement_metrics.json, pair_consensus.csv, agreement_by_stratum.csv,
    label_specific_agreement.csv, agreement_by_confidence.csv, per_annotator_agreement.csv,
    prior_vs_round3.csv, adjudication_queue.csv, AGREEMENT_REPORT.md

Usage
    python analysis/analyze_round.py  --round round_3     # descriptive tables
    python analysis/analyze_round3.py                     # this script
"""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analyze_agreement import AGREE, HARD, SOFT, classify, label_matrix  # noqa: E402
from analyze_round import (  # noqa: E402
    CANONICAL_LABELS, CONFIDENCE_ORDER, git_commit, load_annotations, sha256_of,
)
from metrics import (  # noqa: E402
    gwet_ac1_nominal, krippendorff_alpha_nominal, percent_agreement,
)

SCRIPT_VERSION = "1.0.0"
SEED = 42
TREATMENTS = {
    "three_label": {"Same": 1, "Different": 2, "Unclear": 3},
    "unclear_out": {"Same": 1, "Different": 2},
    "unclear_merged": {"Same": 1, "Different": 2, "Unclear": 2},
}


def count_matrix(df, mapping):
    """items x categories rating counts, for items with >= 2 usable ratings."""
    codes = df["label"].map(mapping)
    ct = pd.crosstab(df["pair_uid"], codes).to_numpy(dtype=float)
    return ct[ct.sum(axis=1) >= 2]


def coefficients(N):
    """(percent agreement, alpha, AC1) from counts; vectorized twin of metrics.py."""
    if len(N) == 0:
        return (np.nan,) * 3
    m = N.sum(axis=1)
    per_item = (N * (N - 1)).sum(axis=1) / (m * (m - 1))
    p = N.sum(axis=0) / N.sum()
    p = p[p > 0]
    Pbar = per_item.mean()
    De = 1 - (p ** 2).sum()
    alpha = 1.0 if De == 0 else 1 - (1 - (per_item * m).sum() / m.sum()) / De
    if len(p) < 2:
        return Pbar, alpha, np.nan
    Pe = (p * (1 - p)).sum() / (len(p) - 1)
    return Pbar, alpha, (Pbar - Pe) / (1 - Pe)


def score(df, treatment, n_boot):
    """Point estimates plus 95% bootstrap CIs for one subset and Unclear treatment."""
    mapping = TREATMENTS[treatment]
    N = count_matrix(df, mapping)
    names = ("percent_agreement", "krippendorff_alpha", "gwet_ac1")
    point = coefficients(N)
    if len(N):  # the fast version must match the shared implementation
        M = label_matrix(df, mapping)
        ref = (percent_agreement(M), krippendorff_alpha_nominal(M), gwet_ac1_nominal(M))
        assert np.allclose(point, ref, equal_nan=True), (point, ref)
    out = {"n_pairs_scored": len(N)}
    rng = np.random.default_rng(SEED)
    boots = (np.array([coefficients(N[rng.integers(0, len(N), len(N))])
                       for _ in range(n_boot)]) if len(N) else None)
    for i, name in enumerate(names):
        out[name] = round(float(point[i]), 4)
        if boots is not None:
            lo, hi = np.nanpercentile(boots[:, i], [2.5, 97.5])
            out[f"{name}_ci95"] = [round(float(lo), 4), round(float(hi), 4)]
    return out


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p, d = k / n, 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(mid - half), 4), round(float(mid + half), 4)]


def majority(labels):
    label, n = Counter(labels).most_common(1)[0]
    return label if n > len(labels) / 2 else ""


def pair_table(df, manifest, final):
    rows = []
    for uid, g in df.groupby("pair_uid", sort=True):
        g = g.sort_values("annotator")
        labels = list(g["label"])
        f = final.loc[uid] if uid in final.index else {}
        row = {
            "pair_uid": uid,
            "conflict_id": g["conflict_id"].iloc[0],
            "n_annotators": len(g),
            "agreement_type": classify(labels) if len(g) > 1 else "single",
            "majority_label": majority(labels) if len(g) > 1 else "",
            "all_labels": "|".join(sorted(labels)),
            "in_round2": manifest[uid]["in_round2"],
            "prior_resolution": f.get("resolution", ""),
            "prior_label": f.get("final_label", ""),
            "round1_label": f.get("round1_label", ""),
        }
        for i, (_, r) in enumerate(g.iterrows(), 1):
            for col in ("annotator", "label", "confidence", "notes"):
                row[f"{col}_{i}"] = r[col]
        rows.append(row)
    return pd.DataFrame(rows)


def rating_pairs(df):
    """One row per unordered pair of annotators on the same item."""
    rows = []
    for uid, g in df.groupby("pair_uid", sort=True):
        for a, b in combinations(g.sort_values("annotator").to_dict("records"), 2):
            rows.append({"pair_uid": uid,
                         "ann_a": a["annotator"], "ann_b": b["annotator"],
                         "label_a": a["label"], "label_b": b["label"],
                         "conf_a": a["confidence"], "conf_b": b["confidence"],
                         "kind": classify([a["label"], b["label"]])})
    return pd.DataFrame(rows)


def label_specific(df):
    """P(another annotator also says L | one annotator said L), pooled over pairs."""
    ct = pd.crosstab(df["pair_uid"], df["label"]).reindex(columns=CANONICAL_LABELS, fill_value=0)
    ct = ct[ct.sum(axis=1) >= 2]
    m = ct.sum(axis=1)
    return pd.DataFrame([{
        "label": l, "n_ratings": int(ct[l].sum()),
        "specific_agreement": round(
            float((ct[l] * (ct[l] - 1)).sum() / (ct[l] * (m - 1)).sum()), 4),
    } for l in CANONICAL_LABELS])


def by_confidence(rp):
    rank = {c: i for i, c in enumerate(CONFIDENCE_ORDER)}
    lowest = [max(a, b, key=rank.get) for a, b in zip(rp["conf_a"], rp["conf_b"])]
    rows = []
    for c in CONFIDENCE_ORDER:
        g = rp[[x == c for x in lowest]]
        rows.append({"lowest_confidence_of_the_two": c, "n_rating_pairs": len(g),
                     **{f"pct_{k}": round(100 * float((g["kind"] == k).mean()), 1)
                        for k in (AGREE, SOFT, HARD)}})
    return pd.DataFrame(rows)


def per_annotator(df, rp):
    rows = []
    for ann, g in df.groupby("annotator", sort=True):
        mine = rp[(rp["ann_a"] == ann) | (rp["ann_b"] == ann)]
        lead = g["lead_time_s"].dropna().astype(float)
        rows.append({
            "annotator": ann, "n_annotations": len(g), "n_comparisons": len(mine),
            **{f"pct_{k}": round(100 * float((mine["kind"] == k).mean()), 1)
               for k in (AGREE, SOFT, HARD)},
            **{f"pct_{l.lower()}": round(100 * float((g["label"] == l).mean()), 1)
               for l in CANONICAL_LABELS},
            "pct_high_confidence": round(100 * float((g["confidence"] == "High").mean()), 1),
            "median_lead_time_s": round(float(lead.median()), 1) if len(lead) else None,
        })
    return pd.DataFrame(rows).sort_values(["pct_agree", "annotator"]).reset_index(drop=True)


def prior_check(pairs):
    """Existing resolution/label vs the round-3 majority, for pairs with >= 2 ratings."""
    rows = []
    for (res, lab), g in pairs[pairs["n_annotators"] >= 2].groupby(
            ["prior_resolution", "prior_label"], sort=True):
        maj = g["majority_label"]
        rows.append({"prior_resolution": res, "prior_label": lab or "(none)", "n_pairs": len(g),
                     **{f"round3_{l}": int((maj == l).sum()) for l in CANONICAL_LABELS},
                     "round3_no_majority": int((maj == "").sum())})
    return pd.DataFrame(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--round", default="round_3")
    p.add_argument("--final-labels", default="rounds/round_2/consolidated/labels_after_round2.csv")
    p.add_argument("--n-boot", type=int, default=2000)
    args = p.parse_args()

    rd = Path("rounds") / args.round
    out = rd / "analysis"
    out.mkdir(parents=True, exist_ok=True)

    df, prov = load_annotations(rd / "annotations")
    manifest = {m["pair_uid"]: m for m in json.loads(
        (rd / "manifest.json").read_text(encoding="utf-8"))}
    final = pd.read_csv(args.final_labels, keep_default_na=False).set_index("pair_uid")

    assigned = {(u, a) for u, m in manifest.items() for a in m["round3_annotators"]}
    done = set(zip(df["pair_uid"], df["annotator"]))
    if done - assigned:
        sys.exit(f"{len(done - assigned)} annotation(s) not in the manifest, "
                 f"e.g. {sorted(done - assigned)[:3]}")
    missing = Counter(a for _, a in assigned - done)

    cov = df.groupby("pair_uid").size().reindex(list(manifest), fill_value=0)
    multi = df[df["pair_uid"].isin(cov[cov >= 2].index)]
    r2 = {u for u, m in manifest.items() if m["in_round2"]}

    pairs = pair_table(df, manifest, final)
    rp = rating_pairs(multi)
    labels = label_specific(multi)
    conf = by_confidence(rp)
    anns = per_annotator(df, rp)
    prior = prior_check(pairs)

    # Round 1's label is one more independent rating of the same randomly chosen pairs.
    r1 = pairs.loc[pairs["round1_label"] != "", ["pair_uid", "round1_label"]].rename(
        columns={"round1_label": "label"}).assign(annotator="(round 1)")
    pooled = pd.concat([df[["pair_uid", "annotator", "label"]], r1])

    subsets = {
        "all": multi,
        "triple_coverage_only": df[df["pair_uid"].isin(cov[cov >= 3].index)],
        "settled_in_round1": multi[~multi["pair_uid"].isin(r2)],
        "hard_sent_to_round2": multi[multi["pair_uid"].isin(r2)],
        "pooled_with_round1_label": pooled,
    }
    metrics = {s: {t: score(d, t, args.n_boot) for t in TREATMENTS}
               for s, d in subsets.items()}

    strata = pd.DataFrame([
        {"subset": s, "unclear_treatment": t,
         **{k: (f"{v[0]}..{v[1]}" if isinstance(v, list) else v) for k, v in m.items()}}
        for s, ts in metrics.items() for t, m in ts.items()])

    # Are the labels accepted from a single round-1 annotator right?
    chk = pairs[(pairs["prior_resolution"] == "round1_confident") & (pairs["n_annotators"] >= 2)]
    n = len(chk)
    n_conf = int((chk["majority_label"] == chk["prior_label"]).sum())
    flip = (chk["majority_label"].isin(["Same", "Different"])
            & (chk["majority_label"] != chk["prior_label"]))
    n_flip = int(flip.sum())
    round1_validation = {
        "n_pairs_checked": n,
        "confirmed": n_conf, "confirmed_rate_ci95": wilson(n_conf, n),
        "overturned": n_flip, "overturned_rate_ci95": wilson(n_flip, n),
        "majority_unclear": int((chk["majority_label"] == "Unclear").sum()),
        "no_majority": int((chk["majority_label"] == "").sum()),
        "overturned_pair_uids": sorted(chk.loc[flip, "pair_uid"]),
    }

    queue = pairs[(pairs["n_annotators"] >= 2) & (
        pairs["agreement_type"].ne(AGREE) | pairs["pair_uid"].isin(
            round1_validation["overturned_pair_uids"]))].copy()
    queue["_o"] = queue["agreement_type"].map({HARD: 0, SOFT: 1, AGREE: 2})
    queue = queue.sort_values(["_o", "pair_uid"]).drop(columns="_o")

    pairs.to_csv(out / "pair_consensus.csv", index=False)
    strata.to_csv(out / "agreement_by_stratum.csv", index=False)
    labels.to_csv(out / "label_specific_agreement.csv", index=False)
    conf.to_csv(out / "agreement_by_confidence.csv", index=False)
    anns.to_csv(out / "per_annotator_agreement.csv", index=False)
    prior.to_csv(out / "prior_vs_round3.csv", index=False)
    queue.to_csv(out / "adjudication_queue.csv", index=False)

    outcomes = {f"{k}_ratings": {
        "n_pairs": int((pairs["n_annotators"] == k).sum()),
        **{t: int(((pairs["n_annotators"] == k) & (pairs["agreement_type"] == t)).sum())
           for t in (AGREE, SOFT, HARD)},
        "has_majority": int(((pairs["n_annotators"] == k)
                             & (pairs["majority_label"] != "")).sum()),
    } for k in (2, 3)}
    summary = {
        "script": "analysis/analyze_round3.py", "script_version": SCRIPT_VERSION,
        "round": args.round, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(), "input_files": prov,
        "final_labels_sha256": sha256_of(Path(args.final_labels)),
        "complete": not missing,
        "n_assignments": len(assigned), "n_annotations": len(df),
        "missing_by_annotator": dict(sorted(missing.items())),
        "coverage": {str(k): int(v) for k, v in cov.value_counts().sort_index().items()},
        "bootstrap": {"n": args.n_boot, "seed": SEED, "unit": "pair"},
        "outcomes": outcomes, "agreement_metrics": metrics,
        "round1_validation": round1_validation,
        "n_adjudication_queue": len(queue),
    }
    (out / "agreement_metrics.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    def table(d):
        d = d.astype(str)
        return "\n".join(["| " + " | ".join(d.columns) + " |", "|" + "---|" * d.shape[1]]
                         + ["| " + " | ".join(r) + " |" for r in d.to_numpy()])

    v = round1_validation
    status = ("Complete." if not missing else
              f"**PROVISIONAL: {len(df)} of {len(assigned)} annotations.** Missing: "
              + ", ".join(f"{a} ({k})" for a, k in sorted(missing.items())))
    report = "\n\n".join([
        f"# Round `{args.round}`: inter-annotator agreement", status,
        f"Pairs by number of ratings: {summary['coverage']}",
        "## Agreement (95% bootstrap CI over pairs)", table(strata),
        "## Pair outcomes", table(pd.DataFrame(outcomes).T.rename_axis("coverage").reset_index()),
        "## Agreement per label", table(labels),
        "## Agreement by confidence (rating pairs)", table(conf),
        "## Existing label vs round-3 majority", table(prior),
        f"Single-annotator round-1 labels checked: {n}. Confirmed {n_conf}, overturned {n_flip}, "
        f"majority Unclear {v['majority_unclear']}, no majority {v['no_majority']}.",
        "## Per annotator", table(anns),
        "_Generated by `analysis/analyze_round3.py`._"])
    (out / "AGREEMENT_REPORT.md").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
