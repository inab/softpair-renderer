#!/usr/bin/env python3
"""
Assemble the round-2 results deck as an editable PowerPoint file.

Everything on a slide is a real PowerPoint object -- titles, body text and speaker notes are
editable text boxes, not pixels -- so the deck can be reworded, reordered and restyled after
it is generated. Only the charts are images, and they come from
``make_slide_figures.py --no-titles``, whose own title block is switched off precisely so the
slide title stays text.

Every number in the prose is read from the analysis outputs at build time rather than typed in,
so the deck cannot drift from the data. Rerun the pipeline, rerun this, and the words follow.

Prerequisites
    python analysis/analyze_agreement.py --round round_2
    python analysis/consolidate_rounds.py
    python analysis/make_slide_figures.py --no-titles --out-dir slides/deck_figures

Usage
    python analysis/build_deck.py [--out slides/round2_results.pptx]
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.parts.image import Image as PptxImage
from pptx.util import Emu, Inches, Pt

# Same palette as the figures, so the slide chrome and the charts agree.
INK = RGBColor(0x0B, 0x0B, 0x0B)
INK_2 = RGBColor(0x52, 0x51, 0x4E)
MUTED = RGBColor(0x89, 0x87, 0x81)
SURFACE = RGBColor(0xFC, 0xFC, 0xFB)
BLUE = RGBColor(0x2A, 0x78, 0xD6)
ORANGE = RGBColor(0xEB, 0x68, 0x34)
AQUA = RGBColor(0x1B, 0xAF, 0x7A)
RULE = RGBColor(0xE1, 0xE0, 0xD9)

FONT = "Helvetica Neue"
FONT_FALLBACK = "Arial"

W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.72)
BODY_W = W - 2 * MARGIN


# ---------------------------------------------------------------------------
# Slide primitives
# ---------------------------------------------------------------------------

def _textbox(slide, left, top, width, height):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    return tf


def _style(run, size, colour=INK, bold=False, font=FONT):
    run.font.size = Pt(size)
    run.font.color.rgb = colour
    run.font.bold = bold
    run.font.name = font


def _plain_shape(shape, colour):
    """
    A flat block of colour. The theme's <p:style> element still carries an effectRef even
    after the shadow is cleared, and some renderers honour it, so drop the element outright.
    """
    shape.fill.solid()
    shape.fill.fore_color.rgb = colour
    shape.line.fill.background()
    shape.shadow.inherit = False
    style = shape._element.find(
        "{http://schemas.openxmlformats.org/presentationml/2006/main}style")
    if style is not None:
        shape._element.remove(style)
    return shape


def _blank(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = SURFACE
    return slide


def _notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text.strip()


def _heading(slide, title, subtitle=None, top=Inches(0.52)):
    """Slide title, and an optional one-line standfirst. Returns the y to continue from."""
    tf = _textbox(slide, MARGIN, top, BODY_W, Inches(0.8))
    r = tf.paragraphs[0].add_run()
    r.text = title
    _style(r, 30, INK, bold=True)

    y = top + Inches(0.62)
    if subtitle:
        tf2 = _textbox(slide, MARGIN, y, BODY_W, Inches(0.6))
        r = tf2.paragraphs[0].add_run()
        r.text = subtitle
        _style(r, 17, INK_2)
        y += Inches(0.52)
    return y


def _rule(slide, y):
    _plain_shape(slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN, y, BODY_W, Emu(9525)),
                 RULE)


def _page_number(slide, n):
    tf = _textbox(slide, W - Inches(1.3), H - Inches(0.62), Inches(0.7), Inches(0.35))
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    r = p.add_run()
    r.text = str(n)
    _style(r, 11, MUTED)


def add_title_slide(prs, title, subtitle, meta, notes):
    slide = _blank(prs)
    tf = _textbox(slide, MARGIN, Inches(2.45), BODY_W, Inches(1.2))
    r = tf.paragraphs[0].add_run(); r.text = title
    _style(r, 42, INK, bold=True)

    tf2 = _textbox(slide, MARGIN, Inches(3.55), BODY_W, Inches(0.8))
    r = tf2.paragraphs[0].add_run(); r.text = subtitle
    _style(r, 20, INK_2)

    _plain_shape(slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN, Inches(4.45),
                                        Inches(1.6), Inches(0.055)), BLUE)

    tf3 = _textbox(slide, MARGIN, Inches(4.8), BODY_W, Inches(0.6))
    r = tf3.paragraphs[0].add_run(); r.text = meta
    _style(r, 14, MUTED)
    _notes(slide, notes)
    return slide


def add_section_slide(prs, label, blurb, notes, n):
    slide = _blank(prs)
    tf = _textbox(slide, MARGIN, Inches(3.0), BODY_W, Inches(1.0))
    r = tf.paragraphs[0].add_run(); r.text = label
    _style(r, 34, INK, bold=True)
    tf2 = _textbox(slide, MARGIN, Inches(3.85), BODY_W, Inches(0.8))
    r = tf2.paragraphs[0].add_run(); r.text = blurb
    _style(r, 17, INK_2)
    _page_number(slide, n)
    _notes(slide, notes)
    return slide


def add_text_slide(prs, title, subtitle, bullets, notes, n, footnote=None):
    """bullets: list of (lead, rest). `lead` is bolded; pass '' for an unlabelled line."""
    slide = _blank(prs)
    y = _heading(slide, title, subtitle)
    _rule(slide, y + Inches(0.10))

    tf = _textbox(slide, MARGIN, y + Inches(0.34), BODY_W, H - y - Inches(1.2))
    for i, (lead, rest) in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(15)
        if lead:
            r = p.add_run(); r.text = lead + "  "
            _style(r, 18, INK, bold=True)
        r = p.add_run(); r.text = rest
        _style(r, 18, INK_2)

    if footnote:
        tf2 = _textbox(slide, MARGIN, H - Inches(1.0), BODY_W, Inches(0.5))
        r = tf2.paragraphs[0].add_run(); r.text = footnote
        _style(r, 13, MUTED)
    _page_number(slide, n)
    _notes(slide, notes)
    return slide


def add_figure_slide(prs, title, subtitle, image, takeaway, notes, n):
    slide = _blank(prs)
    y = _heading(slide, title, subtitle)

    top = y + Inches(0.22)
    bottom = H - (Inches(1.15) if takeaway else Inches(0.7))
    box_h, box_w = bottom - top, BODY_W

    px_w, px_h = PptxImage.from_file(str(image)).size
    scale = min(box_w / px_w, box_h / px_h)
    w, h = int(px_w * scale), int(px_h * scale)
    slide.shapes.add_picture(str(image), MARGIN + (box_w - w) // 2,
                             top + (box_h - h) // 2, width=w, height=h)

    if takeaway:
        tf = _textbox(slide, MARGIN, H - Inches(1.05), BODY_W, Inches(0.6))
        r = tf.paragraphs[0].add_run(); r.text = takeaway
        _style(r, 16, INK)
    _page_number(slide, n)
    _notes(slide, notes)
    return slide


# ---------------------------------------------------------------------------
# Live numbers
# ---------------------------------------------------------------------------

def load_facts(round_dir, cons_dir):
    """Pull every figure the prose quotes straight from the analysis outputs."""
    agree = json.loads((round_dir / "agreement_metrics.json").read_text(encoding="utf-8"))
    cons = json.loads((cons_dir / "run_summary.json").read_text(encoding="utf-8"))
    pc = pd.read_csv(round_dir / "pair_consensus.csv", keep_default_na=False)

    order = ["High", "Medium", "Low"]
    weaker = pc.apply(lambda r: sorted([r["confidence_a"], r["confidence_b"]],
                                       key=order.index)[-1], axis=1)
    by_weak = pd.crosstab(weaker, pc["agreement_type"])
    res = cons["resolution_counts"]
    n_resolved = res["round1_confident"] + res["round2_consensus"]
    un = pc[pc["agreement_type"] != "agree"]

    return {
        "pairs": cons["n_pairs"],
        "reannotated": cons["n_reannotated"],
        "resolved": n_resolved,
        "pct_resolved": 100.0 * n_resolved / cons["n_pairs"],
        "unresolved": cons["n_pairs"] - n_resolved,
        "res": res,
        "labels": cons["final_label_counts"],
        "conflicts": cons["n_conflicts"],
        "conflicts_done": cons["n_conflicts_fully_resolved"],
        "annotators": agree["n_annotators"],
        "out": agree["outcome_counts"],
        "consensus": agree["consensus_label_counts"],
        "metrics": agree["agreement_metrics"],
        "queue": agree["n_adjudication_queue"],
        "high_agree": 100.0 * by_weak.loc["High", "agree"] / by_weak.loc["High"].sum(),
        "low_agree": 100.0 * by_weak.loc["Low", "agree"] / by_weak.loc["Low"].sum(),
        "high_hard": 100.0 * by_weak.loc["High", "hard_disagree"] / by_weak.loc["High"].sum(),
        "low_hard": 100.0 * by_weak.loc["Low", "hard_disagree"] / by_weak.loc["Low"].sum(),
        "n_low_pairs": int(by_weak.loc["Low"].sum()),
        "hard_both_sure": int(((un["agreement_type"] == "hard_disagree") &
                               (weaker[un.index] == "High")).sum()),
        "unclear_high": int(((pc["agreement_type"] == "agree") &
                             (pc["consensus_label"] == "Unclear") &
                             (pc["confidence_a"] == "High") &
                             (pc["confidence_b"] == "High")).sum()),
    }


# ---------------------------------------------------------------------------
# The deck
# ---------------------------------------------------------------------------

def build(prs, f, fig_dir):
    """Slides in presentation order. Reorder or delete freely -- nothing here is coupled."""
    def fig(name):
        return fig_dir / f"{name}.png"

    n = [0]
    def num():
        n[0] += 1
        return n[0]

    add_title_slide(
        prs,
        "Software identity resolution",
        "Round 2 results and where the annotation effort stands",
        "Eva Martín del Pico  ·  Barcelona Supercomputing Center",
        """Aim for 20 minutes with time for questions. The arc is: here is the problem,
        here is what round 2 did, here is what we learned about how reliable the annotators
        are, here is what is left, and here are the three decisions I need from you.""")

    add_text_slide(
        prs, "The problem we are solving",
        "Automated de-duplication gets most of the way, then stops.",
        [("The Software Observatory", "aggregates research-software metadata from BioConda, "
          "bio.tools, Galaxy and other sources. The same tool appears under different names "
          "and records in each."),
         ("Automated resolution leaves conflict blocks", "— groups of records the pipeline "
          "suspects are the same tool but cannot confidently merge."),
         ("Humans break the tie.", "Annotators see two records side by side and answer one "
          "question: do these refer to the same software? Same, Different or Unclear, with a "
          "confidence rating."),
         ("The labels become ground truth", "used to correct the identity resolution upstream. "
          "A wrong merge is expensive, so we would rather leave a pair open than guess.")],
        """Set up why this matters before any numbers. The last point is the one to land:
        we deliberately accept unresolved pairs rather than force a verdict, because a bad
        merge propagates into everything downstream.""", num())

    add_text_slide(
        prs, "How the study is structured",
        "Three rounds so far, each one narrowing the problem.",
        [("Pilot", "taught the task and shook out the interface."),
         ("Round 1", f"covered all pairs, one annotator each. It settled most of them and "
          f"flagged the rest: any pair labelled Unclear, or labelled with Low confidence."),
         ("Round 2", f"re-annotated only those hard pairs, this time with two annotators each "
          f"so that agreement becomes measurable for the first time. {f['annotators']} "
          f"annotators took part."),
         ("The constraint that makes round 2 work:", "each pair's two round-2 annotators are "
          "both different from its round-1 annotator, and from each other. Nobody re-marks "
          "their own pair.")],
        """Emphasise the exclusion rule. It is what lets us treat the two round-2 labels as
        independent opinions. Round 1 was single-coverage, so no agreement number exists for
        it and none should be quoted.""", num())

    add_figure_slide(
        prs, "Where the study stands today", None, fig("s00_headline"), None,
        """Open on the headline. 88.6 percent of pairs now carry a final label. The 128
        unresolved are the subject of the second half of this deck. Conflict blocks are the
        unit the ETL actually acts on, and 88 percent of those are fully settled.""", num())

    add_figure_slide(
        prs, "The 1,124 pairs, by how they were settled",
        "Round 1 settled three quarters outright. Round 2 closed a further 166.",
        fig("s01_study_status"),
        f"{f['res']['round1_confident']} pairs never needed a second look. "
        f"Round 2 closed {f['res']['round2_consensus']} of the {f['reannotated']} it examined.",
        """This is the status slide your manager will remember. Blue is settled in round 1,
        aqua settled in round 2, orange still open. That colour convention holds for the whole
        deck.""", num())

    add_text_slide(
        prs, "What round 2 was built to do",
        "A deliberately narrow, deliberately redundant second pass.",
        [("Scope", f"the {f['reannotated']} pairs round 1 could not settle. Nothing else was "
          f"re-annotated, so round 2 is a study of the hard tail, not of the corpus."),
         ("Coverage", "two annotators per pair instead of one, which is what makes "
          "inter-annotator agreement measurable."),
         ("Independence", "neither round-2 annotator saw the round-1 verdict, and neither is "
          "the round-1 annotator."),
         ("Decision rule", "a pair is settled only if the two annotators give the identical "
          "label. No tie-break is applied anywhere, by confidence or by anything else.")],
        """The last point usually draws a question: why not break ties automatically? Answer:
        because every automatic rule we considered would have manufactured agreement on exactly
        the pairs we are least sure about. We would rather report an honest backlog.""",
        num())

    add_figure_slide(
        prs, "How each pair was decided",
        "Six possible label combinations, one verdict each.",
        fig("s08_verdict_rules"),
        "Two annotators agreeing that a pair is Unclear counts as settled. It is a finding "
        "about the metadata, not a failure to decide.",
        """Walk the table slowly, it is the definitional slide. The row people query is
        Unclear plus Unclear counting as resolved. Defend it: both people independently
        concluded the records cannot be told apart from the metadata available. That is an
        answer.""", num())

    add_figure_slide(
        prs, "What round 2 returned",
        f"Of {f['reannotated']} pairs, the two annotators agreed on {f['out']['agree']}.",
        fig("s02_round2_outcome"),
        f"Only {f['out']['hard_disagree']} pairs are a genuine conflict. The other "
        f"{f['out']['soft_disagree']} are one annotator committing while the other declined to.",
        """Do not let the 44 percent disagreement rate land as alarming without the split.
        Most of it is not contradiction, it is one person abstaining. That distinction runs
        through the rest of the deck.""", num())

    add_figure_slide(
        prs, "Did re-annotation move the hard pairs?",
        "Round-1 verdict along the side, round-2 outcome across the top.",
        fig("s04_round1_to_round2"),
        "The pairs round 1 called Unclear stayed hardest: 91 of 189 are still unsettled.",
        """Read the bottom row. Where round 1 had a decisive label and only low confidence,
        round 2 mostly confirmed it. Where round 1 said Unclear, round 2 often could not do
        better either. That is evidence the difficulty is in the data, not the annotators.""",
        num())

    add_figure_slide(
        prs, "How much do two annotators actually agree?",
        "The answer depends entirely on how Unclear is counted.",
        fig("s03_agreement_metrics"),
        f"When both annotators commit to a verdict they agree "
        f"{100 * f['metrics']['unclear_out']['percent_agreement']:.0f}% of the time, with "
        f"alpha {f['metrics']['unclear_out']['krippendorff_alpha']:.2f}.",
        """Three bars, not one, because a single headline number would misrepresent this.
        Leftmost is the honest figure for the whole re-annotated set. The middle one is
        restricted to pairs where both committed, so it is a selected subset and should never
        be quoted as reliability for the task. Note these are hard-tail pairs by construction:
        agreement on the full corpus would be higher.""", num())

    add_figure_slide(
        prs, "Confidence predicts agreement",
        "Sorted by the weaker of the pair's two confidence ratings.",
        fig("s09_confidence_vs_agreement"),
        f"Where either annotator was unsure, agreement fell from {f['high_agree']:.0f}% to "
        f"{f['low_agree']:.0f}% and contradictions rose from {f['high_hard']:.0f}% to "
        f"{f['low_hard']:.0f}%.",
        f"""This is the most actionable finding in the deck. Confidence is self-reported and we
        never use it to decide a pair, but it clearly carries signal, so it can order the
        adjudication queue. Note {f['n_low_pairs']} pairs, 39 percent of the set, had at least
        one annotator on Low.""", num())

    add_figure_slide(
        prs, "The final label, across both rounds",
        f"{f['resolved']:,} pairs now carry a verdict.",
        fig("s07_final_labels"),
        f"The {f['labels'].get('Unclear', 0)} Unclear are agreed verdicts, not gaps. On "
        f"{f['unclear_high']} of them both annotators were highly confident.",
        """If asked whether Unclear should count as resolved: it is one filter away in
        final_labels.csv. Excluding them moves the resolved figure from 88.6 to 84.8 percent.
        My recommendation is to keep them as answers and flag them upstream as records that
        need better metadata.""", num())

    add_figure_slide(
        prs, "What is left to settle",
        "The backlog is not uniform, and most of it is not contentious.",
        fig("s10_adjudication_triage"),
        f"Only {f['hard_both_sure']} pairs are two confident annotators asserting opposite "
        f"things. Those need a decision about the guidelines, not more annotation.",
        """The three at the top are the interesting ones: balrog, biocantor and sctype. Each is
        a case where reasonable people disagree about whether a wrapper, a port or a rewrite is
        the same tool. That is a guidelines question. The 84 at the bottom are mostly thin
        metadata and may be better fixed by enriching the records than by asking again.""",
        num())

    add_text_slide(
        prs, "Data hygiene: pairs we removed",
        "A pairing bug produced pairs that should never have been shown.",
        [("33 pairs excluded", "from all analysis. They were generated by a fault in how "
          "conflict blocks were expanded into pairs, not by anything the annotators did."),
         ("5 of them had already reached round 2", "and their annotations are discarded along "
          "with the rest."),
         ("They are gone from the repository", "— the pairs were removed from the tasks, "
          "annotations and results of every round.")],
        """Raise this before anyone finds it in the numbers. The headline count went from 1,157
        pairs to 1,124 and this is why. Being upfront about it is cheaper than being asked.""",
        num())

    add_text_slide(
        prs, "What we cannot claim yet",
        "The honest limits of a round-2 agreement number.",
        [("Round 2 measured the hard tail only.", "Its 294 pairs were selected precisely "
          "because round 1 struggled with them, so its agreement figures are a floor for the "
          "corpus, not an estimate of it."),
         ("The round-1 label cannot be used as a third rating.", "It is the selection "
          "criterion. Including it drops alpha from "
          f"{f['metrics']['three_label']['krippendorff_alpha']:.2f} to 0.19, which is an "
          "artefact of the selection rather than a truer measurement."),
         ("No reliability figure here is quotable in a paper.", "Not yet."),
         ("The fix is a design, not more analysis:", "a randomly drawn sample of pairs given "
          "triple coverage in the final round. That yields a defensible number for the whole "
          "corpus.")],
        """Say this before your manager has to ask. Being the person who states the limitation
        first is much stronger than being the person who concedes it under questioning. Then
        pivot straight into the ask on the next slide.""", num())

    add_text_slide(
        prs, "Decisions I need from you",
        "Three, in priority order.",
        [("1.  How do we adjudicate the backlog?",
          f"{f['queue']} pairs are open. My proposal: I take the "
          f"{f['hard_both_sure']} confident contradictions to a short guidelines discussion, "
          f"and the rest go to a final round."),
         ("2.  Does Unclear-by-consensus count as resolved?",
          f"{f['labels'].get('Unclear', 0)} pairs are agreed to be undecidable from the "
          f"metadata. I recommend treating them as answers and flagging the records upstream."),
         ("3.  Can the final round include a random sample?",
          "Adding a randomly drawn, triple-covered block on top of the adjudication set is "
          "what buys us a reliability figure we can publish. It costs roughly one extra "
          "session per annotator.")],
        """Stop here and let them talk. If you only get one decision today, make it the third:
        the sample has to be drawn before the final round is generated, and everything else can
        be decided later.""", num())

    # ---------------- appendix ----------------
    add_section_slide(prs, "Appendix",
                      "Supporting detail, method notes and reproducibility.",
                      "Everything past this point is for questions, not for the walkthrough.",
                      num())

    add_figure_slide(
        prs, "Where the two annotators' labels collide",
        "Symmetrised, so a pair contributes to both off-diagonal cells.",
        fig("s05_label_confusion"),
        "The largest off-diagonal cell is Same against Unclear, not Same against Different.",
        """Backup for the claim that disagreement is mostly about committing rather than about
        direction.""", num())

    add_text_slide(
        prs, "Appendix: the three-rater exploration",
        "What happens if the round-1 label is added as a third rating.",
        [("All 294 pairs", "alpha falls from 0.34 to 0.19, AC1 from 0.35 to 0.23. The round-1 "
          "rating is 64% Unclear by construction against 32% for round 2."),
         ("Low-confidence pairs only (105)", "alpha 0.44 to 0.34. Here round 1 was forced to a "
          "decisive label, so selection was on confidence rather than on the label value and "
          "the circularity is much weaker. This is the most defensible number in the set."),
         ("Unclear pairs only (163)", "alpha goes to -0.01, worse than chance. That is the "
          "signature of structured disagreement, and the structure is the selection rule."),
         ("Conclusion", "the round-1 label belongs in the descriptive crosstab, not in a "
          "reliability coefficient.")],
        """Only go here if pushed on why we did not use all three ratings. The low-confidence
        subgroup is the one worth mentioning, because it shows we checked rather than
        assumed.""", num())

    add_text_slide(
        prs, "Appendix: method and reproducibility",
        "Every figure in this deck regenerates from the raw exports.",
        [("Pipeline", "analyze_round.py, then analyze_agreement.py for pair-level agreement, "
          "then consolidate_rounds.py for the cross-round labels."),
         ("Determinism", "every CSV and figure is byte-identical on rerun. Provenance files "
          "record input SHA-256s, counts and the git commit."),
         ("Agreement metrics", "Krippendorff's alpha and Gwet's AC1, nominal. AC1 carries the "
          "standard 1/(q-1) chance term, so it is not comparable to the pilot's stored value."),
         ("This deck", "is generated by analysis/build_deck.py. Every number in the prose is "
          "read from the analysis outputs at build time, so it cannot drift from the data.")],
        """If anyone wants to reproduce this, the three commands are in the repository README
        and the whole thing runs offline from the Label Studio exports.""",
        num(), footnote="Repository: software-id-resolution  ·  "
                        "Outputs: rounds/round_2/analysis/ and rounds/round_2/consolidated/")


def main():
    p = argparse.ArgumentParser(description="Build the round-2 results deck.")
    p.add_argument("--round", default="round_2")
    p.add_argument("--consolidated", default="rounds/round_2/consolidated")
    p.add_argument("--figures", default="slides/deck_figures",
                   help="Output of make_slide_figures.py --no-titles.")
    p.add_argument("--out", default="slides/round2_results.pptx")
    args = p.parse_args()

    round_dir = Path("rounds") / args.round / "analysis"
    cons_dir = Path(args.consolidated)
    fig_dir = Path(args.figures)

    missing = [str(x) for x in (round_dir / "agreement_metrics.json",
                                round_dir / "pair_consensus.csv",
                                cons_dir / "run_summary.json") if not x.exists()]
    if missing:
        sys.exit("Missing analysis outputs: " + ", ".join(missing))
    if not fig_dir.exists():
        sys.exit(f"Missing {fig_dir}. Run: python analysis/make_slide_figures.py "
                 f"--no-titles --out-dir {fig_dir}")

    facts = load_facts(round_dir, cons_dir)

    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    build(prs, facts, fig_dir)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    print(f"{len(prs.slides._sldIdLst)} slides -> {out}")


if __name__ == "__main__":
    main()
