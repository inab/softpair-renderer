#!/usr/bin/env python3
"""
The manual-annotation analysis for the paper.

Reads generated outputs only (never the raw exports) and writes every number the text and the
figures use to ``paper/results.json``, plus ``paper/tables/*.csv`` and ``.tex``.

Agreement is always computed on the annotators' original labels. Annotators are never named: they appear as A01..A16.

Prerequisites: analyze_round.py (rounds 1-3), analyze_agreement.py (round 2), analyze_round3.py,
and consolidate_rounds.py for both the after-round-2 state and ``final_labels/``.

Usage
    python analysis/paper_analysis.py
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analyze_round import CANONICAL_LABELS, CONFIDENCE_ORDER, normalize_label  # noqa: E402
from analyze_round3 import (  # noqa: E402
    SEED, TREATMENTS, label_specific, rating_pairs, score, wilson,
)

# A pairing error created 33 pairs, 30 of them the only pairs of their conflict block. They were
# annotated, then removed from every data file. Kept here so the paper can report the exclusion.
EXCLUDED_PAIRS, EXCLUDED_BLOCKS = 33, 30
PAIRS = "data/enriched_pairs.14052026.json"


def read(path):
    return pd.read_csv(path, keep_default_na=False)


def share(k, n):
    lo, hi = wilson(int(k), int(n))
    return {"k": int(k), "n": int(n), "share": round(k / n, 4) if n else None, "ci95": [lo, hi]}


def has_link(entry):
    d = entry.get("data", entry)
    return bool(d.get("repository") or d.get("webpage"))


def is_galaxy(entry):
    src = entry.get("data", entry).get("source") or []
    return any(s.startswith("galaxy") or s == "toolshed" for s in src)


def load_rounds():
    out = {}
    for i in (1, 2, 3):
        d = read(f"rounds/round_{i}/analysis/annotations_long.csv")
        d["lead_time_s"] = pd.to_numeric(d["lead_time_s"], errors="coerce")
        out[i] = d
    p = read("rounds/pilot/analysis/annotations_long.csv")
    p = p.assign(pair_uid=p["task_id"].astype(str), label=p["label"].map(normalize_label))
    p = (p[p["label"].notna()].sort_values("updated_at")
          .drop_duplicates(["pair_uid", "annotator"], keep="last"))
    return p, out


def label_specific_ci(df, n_boot):
    """Per-label agreement (as in analyze_round3.label_specific) with a bootstrap over pairs."""
    ct = (pd.crosstab(df["pair_uid"], df["label"])
            .reindex(columns=CANONICAL_LABELS, fill_value=0).to_numpy(dtype=float))
    num, den = ct * (ct - 1), ct * (ct.sum(axis=1, keepdims=True) - 1)
    idx = np.random.default_rng(SEED).integers(0, len(ct), (n_boot, len(ct)))
    lo, hi = np.percentile(num[idx].sum(axis=1) / den[idx].sum(axis=1), [2.5, 97.5], axis=0)
    point = num.sum(axis=0) / den.sum(axis=0)
    ref = {r["label"]: r["specific_agreement"] for r in label_specific(df).to_dict("records")}
    out = {}
    for i, l in enumerate(CANONICAL_LABELS):
        assert abs(point[i] - ref[l]) < 1e-3
        out[l] = {"share": round(float(point[i]), 4), "n_labels": int(ct[:, i].sum()),
                  "ci95": [round(float(lo[i]), 4), round(float(hi[i]), 4)]}
    return out


def human_ceiling(r3, n_boot):
    """Each annotator against the other two, on items where those two agree."""
    rows = []
    for uid, g in r3.groupby("pair_uid", sort=True):
        labels = list(g["label"])
        for i, l in enumerate(labels):
            a, b = labels[:i] + labels[i + 1:]
            if a == b:
                rows.append((uid, l, a))
    d = pd.DataFrame(rows, columns=["pair_uid", "label", "reference"])
    out = {}
    for name, sub in (("all_references", d),
                      ("decisive_references", d[d["reference"] != "Unclear"])):
        ok = (sub["label"] == sub["reference"])
        per = ok.groupby(sub["pair_uid"]).agg(["sum", "count"]).to_numpy()
        rng = np.random.default_rng(SEED)
        idx = rng.integers(0, len(per), (n_boot, len(per)))
        boot = per[idx].sum(axis=1)
        lo, hi = np.percentile(boot[:, 0] / boot[:, 1], [2.5, 97.5])
        out[name] = {
            "n_comparisons": len(sub), "n_pairs": len(per), "accuracy": round(float(ok.mean()), 4),
            "ci95": [round(float(lo), 4), round(float(hi), 4)],
            "opposite_label": round(float((~ok & (sub["label"] != "Unclear")
                                           & (sub["reference"] != "Unclear")).mean()), 4),
            "said_unclear": round(float((~ok & (sub["label"] == "Unclear")).mean()), 4),
        }
    return out


def validation(pc, r1):
    """Round-1 labels accepted from one annotator, against the round-3 majority."""
    d = pc[pc["prior_resolution"] == "round1_confident"].merge(
        r1[["pair_uid", "confidence"]], on="pair_uid")
    def tally(g):
        same = g["majority_label"] == g["prior_label"]
        unclear = g["majority_label"] == "Unclear"
        none = g["majority_label"] == ""
        return {"confirmed": share(same.sum(), len(g)),
                "reversed": share((~same & ~unclear & ~none).sum(), len(g)),
                "unclear": share(unclear.sum(), len(g)), "no_majority": share(none.sum(), len(g))}
    return {"overall": tally(d),
            "by_label": {k: tally(g) for k, g in d.groupby("prior_label")},
            "by_confidence": {k: tally(d[d["confidence"] == k]) for k in ("High", "Medium")}}


def difficulty(final, pc, E, r3):
    miss = {u: sum(not has_link(x) for x in E[u]) for u in final["pair_uid"]}
    gal = {u: any(is_galaxy(x) for x in E[u]) for u in final["pair_uid"]}
    f = final.assign(missing=final["pair_uid"].map(miss) > 0, galaxy=final["pair_uid"].map(gal))
    p = pc.assign(missing=pc["pair_uid"].map(miss) > 0, galaxy=pc["pair_uid"].map(gal))
    out = {}
    for name, col in (("link", "missing"), ("galaxy", "galaxy")):
        out[name] = {}
        for v, key in ((False, "no"), (True, "yes")):
            g, h = f[f[col] == v], p[p[col] == v]
            out[name][key] = {
                "n_pairs": len(g),
                "flagged_in_round1": share(g["reannotated"].astype(str).eq("True").sum(), len(g)),
                "round3_n": len(h),
                "round3_unanimous": share((h["agreement_type"] == "agree").sum(), len(h)),
                "round3_soft": share((h["agreement_type"] == "soft_disagree").sum(), len(h)),
                "round3_hard": share((h["agreement_type"] == "hard_disagree").sum(), len(h)),
                "round3_majority": {l: int((h["majority_label"] == l).sum())
                                    for l in CANONICAL_LABELS},
            }
    # Galaxy records rarely carry links; does the source matter once links are present?
    linked = f[~f["missing"]]
    out["galaxy_among_linked"] = {
        k: share(g["reannotated"].astype(str).eq("True").sum(), len(g))
        for k, g in (("no", linked[~linked["galaxy"]]), ("yes", linked[linked["galaxy"]]))}

    rp = rating_pairs(r3)
    rank = {c: i for i, c in enumerate(CONFIDENCE_ORDER)}
    low = pd.Series([max(a, b, key=rank.get) for a, b in zip(rp["conf_a"], rp["conf_b"])])
    out["confidence"] = {c: {"n_rating_pairs": int((low == c).sum()),
                             **{k: round(float((rp["kind"][low == c] == k).mean()), 4)
                                for k in ("agree", "soft_disagree", "hard_disagree")}}
                         for c in CONFIDENCE_ORDER}
    return out


def final_labels():
    f = read("final_labels/final_labels.csv")
    c = read("final_labels/conflict_status.csv")
    lab = f.loc[f["final_label"] != "", "final_label"].value_counts()
    return f, {
        "n_pairs": len(f), "n_labelled": int(lab.sum()),
        "n_unresolved": int((f["final_label"] == "").sum()),
        "n_decisive": int(lab.get("Same", 0) + lab.get("Different", 0)),
        "labels": {l: int(lab.get(l, 0)) for l in CANONICAL_LABELS},
        "resolutions": {k: int(v) for k, v in f["resolution"].value_counts().sort_index().items()},
        "n_blocks": len(c), "n_blocks_resolved": int((c["fully_resolved"].astype(str) == "True").sum()),
    }


def write_table(df, name, caption):
    df.to_csv(f"paper/tables/{name}.csv", index=False)
    tex = df.to_latex(index=False, escape=True, caption=caption, label=f"tab:{name}",
                      column_format="l" + "r" * (df.shape[1] - 1), position="t")
    Path(f"paper/tables/{name}.tex").write_text(tex, encoding="utf-8")


def fmt(m, key):
    lo, hi = m[f"{key}_ci95"]
    return f"{m[key]:.2f} ({lo:.2f}, {hi:.2f})"


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--n-boot", type=int, default=2000)
    args = p.parse_args()
    Path("paper/tables").mkdir(parents=True, exist_ok=True)

    E = json.loads(Path(PAIRS).read_text(encoding="utf-8"))
    pilot, rounds = load_rounds()
    r1, r2, r3 = (rounds[i] for i in (1, 2, 3))
    pc = read("rounds/round_3/analysis/pair_consensus.csv")
    if (pc["n_annotators"] != 3).any():
        sys.exit("Round 3 is incomplete; rerun analyze_round3.py once all exports are in.")
    hard = set(pc.loc[pc["in_round2"].astype(str) == "True", "pair_uid"])

    sets = {"pilot": pilot, "round_2": r2, "round_3": r3,
            "round_3_settled_in_round1": r3[~r3["pair_uid"].isin(hard)],
            "round_3_sent_to_round2": r3[r3["pair_uid"].isin(hard)]}
    agreement = {s: {t: score(d, t, args.n_boot) for t in TREATMENTS} for s, d in sets.items()}

    # The published per-round reports must say the same thing.
    for s, f in (("round_2", "rounds/round_2/analysis/agreement_metrics.json"),
                 ("round_3", "rounds/round_3/analysis/agreement_metrics.json")):
        ref = json.loads(Path(f).read_text())["agreement_metrics"]
        ref = ref["all"] if s == "round_3" else ref
        for t in TREATMENTS:
            for k in ("percent_agreement", "krippendorff_alpha", "gwet_ac1"):
                assert abs(agreement[s][t][k] - ref[t][k]) < 1e-3, (s, t, k)

    final, totals = final_labels()
    assert set(final["pair_uid"]) == set(E)
    r2_pc = read("rounds/round_2/analysis/pair_consensus.csv")
    after_r2 = read("rounds/round_2/consolidated/labels_after_round2.csv")

    names = sorted(set(r3["annotator"]))
    rp = rating_pairs(r3)
    per_ann = pd.DataFrame([{
        "annotator": n,
        "agreement": round(float((rp.loc[(rp["ann_a"] == n) | (rp["ann_b"] == n), "kind"]
                                  == "agree").mean()), 4),
        "unclear_rate": round(float((r3.loc[r3["annotator"] == n, "label"] == "Unclear").mean()), 4),
    } for n in names])

    def info(key, purpose, d):
        t = pd.to_datetime(d["created_at"], utc=True, format="ISO8601")
        lead = "lead_time_s" if "lead_time_s" in d else "lead_time"
        per = d.groupby("pair_uid").size()
        return {"round": key, "purpose": purpose, "pairs": d["pair_uid"].nunique(),
                "annotators": d["annotator"].nunique(),
                "annotators_per_pair": f"{per.min()}" if per.min() == per.max()
                else f"{per.min()}-{per.max()}",
                "annotations": len(d), "first": t.min().strftime("%Y-%m-%d"),
                "last": t.max().strftime("%Y-%m-%d"),
                "median_seconds": round(float(pd.to_numeric(d[lead], errors="coerce").median()), 1)}
    design = [info("Pilot", "Training", pilot),
              info("Round 1", "Label every pair", r1),
              info("Round 2", "Re-annotate unclear or low-confidence pairs", r2),
              info("Round 3", "Random sample for reliability", r3)]

    outcomes = pc["agreement_type"].value_counts()
    val = validation(pc, r1)
    n_r1 = int((after_r2["resolution"] == "round1_confident").sum())
    results = {
        "design": design,
        "flow": {
            "pairs_built": len(E) + EXCLUDED_PAIRS,
            "blocks": totals["n_blocks"] + EXCLUDED_BLOCKS,
            "excluded": EXCLUDED_PAIRS, "pairs": len(E),
            "round1_confident": n_r1,
            "sent_to_round2": int((after_r2["resolution"] != "round1_confident").sum()),
            "round2": {k: int(v) for k, v in r2_pc["agreement_type"].value_counts().items()},
            "round3_pairs": len(pc), "round3_from_settled": len(pc) - len(hard),
            "round3_from_round2": len(hard),
        },
        "agreement": agreement,
        "label_specific": label_specific_ci(r3, args.n_boot),
        "round3_outcomes": {k: share(outcomes.get(k, 0), len(pc))
                            for k in ("agree", "soft_disagree", "hard_disagree")},
        "round3_majority": {l: int((pc["majority_label"] == l).sum()) for l in CANONICAL_LABELS}
        | {"none": int((pc["majority_label"] == "").sum())},
        "round1_validation": val | {"n_round1_confident": n_r1, "expected_reversed": {
            "estimate": round(n_r1 * val["overall"]["reversed"]["share"]),
            "ci95": [round(n_r1 * x) for x in val["overall"]["reversed"]["ci95"]]}},
        "round2_validation": {
            "n": int((pc["prior_resolution"] == "round2_consensus").sum()),
            "confirmed": int(((pc["prior_resolution"] == "round2_consensus")
                              & (pc["majority_label"] == pc["prior_label"])).sum())},
        "difficulty": difficulty(after_r2, pc, E, r3),
        "human_ceiling": human_ceiling(r3, args.n_boot),
        "per_annotator": per_ann.to_dict("records"),
        "final": totals,
        "bootstrap": {"n": args.n_boot, "seed": SEED},
    }
    Path("paper/results.json").write_text(
        json.dumps(results, indent=1, ensure_ascii=False, default=int), encoding="utf-8")

    write_table(pd.DataFrame(design).rename(columns=lambda c: c.replace("_", " ").capitalize()),
                "rounds", f"Annotation rounds. Counts leave out {EXCLUDED_PAIRS} pairs created by a pairing error.")
    label = {"pilot": "Pilot (training)", "round_2": "Round 2 (difficult pairs)",
             "round_3": "Round 3 (random sample)",
             "round_3_settled_in_round1": "  settled in round 1",
             "round_3_sent_to_round2": "  sent to round 2"}
    tname = {"three_label": "Same / Different / Unclear", "unclear_out": "Same / Different only",
             "unclear_merged": "Unclear counted as Different"}
    write_table(pd.DataFrame([{
        "Data": label[s].strip(), "Labels": tname[t], "Pairs": m["n_pairs_scored"],
        "Agreement": fmt(m, "percent_agreement"), "Krippendorff alpha": fmt(m, "krippendorff_alpha"),
        "Gwet AC1": fmt(m, "gwet_ac1")} for s, ts in agreement.items() for t, m in ts.items()]),
        "agreement", "Inter-annotator agreement with 95% bootstrap confidence intervals over pairs.")

    steps = [("round1_confident", "Round 1, one confident annotator"),
             ("round2_consensus", "Round 2, two annotators agreed"),
             ("round3_majority", "Round 3, majority of three"),
             ("unresolved", "Unresolved")]
    rows = []
    for k, text in steps:
        g = final[final["resolution"].str.startswith(k)]
        rows.append({"Settled by": text, "Pairs": len(g),
                     **{l: int((g["final_label"] == l).sum()) for l in CANONICAL_LABELS}})
    rows.append({"Settled by": "Total", "Pairs": len(final), **totals["labels"]})
    write_table(pd.DataFrame(rows), "final_labels", "Final labels by how each pair was settled.")

    rname = {"round1_confident": "Round 1", "round2_consensus": "Round 2",
             "unresolved_soft": "Unresolved", "unresolved_hard": "Unresolved"}
    t = pc.assign(src=pc["prior_resolution"].map(rname),
                  lab=pc["prior_label"].replace("", "none"),
                  maj=pc["majority_label"].replace("", "No majority"))
    ct = (pd.crosstab([t["src"], t["lab"]], t["maj"])
            .reindex(columns=CANONICAL_LABELS + ["No majority"], fill_value=0).reset_index()
            .rename(columns={"src": "Earlier source", "lab": "Earlier label"}))
    ct.columns.name = None
    write_table(ct, "earlier_vs_round3", "Earlier label against the round-3 majority.")

    text = "".join(f.read_text(encoding="utf-8") for f in Path("paper").rglob("*")
                   if f.suffix in (".json", ".csv", ".tex", ".md"))
    # Names live only in the git-ignored key; without it there is nothing to check against.
    key = Path("private/annotator_key.csv")
    real = pd.read_csv(key)["name"].tolist() if key.exists() else []
    leaked = [n for n in real if n.lower() in text.lower()]
    if leaked:
        sys.exit(f"{len(leaked)} annotator name(s) leaked into paper/")
    print(f"paper/results.json and {len(list(Path('paper/tables').glob('*.csv')))} tables written")


if __name__ == "__main__":
    main()
