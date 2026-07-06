# pilot_end_to_end.py (Jupyter-friendly single cell)
# --------------------------------------------------
# Parse your pilot JSON -> tidy tables -> (optionally) merge adjudications ->
# per-annotator confusion matrices, CIs, pooled matrix, agreement metrics, and DS posteriors.

import json, io, math
import pandas as pd
import numpy as np
from pathlib import Path

# ====== CONFIG ======
INPUT_JSON = "rounds/pilot/annotations/project-2-at-2025-11-11-16-45-c4464672.json"   # set to your uploaded JSON
ADJUDICATIONS_PATH = None  # e.g., "adjudications.csv" with columns: conflict_id,true_label
OUT_DIR = Path("rounds/pilot/analysis")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ====== NORMALIZATION ======
LABEL_NORMALIZE = {
    "yes": "Yes", "true":"Yes", "1":"Yes",
    "no":"No", "false":"No", "0":"No",
    "unsure":"Unsure", "unknown":"Unsure", "maybe":"Unsure", "idk":"Unsure"
}
CANON_LABELS = ["Yes","No","Unsure"]  # order used in confusion matrices

def norm_label(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    s = str(x).strip()
    low = s.lower()
    return LABEL_NORMALIZE.get(low, s)

def to_dt(s):
    if not s or (isinstance(s, float) and np.isnan(s)):
        return pd.NaT
    try:
        return pd.to_datetime(s, utc=True)
    except Exception:
        return pd.NaT

# ====== JSON PARSE ======
def extract_label(result_list):
    """Pull ('same_software' choice, 'notes') from a Label Studio-like result list."""
    label, notes = None, None
    for r in result_list or []:
        rtype = r.get("type")
        fname = r.get("from_name")
        val = r.get("value", {}) or {}
        if rtype == "choices" and fname == "same_software":
            ch = val.get("choices", []) or []
            if ch: label = ch[0]
        elif rtype == "textarea" and fname == "notes":
            txt = val.get("text", []) or []
            if txt: notes = txt[0]
    return label, notes

with open(INPUT_JSON, "r", encoding="utf-8") as f:
    data = json.load(f)
if not isinstance(data, list):
    raise ValueError("Top-level JSON must be a list of task objects.")

tasks_rows, ann_rows = [], []
for t in data:
    task_id = t.get("id")
    d = t.get("data", {}) or {}
    conflict_id = d.get("conflict_id")
    tasks_rows.append({
        "task_id": task_id,
        "conflict_id": conflict_id,
        "created_at": to_dt(t.get("created_at")),
        "updated_at": to_dt(t.get("updated_at")),
        "total_annotations": t.get("total_annotations"),
        "inner_id": t.get("inner_id")
    })
    for a in t.get("annotations", []) or []:
        label_raw, notes = extract_label(a.get("result", []) or [])
        ann_rows.append({
            "task_id": task_id,
            "conflict_id": conflict_id,
            "annotation_id": a.get("id"),
            "annotator": a.get("completed_by"),
            "label_raw": label_raw,
            "label": norm_label(label_raw),
            "notes": notes,
            "lead_time": pd.to_numeric(a.get("lead_time"), errors="coerce"),
            "created_at": to_dt(a.get("created_at")),
            "updated_at": to_dt(a.get("updated_at")),
        })

df_tasks = pd.DataFrame(tasks_rows).sort_values("task_id").reset_index(drop=True)
df_ann   = pd.DataFrame(ann_rows).sort_values(["task_id","annotation_id"]).reset_index(drop=True)

# Basic saves (pre-adjudication)
df_tasks.to_csv(OUT_DIR/"tasks.csv", index=False)
df_ann.to_csv(OUT_DIR/"annotations_long.csv", index=False)

# ====== PRE-ADJUDICATION SUMMARIES ======
labels_by_task = (
    df_ann.groupby(["task_id","conflict_id","label"], dropna=False)
          .size().rename("count").reset_index()
)
labels_wide = (
    labels_by_task.pivot_table(index=["task_id","conflict_id"],
                               columns="label", values="count",
                               aggfunc="sum", fill_value=0)
                 .reset_index()
)
def _majority(row):
    label_cols = [c for c in row.index if c not in ("task_id","conflict_id")]
    counts = row[label_cols].astype(int)
    tot = counts.sum()
    if tot == 0:
        return pd.Series({"majority_label": None, "majority_share": np.nan, "n_labels": 0})
    top_idx = counts.values.argmax()
    return pd.Series({
        "majority_label": label_cols[top_idx],
        "majority_share": counts.iloc[top_idx]/tot,
        "n_labels": int(tot)
    })

items_summary = pd.concat([labels_wide, labels_wide.apply(_majority, axis=1)], axis=1)

per_annotator_counts = df_ann.groupby("annotator").size().rename("n_labels").reset_index()
per_annotator_label_mix = (
    df_ann.pivot_table(index="annotator", columns="label",
                       values="annotation_id", aggfunc="count", fill_value=0).reset_index()
)

# Save pre-adjudication outputs
labels_by_task.to_csv(OUT_DIR/"labels_by_task_long.csv", index=False)
items_summary.to_csv(OUT_DIR/"items_summary.csv", index=False)
per_annotator_counts.to_csv(OUT_DIR/"per_annotator_counts.csv", index=False)
per_annotator_label_mix.to_csv(OUT_DIR/"per_annotator_label_mix.csv", index=False)

print(f"Parsed: tasks={df_tasks['task_id'].nunique()}  conflicts={df_tasks['conflict_id'].nunique()}  annotations={len(df_ann)}  annotators={df_ann['annotator'].nunique()}")

# ====== AGREEMENT METRICS (no truth needed) ======
# Build item x annotator matrix of labels (nominal). We'll map labels to ints for stats.
LABEL_TO_INT = {lab:i for i,lab in enumerate(CANON_LABELS, start=1)}  # Yes=1, No=2, Unsure=3
def map_label_int(x): return LABEL_TO_INT.get(x, 0)  # 0 for missing

mat = df_ann.pivot_table(index="task_id", columns="annotator", values="label", aggfunc=lambda x: x.iloc[0] if len(x)>0 else None)
mat_int = mat.applymap(map_label_int)

def krippendorff_alpha_nominal(M):
    """
    M: items x annotators integer matrix with 0 for missing.
    Implementation for nominal metric.
    """
    A = np.asarray(M, dtype=int)
    # mask missing
    mask = A>0
    n_i = mask.sum(axis=1)
    # Items with fewer than 2 ratings are ignored
    valid = n_i >= 2
    A = A[valid]; mask = mask[valid]; n_i = n_i[valid]
    if A.size == 0 or len(A)==0:
        return np.nan
    # observed disagreement Do
    Do_num, Do_den = 0.0, 0.0
    for i,row in enumerate(A):
        vals = row[mask[i]]
        if len(vals) < 2: continue
        # pairwise mismatch count
        m = len(vals)
        # For nominal: distance = 1 if different else 0
        # Number of disagreeing pairs = total pairs - agreeing pairs
        counts = pd.Series(vals).value_counts()
        agree_pairs = (counts*(counts-1)).sum()
        total_pairs = m*(m-1)
        disagree_pairs = total_pairs - agree_pairs
        Do_num += disagree_pairs / total_pairs if total_pairs>0 else 0
        Do_den += 1
    Do = Do_num / Do_den if Do_den>0 else np.nan

    # expected disagreement De (by label prevalence)
    vals_all = A[mask]
    counts_all = pd.Series(vals_all).value_counts()
    N = counts_all.sum()
    if N <= 1:
        return np.nan
    p = counts_all / N
    De = 1 - (p**2).sum()
    if De == 0:
        return 1.0  # perfect agreement
    return 1 - Do/De

def gwet_ac1_nominal(M):
    """
    Simple Gwet's AC1 for multiple raters nominal.
    M: items x annotators integer matrix with 0 for missing.
    """
    A = np.asarray(M, dtype=int)
    mask = A>0
    n_i = mask.sum(axis=1)
    valid = n_i >= 2
    A = A[valid]; mask = mask[valid]; n_i = n_i[valid]
    if A.size == 0 or len(A)==0:
        return np.nan
    # per-item agreement proportion
    P_i = []
    for i,row in enumerate(A):
        vals = row[mask[i]]
        m = len(vals)
        if m<2: continue
        counts = pd.Series(vals).value_counts()
        agree_pairs = (counts*(counts-1)).sum()
        total_pairs = m*(m-1)
        P_i.append(agree_pairs/total_pairs if total_pairs>0 else np.nan)
    Pbar = np.nanmean(P_i) if len(P_i)>0 else np.nan
    # expected chance using overall prevalence
    vals_all = A[mask]
    p = pd.Series(vals_all).value_counts(normalize=True)
    Pe = (p*(1-p)).sum()*2 + (p**2).sum() - (p**2).sum()  # simplify:
    # For AC1 nominal, chance agreement: Pe = sum_k p_k*(1-p_k)
    Pe = (p*(1-p)).sum()
    if (1-Pe)==0:
        return np.nan
    return (Pbar - Pe)/(1 - Pe)

alpha = krippendorff_alpha_nominal(mat_int)
ac1   = gwet_ac1_nominal(mat_int)
pd.DataFrame({"metric":["Krippendorff_alpha","Gwet_AC1"], "estimate":[alpha, ac1]}).to_csv(OUT_DIR/"agreement_metrics.csv", index=False)

print(f"Agreement (nominal): Krippendorff α={alpha:.3f} | Gwet AC1={ac1:.3f}")

# ====== LOAD ADJUDICATIONS (OPTIONAL NOW; REQUIRED FOR CONFUSION MATRICES) ======
df_truth = None
if ADJUDICATIONS_PATH:
    sep = "\t" if ADJUDICATIONS_PATH.lower().endswith((".tsv",".txt")) else ","
    df_truth = pd.read_csv(ADJUDICATIONS_PATH, sep=sep, dtype=str)
    df_truth.columns = [c.strip() for c in df_truth.columns]
    # required columns: conflict_id, true_label
    need = {"conflict_id","true_label"}
    if not need.issubset(set(df_truth.columns)):
        raise ValueError(f"Adjudications file must have columns {need}")
    df_truth["conflict_id"] = df_truth["conflict_id"].astype(str)
    df_truth["true_label"]  = df_truth["true_label"].map(norm_label)
    df_truth.to_csv(OUT_DIR/"adjudications_clean.csv", index=False)
    print(f"Loaded adjudications: {len(df_truth)} rows")

# ====== CONFUSION MATRICES (IF TRUTH AVAILABLE) ======
def dirichlet_smooth_counts(row_counts, beta0=1.0):
    # row_counts: Series indexed by CANON_LABELS (predicted), integer counts for a fixed true class.
    arr = np.array([row_counts.get(lbl, 0) for lbl in CANON_LABELS], dtype=float)
    arr += beta0
    return arr / arr.sum()

def compute_confusion_matrices(df_ann, df_truth, beta0=1.0):
    """
    Returns:
      df_conf_long: columns [annotator, true, pred, prob, n_true]
      df_conf_diag_ci: Wilson 95% CIs for diagonal per annotator x class
      df_conf_wide: per-annotator wide matrix (rows=annotator x true class, cols=pred labels)
      pooled: pooled (group-level) matrix (rows=true, cols=pred)
    """
    # merge truth on conflict_id
    dfm = df_ann.merge(df_truth[["conflict_id","true_label"]],
                       on="conflict_id", how="inner")
    dfm["true_label"] = dfm["true_label"].map(norm_label)
    dfm["label"] = dfm["label"].map(norm_label)
    # Count per annotator, per true class, predicted label
    counts = (
        dfm.groupby(["annotator","true_label","label"])
           .size().rename("n").reset_index()
    )
    # total per annotator x true
    totals = counts.groupby(["annotator","true_label"])["n"].sum().rename("n_true").reset_index()
    counts = counts.merge(totals, on=["annotator","true_label"], how="left")
    # smooth row-wise
    rows = []
    for (ann, tru), sub in counts.groupby(["annotator","true_label"]):
        row_counts = sub.set_index("label")["n"]
        probs = dirichlet_smooth_counts(row_counts, beta0=beta0)
        for pred, p in zip(CANON_LABELS, probs):
            rows.append({"annotator":ann, "true":tru, "pred":pred,
                         "prob":p, "n_true":int(sub["n_true"].iloc[0])})
    df_conf_long = pd.DataFrame(rows)
    # wide
    df_conf_wide = df_conf_long.pivot_table(index=["annotator","true"], columns="pred", values="prob").reset_index()

    # pooled/group-level confusion (merge over annotators before smoothing)
    gcounts = (
        dfm.groupby(["true_label","label"]).size().rename("n").reset_index()
    )
    gtotals = gcounts.groupby("true_label")["n"].sum().rename("n_true").reset_index()
    gcounts = gcounts.merge(gtotals, on="true_label")
    grew = []
    for tru, sub in gcounts.groupby("true_label"):
        row_counts = sub.set_index("label")["n"]
        probs = dirichlet_smooth_counts(row_counts, beta0=beta0)
        for pred, p in zip(CANON_LABELS, probs):
            grew.append({"true":tru, "pred":pred, "prob":p, "n_true":int(sub["n_true"].iloc[0])})
    pooled = pd.DataFrame(grew).pivot_table(index="true", columns="pred", values="prob")

    # Wilson CI for diagonals per annotator x true class (unsmoothed counts-based CI)
    def wilson_ci(x, n, z=1.96):
        if n == 0: return (np.nan, np.nan)
        p = x / n
        denom = 1 + z*z/n
        center = (p + z*z/(2*n)) / denom
        half = (z*math.sqrt((p*(1-p)+z*z/(4*n))/n)) / denom
        return (max(0.0, center-half), min(1.0, center+half))

    diag_rows = []
    # Need raw counts matrix (unsmoothed) to compute diag counts
    raw = (
        dfm.groupby(["annotator","true_label","label"]).size().rename("n").reset_index()
    )
    totals_raw = raw.groupby(["annotator","true_label"])["n"].sum().rename("n_true").reset_index()
    raw = raw.merge(totals_raw, on=["annotator","true_label"])
    for (ann, tru), sub in raw.groupby(["annotator","true_label"]):
        n_true = int(sub["n_true"].iloc[0])
        n_diag = int(sub.loc[sub["label"]==tru, "n"].sum()) if tru in sub["label"].values else 0
        lo, hi = wilson_ci(n_diag, n_true)
        diag_rows.append({"annotator":ann, "true":tru, "n_true":n_true, "n_diag":n_diag,
                          "wilson_low":lo, "wilson_high":hi})
    df_conf_diag_ci = pd.DataFrame(diag_rows)

    return df_conf_long, df_conf_diag_ci, df_conf_wide, pooled

df_conf_long = df_conf_diag_ci = df_conf_wide = pooled_conf = None
if df_truth is not None:
    df_conf_long, df_conf_diag_ci, df_conf_wide, pooled_conf = compute_confusion_matrices(df_ann, df_truth, beta0=1.0)
    df_conf_long.to_csv(OUT_DIR/"confusion_long.csv", index=False)
    df_conf_diag_ci.to_csv(OUT_DIR/"confusion_diag_wilson.csv", index=False)
    df_conf_wide.to_csv(OUT_DIR/"confusion_wide.csv", index=False)
    pooled_conf.to_csv(OUT_DIR/"confusion_pooled.csv")

    print("Confusion matrices computed and saved.")
else:
    print("Adjudications not provided yet -> skipping confusion matrices (this is expected).")

# ====== DS POSTERIOR + ADAPTIVE STOPPING (for later use) ======
def ds_item_posterior(votes, annotators, conf_long, priors=None):
    """
    votes: list of labels (e.g., ["Yes","Yes","Unsure"])
    annotators: list of annotator ids corresponding to votes
    conf_long: df_conf_long as returned above (needs columns annotator,true,pred,prob)
    priors: dict like {"Yes":0.5,"No":0.3,"Unsure":0.2} or None (uniform)
    Returns: dict posterior over true classes.
    """
    labs = CANON_LABELS
    if priors is None:
        priors = {k: 1.0/len(labs) for k in labs}
    # Map (annotator,true,pred) -> prob
    key = conf_long.set_index(["annotator","true","pred"])["prob"]
    # accumulate log-likelihoods for stability
    logp = {k: math.log(max(priors.get(k, 1e-12), 1e-12)) for k in labs}
    for v,a in zip(votes, annotators):
        pv = norm_label(v)
        for k in labs:
            p = key.get((a,k,pv), np.nan)
            if np.isnan(p) or p<=0: p = 1e-12
            logp[k] += math.log(p)
    # normalize
    m = max(logp.values())
    expv = {k: math.exp(logp[k]-m) for k in labs}
    Z = sum(expv.values())
    return {k: expv[k]/Z for k in labs}

def adaptive_stop(votes, annotators, conf_long, priors=None, tau=0.90, cap=5):
    """
    Illustrative helper: given sequential votes, decide when to stop.
    Returns: (accepted_label, posterior_dict, n_used)
    """
    for t in range(2, min(len(votes), cap)+1):
        post = ds_item_posterior(votes[:t], annotators[:t], conf_long, priors)
        top = max(post, key=post.get)
        if post[top] >= tau:
            return top, post, t
    # if cap exceeded or not reached tau:
    post = ds_item_posterior(votes[:min(len(votes), cap)], annotators[:min(len(annotators), cap)], conf_long, priors)
    top = max(post, key=post.get)
    return top, post, min(len(votes), cap)

print("Ready. Outputs in:", OUT_DIR.resolve())
print("• Pre-adjudication tables saved. Agreement metrics saved to agreement_metrics.csv.")
print("• Once you have adjudications, set ADJUDICATIONS_PATH and re-run to compute confusion matrices and DS utilities.")