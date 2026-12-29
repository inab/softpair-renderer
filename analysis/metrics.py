#!/usr/bin/env python3
"""
Nominal inter-annotator agreement metrics, importable.

These are lifted from ``analysis/agreement.py``, which cannot be imported: it is a
single-cell pilot script that reads the pilot export and writes CSVs at module level.
That file is left alone as pilot legacy; new code imports from here.

Two deliberate differences from the pilot version:

  * Gwet's AC1 chance agreement is ``Pe = (1/(q-1)) * sum_k p_k (1 - p_k)`` over the q
    categories actually observed. The pilot version dropped the ``1/(q-1)`` factor, which
    inflates Pe and so deflates AC1. Round-2 AC1 is therefore not comparable to the number
    in ``rounds/pilot/analysis/agreement_metrics.csv``.
  * Krippendorff's alpha weights each item by its number of ratings (the standard
    coincidence-matrix weighting) rather than averaging per-item disagreement unweighted.
    With exactly two raters on every item, as in round 2, the two are identical; it matters
    for round 3, where coverage can be uneven.

Both take an items x raters integer matrix, 0 meaning "not rated". Items with fewer than
two ratings are ignored, as the coefficients are undefined for them.
"""

import numpy as np
import pandas as pd


def _valid_items(M):
    """Drop items rated fewer than twice; return (matrix, mask) or (None, None)."""
    A = np.asarray(M, dtype=int)
    mask = A > 0
    keep = mask.sum(axis=1) >= 2
    A, mask = A[keep], mask[keep]
    if A.size == 0:
        return None, None
    return A, mask


def _pair_counts(vals):
    """(agreeing pairs, total ordered pairs) among one item's ratings."""
    counts = pd.Series(vals).value_counts()
    return float((counts * (counts - 1)).sum()), float(len(vals) * (len(vals) - 1))


def krippendorff_alpha_nominal(M):
    """Krippendorff's alpha, nominal metric. Returns NaN when undefined."""
    A, mask = _valid_items(M)
    if A is None:
        return float("nan")

    # Each item's rating pairs are scaled by 1/(m-1), so an item weighs in proportion to its
    # m ratings (Krippendorff's coincidence matrix), not to its m(m-1) rating pairs.
    agree = total = 0.0
    for i, row in enumerate(A):
        a, t = _pair_counts(row[mask[i]])
        m = int(mask[i].sum())
        agree += a / (m - 1)
        total += t / (m - 1)
    if total == 0:
        return float("nan")
    Do = 1.0 - agree / total

    p = pd.Series(A[mask]).value_counts(normalize=True)
    De = 1.0 - float((p ** 2).sum())
    if De == 0:
        return 1.0  # one category only: everyone agreed by construction
    return 1.0 - Do / De


def gwet_ac1_nominal(M):
    """Gwet's AC1, nominal metric. Returns NaN when undefined."""
    A, mask = _valid_items(M)
    if A is None:
        return float("nan")

    per_item = []
    for i, row in enumerate(A):
        a, t = _pair_counts(row[mask[i]])
        if t > 0:
            per_item.append(a / t)
    if not per_item:
        return float("nan")
    Pbar = float(np.mean(per_item))

    p = pd.Series(A[mask]).value_counts(normalize=True)
    q = len(p)
    if q < 2:
        return float("nan")
    Pe = float((p * (1.0 - p)).sum()) / (q - 1)
    if Pe == 1.0:
        return float("nan")
    return (Pbar - Pe) / (1.0 - Pe)


def percent_agreement(M):
    """Mean over items of the share of rating pairs that agree."""
    A, mask = _valid_items(M)
    if A is None:
        return float("nan")
    per_item = []
    for i, row in enumerate(A):
        a, t = _pair_counts(row[mask[i]])
        if t > 0:
            per_item.append(a / t)
    return float(np.mean(per_item)) if per_item else float("nan")
