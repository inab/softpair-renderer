# === Pilot plots from JSON (single Jupyter cell) ===
# Set INPUT_JSON to your file path.

import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ---------- CONFIG ----------
INPUT_JSON = "rounds/pilot/annotations/project-2-at-2025-11-11-16-45-c4464672.json"  # <- change if needed
PLOTS_DIR = Path("rounds/pilot/analysis")
PLOTS_DIR.mkdir(parents=True, exist_ok=True)

# ---------- HELPERS ----------
LABEL_NORMALIZE = {
    "yes": "Yes", "true": "Yes", "1": "Yes",
    "no": "No", "false": "No", "0": "No",
    "unsure": "Unsure", "unknown": "Unsure", "maybe": "Unsure", "idk": "Unsure"
}

def norm_label(x):
    if x is None: return None
    s = str(x).strip()
    return LABEL_NORMALIZE.get(s.lower(), s)

def to_dt(s):
    if not s: return pd.NaT
    try: return pd.to_datetime(s, utc=True)
    except Exception: return pd.NaT

def extract_label(result_list):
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

# ---------- LOAD & TIDY ----------
with open(INPUT_JSON, "r", encoding="utf-8") as f:
    data = json.load(f)
if not isinstance(data, list):
    raise ValueError("Top-level JSON must be a list of task objects.")

rows = []
for t in data:
    task_id = t.get("id")
    conflict_id = (t.get("data", {}) or {}).get("conflict_id")
    for a in t.get("annotations", []) or []:
        label_raw, notes = extract_label(a.get("result", []) or [])
        rows.append({
            "task_id": task_id,
            "conflict_id": conflict_id,
            "annotator": a.get("completed_by"),
            "label": norm_label(label_raw),
            "lead_time": pd.to_numeric(a.get("lead_time"), errors="coerce"),
            "created_at": to_dt(a.get("created_at")),
        })

df = pd.DataFrame(rows)
if df.empty:
    raise ValueError("No annotations found in the JSON file.")

# ---------- SUMMARIES ----------
label_counts = (df["label"]
                .value_counts(dropna=False)
                .rename_axis("label")
                .reset_index(name="count"))

labels_by_item = (
    df.groupby(["task_id","conflict_id","label"], dropna=False)
      .size().rename("count").reset_index()
)
labels_wide = (
    labels_by_item.pivot_table(index=["task_id","conflict_id"],
                               columns="label", values="count",
                               aggfunc="sum", fill_value=0)
                 .reset_index()
)

def majority_share_row(row):
    cols = [c for c in row.index if c not in ("task_id","conflict_id")]
    counts = row[cols].astype(int)
    tot = counts.sum()
    return counts.max()/tot if tot else np.nan

maj_df = labels_wide.copy()
maj_df["majority_share"] = labels_wide.apply(majority_share_row, axis=1)

per_annotator = df.groupby("annotator").size().rename("n_labels").reset_index()

lead_by_label = df.dropna(subset=["lead_time"]).groupby("label")["lead_time"]

# ---------- PLOTS ----------
# 1) Overall label distribution
plt.figure()
plt.bar(label_counts["label"].astype(str), label_counts["count"].astype(int))
plt.title("Label distribution (overall)")
plt.xlabel("Label"); plt.ylabel("Count"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "01_label_distribution.png", dpi=150)
plt.show()

# 2) Per-item majority share histogram
plt.figure()
vals = maj_df["majority_share"].dropna().values
bins = np.linspace(0, 1, 11)
plt.hist(vals, bins=bins, edgecolor="black")
plt.title("Per-item majority share (agreement strength)")
plt.xlabel("Majority share"); plt.ylabel("Number of items"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "02_majority_share_hist.png", dpi=150)
plt.show()

# 3) Per-annotator counts
plt.figure()
aa = per_annotator.sort_values("n_labels", ascending=False)
plt.bar(aa["annotator"].astype(str), aa["n_labels"].astype(int))
plt.title("Labels per annotator")
plt.xlabel("Annotator"); plt.ylabel("Count")
plt.xticks(rotation=45, ha="right"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "03_per_annotator_counts.png", dpi=150)
plt.show()

# 4) Lead time by label (boxplot)
plt.figure()
groups = [g.values for _, g in lead_by_label]
labels_order = list(lead_by_label.groups.keys())
plt.boxplot(groups, labels=[str(x) for x in labels_order], showfliers=True)
plt.title("Lead time by label")
plt.xlabel("Label"); plt.ylabel("Lead time (seconds)"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "04_lead_time_by_label_boxplot.png", dpi=150)
plt.show()

# 5) Daily annotations over time (line)
plt.figure()
df_time = df.dropna(subset=["created_at"]).copy()
df_time["day"] = df_time["created_at"].dt.tz_convert(None).dt.date
daily = df_time.groupby("day").size().rename("count").reset_index()
plt.plot(daily["day"], daily["count"])
plt.title("Annotations over time (daily counts)")
plt.xlabel("Day"); plt.ylabel("Annotations")
plt.xticks(rotation=45, ha="right"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "05_annotations_over_time.png", dpi=150)
plt.show()

# (Optional) 6) Stacked bars per conflict (label composition)
plt.figure()
stack = labels_wide.fillna(0).set_index(["task_id","conflict_id"]).copy()
stack = stack[[c for c in stack.columns if c not in ("task_id","conflict_id")]]
stack.plot(kind="bar", stacked=True, legend=True)
plt.title("Per-conflict label composition (stacked)")
plt.xlabel("task_id, conflict_id"); plt.ylabel("Count"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "06_per_conflict_stacked.png", dpi=150)
plt.show()

# (Optional) 7) Annotator 'Unsure' share (bar)
plt.figure()
mix = (df.pivot_table(index="annotator", columns="label", values="task_id",
                      aggfunc="count", fill_value=0))
mix["total"] = mix.sum(axis=1)
mix["unsure_share"] = mix.get("Unsure", 0) / mix["total"]
mix = mix.sort_values("unsure_share", ascending=False)
plt.bar(mix.index.astype(str), mix["unsure_share"].values)
plt.title("Annotator Unsure share")
plt.xlabel("Annotator"); plt.ylabel("Unsure / Total")
plt.xticks(rotation=45, ha="right"); plt.tight_layout()
plt.savefig(PLOTS_DIR / "07_annotator_unsure_share.png", dpi=150)
plt.show()

print("Saved plot files in:", PLOTS_DIR.resolve())