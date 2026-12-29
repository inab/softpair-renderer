#!/usr/bin/env python3
"""
Figures for the manual-annotation section of the paper, from ``paper/results.json`` only.

Column-width, no baked-in titles (the caption carries them), PDF + SVG + a PNG preview.
Labels keep one hue throughout: Same blue, Different orange, Unclear aqua. The degree of
disagreement is ordered, so it uses steps of one hue instead.

Usage
    python analysis/make_paper_figures.py
"""

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_slide_figures import (  # noqa: E402
    AQUA, BASELINE, BLUE, BLUE_RAMP, FONT_STACK, GRID, INK, INK_2, ORANGE,
)

OUT = Path("paper/figures")
LABEL_COLOR = {"Same": BLUE, "Different": ORANGE, "Unclear": AQUA}
KIND = [("agree", "Agree", BLUE_RAMP[2]), ("soft_disagree", "Label vs Unclear", BLUE_RAMP[6]),
        ("hard_disagree", "Same vs Different", BLUE_RAMP[12])]
ONE_COL, TWO_COL = 3.5, 7.2


def style():
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": FONT_STACK, "font.size": 7.5,
        "axes.edgecolor": BASELINE, "axes.linewidth": 0.6, "axes.labelcolor": INK_2,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "xtick.color": INK_2, "ytick.color": INK, "ytick.major.size": 0, "xtick.major.size": 0,
        "text.color": INK, "pdf.fonttype": 42, "svg.fonttype": "none",
        "svg.hashsalt": "software-id-resolution-paper", "legend.frameon": False,
        "figure.facecolor": "white", "savefig.facecolor": "white",
    })


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight", metadata={"CreationDate": None})
    fig.savefig(OUT / f"{name}.svg", bbox_inches="tight", metadata={"Date": None})
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def text_on(color):
    r, g, b = matplotlib.colors.to_rgb(color)
    return "white" if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.45 else INK


def stacked(ax, y, parts, height=0.5, min_label=0.07):
    """One 100% bar; parts are (share, color, label)."""
    left = 0
    for value, color, label in parts:
        if value > 0:
            ax.barh(y, value, height, left=left, color=color, edgecolor="white", linewidth=1.2)
            if value >= min_label:
                ax.text(left + value / 2, y, label, ha="center", va="center",
                        color=text_on(color), fontsize=7)
        left += value


def legend(ax, items, **kw):
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for _, c in items], [t for t, _ in items],
              handlelength=0.9, handleheight=0.9, columnspacing=1.2, handletextpad=0.5,
              fontsize=7, **kw)


def fig_workflow(r):
    f, final = r["flow"], r["final"]
    fig, ax = plt.subplots(figsize=(TWO_COL, 2.9))
    ax.set_xlim(-1, 101); ax.set_ylim(0, 42); ax.axis("off")

    def box(x, y, w, h, head, sub, fill="white"):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1",
                                    fc=fill, ec=BASELINE, lw=0.8))
        ax.text(x + w / 2, y + h * 0.66, head, ha="center", va="center", fontsize=7.8,
                fontweight="bold")
        ax.text(x + w / 2, y + h * 0.29, sub, ha="center", va="center", fontsize=6.8,
                color=INK_2, linespacing=1.25)

    def arrow(a, b, label=None, dx=0, dy=0, ha="center"):
        ax.annotate("", b, a, arrowprops=dict(arrowstyle="-|>", lw=0.8, color=INK_2,
                                              shrinkA=1, shrinkB=1, mutation_scale=7))
        if label:
            ax.text((a[0] + b[0]) / 2 + dx, (a[1] + b[1]) / 2 + dy, label, ha=ha, va="center",
                    fontsize=6.8, color=INK_2)

    tint = "#eef4fc"
    box(0, 27, 18, 11, "Candidate pairs", f"{f['pairs_built']:,} from {f['blocks']:,}\nconflict blocks")
    box(27, 27, 18, 11, "Round 1", f"{f['pairs']:,} pairs\n1 annotator each", tint)
    box(58, 27, 18, 11, "Round 2", f"{f['sent_to_round2']} pairs\n2 annotators each", tint)
    box(42, 4, 20, 11, "Round 3", f"{f['round3_pairs']} random pairs\n3 annotators each", tint)
    box(84, 4, 16, 11, "Final labels", f"{final['n_labelled']:,} labelled\n{final['n_unresolved']} unresolved")
    arrow((18, 32.5), (27, 32.5), f"{f['excluded']}\nexcluded", dy=4)
    arrow((45, 32.5), (58, 32.5), "Unclear or\nlow confidence", dy=4)
    arrow((36, 27), (47, 15), f"{f['round3_from_settled']} settled", dx=-1.8, dy=0, ha="right")
    arrow((67, 27), (57, 15), f"{f['round3_from_round2']} re-annotated", dx=-1.5, dy=1.2, ha="right")
    arrow((62, 9.5), (84, 9.5), "majority replaces\nearlier label", dy=3.6)
    arrow((76, 27), (92, 15), "agreed", dx=1.5, dy=1.5, ha="left")
    # settled round-1 labels go straight to the final set, along the top
    ax.plot([36, 36, 96, 96], [38, 41, 41, 16.5], lw=0.8, color=INK_2)
    ax.annotate("", (96, 15), (96, 17), arrowprops=dict(arrowstyle="-|>", lw=0.8, color=INK_2,
                                                        shrinkA=0, shrinkB=1, mutation_scale=7))
    ax.text(66, 39.7, f"{f['round1_confident']} settled in round 1", ha="center", va="center",
            fontsize=6.8, color=INK_2)
    save(fig, "fig1_workflow")


def fig_agreement(r):
    rows = [("round_2", "Round 2\n(difficult pairs)"), ("round_3", "Round 3\n(random sample)"),
            ("round_3_settled_in_round1", "Round 3: settled\nin round 1"),
            ("round_3_sent_to_round2", "Round 3: sent\nto round 2")]
    treat = [("three_label", "Same / Different / Unclear", BLUE_RAMP[4], "o"),
             ("unclear_out", "Same / Different only", BLUE_RAMP[11], "s")]
    fig, (ax, b) = plt.subplots(1, 2, figsize=(TWO_COL, 2.5),
                                gridspec_kw={"wspace": 0.5, "width_ratios": [1.35, 1]})
    for i, (key, _) in enumerate(rows):
        for j, (t, _, color, marker) in enumerate(treat):
            m = r["agreement"][key][t]
            y = -i + (0.17 if j == 0 else -0.17)
            lo, hi = m["krippendorff_alpha_ci95"]
            ax.plot([lo, hi], [y, y], color=color, lw=1.5, solid_capstyle="round")
            ax.plot(m["krippendorff_alpha"], y, marker, color=color, ms=6, mec="white", mew=1)
            ax.text(1.03, y, f"{m['krippendorff_alpha']:.2f}", va="center", fontsize=7)
    ax.set_yticks([-i for i in range(len(rows))], [t for _, t in rows])
    ax.set_xlim(0, 1); ax.set_ylim(-len(rows) + 0.5, 0.5)
    ax.set_xticks([0, 0.2, 0.4, 0.6, 0.8, 1.0]); ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.set_xlabel("Krippendorff α (95% CI)")
    h = [plt.Line2D([], [], color=c, marker=m, ms=5, lw=1.5, mec="white") for _, _, c, m in treat]
    ax.legend(h, [t for _, t, _, _ in treat], loc="lower center", bbox_to_anchor=(0.3, 1.0),
              ncol=2, fontsize=7, columnspacing=1, handletextpad=0.4)
    for i, (lab, color) in enumerate(LABEL_COLOR.items()):
        x = r["label_specific"][lab]
        b.barh(-i, x["share"], 0.42, color=color)
        b.plot(x["ci95"], [-i, -i], color=INK, lw=1)
        b.text(x["ci95"][1] + 0.02, -i, f"{100 * x['share']:.0f}%", va="center", fontsize=7.5)
    b.set_yticks([0, -1, -2], [f"{l}\n(n = {r['label_specific'][l]['n_labels']})"
                               for l in LABEL_COLOR])
    b.set_xlim(0, 1); b.set_ylim(-2.5, 0.5); b.set_xticks([0, 0.25, 0.5, 0.75, 1])
    b.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, decimals=0))
    b.grid(axis="x", color=GRID, lw=0.6); b.set_axisbelow(True)
    b.set_xlabel("Another annotator chose the same label")
    for a, tag, x in ((ax, "A", -0.32), (b, "B", -0.3)):
        a.text(x, 1.06, tag, transform=a.transAxes, fontweight="bold", fontsize=9)
    save(fig, "fig2_agreement")


def fig_difficulty(r):
    d = r["difficulty"]
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(TWO_COL, 1.9), gridspec_kw={"wspace": 0.55, "width_ratios": [1, 1.25, 1.1]})
    rows = [("Both have\na link", d["link"]["no"]), ("Link\nmissing", d["link"]["yes"])]
    for i, (_, x) in enumerate(rows):
        s = x["flagged_in_round1"]
        a.barh(-i, s["share"], 0.42, color=BLUE)
        a.plot(s["ci95"], [-i, -i], color=INK, lw=1)
        a.text(s["ci95"][1] + 0.03, -i, f"{100 * s['share']:.0f}%", va="center", fontsize=7.5)
        parts = [x["round3_unanimous"], x["round3_soft"], x["round3_hard"]]
        stacked(b, -i, [(p["share"], col, f"{100 * p['share']:.0f}%")
                        for p, (_, _, col) in zip(parts, KIND)], height=0.42, min_label=0.14)
    a.set_yticks([0, -1], [f"{t}\n(n = {x['n_pairs']})" for t, x in rows])
    b.set_yticks([0, -1], [f"{t}\n(n = {x['round3_n']})" for t, x in rows])
    a.set_xlabel("Pairs not settled in round 1"); b.set_xlabel("Round 3 pairs")
    conf = [("High", "Both High"), ("Medium", "Lowest\nMedium"), ("Low", "Lowest\nLow")]
    for i, (k, _) in enumerate(conf):
        x = d["confidence"][k]
        stacked(c, -i, [(x[key], col, f"{100 * x[key]:.0f}%") for key, _, col in KIND],
                height=0.55, min_label=0.14)
    c.set_yticks([0, -1, -2], [f"{t}\n(n = {d['confidence'][k]['n_rating_pairs']})" for k, t in conf])
    c.set_xlabel("Round 3 comparisons")
    for ax, tag, n in ((a, "A", 2), (b, "B", 2), (c, "C", 3)):
        ax.set_xlim(0, 1); ax.set_ylim(-n + 0.5, 0.5); ax.set_axisbelow(True)
        ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, decimals=0))
        ax.set_xticks([0, 0.5, 1])
        ax.text(-0.42, 1.06, tag, transform=ax.transAxes, fontweight="bold", fontsize=9)
    a.grid(axis="x", color=GRID, lw=0.6)
    fig.legend([plt.Rectangle((0, 0), 1, 1, color=k[2]) for k in KIND], [k[1] for k in KIND],
               loc="lower center", bbox_to_anchor=(0.65, 1.0), ncol=3, fontsize=7,
               handlelength=0.9, handleheight=0.9, columnspacing=1.2, handletextpad=0.5)
    save(fig, "fig3_difficulty")


def fig_validation(r):
    v = r["round1_validation"]["by_label"]
    fig, ax = plt.subplots(figsize=(ONE_COL, 1.35))
    for i, lab in enumerate(("Same", "Different")):
        x, other = v[lab], "Different" if lab == "Same" else "Same"
        got = {lab: x["confirmed"], other: x["reversed"], "Unclear": x["unclear"]}
        stacked(ax, -i, [(got[l]["share"], LABEL_COLOR[l], str(got[l]["k"]))
                         for l in ("Same", "Different", "Unclear")], min_label=0.025)
    ax.set_yticks([0, -1], [f"{l}\n(n = {v[l]['confirmed']['n']})" for l in ("Same", "Different")])
    ax.set_ylabel("Round 1 label"); ax.set_xlim(0, 1); ax.set_ylim(-1.5, 0.5)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, decimals=0))
    ax.set_xlabel("Round 3 majority (number of pairs in bars)")
    legend(ax, list(LABEL_COLOR.items()), loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=3)
    save(fig, "fig4_round1_validation")


def main():
    r = json.loads(Path("paper/results.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    style()
    for f in (fig_workflow, fig_agreement, fig_difficulty, fig_validation):
        f(r)
    print(f"4 figures -> {OUT}/ (pdf, svg, png)")


if __name__ == "__main__":
    main()
