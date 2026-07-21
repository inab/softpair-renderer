"""
Generate Round 2 Label Studio tasks: constrained double-coverage re-annotation.

Round 1 was single-coverage (one annotator per pair). Round 2 re-annotates only the pairs
the round-1 analysis flagged as hard -- Unclear label OR Low confidence, listed in
``reannotate_candidates.csv`` -- this time with TWO annotators per pair so we can measure
inter-annotator agreement. Constraints:

  * Each pair's two round-2 annotators must both differ from its round-1 annotator.
  * The two annotators for a pair must differ from each other.
  * Workload is balanced across the pool.

The pool is the same 16 people as round 1, except the round-1 placeholder identity
"AINA JENE" is corrected to "RUBÉN CORDERO" (the same person). Because they are the same
person, Rubén Cordero is automatically excluded from the pairs "AINA JENE" annotated in
round 1 (the exclusion applies to the name-fixed round-1 annotator).

Content (itemA/itemB) comes from the offline enriched-pairs file -- no DB access needed.

Usage
    python generate_round2_tasks.py \
        --candidates rounds/round_1/analysis/reannotate_candidates.csv \
        --pairs data/enriched_pairs.14052026.json \
        --round round_2 [--chunk-size 30]
"""

import argparse
import csv
import json
import os
import random
import sys
import uuid

from bson import json_util

# Reuse the round-1 helpers unchanged.
from generate_tasks import get_html_for_pair, slugify_name, write_split_task_files


# "AINA JENE" (and the misspelled "AINA JENNE" in generate_tasks.py's list) is Rubén Cordero.
NAME_FIXUP = {
    "AINA JENE": "RUBÉN CORDERO",
    "AINA JENNE": "RUBÉN CORDERO",
}

# Round-2 annotator pool = round-1 pool with the placeholder name corrected.
ANNOTATORS = [
    "ARNOLD AMUSENGERI",
    "AINHOA DE LA TORRE MONTANA",
    "ANDREA MORALES MATA",
    "ANI LISETH VALLE BANEGAS",
    "EVA MARTIN DEL PICO",
    "JUAN CRISANTOS PEREZ CARRASCO",
    "LAURA ANTIGA",
    "LAURA PORTELL SILVA",
    "MARIA MORALES MARTINEZ",
    "PAULA IBORRA DE TOLEDO",
    "PABLO IGNACIO MARTINEZ DIAZ",
    "SILVIA DI GIORGIO",
    "RUBÉN CORDERO",
    "SALVADOR CAPELLA GUTIÉRREZ",
    "MARIA PAOLA FERRI",
    "DIMITRY REPCHEVSKY",
]

ANNOTATORS_PER_PAIR = 2


def fix_name(name):
    return NAME_FIXUP.get(name, name)


def load_candidates(path):
    """Read reannotate_candidates.csv -> ordered {pair_uid: {round-1 provenance}}."""
    with open(path, "r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    candidates = {}
    for r in rows:
        pair_uid = r["pair_uid"]
        candidates[pair_uid] = {
            "conflict_id": r["conflict_id"],
            "round1_annotator": fix_name(r["annotator"]),
            "round1_label": r["label"],
            "round1_confidence": r["confidence"],
            "reason": r["reason"],
        }
    return candidates


def assign_two_annotators(candidates, annotators):
    """
    Assign ANNOTATORS_PER_PAIR distinct annotators to each pair, excluding the pair's
    round-1 annotator, balancing workload greedily.

    Returns {pair_uid: [annotatorA, annotatorB]}.
    """
    task_counts = {a: 0 for a in annotators}

    pair_uids = list(candidates.keys())
    random.shuffle(pair_uids)

    assignment = {}
    for pair_uid in pair_uids:
        round1_annotator = candidates[pair_uid]["round1_annotator"]
        eligible = [a for a in annotators if a != round1_annotator]

        if len(eligible) < ANNOTATORS_PER_PAIR:
            sys.exit(
                f"Pair {pair_uid}: only {len(eligible)} eligible annotators, "
                f"need {ANNOTATORS_PER_PAIR}."
            )

        # Pick the least-loaded eligible annotators; random tiebreak keeps it balanced
        # and reproducible under the seed.
        eligible.sort(key=lambda a: (task_counts[a], random.random()))
        chosen = eligible[:ANNOTATORS_PER_PAIR]

        for a in chosen:
            task_counts[a] += 1
        assignment[pair_uid] = chosen

    return assignment, task_counts


def build_tasks(candidates, assignment, pairs):
    """
    One Label Studio task per (pair, assigned annotator). Same pair_uid across both tasks,
    distinct task id, so the pair gets double coverage across two annotators' projects.

    Returns (tasks_by_annotator, manifest_records).
    """
    tasks_by_annotator = {a: [] for a in ANNOTATORS}
    manifest_records = []

    # Deterministic pair order in the manifest.
    for pair_uid in sorted(candidates.keys()):
        meta = candidates[pair_uid]
        rawA, rawB = pairs[pair_uid]
        html = get_html_for_pair(rawA, rawB)

        for annotator in assignment[pair_uid]:
            task = {
                "id": str(uuid.uuid4()),
                "data": {
                    "pair_uid": pair_uid,
                    "conflict_id": meta["conflict_id"],
                    "annotator": annotator,
                    "html": html,
                },
            }
            tasks_by_annotator[annotator].append(task)

        manifest_records.append({
            "pair_uid": pair_uid,
            "conflict_id": meta["conflict_id"],
            "round1_annotator": meta["round1_annotator"],
            "round1_label": meta["round1_label"],
            "round1_confidence": meta["round1_confidence"],
            "reason": meta["reason"],
            "round2_annotators": assignment[pair_uid],
        })

    return tasks_by_annotator, manifest_records


def main():
    parser = argparse.ArgumentParser(
        description="Generate Round 2 double-coverage re-annotation tasks."
    )
    parser.add_argument(
        "--candidates",
        default="rounds/round_1/analysis/reannotate_candidates.csv",
        help="CSV of pairs to re-annotate (Unclear or Low confidence).",
    )
    parser.add_argument(
        "--pairs",
        default="data/enriched_pairs.14052026.json",
        help="Enriched-pairs JSON mapping pair_uid -> [itemA, itemB].",
    )
    parser.add_argument(
        "--round",
        default="round_2",
        help="Round name; tasks and manifest are written under rounds/<round>/.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=30,
        help="Number of tasks per output file.",
    )
    args = parser.parse_args()

    candidates = load_candidates(args.candidates)

    with open(args.pairs, "r", encoding="utf-8") as fh:
        pairs = json.load(fh)

    missing = [pid for pid in candidates if pid not in pairs]
    if missing:
        sys.exit(
            f"{len(missing)} candidate pair_uid(s) missing from {args.pairs}, "
            f"e.g. {missing[:5]}"
        )

    random.seed(42)

    assignment, task_counts = assign_two_annotators(candidates, ANNOTATORS)
    tasks_by_annotator, manifest_records = build_tasks(candidates, assignment, pairs)

    round_dir = os.path.join("rounds", args.round)
    output_dir = os.path.join(round_dir, "tasks")
    os.makedirs(round_dir, exist_ok=True)

    write_split_task_files(
        tasks_by_annotator,
        output_dir=output_dir,
        chunk_size=args.chunk_size,
    )

    manifest_path = os.path.join(round_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(
            manifest_records,
            f,
            ensure_ascii=False,
            indent=2,
            default=json_util.default,
        )

    n_pairs = len(candidates)
    n_assignments = sum(task_counts.values())
    print(f"\nPairs: {n_pairs} | assignments: {n_assignments} "
          f"(x{ANNOTATORS_PER_PAIR} coverage)")
    print("Per-annotator task counts:")
    for a in sorted(ANNOTATORS, key=lambda a: (-task_counts[a], a)):
        print(f"  {task_counts[a]:3d}  {a}")
    print(f"Spread: min {min(task_counts.values())} .. max {max(task_counts.values())}")
    print(f"Manifest written with {len(manifest_records)} pair records -> {manifest_path}")


if __name__ == "__main__":
    main()
