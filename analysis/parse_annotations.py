# parse_pilot_json.py
# -------------------
# Parse Label Studio–style JSON into tidy tables for metrics.
# Works with your file: project-2-at-2025-11-11-16-45-c4464672.json

import json
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime

# ====== CONFIG ======
INPUT_JSON = "rounds/pilot/annotations/project-2-at-2025-11-11-16-45-c4464672.json"
OUT_DIR = Path("rounds/pilot/analysis")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ====== HELPERS ======
LABEL_NORMALIZE = {
    "yes": "Yes", "true":"Yes", "1":"Yes",
    "no": "No", "false":"No", "0":"No",
    "unsure": "Unsure", "unknown":"Unsure", "maybe":"Unsure", "idk":"Unsure"
}

def to_dt(s):
    if not s:
        return pd.NaT
    try:
        return pd.to_datetime(s, utc=True)
    except Exception:
        return pd.NaT

def extract_label(result_list):
    """
    From an annotation's 'result' list, extract:
      - label (from 'choices' where from_name == 'same_software')
      - notes (from 'textarea' where from_name == 'notes')
    Returns (label, notes) or (None, None) if missing.
    """
    label, notes = None, None
    for r in result_list or []:
        rtype = r.get("type")
        fname = r.get("from_name")
        val = r.get("value", {})
        if rtype == "choices" and fname == "same_software":
            ch = val.get("choices", [])
            if ch:
                label = ch[0]
        elif rtype == "textarea" and fname == "notes":
            txt = val.get("text", [])
            if txt:
                notes = txt[0]
    return label, notes

def norm_label(x):
    if x is None:
        return None
    s = str(x).strip()
    low = s.lower()
    return LABEL_NORMALIZE.get(low, s)

# ====== LOAD ======
with open(INPUT_JSON, "r", encoding="utf-8") as f:
    data = json.load(f)

# Expect `data` to be a list of task dicts
if not isinstance(data, list):
    raise ValueError("Expected a list of task objects at top level.")

# ====== PARSE TASK-LEVEL ======
tasks_rows = []
ann_rows = []

for t in data:
    task_id = t.get("id")
    d = t.get("data", {}) or {}
    conflict_id = d.get("conflict_id")
    created_at = to_dt(t.get("created_at"))
    updated_at = to_dt(t.get("updated_at"))
    total_annotations = t.get("total_annotations")
    inner_id = t.get("inner_id")

    tasks_rows.append({
        "task_id": task_id,
        "conflict_id": conflict_id,
        "created_at": created_at,
        "updated_at": updated_at,
        "total_annotations": total_annotations,
        "inner_id": inner_id
    })

    # Parse each completed annotation on this task
    for a in t.get("annotations", []) or []:
        ann_id = a.get("id")
        annotator = a.get("completed_by")  # numeric user id
        ann_created = to_dt(a.get("created_at"))
        ann_updated = to_dt(a.get("updated_at"))
        lead_time = a.get("lead_time")
        result_list = a.get("result", []) or []
        result_count = a.get("result_count")

        label_raw, notes = extract_label(result_list)
        label_norm = norm_label(label_raw)

        ann_rows.append({
            "task_id": task_id,
            "conflict_id": conflict_id,
            "annotation_id": ann_id,
            "annotator": annotator,
            "label_raw": label_raw,
            "label": label_norm,
            "notes": notes,
            "lead_time": lead_time,
            "created_at": ann_created,
            "updated_at": ann_updated,
            "result_count": result_count
        })

df_tasks = pd.DataFrame(tasks_rows).sort_values("task_id").reset_index(drop=True)
df_ann = pd.DataFrame(ann_rows).sort_values(["task_id","annotation_id"]).reset_index(drop=True)

# ====== BASIC CHECKS ======
n_tasks = df_tasks["task_id"].nunique()
n_conflicts = df_tasks["conflict_id"].nunique()
n_ann = len(df_ann)
n_annotators = df_ann["annotator"].nunique()

print(f"Tasks: {n_tasks} | Conflicts: {n_conflicts} | Annotations: {n_ann} | Annotators: {n_annotators}")

# ====== METRICS-READY TABLES ======

# 1) Per-item label distribution (long -> wide)
labels_by_task = (
    df_ann
      .groupby(["task_id","conflict_id","label"], dropna=False)
      .size().rename("count").reset_index()
)

labels_wide = (
    labels_by_task
      .pivot_table(index=["task_id","conflict_id"], columns="label", values="count", aggfunc="sum", fill_value=0)
      .reset_index()
)

# Majority label & share
def majority_label_share(row):
    label_cols = [c for c in row.index if c not in ("task_id","conflict_id")]
    counts = row[label_cols].astype(int)
    total = counts.sum()
    if total == 0:
        return pd.Series({"majority_label": None, "majority_share": np.nan, "n_labels": 0})
    top_idx = counts.values.argmax()
    return pd.Series({
        "majority_label": label_cols[top_idx],
        "majority_share": counts.iloc[top_idx] / total,
        "n_labels": int(total)
    })

maj = labels_wide.apply(majority_label_share, axis=1)
items_summary = pd.concat([labels_wide, maj], axis=1)

# 2) Per-annotator counts and label mix
per_annotator_counts = (
    df_ann.groupby("annotator").size().rename("n_labels").reset_index()
)

per_annotator_label_mix = (
    df_ann.pivot_table(index="annotator", columns="label",
                       values="annotation_id", aggfunc="count", fill_value=0)
           .reset_index()
)

# 3) Lead time summaries
df_ann["lead_time"] = pd.to_numeric(df_ann["lead_time"], errors="coerce")
lead_overall = df_ann["lead_time"].describe(percentiles=[0.5, 0.9, 0.95]).to_frame("overall")
lead_by_label = df_ann.groupby("label")["lead_time"].describe(percentiles=[0.5, 0.9]).T

# ====== SAVE OUTPUTS ======
df_tasks.to_csv(OUT_DIR / "tasks.csv", index=False)
df_ann.to_csv(OUT_DIR / "annotations_long.csv", index=False)
labels_by_task.to_csv(OUT_DIR / "labels_by_task_long.csv", index=False)
items_summary.to_csv(OUT_DIR / "items_summary.csv", index=False)
per_annotator_counts.to_csv(OUT_DIR / "per_annotator_counts.csv", index=False)
per_annotator_label_mix.to_csv(OUT_DIR / "per_annotator_label_mix.csv", index=False)
lead_overall.reset_index().rename(columns={"index":"stat"}).to_csv(OUT_DIR / "lead_time_overall.csv", index=False)
lead_by_label.reset_index().rename(columns={"index":"stat"}).to_csv(OUT_DIR / "lead_time_by_label.csv", index=False)

print(f"Saved to: {OUT_DIR.resolve()}")
print("\nPreview: items_summary (head)")
#print(items_summary.head())
print(items_summary)

# ====== WHAT YOU CAN DO NEXT (after adjudication) ======
# - Compute per-annotator confusion matrices using adjudicated true labels per task.
# - Compute Krippendorff’s alpha / Gwet’s AC1 across annotators on 'label'.
# - Run bootstrap over tasks on 'items_summary' to get CIs for majority_share.


