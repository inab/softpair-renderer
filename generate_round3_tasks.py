"""
Generate Round 3 Label Studio tasks: random-sample triple-coverage annotation.

Round 3 draws a uniform random sample of pairs (default 170) from the full enriched-pairs
set and gives each pair to THREE annotators. Constraints:

  * No annotator gets a pair they already annotated (or were assigned) in round 1 or 2.
  * The three annotators for a pair are distinct.
  * The eight pairs in ``NOT_SAMPLED`` are left out of the sample.
  * Workload is balanced across the pool.

Round-2 pairs are eligible; they already carry three prior annotators (one from round 1,
two from round 2), leaving 13 of the 16 people eligible.

Prior-annotator history is the union of the round-1/round-2 analysis ``annotations_long.csv``
(who actually annotated) and both manifests (who was assigned). Annotators are codes
(A01..A16).

Usage
    python generate_round3_tasks.py \
        --pairs data/enriched_pairs.14052026.json \
        --round round_3 [--n-pairs 170] [--annotators-per-pair 3] [--chunk-size 40]
"""

import argparse
import csv
import json
import os
import random
import sys
import uuid
from collections import defaultdict

from bson import json_util

# Reuse the earlier-round helpers unchanged.
from generate_tasks import get_html_for_pair, write_split_task_files  # noqa: E402
from generate_round2_tasks import ANNOTATORS  # noqa: E402


# Pairs under review when round 3 was drawn: the only difference between the two records was a
# homepage, and they were probably the same tool. They are part of the dataset and keep their
# labels; they were only left out of this random sample.
NOT_SAMPLED = {
    "cats/*", "cobra/*", "jbrowse/*", "readseq/*__pair_1", "readseq/*__pair_2",
    "tcoffee/*__pair_1", "tcoffee/*__pair_2", "trimmomatic/cmd",
}

PRIOR_ANNOTATIONS = [
    "rounds/round_1/analysis/annotations_long.csv",
    "rounds/round_2/analysis/annotations_long.csv",
]
ROUND1_MANIFEST = "rounds/round_1/manifest.json"
ROUND2_MANIFEST = "rounds/round_2/manifest.json"


def load_history():
    """
    Build {pair_uid: set(annotators)} of everyone who annotated or was assigned each pair
    in rounds 1 and 2. Also returns the set of round-2 pair_uids.
    """
    history = defaultdict(set)

    for path in PRIOR_ANNOTATIONS:
        with open(path, "r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                history[r["pair_uid"]].add(r["annotator"])

    with open(ROUND1_MANIFEST, "r", encoding="utf-8") as fh:
        for r in json.load(fh):
            history[r["pair_uid"]].add(r["annotator"])

    with open(ROUND2_MANIFEST, "r", encoding="utf-8") as fh:
        round2 = json.load(fh)
    round2_pairs = set()
    for r in round2:
        round2_pairs.add(r["pair_uid"])
        for a in r["round2_annotators"]:
            history[r["pair_uid"]].add(a)

    # A name outside the pool would silently fail to exclude anyone.
    unknown = {a for names in history.values() for a in names} - set(ANNOTATORS)
    if unknown:
        sys.exit(f"History contains annotator names not in ANNOTATORS: {sorted(unknown)}")

    return history, round2_pairs


def assign_annotators(sample, history, annotators, k, rng):
    """
    Assign k distinct annotators to each sampled pair, excluding its prior annotators,
    balancing workload greedily. The most-constrained pairs go first so the tight ones
    are not left with only overloaded annotators.

    Returns ({pair_uid: [annotators]}, task_counts).
    """
    task_counts = {a: 0 for a in annotators}

    order = list(sample)
    rng.shuffle(order)
    order.sort(key=lambda p: -len(history[p]))  # stable: shuffle breaks ties

    assignment = {}
    for pair_uid in order:
        eligible = [a for a in annotators if a not in history[pair_uid]]
        if len(eligible) < k:
            sys.exit(f"Pair {pair_uid}: only {len(eligible)} eligible annotators, need {k}.")

        eligible.sort(key=lambda a: (task_counts[a], rng.random()))
        chosen = eligible[:k]

        for a in chosen:
            task_counts[a] += 1
        assignment[pair_uid] = chosen

    return assignment, task_counts


def build_tasks(sample, assignment, history, round2_pairs, pairs):
    """
    One Label Studio task per (pair, assigned annotator), same shape as round 2.

    Returns (tasks_by_annotator, manifest_records).
    """
    tasks_by_annotator = {a: [] for a in ANNOTATORS}
    manifest_records = []

    for pair_uid in sorted(sample):
        conflict_id = pair_uid.split("__pair_")[0]
        rawA, rawB = pairs[pair_uid]
        html = get_html_for_pair(rawA, rawB)

        for annotator in assignment[pair_uid]:
            tasks_by_annotator[annotator].append({
                "id": str(uuid.uuid4()),
                "data": {
                    "pair_uid": pair_uid,
                    "conflict_id": conflict_id,
                    "annotator": annotator,
                    "html": html,
                },
            })

        manifest_records.append({
            "pair_uid": pair_uid,
            "conflict_id": conflict_id,
            "prior_annotators": sorted(history[pair_uid]),
            "in_round2": pair_uid in round2_pairs,
            "round3_annotators": assignment[pair_uid],
        })

    return tasks_by_annotator, manifest_records


def check(sample, assignment, history, pairs, n_pairs, k):
    """Hard invariants, checked before anything is written."""
    assert len(sample) == n_pairs == len(set(sample)), "sample size / duplicates"
    assert not set(sample) & NOT_SAMPLED, "pair under review sampled"
    assert all(p in pairs for p in sample), "sampled pair missing from enriched pairs"
    for p in sample:
        chosen = assignment[p]
        assert len(chosen) == k == len(set(chosen)), f"{p}: annotators not {k} distinct"
        assert not set(chosen) & history[p], f"{p}: annotator reassigned a prior pair"
    assert sum(len(v) for v in assignment.values()) == n_pairs * k, "task total"


def main():
    parser = argparse.ArgumentParser(
        description="Generate Round 3 random-sample triple-coverage tasks."
    )
    parser.add_argument(
        "--pairs",
        default="data/enriched_pairs.14052026.json",
        help="Enriched-pairs JSON mapping pair_uid -> [itemA, itemB].",
    )
    parser.add_argument(
        "--round",
        default="round_3",
        help="Round name; tasks and manifest are written under rounds/<round>/.",
    )
    parser.add_argument("--n-pairs", type=int, default=170, help="Pairs to sample.")
    parser.add_argument(
        "--annotators-per-pair", type=int, default=3, help="Coverage per pair."
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=40,
        help="Number of tasks per output file.",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed.")
    args = parser.parse_args()

    with open(args.pairs, "r", encoding="utf-8") as fh:
        pairs = json.load(fh)

    history, round2_pairs = load_history()

    rng = random.Random(args.seed)
    eligible_pairs = sorted(set(pairs) - NOT_SAMPLED)
    sample = rng.sample(eligible_pairs, args.n_pairs)

    assignment, task_counts = assign_annotators(
        sample, history, ANNOTATORS, args.annotators_per_pair, rng
    )
    check(sample, assignment, history, pairs,
          args.n_pairs, args.annotators_per_pair)

    tasks_by_annotator, manifest_records = build_tasks(
        sample, assignment, history, round2_pairs, pairs
    )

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

    n_assignments = sum(task_counts.values())
    n_from_round2 = sum(r["in_round2"] for r in manifest_records)
    print(f"\nEligible pool: {len(eligible_pairs)} pairs "
          f"({len(pairs)} total - {len(NOT_SAMPLED)} left out)")
    print(f"Sampled: {len(sample)} pairs ({n_from_round2} also in round 2) | "
          f"assignments: {n_assignments} (x{args.annotators_per_pair} coverage)")
    print("Per-annotator task counts:")
    for a in sorted(ANNOTATORS, key=lambda a: (-task_counts[a], a)):
        print(f"  {task_counts[a]:3d}  {a}")
    print(f"Spread: min {min(task_counts.values())} .. max {max(task_counts.values())}")
    print(f"Manifest written with {len(manifest_records)} pair records -> {manifest_path}")


if __name__ == "__main__":
    main()
