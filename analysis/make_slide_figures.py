#!/usr/bin/env python3
"""
Render the round-2 results as slide-ready figures.

The plots ``analyze_round.py`` and ``analyze_agreement.py`` emit are working charts: dense,
default-styled, meant to be read on a screen at full size. These are the same numbers sized and
styled for projection -- few marks, large type, values on the marks so nothing depends on
squinting at an axis.

Reads only the generated analysis outputs, so it never touches the raw exports and stays in step
with whatever the pipeline last produced.

Colour is consistent across every figure, and each hue means one thing throughout:

    blue    settled in round 1
    aqua    settled in round 2 (the two annotators agreed)
    orange  unresolved

Round 2's two kinds of disagreement share the orange, separated by a 45-degree hatch rather than
a second hue: orange and red are too close to tell apart under deuteranopia, and hue is the wrong
channel for what is really a severity step. Heatmaps use a single blue ramp, light to dark.

Every figure is written as both PNG (200 dpi, for dropping into a deck) and SVG (for rescaling or
recolouring in the deck tool).

Usage
    python analysis/make_slide_figures.py [--out-dir slides] [--round round_2]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

# ---------------------------------------------------------------------------
# Palette. Validated categorical slots 1-3 (all-pairs, light surface) plus the
# blue sequential ramp and chart ink, from the design system's reference palette.
# ---------------------------------------------------------------------------
BLUE = "#2a78d6"     # slot 1 -- settled in round 1
ORANGE = "#eb6834"   # slot 2 -- unresolved
AQUA = "#1baf7a"     # slot 3 -- settled in round 2
ORANGE_INK = "#a44924"  # a darker step of the orange, for tone-on-tone hatching

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
BASELINE = "#c3c2b7"

# Blue sequential ramp, steps 100 -> 700.
BLUE_RAMP = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7",
             "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"]
SEQ = LinearSegmentedColormap.from_list("blue_seq", ["#ffffff"] + BLUE_RAMP)

FONT_STACK = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]

# When False, figures are drawn without their title/subtitle block, for embedding in a deck
# where the title is a real editable text box rather than pixels. Set via --no-titles.
SHOW_TITLES = True

# A 2px surface gap between adjacent fills, in points at our figure scale.
GAP = 2.0


def apply_style():
    plt.rcParams.update({
        "svg.hashsalt": "software-id-resolution-slides",
        "font.family": "sans-serif",
        "font.sans-serif": FONT_STACK,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "text.color": INK,
        "axes.labelcolor": INK_2,
        "axes.edgecolor": BASELINE,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.titlesize": 23,
        "axes.labelsize": 16,
        "xtick.labelsize": 15,
        "ytick.labelsize": 15,
        "legend.fontsize": 15,
        "axes.grid": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.autolayout": False,
    })


def bare(ax, keep=()):
    """Strip chrome down to what the figure actually needs."""
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(side in keep)
    if "bottom" in keep:
        ax.spines["bottom"].set_color(BASELINE)
        ax.spines["bottom"].set_linewidth(1.0)
    if "left" in keep:
        ax.spines["left"].set_color(BASELINE)
        ax.spines["left"].set_linewidth(1.0)


def title(fig, text, subtitle=None):
    """
    Title block measured in inches from the top of the figure, then the axes pushed
    down to clear it. Axes-fraction placement drifts as figure heights change and
    lets the subtitle land on top of the plot.

    Under --no-titles the block is omitted and only a small top margin is kept, so the
    deck can carry the words as editable text instead.
    """
    h = fig.get_figheight()
    if not SHOW_TITLES:
        fig.subplots_adjust(top=1 - 0.22 / h)
        return
    fig.text(0.015, 1 - 0.30 / h, text, fontsize=23, color=INK,
             fontweight="semibold", va="top", ha="left")
    if subtitle:
        fig.text(0.015, 1 - 0.72 / h, subtitle, fontsize=16, color=INK_2,
                 va="top", ha="left")
    fig.subplots_adjust(top=1 - (1.15 if subtitle else 0.75) / h)



def save(fig, out_dir, name):
    # Match the rest of the pipeline: reruns produce byte-identical files. SVG needs help --
    # a fixed hashsalt (set in apply_style) pins the generated clip-path ids, and dropping the
    # Date metadata removes the only remaining per-run value.
    for ext, kw in (("png", {"dpi": 200}), ("svg", {"metadata": {"Date": None}})):
        fig.savefig(out_dir / f"{name}.{ext}", bbox_inches="tight",
                    pad_inches=0.35, **kw)
    plt.close(fig)
    print(f"  {name}.png  {name}.svg")


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------

def fig_headline(stats, out_dir):
    """The four numbers the deck opens on. A hero figure, not a chart."""
    fig = plt.figure(figsize=(13, 4.6))
    fig.patch.set_facecolor(SURFACE)

    if SHOW_TITLES:
        fig.text(0.015, 0.90, "Software identity resolution — where the study stands",
                 fontsize=23, color=INK, fontweight="semibold", va="top")

    # Labels are hard-wrapped: the tile columns are narrow enough that an unwrapped
    # caption runs straight into its neighbour.
    tiles = [
        (f"{stats['pct_resolved']:.1f}%", "of pairs now carry\na final label", BLUE),
        (f"{stats['n_pairs']:,}", "pairs, without the\npairing-bug ones", INK),
        (f"{stats['n_unresolved']:,}", "still unresolved\nafter round 2", ORANGE),
        (f"{stats['pct_conflicts']:.0f}%", "of conflict blocks\nfully settled", AQUA),
    ]
    for i, (value, label, colour) in enumerate(tiles):
        x = 0.02 + i * 0.245
        fig.text(x, 0.50, value, fontsize=54, color=colour, va="center", ha="left")
        fig.text(x, 0.19, label, fontsize=16, color=INK_2, va="center", ha="left",
                 linespacing=1.5)
        if i:
            fig.add_artist(plt.Line2D([x - 0.028, x - 0.028], [0.07, 0.66],
                                      color=GRID, linewidth=1.2))
    save(fig, out_dir, "s00_headline")


def _stacked_row(ax, segments, total, y=0):
    """One horizontal stacked bar with a surface gap between segments."""
    left = 0
    for value, colour, hatch in segments:
        # The 2px surface gap needs edgecolor=SURFACE, but matplotlib draws the hatch
        # in the edge colour too. So: solid fill first, then a fill-less overlay that
        # carries the hatch in a darker step of the segment's own hue.
        ax.barh(y, value, left=left, height=0.52, color=colour,
                edgecolor=SURFACE, linewidth=GAP, zorder=3)
        if hatch:
            ax.barh(y, value, left=left, height=0.52, color="none",
                    edgecolor=ORANGE_INK, hatch=hatch, linewidth=0, zorder=3.5)
        left += value
    ax.set_xlim(0, total)
    ax.set_ylim(-0.33, 0.33)
    ax.set_yticks([])
    ax.set_xticks([])
    bare(ax)


def _segment_labels(ax, segments, total, names):
    """
    Value inside each segment; the category names in an evenly spaced legend row
    below. Captions centred under their own segment collide as soon as a segment
    is narrow, which is exactly where the interesting categories sit here.
    """
    from matplotlib.patches import Patch

    left = 0
    for value, colour, hatch in segments:
        ax.annotate(f"{value:,}", xy=(left + value / 2, 0), ha="center", va="center",
                    fontsize=20, color="white", fontweight="semibold", zorder=4)
        left += value

    handles = [Patch(facecolor=c, hatch=h,
                     edgecolor=ORANGE_INK if h else SURFACE, linewidth=GAP,
                     label=f"{n}   {100.0 * v / total:.0f}%")
               for (v, c, h), n in zip(segments, names)]
    ax.legend(handles=handles, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.22), ncols=len(handles),
              labelcolor=INK_2, handlelength=1.1, handleheight=1.1,
              columnspacing=2.6, handletextpad=0.7)


def fig_study_status(stats, out_dir):
    """Where all 1124 surviving pairs stand, in one bar."""
    n_r1 = stats["resolution_counts"]["round1_confident"]
    n_r2 = stats["resolution_counts"]["round2_consensus"]
    n_un = stats["n_unresolved"]
    total = stats["n_pairs"]

    fig, ax = plt.subplots(figsize=(13, 3.6))
    fig.subplots_adjust(left=0.015, right=0.985)
    segments = [(n_r1, BLUE, None), (n_r2, AQUA, None), (n_un, ORANGE, None)]
    _stacked_row(ax, segments, total)
    _segment_labels(ax, segments, total,
                    ["Settled in round 1", "Settled in round 2", "Still unresolved"])
    title(fig, f"{total:,} pairs, without the pairing-bug ones",
          "Round 2 re-annotated the 294 pairs round 1 could not settle, and closed 166 of them")
    save(fig, out_dir, "s01_study_status")


def fig_round2_outcome(agree, soft, hard, out_dir):
    """What the two round-2 annotators did with the hard pairs."""
    total = agree + soft + hard
    fig, ax = plt.subplots(figsize=(13, 3.6))
    fig.subplots_adjust(left=0.015, right=0.985)
    segments = [(agree, AQUA, None), (soft, ORANGE, None), (hard, ORANGE, "///")]
    _stacked_row(ax, segments, total)
    _segment_labels(ax, segments, total,
                    ["Agreed", "Split on Unclear", "Contradicted each other"])
    title(fig, f"{total} pairs, two independent annotators each",
          "Only 28 pairs are a real conflict: one annotator said Same, the other Different")
    save(fig, out_dir, "s02_round2_outcome")


def fig_agreement_metrics(metrics, out_dir):
    """The headline finding: agreement depends entirely on how Unclear is treated."""
    order = ["three_label", "unclear_out", "unclear_merged"]
    names = ["Unclear kept\nas its own label",
             "Unclear dropped\n(both committed)",
             "Unclear merged\ninto Different"]
    series = [("Percent agreement", "percent_agreement", BLUE),
              ("Krippendorff α", "krippendorff_alpha", ORANGE),
              ("Gwet AC1", "gwet_ac1", AQUA)]

    fig, ax = plt.subplots(figsize=(13, 6.2))
    x = np.arange(len(order))
    width = 0.26

    for i, (label, key, colour) in enumerate(series):
        vals = [metrics[t][key] for t in order]
        pos = x + (i - 1) * width
        ax.bar(pos, vals, width * 0.88, color=colour, label=label,
               edgecolor=SURFACE, linewidth=GAP, zorder=3)
        for xp, v in zip(pos, vals):
            ax.annotate(f"{v:.2f}", xy=(xp, v), xytext=(0, 7),
                        textcoords="offset points", ha="center", va="bottom",
                        fontsize=15, color=INK, fontweight="semibold")

    ax.set_xticks(x, names)
    ax.set_ylim(0, 1.0)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_ylabel("agreement coefficient")
    ax.yaxis.grid(True, color=GRID, linewidth=1.0, zorder=0)
    ax.set_axisbelow(True)
    bare(ax, keep=("bottom",))
    ax.legend(frameon=False, loc="lower left", ncols=3,
              bbox_to_anchor=(0, 1.03), labelcolor=INK_2, handlelength=1.1,
              handleheight=1.1, columnspacing=2.4, handletextpad=0.7)
    title(fig, "Agreement hinges on how Unclear is counted",
          "When both annotators commit to a decision they agree 81% of the time")
    # title() reserves room for the title block; the legend needs its own band below it.
    fig.subplots_adjust(top=0.73)
    save(fig, out_dir, "s03_agreement_metrics")


def _cell_ink(rgba):
    """Pick black or white for a cell label from the fill's own luminance, rather than
    from a value threshold, which lands arbitrarily in the middle of the ramp."""
    r, g, b = rgba[:3]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    # 0.18 is where white-on-fill and black-on-fill contrast ratios cross.
    return "white" if lum < 0.18 else INK


def _heatmap(ax, mat, row_labels, col_labels, vmax=None):
    # Head-room above the largest cell keeps the mid-range cells off the darkest steps,
    # where neither ink colour is comfortable.
    vmax = vmax or mat.max() * 1.15
    ax.imshow(mat, cmap=SEQ, vmin=0, vmax=vmax, aspect="auto")
    ax.set_xticks(range(len(col_labels)), col_labels, fontsize=15, color=INK_2)
    ax.set_yticks(range(len(row_labels)), row_labels, fontsize=15, color=INK_2)
    ax.set_xticks(np.arange(-0.5, len(col_labels), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(row_labels), 1), minor=True)
    ax.grid(which="minor", color=SURFACE, linewidth=3)
    ax.tick_params(which="both", length=0)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            v = mat[i, j]
            ax.annotate(f"{v:,}", xy=(j, i), ha="center", va="center", fontsize=19,
                        color=_cell_ink(SEQ(v / vmax)), fontweight="semibold")


def fig_round1_to_round2(ct, out_dir):
    """Did re-annotation move the pairs round 1 found hard?"""
    # Name the two disagreement columns by their label combination, the same notation
    # s08 uses. "Split on Unclear" sat one column away from a plain "Unclear" column
    # that means the opposite thing -- both annotators agreeing the pair is undecidable.
    pretty = {"soft_disagree": "Unclear +\nSame/Different",
              "hard_disagree": "Same +\nDifferent"}
    cols = [pretty.get(c, c) for c in ct.columns]
    fig, ax = plt.subplots(figsize=(13, 6.2))
    fig.subplots_adjust(left=0.12, right=0.98, bottom=0.26)
    _heatmap(ax, ct.values, [f"{r}  " for r in ct.index], cols)
    ax.set_ylabel("round 1 label", labelpad=14)

    unclear = ct.loc["Unclear"] if "Unclear" in ct.index else None
    if unclear is not None:
        stuck = int(unclear.get("soft_disagree", 0) + unclear.get("hard_disagree", 0))
        sub = (f"The pairs round 1 called Unclear are where re-annotation struggled: "
               f"{stuck} of {int(unclear.sum())} stayed unsettled")
    else:
        sub = None
    title(fig, "What round 2 did with each round-1 verdict", sub)
    fig.text(0.12, 0.26 / fig.get_figheight(),
             "Round 2 outcome. The first three columns are pairs where both annotators gave "
             "that label, so the pair is resolved.\nThe last two are pairs where they "
             "disagreed, so it is not.",
             fontsize=14, color=MUTED, va="bottom", ha="left", linespacing=1.5)
    save(fig, out_dir, "s04_round1_to_round2")


def fig_label_confusion(mat, labels, out_dir):
    """Where the two round-2 annotators' labels collide."""
    fig, ax = plt.subplots(figsize=(9.5, 5.6))
    fig.subplots_adjust(left=0.16, right=0.98)
    _heatmap(ax, mat, [f"{l}  " for l in labels], labels)
    title(fig, "Where the two annotators' labels collide",
          "Diagonal is agreement. Unclear against a decision is the biggest off-diagonal cell.")
    save(fig, out_dir, "s05_label_confusion")


def fig_per_annotator(per_ann, mean_pct, out_dir):
    """Emphasis: one annotator is well off the pace, the rest cluster."""
    d = per_ann.sort_values("pct_agree")
    outlier = d.iloc[0]
    colours = [ORANGE if a == outlier["annotator"] else BLUE for a in d["annotator"]]
    names = [a.title() for a in d["annotator"]]

    fig, ax = plt.subplots(figsize=(13, 7.4))
    fig.subplots_adjust(left=0.245, right=0.975)
    ax.barh(names, d["pct_agree"], height=0.62, color=colours,
            edgecolor=SURFACE, linewidth=GAP, zorder=3)
    ax.axvline(mean_pct, color=MUTED, linewidth=1.6, zorder=2)
    ax.annotate(f"round mean  {mean_pct:.0f}%", xy=(mean_pct, -0.9),
                xytext=(-10, 0), textcoords="offset points",
                fontsize=15, color=INK_2, va="center", ha="right")

    # Values in a column past the longest bar, not at each bar end: at bar end they
    # sit right on top of the mean rule for everyone scoring near the mean.
    value_x = max(d["pct_agree"]) * 1.06
    for i, v in enumerate(d["pct_agree"]):
        ax.annotate(f"{v:.0f}%", xy=(value_x, i), va="center", ha="left",
                    fontsize=15, color=INK_2)

    ax.set_xlim(0, value_x * 1.12)
    ax.set_ylim(-1.4, len(d) - 0.4)
    ax.set_xticks([])
    bare(ax)
    ax.tick_params(axis="y", labelsize=15, colors=INK_2, pad=8, length=0)
    title(fig, "Agreement with partner, per annotator",
          f"{outlier['annotator'].title()} matched on {outlier['pct_agree']:.0f}% of pairs "
          f"and never once used Unclear")
    save(fig, out_dir, "s06_per_annotator_agreement")


def fig_final_labels(counts, out_dir):
    """One series, one colour: the classes are nominal, the bar length is the story."""
    order = ["Same", "Different", "Unclear"]
    vals = [counts.get(k, 0) for k in order]
    total = sum(vals)

    fig, ax = plt.subplots(figsize=(11, 4.6))
    fig.subplots_adjust(left=0.13, right=0.97)
    ax.barh(order[::-1], vals[::-1], height=0.44, color=BLUE,
            edgecolor=SURFACE, linewidth=GAP, zorder=3)
    for i, v in enumerate(vals[::-1]):
        ax.annotate(f"{v:,}   {100.0 * v / total:.0f}%", xy=(v, i), xytext=(10, 0),
                    textcoords="offset points", va="center", fontsize=17, color=INK_2)
    ax.set_xlim(0, max(vals) * 1.25)
    ax.set_xticks([])
    bare(ax)
    ax.tick_params(axis="y", labelsize=17, colors=INK, length=0, pad=8)
    title(fig, f"Final label for the {total:,} resolved pairs",
          "Unclear here means both round-2 annotators agreed the pair cannot be decided")
    save(fig, out_dir, "s07_final_labels")


def fig_verdict_rules(pairs_csv, out_dir):
    """
    The decision rule as a table. Six label combinations, one verdict each.

    A table, not a chart: the reader needs to look up a specific combination, and six
    exact counts carry more than six bar lengths would. Companion to s02, which shows
    the same 294 pairs as magnitudes.
    """
    pc = pd.read_csv(pairs_csv, keep_default_na=False)
    pc["combo"] = pc.apply(lambda r: " + ".join(sorted([r["label_a"], r["label_b"]])), axis=1)
    counts = pc["combo"].value_counts().to_dict()

    # Rows carry the label pair, not a pre-joined string: the lookup key is the
    # alphabetically sorted join used above, while the row is displayed in the
    # Same / Different / Unclear order the labelling interface uses.
    resolved = [(("Same", "Same"), "both called it the same tool", "Same"),
                (("Different", "Different"), "both called it a different tool", "Different"),
                (("Unclear", "Unclear"), "both said the metadata cannot decide", "Unclear")]
    unresolved = [(("Same", "Unclear"), "one committed, the other declined", "soft"),
                  (("Different", "Unclear"), "one committed, the other declined", "soft"),
                  (("Same", "Different"), "a genuine contradiction", "hard")]

    def key(pair):
        return " + ".join(sorted(pair))

    n_res = sum(counts.get(key(pr), 0) for pr, _, _ in resolved)
    n_unres = sum(counts.get(key(pr), 0) for pr, _, _ in unresolved)

    # Every pair must land in exactly one row; a typo in a key would otherwise show
    # up as a quietly plausible zero.
    listed = n_res + n_unres
    if listed != len(pc):
        sys.exit(f"Verdict table covers {listed} of {len(pc)} pairs. "
                 f"Unlisted combinations: "
                 f"{sorted(set(counts) - {key(pr) for pr, _, _ in resolved + unresolved})}")

    # Laid out in inches from the top, and the canvas sized to the content, so the figure
    # crops tight in both the titled and --no-titles variants. Fractional positioning on a
    # full-canvas axes leaves dead space that a deck then scales the whole table down to fit.
    TOP = 1.25 if SHOW_TITLES else 0.30
    BAND_H, ROW_H, GROUP_GAP, BOTTOM = 0.55, 0.55, 0.30, 0.25
    height = TOP + 2 * BAND_H + 6 * ROW_H + GROUP_GAP + BOTTOM

    fig = plt.figure(figsize=(13, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

    X_SWATCH, X_COMBO, X_NOTE, X_PAIRS = 0.030, 0.075, 0.44, 0.965
    cursor = [TOP]

    def frac(inches_from_top):
        return 1.0 - inches_from_top / height

    def swatch(y_mid, colour, hatch=None):
        h = 0.34 / height
        ax.add_patch(plt.Rectangle((X_SWATCH, y_mid - h / 2), 0.026, h,
                                   facecolor=colour, edgecolor="none"))
        if hatch:
            ax.add_patch(plt.Rectangle((X_SWATCH, y_mid - h / 2), 0.026, h,
                                       facecolor="none", edgecolor=ORANGE_INK,
                                       hatch=hatch, linewidth=0))

    def band(label, total, colour):
        y = frac(cursor[0] + BAND_H * 0.40)
        ax.annotate(label, xy=(X_SWATCH, y), fontsize=17, color=INK,
                    fontweight="semibold", va="center", ha="left")
        ax.annotate(f"{total} pairs", xy=(X_PAIRS, y), fontsize=17, color=colour,
                    fontweight="semibold", va="center", ha="right")
        ax.plot([X_SWATCH, X_PAIRS], [frac(cursor[0] + BAND_H * 0.85)] * 2,
                color=BASELINE, linewidth=1.2)
        cursor[0] += BAND_H

    def row(combo, note, tail, colour, hatch=None):
        y = frac(cursor[0] + ROW_H / 2)
        swatch(y, colour, hatch)
        ax.annotate(combo, xy=(X_COMBO, y), fontsize=17, color=INK, va="center", ha="left")
        ax.annotate(note, xy=(X_NOTE, y), fontsize=15, color=MUTED, va="center", ha="left")
        ax.annotate(tail, xy=(X_PAIRS, y), fontsize=17, color=INK_2, va="center", ha="right")
        cursor[0] += ROW_H
        ax.plot([X_SWATCH, X_PAIRS], [frac(cursor[0])] * 2, color=GRID, linewidth=1.0)

    band("Resolved — the two labels match", n_res, AQUA)
    for pair, note, final in resolved:
        row(" + ".join(pair), note, f"{final}      {counts.get(key(pair), 0)}", AQUA)

    cursor[0] += GROUP_GAP
    band("Unresolved — the two labels differ", n_unres, ORANGE)
    for pair, note, kind in unresolved:
        row(" + ".join(pair), note, f"no label      {counts.get(key(pair), 0)}", ORANGE,
            "///" if kind == "hard" else None)

    title(fig, f"How each of the {len(pc)} re-annotated pairs was decided",
          "The two labels either match or they do not. Confidence is recorded but never "
          "breaks a tie.")
    save(fig, out_dir, "s08_verdict_rules")


CONF_ORDER = ["High", "Medium", "Low"]


def _weaker_confidence(pc):
    """The lower of a pair's two confidence ratings -- the one that predicts the outcome."""
    return pc.apply(
        lambda r: sorted([r["confidence_a"], r["confidence_b"]],
                         key=CONF_ORDER.index)[-1], axis=1)


def fig_confidence_vs_agreement(pairs_csv, out_dir):
    """
    Agreement against the weaker of the pair's two confidence ratings.

    Stacked rows rather than a grouped bar: the agreement rate and the contradiction
    rate differ by an order of magnitude, so as grouped bars the contradictions would
    be invisible. As part-to-whole both gradients read off the same row.
    """
    pc = pd.read_csv(pairs_csv, keep_default_na=False)
    pc["weaker"] = _weaker_confidence(pc)
    t = (pd.crosstab(pc["weaker"], pc["agreement_type"])
           .reindex(index=CONF_ORDER,
                    columns=["agree", "soft_disagree", "hard_disagree"])
           .fillna(0).astype(int))

    fig, ax = plt.subplots(figsize=(13, 6.0))
    fig.subplots_adjust(left=0.20, right=0.975, bottom=0.20)

    # Rows normalised to 100%: the claim is about rates, and rows scaled by group size
    # would make the High row the shortest, which fights the message. Group sizes are
    # in the row labels instead.
    for row, conf in enumerate(CONF_ORDER):
        counts = list(t.loc[conf])
        total = sum(counts)
        y = len(CONF_ORDER) - 1 - row
        left = 0
        for value, colour, hatch in zip(counts, (AQUA, ORANGE, ORANGE),
                                        (None, None, "///")):
            width = 100.0 * value / total
            ax.barh(y, width, left=left, height=0.52, color=colour,
                    edgecolor=SURFACE, linewidth=GAP, zorder=3)
            if hatch:
                ax.barh(y, width, left=left, height=0.52, color="none",
                        edgecolor=ORANGE_INK, hatch=hatch, linewidth=0, zorder=3.5)
            # Only label a segment wide enough to hold the text.
            if width > 7:
                ax.annotate(f"{width:.0f}%", xy=(left + width / 2, y), ha="center",
                            va="center", fontsize=18, color="white",
                            fontweight="semibold", zorder=4)
            left += width

    ax.set_yticks(range(len(CONF_ORDER)),
                  [f"{c}\n{t.loc[c].sum()} pairs" for c in CONF_ORDER[::-1]])
    ax.set_xlim(0, 100)
    ax.set_xticks([])
    bare(ax)
    ax.tick_params(axis="y", labelsize=17, colors=INK, length=0, pad=10)
    ax.set_ylabel("weaker of the pair's\ntwo confidence ratings", labelpad=16, fontsize=15)

    from matplotlib.patches import Patch
    handles = [Patch(facecolor=AQUA, edgecolor=SURFACE, linewidth=GAP, label="Agreed"),
               Patch(facecolor=ORANGE, edgecolor=SURFACE, linewidth=GAP,
                     label="Split on Unclear"),
               Patch(facecolor=ORANGE, hatch="///", edgecolor=ORANGE_INK, linewidth=GAP,
                     label="Contradicted each other")]
    ax.legend(handles=handles, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.04), ncols=3, labelcolor=INK_2,
              handlelength=1.1, handleheight=1.1, columnspacing=2.6, handletextpad=0.7)

    title(fig, "Confidence predicts agreement",
          "A pair both annotators felt sure about agreed 74% of the time and contradicted "
          "on 4%.\nWhere either was unsure, agreement fell to 40% and contradictions "
          "quadrupled.")
    save(fig, out_dir, "s09_confidence_vs_agreement")


def fig_adjudication_triage(pairs_csv, out_dir):
    """
    The unresolved pairs ranked by how much a human pass is really needed.

    A table, not a heatmap: the urgent cell is the smallest one, so a magnitude
    encoding would put the visual emphasis in exactly the wrong place.
    """
    pc = pd.read_csv(pairs_csv, keep_default_na=False)
    pc["weaker"] = _weaker_confidence(pc)
    un = pc[pc["agreement_type"] != "agree"]

    tiers = [
        ("Contradiction, both sure", "hard_disagree", True, "///",
         "Same vs Different, both High. A real dispute about what counts as one tool."),
        ("Contradiction, one unsure", "hard_disagree", False, "///",
         "Same vs Different, but somebody already signalled doubt."),
        ("Split on Unclear, both sure", "soft_disagree", True, None,
         "One committed at High, the other declined at High."),
        ("Split on Unclear, one unsure", "soft_disagree", False, None,
         "The bulk of the queue. Likely a metadata gap, not a judgement call."),
    ]

    TOP = 1.35 if SHOW_TITLES else 0.30
    HEAD_H, ROW_H, BOTTOM = 0.50, 0.78, 0.25
    height = TOP + HEAD_H + len(tiers) * ROW_H + BOTTOM

    fig = plt.figure(figsize=(13, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

    X_SWATCH, X_NAME, X_N = 0.030, 0.075, 0.965
    cursor = TOP
    listed = 0

    def frac(inches_from_top):
        return 1.0 - inches_from_top / height

    y_head = frac(cursor + HEAD_H * 0.35)
    ax.annotate("PRIORITY", xy=(X_SWATCH, y_head), fontsize=13, color=MUTED, ha="left")
    ax.annotate("PAIRS", xy=(X_N, y_head), fontsize=13, color=MUTED, ha="right")
    ax.plot([X_SWATCH, X_N], [frac(cursor + HEAD_H * 0.80)] * 2,
            color=BASELINE, linewidth=1.2)
    cursor += HEAD_H

    for i, (name, kind, both_sure, hatch, note) in enumerate(tiers):
        mask = (un["agreement_type"] == kind) & (
            (un["weaker"] == "High") if both_sure else (un["weaker"] != "High"))
        n = int(mask.sum())
        listed += n
        y = frac(cursor + ROW_H / 2)
        # Every row here is an unresolved pair, so every swatch is orange. The hatch marks a
        # contradiction, exactly as on s02 and s09. Aqua would say "settled", which none of
        # these are. Priority is carried by order and weight instead.
        sh = 0.34 / height
        ax.add_patch(plt.Rectangle((X_SWATCH, y - sh / 2), 0.026, sh,
                                   facecolor=ORANGE, edgecolor="none"))
        if hatch:
            ax.add_patch(plt.Rectangle((X_SWATCH, y - sh / 2), 0.026, sh,
                                       facecolor="none", edgecolor=ORANGE_INK,
                                       hatch=hatch, linewidth=0))
        ax.annotate(name, xy=(X_NAME, frac(cursor + ROW_H * 0.34)), fontsize=18,
                    color=INK if i == 0 else INK_2,
                    fontweight="semibold" if i == 0 else "normal", va="center", ha="left")
        ax.annotate(note, xy=(X_NAME, frac(cursor + ROW_H * 0.70)), fontsize=14,
                    color=MUTED, va="center", ha="left")
        ax.annotate(f"{n}", xy=(X_N, y), fontsize=26 if i == 0 else 22,
                    color=INK if i == 0 else INK_2,
                    fontweight="semibold" if i == 0 else "normal", va="center", ha="right")
        cursor += ROW_H
        ax.plot([X_SWATCH, X_N], [frac(cursor)] * 2, color=GRID, linewidth=1.0)

    if listed != len(un):
        sys.exit(f"Triage tiers cover {listed} of {len(un)} unresolved pairs.")

    title(fig, f"Not all {len(un)} unresolved pairs need the same attention",
          "Confidence orders the queue. It is still never used to decide a pair.")
    save(fig, out_dir, "s10_adjudication_triage")


# ---------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(description="Render slide-ready figures for the round-2 results.")
    p.add_argument("--round", default="round_2")
    p.add_argument("--consolidated", default="rounds/round_2/consolidated")
    p.add_argument("--out-dir", default="slides")
    p.add_argument("--no-titles", action="store_true",
                   help="Omit the baked-in title block, for decks that carry the title as text.")
    args = p.parse_args()

    global SHOW_TITLES
    SHOW_TITLES = not args.no_titles

    rdir = Path("rounds") / args.round / "analysis"
    cdir = Path(args.consolidated)
    needed = [rdir / "agreement_metrics.json", rdir / "per_annotator_agreement.csv",
              rdir / "pair_consensus.csv",
              rdir / "round1_vs_round2.csv", rdir / "label_confusion.csv",
              cdir / "run_summary.json"]
    missing = [str(f) for f in needed if not f.exists()]
    if missing:
        sys.exit("Missing analysis outputs: " + ", ".join(missing) +
                 "\nRun analyze_agreement.py and consolidate_rounds.py first.")

    agree_json = json.loads((rdir / "agreement_metrics.json").read_text(encoding="utf-8"))
    cons = json.loads((cdir / "run_summary.json").read_text(encoding="utf-8"))
    per_ann = pd.read_csv(rdir / "per_annotator_agreement.csv")
    ct = pd.read_csv(rdir / "round1_vs_round2.csv", index_col=0)
    conf = pd.read_csv(rdir / "label_confusion.csv", index_col=0)

    res = cons["resolution_counts"]
    n_resolved = res["round1_confident"] + res["round2_consensus"]
    stats = {
        "n_pairs": cons["n_pairs"],
        "n_unresolved": cons["n_pairs"] - n_resolved,
        "pct_resolved": 100.0 * n_resolved / cons["n_pairs"],
        "pct_conflicts": 100.0 * cons["n_conflicts_fully_resolved"] / cons["n_conflicts"],
        "resolution_counts": res,
    }
    outcomes = agree_json["outcome_counts"]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    apply_style()

    print(f"Slide figures -> {out_dir}")
    fig_headline(stats, out_dir)
    fig_study_status(stats, out_dir)
    fig_round2_outcome(outcomes["agree"], outcomes["soft_disagree"],
                       outcomes["hard_disagree"], out_dir)
    fig_agreement_metrics(agree_json["agreement_metrics"], out_dir)
    fig_round1_to_round2(ct, out_dir)
    fig_label_confusion(conf.values, list(conf.columns), out_dir)
    fig_per_annotator(per_ann, 100.0 * outcomes["agree"] /
                      agree_json["n_pairs_analyzed"], out_dir)
    fig_final_labels(cons["final_label_counts"], out_dir)
    fig_verdict_rules(rdir / "pair_consensus.csv", out_dir)
    fig_confidence_vs_agreement(rdir / "pair_consensus.csv", out_dir)
    fig_adjudication_triage(rdir / "pair_consensus.csv", out_dir)


if __name__ == "__main__":
    main()
