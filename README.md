# Software identity resolution — Label Studio annotation

## Objective

The Software Observatory aggregates research-software metadata from many sources (BioConda, bio.tools,
Galaxy, and more). The same tool often appears under slightly different names or records across sources,
and an automated de-duplication step can only go so far: it produces **conflict blocks** — groups of
records it *suspects* are the same tool but cannot confidently resolve.

This repo turns those ambiguous cases into a **human annotation task** and manages its results. It builds
side-by-side HTML panels from two software metadata records and presents them in
[Label Studio](https://labelstudio-inb.bsc.es), where annotators judge whether the two records refer to
the **same software** (*Same / Different / Unclear*, with a confidence level). The resulting labels become
the ground truth used to correct and improve identity resolution upstream.

Annotation runs in **rounds**: a pilot (to teach annotators the task), then round 1 over the full set of
pairs, then further rounds that re-annotate targeted subsets based on prior results — e.g. every pair
marked *Unclear*, or where annotators disagreed. The repo is organized so each round is a self-contained
unit (its input tasks, raw annotations, and analysis live together under `rounds/<round>/`).

## Pipeline

The flow is deliberately two-staged so the database is hit only once and everything downstream is
reproducible and offline. Run both scripts from the repo root.

1. **`build_enriched_pairs.py`** *(online — needs MongoDB)* — reads a conflict-blocks file, fetches full
   metadata from MongoDB, expands each conflict into disambiguation pairs (`pairing.build_pairs`), fixes
   Galaxy links, and writes a shared pairs file. **This is the only step that touches the database.**
   ```bash
   python build_enriched_pairs.py \
       --conflicts data/conflicts.20260421T111602Z-8d84134d-manual_group_correction.json \
       --output data/enriched_pairs.json
   ```

2. **`generate_tasks.py`** *(offline)* — loads an enriched-pairs file, renders each pair to HTML with the
   Jinja2 template `pair_panels.html.j2`, assigns each pair to exactly one annotator (load-balanced,
   `random.seed(42)` for reproducibility), and writes per-annotator task chunks plus a manifest under
   `rounds/<round>/`.
   ```bash
   python generate_tasks.py --pairs data/enriched_pairs.14052026.json --round round_1
   # optional: --sample-size N   --chunk-size 30
   ```
   Outputs:
   - `rounds/<round>/tasks/tasks_<annotator>_part_NN.json` — Label Studio import files
   - `rounds/<round>/manifest.json` — full pair→annotator assignment record (with itemA/itemB)

   The annotator list is hardcoded in the `__main__` block of `generate_tasks.py`; edit it there.

3. **Label Studio** — set the project labeling interface from `labelstudio_config.html` (asks
   *Same / Different / Unclear* + *Confidence High/Medium/Low* + a notes box), then import the task files.
   Each task's `data.html` is displayed via a `HyperText` tag.

4. **`analysis/analyze_round.py`** *(offline)* — analyzes a completed round's annotations into
   auditable, reproducible tables, plots, and a re-annotation set for the next round. See "Analysis" below.
   ```bash
   python analysis/analyze_round.py --round round_1
   ```

## Repository layout

The active pipeline code lives at the repo root; cross-round source data lives in `data/`; each
annotation round is a self-contained folder under `rounds/`; and superseded one-off scripts are kept
out of the way in `archive/`.

```
build_enriched_pairs.py  generate_tasks.py     # the pipeline (run from root)
pairing.py utils.py metadata.py database_entries.py
pair_panels.html.j2  labelstudio_config.html
software_instance/   db/                        # shared model + MongoDB packages
analysis/                                       # annotation analysis scripts
data/                                           # shared, cross-round source data
  conflict_blocks_*.json  conflicts.*.json  enriched_pairs.*.json
rounds/                                         # per-round artifacts
  pilot/   {tasks, annotations, analysis}
  round_1/ {tasks, annotations, analysis} + manifest.json
  round_N/ ...                                  # future rounds
archive/                                        # superseded one-off scripts & previews
```


## Setup

```bash
pip install -r requirements.txt
```

`build_enriched_pairs.py` connects to MongoDB via `db/mongo/mongo_adapter.py`, which reads credentials
from an **external** `.env` (path hardcoded in that file) and expects an SSH tunnel to the Mongo host on
`127.0.0.1:27018`. Task generation and analysis need no database.

## Analysis

`analysis/analyze_round.py --round <round>` reads every Label Studio export under
`rounds/<round>/annotations/`, normalizes the labels, and writes everything to
`rounds/<round>/analysis/`. It is deterministic (reruns produce byte-identical CSVs) and records
provenance for auditability. Outputs:

- **Tables** — `annotations_long.csv` (one row per pair×annotator), `label_distribution.csv`,
  `confidence_distribution.csv`, `label_by_confidence.csv`, `per_annotator_summary.csv`,
  `lead_time_by_label.csv`, `conflict_summary.csv`.
- **Re-annotation set** — `reannotate_candidates.csv`: the pairs to carry into the next round,
  each tagged with a `reason` (`unclear`, `low_confidence`, or both). This is the bridge between rounds.
- **Provenance** — `run_summary.json` (input files + SHA-256, counts, distributions, git commit, UTC
  timestamp) and a human-readable `REPORT.md`.
- **Plots** — label/confidence distributions, per-annotator label mix, lead time by label
  (`--no-plots` to skip).

Round 1 is **single-coverage** (each pair → exactly one annotator), so inter-annotator agreement does
not apply; the script reports coverage and only computes agreement when a pair has more than one
annotator. Detailed agreement for multi-coverage data (Krippendorff/Gwet, confusion vs. adjudications)
lives in `analysis/agreement.py`.

The pilot used a different export schema (a single project, many annotators per task, `Yes/No/Unsure`,
no `pair_uid`); it is analyzed by the pilot-specific `analysis/parse_annotations.py`, `plots.py`, and
`agreement.py` (`analyze_round.py` exits with a pointer if run against it).

## Task JSON shape

```json
{
  "id": "f6a24b9e-1234-4e7c-a89b-9db8fa04aabb",
  "data": {
    "pair_uid": "block-42__pair_1",
    "conflict_id": "block-42",
    "annotator": "EVA MARTIN DEL PICO",
    "html": "<div>…rendered HTML for pair A/B…</div>"
  }
}
```
