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

| Round | Pairs | Annotators per pair | Purpose |
|---|---|---|---|
| `pilot` | 27 | 15–17 | Teach the task |
| `round_1` | 1,124 | 1 | Label the full set |
| `round_2` | 294 | 2 | Re-annotate the *Unclear* and low-confidence pairs of round 1 |
| `round_3` | 170 | 3 | Random sample, to measure agreement and check earlier labels |

All rounds are complete. **The final labels are in `final_labels/final_labels.csv`**, one row per pair.

Annotators originally labelled 1,157 pairs. A pairing error had created 33 of them (5 also went to
round 2), and these were removed from the pairs file, tasks, annotations and results of every round.

## Annotator identities

Annotators appear only as codes, `A01` to `A16`, in filenames, data, charts and scripts. A code means
the same person in every round and in the paper. The name-to-code key and the original files with names
are in `private/`, which git ignores: **a fresh clone does not have it, and it must never be committed**.

When adding annotations:

- Generate tasks with codes, not names, in the annotator lists.
- Name each Label Studio export by code, e.g. `A01_round4.json`.
- Check the export for `drafts`. Unsaved drafts carry the annotator's email in `user` and
  `created_username`; replace it with the code.

People named inside the tool metadata (software authors and contacts) are source data and stay as they are.
Commits made before the switch to codes still contain annotator names, so publish from a fresh repository
rather than from this one's history.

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

   **Round 2** (`generate_round2_tasks.py`) reads `rounds/round_1/analysis/reannotate_candidates.csv` and
   gives each pair to two annotators, neither of whom labelled it in round 1.
   ```bash
   python generate_round2_tasks.py
   ```

   **Round 3** (`generate_round3_tasks.py`) samples 170 random pairs and gives each one to three
   different annotators. None of them may have annotated that pair in round 1 or 2. Eight
   pairs under review at the time (`NOT_SAMPLED` in the script) were left out of the sample.
   ```bash
   python generate_round3_tasks.py
   # optional: --n-pairs 170  --annotators-per-pair 3  --chunk-size 40  --seed 42
   ```

3. **Label Studio** — set the project labeling interface from `labelstudio_config.html` (asks
   *Same / Different / Unclear* + *Confidence High/Medium/Low* + a notes box), then import the task files.
   Each task's `data.html` is displayed via a `HyperText` tag.

4. **`analysis/analyze_round.py`** *(offline)* — analyzes a completed round's annotations into
   auditable, reproducible tables, plots, and a re-annotation set for the next round. See "Analysis" below.
   ```bash
   python analysis/analyze_round.py --round round_1
   ```

**The files in `rounds/` are the record of what was annotated.** With the 33 pairs gone, rerunning
`build_enriched_pairs.py` would bring them back, and rerunning the round 1 or round 2 task generation
would assign pairs to different annotators. Round 3 still reproduces its manifest.

## Repository layout

The pipeline code lives at the repo root, cross-round source data in `data/`, and each annotation round
in its own folder under `rounds/`.

```
build_enriched_pairs.py  generate_tasks.py      # the pipeline (run from root)
generate_round2_tasks.py  generate_round3_tasks.py
pairing.py utils.py metadata.py database_entries.py
pair_panels.html.j2  labelstudio_config.html
software_instance/   db/                        # shared model + MongoDB packages
analysis/                                       # annotation analysis scripts
data/                                           # shared, cross-round source data
  conflicts.*.json                              # conflict blocks from the upstream pipeline
  enriched_pairs.*.json                         # the 1,124 pairs with full metadata
rounds/                                         # per-round artifacts
  pilot/   {tasks, annotations, analysis}
  round_1/ round_2/ round_3/  {tasks, annotations, analysis} + manifest.json
    round_2/consolidated/                       # labels as they stood after round 2
final_labels/                                   # FINAL labels, using all three rounds
paper/                                          # results.json, tables, figures and draft text
slides/                                         # round-2 figures and results deck
private/                                        # git-ignored: annotator key and named originals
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
annotator.

### Multi-coverage rounds: agreement

`analysis/analyze_agreement.py --round <round>` describes a round one *pair* at a time rather than one
annotation at a time, which only becomes meaningful once a pair carries more than one annotator. Round 2
is the first such round. It writes into the same `rounds/<round>/analysis/` folder:

- **`pair_consensus.csv`** — one row per pair with both annotators side by side, an `agreement_type`
  (`agree` / `soft_disagree` / `hard_disagree`) and a `consensus_label`, set only when the annotators
  are unanimous.
- **`agreement_metrics.json`** — percent agreement, Krippendorff α and Gwet AC1 under three treatments
  of *Unclear*: kept as its own label, dropped, and merged into *Different*. *Unclear* drives most of
  the disagreement, so a single headline α would misrepresent the round.
- **`label_confusion.csv`**, **`per_annotator_agreement.csv`**, **`round1_vs_round2.csv`** — where the
  labels collide, which annotators run hot or cold, and whether re-annotation actually moved the pairs
  round 1 found hard.
- **`adjudication_queue.csv`** — the pairs the two annotators did not settle, hard conflicts first, with
  both annotators' notes. **This, not `reannotate_candidates.csv`, is the bridge out of a
  multi-coverage round.**

The two disagreement kinds mean different things and are never collapsed: `hard_disagree` is one
annotator saying *Same* and the other *Different*; `soft_disagree` is one committing to a label while
the other says *Unclear*. No tie-break is applied to a two-annotator round.

### Round 3: agreement and check of earlier labels

`analysis/analyze_round3.py` handles the three-annotator round and compares
the majority label with the after-round-2 labels in `rounds/round_2/consolidated/`. `analyze_round.py` writes the tidy
`annotations_long.csv` that the paper analysis also needs, so run both. Start with
`AGREEMENT_REPORT.md` in `rounds/round_3/analysis/`; `pair_consensus.csv` holds the majority label per pair.

```bash
python analysis/analyze_round.py --round round_3
python analysis/analyze_round3.py
```

Krippendorff/Gwet for the **pilot** (confusion vs. adjudications, Dawid–Skene posteriors) still lives in
`analysis/agreement.py`. That file is a single-cell script and cannot be imported, so the two
coefficients are also kept importable in `analysis/metrics.py`, with a corrected AC1 chance term — see
the module docstring.

### Consolidating rounds

`analysis/consolidate_rounds.py` joins the rounds into one label per pair. When rounds differ, the
round-3 majority comes first, then round-2 consensus, then the confident round-1 label. Pairs that none
of these settle stay unresolved.

```bash
python analysis/consolidate_rounds.py     # state after round 2 -> rounds/round_2/consolidated/
python analysis/consolidate_rounds.py \
    --round3 rounds/round_3/analysis/pair_consensus.csv --out-dir final_labels
```

Both folders have the same files, except that the after-round-2 labels are called
`labels_after_round2.csv`. **Use `final_labels/`**; the after-round-2 state exists only because the
round-3 analysis and the slides read it.

- **`final_labels.csv`** — every pair with its `final_label` and a `resolution` of `round3_majority`,
  `round2_consensus`, `round1_confident`, `unresolved_soft` or `unresolved_hard`. `final_label` is empty
  for the two unresolved states.
- **`conflict_status.csv`** — rolled up to `conflict_id`, the grain the upstream ETL acts on: a conflict
  block is only safe to act on once all of its pairs are settled.
- **`run_summary.json`**, **`REPORT.md`**.

### Slide figures

The slides show the results **after round 2**, before round 3 was annotated. They are not the final results.

`analysis/make_slide_figures.py` re-renders the same numbers for projection: few marks, large
type, values on the marks. It reads only the generated analysis outputs, so it never touches the
raw exports. Each figure is written to `slides/` as both PNG (200 dpi, for dropping into a deck)
and SVG (for rescaling or recolouring in the deck tool).

```bash
python analysis/make_slide_figures.py
```

| Figure | What it says |
|---|---|
| `s00_headline` | The four numbers to open on |
| `s01_study_status` | Where all 1,124 pairs stood |
| `s02_round2_outcome` | Agreed / split on Unclear / contradicted |
| `s03_agreement_metrics` | Agreement under three treatments of *Unclear* |
| `s04_round1_to_round2` | Round-1 verdict against round-2 outcome |
| `s05_label_confusion` | Where the two annotators' labels collide |
| `s06_per_annotator_agreement` | Match rate per annotator, against the round mean |
| `s07_final_labels` | Final label for the resolved pairs |
| `s08_verdict_rules` | The decision rule: six label combinations, one verdict each |
| `s09_confidence_vs_agreement` | Agreement by the weaker of a pair's two confidence ratings |
| `s10_adjudication_triage` | The unresolved pairs ranked by how badly a human pass is needed |

Colour is consistent across the set and each hue means one thing throughout: **blue** settled in
round 1, **aqua** settled in round 2, **orange** unresolved. Round 2's two disagreement kinds
share the orange and are separated by a 45-degree hatch rather than a second hue, because orange
and red are too close to tell apart under deuteranopia and hue is the wrong channel for what is
really a severity step.

### The results deck

`analysis/build_deck.py` assembles a 20-slide PowerPoint of the round-2 results in
`slides/round2_results.pptx`. Titles, body text and speaker notes are real PowerPoint objects, so
the deck can be reworded, reordered and restyled after it is generated; only the charts are
images. Every number in the prose is read from the analysis outputs at build time, so the words
cannot drift from the data.

```bash
python analysis/make_slide_figures.py --no-titles --out-dir slides/deck_figures
python analysis/build_deck.py
```

The `--no-titles` variant exists for exactly this: the charts are rendered without their baked-in
title block so the slide title stays editable text. The titled variant in `slides/` is the one to
use anywhere the figure stands alone.

The narrative runs: the problem, how the study is structured, where it stands, what round 2 did,
how a pair was decided, the agreement findings, the confidence finding, what is left, the
removed pairs, the limits of a round-2 reliability number, and the decisions to be taken. An appendix
carries the label confusion matrix, the three-rater exploration and the method notes.

### Paper analysis

`paper/` holds the manual-annotation analysis for the paper: `results.json` (every number used),
`tables/`, `figures/` and the draft `manual_annotation.md`. To regenerate everything offline from the exports:

```bash
for r in 1 2 3; do python analysis/analyze_round.py --round round_$r; done
python analysis/analyze_agreement.py --round round_2
python analysis/consolidate_rounds.py
python analysis/analyze_round3.py
python analysis/consolidate_rounds.py --round3 rounds/round_3/analysis/pair_consensus.csv --out-dir final_labels
python analysis/paper_analysis.py
python analysis/make_paper_figures.py
python analysis/write_paper_draft.py
```

If `private/annotator_key.csv` is present, `paper_analysis.py` also stops if an annotator name appears in
`paper/`. Without the key that check is skipped.

### Pilot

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
    "annotator": "A06",
    "html": "<div>…rendered HTML for pair A/B…</div>"
  }
}
```
