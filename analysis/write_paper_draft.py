#!/usr/bin/env python3
"""
Write ``paper/manual_annotation.md``: Methods and Results for the manual annotation.

Every number comes from ``paper/results.json``. The file is regenerated on each run, so edit the
wording here while results can still change, and in the manuscript once they are final.

The paper reports annotator labels only.

Usage
    python analysis/write_paper_draft.py
"""

import json
from pathlib import Path

ALPHA, AC1, PCT = "krippendorff_alpha", "gwet_ac1", "percent_agreement"


def pct(x, d=0):
    return f"{100 * x:.{d}f}%"


def sh(s):
    """k of n (share; 95% CI)."""
    return (f"{s['k']} of {s['n']} ({pct(s['share'])}, 95% CI "
            f"{pct(s['ci95'][0])} to {pct(s['ci95'][1])})")


def ci(m, k):
    return f"{m[k]:.2f} (95% CI {m[k + '_ci95'][0]:.2f} to {m[k + '_ci95'][1]:.2f})"


def main():
    r = json.loads(Path("paper/results.json").read_text(encoding="utf-8"))
    f, ag, v, d = r["flow"], r["agreement"], r["round1_validation"], r["difficulty"]
    ao, h = r["final"], r["human_ceiling"]
    pilot, _, r2d, r3d = r["design"]
    o3, ls, link, conf = r["round3_outcomes"], r["label_specific"], d["link"], d["confidence"]
    r3a, r2a = ag["round_3"], ag["round_2"]
    ex, r2v = v["expected_reversed"], r["round2_validation"]
    unclear = [a["unclear_rate"] for a in r["per_annotator"]]

    text = f"""# Manual annotation: Methods and Results (draft)

## Methods

### Pairs

The automated identity-resolution step left {f['blocks']:,} conflict blocks: groups of metadata records it suspected described the same tool but could not confirm. Each block was expanded into pairs of records, giving {f['pairs_built']:,} pairs. After annotation, {f['excluded']} pairs were excluded because a pairing error had created them, leaving {f['pairs']:,} pairs for analysis.

### Annotation task and guide

Annotators saw the metadata of both records side by side and answered whether they described the same software (*Same*, *Different* or *Unclear*), with a confidence level (*High*, *Medium* or *Low*) and optional notes. The guide defined *Same* as the same software even if hosted separately, *Different* as distinct software projects, and *Unclear* as insufficient evidence. It covered forks that continue a project (*Same*), derived projects that diverge (*Different*), independent implementations (*Different*) and ambiguous forks (*Unclear*), and asked annotators to choose *Unclear* rather than guess. The criteria were written before the pilot, presented at the pilot, and repeated before later rounds.

### Annotation rounds

A pilot on {pilot['pairs']} pairs, each labelled by {pilot['annotators_per_pair'].replace('-', ' to ')} people, served as training and is not part of the dataset. Three rounds followed, with {r3d['annotators']} annotators (Figure 1, Table 1). In round 1, one annotator labelled each pair. Pairs labelled *Unclear* or with low confidence went to round 2, where two other annotators labelled each one independently ({r2d['pairs']} pairs after exclusions). In round 3, a random sample of {f['round3_pairs']} pairs was labelled by three annotators each, none of whom had seen the pair before. Of these, {f['round3_from_settled']} had been settled in round 1 and {f['round3_from_round2']} had been through round 2.

### Agreement

We report percent agreement, Krippendorff's α and Gwet's AC1, with 95% confidence intervals from {r['bootstrap']['n']:,} bootstrap resamples of pairs. *Unclear* is an abstention rather than a third category of software identity, so we computed agreement on all three labels and again on *Same* and *Different* only. All agreement figures use the annotators' original labels. Intervals for proportions are Wilson intervals.

### Final labels

Each pair took its label from the strongest evidence available: the round 3 majority, then unanimous agreement in round 2, then the confident round 1 label. Pairs without any of these remained unresolved. No label was changed after annotation.

## Results

### Annotators agreed well when they committed to a label

In the random sample, α was {ci(r3a['three_label'], ALPHA)} for the three labels and {ci(r3a['unclear_out'], ALPHA)} for *Same* against *Different* (Table 2, Figure 2A). The three annotators were unanimous on {sh(o3['agree'])}. In {o3['soft_disagree']['k']} pairs the disagreement involved only *Unclear*, and in {o3['hard_disagree']['k']} at least one annotator said *Same* and another *Different*.

*Unclear* was the least reproducible label. When one annotator chose it, another annotator of the same pair agreed {pct(ls['Unclear']['share'])} of the time, compared with {pct(ls['Same']['share'])} for *Same* and {pct(ls['Different']['share'])} for *Different* (Figure 2B). Its use ranged from {pct(min(unclear))} to {pct(max(unclear))} of labels across annotators.

### Difficult pairs remained difficult

Agreement on the pairs selected for round 2 was much lower, with α = {ci(r2a['three_label'], ALPHA)}. The round 3 pairs that had previously gone to round 2 gave a similar value with different annotators, α = {ci(ag['round_3_sent_to_round2']['three_label'], ALPHA)}, which suggests that the difficulty lies in the pairs rather than in who labelled them.

### Confident single annotations were mostly right

Round 3 tested {v['overall']['confirmed']['n']} of the {v['n_round1_confident']} labels accepted from a single confident annotator. The majority confirmed {sh(v['overall']['confirmed'])}, reversed {sh(v['overall']['reversed'])}, and judged {v['overall']['unclear']['k']} *Unclear* (Table 4, Figure 4). Applied to all {v['n_round1_confident']} such labels, this suggests about {ex['estimate']} reversals (95% CI {ex['ci95'][0]} to {ex['ci95'][1]}). Labels from round 2 consensus were confirmed less often ({r2v['confirmed']} of {r2v['n']}), as expected for pairs selected for being difficult.

### Pairs with missing links were harder to settle

Round 1 could not settle {sh(link['yes']['flagged_in_round1'])} of the pairs in which at least one record had no repository or web page, compared with {sh(link['no']['flagged_in_round1'])} when both records had one (Figure 3A). Pairs with a Galaxy record were also harder overall ({pct(d['galaxy']['yes']['flagged_in_round1']['share'])} against {pct(d['galaxy']['no']['flagged_in_round1']['share'])}), but not when both records had a link ({pct(d['galaxy_among_linked']['yes']['share'])} against {pct(d['galaxy_among_linked']['no']['share'])}). The effect is therefore associated with missing links rather than with the source itself.

The type of disagreement also differed. In round 3, none of the {link['yes']['round3_n']} pairs with a missing link produced a *Same* against *Different* conflict, whereas {link['no']['round3_hard']['k']} of the {link['no']['round3_n']} pairs with links did (Figure 3B). Missing information led annotators to abstain, while direct contradictions arose when the evidence was available but open to interpretation.

Confidence was informative: two annotators gave the same label in {pct(conf['High']['agree'])} of comparisons when both reported high confidence, and in {pct(conf['Low']['agree'])} when at least one reported low confidence (Figure 3C).

### Final dataset

Annotator labels alone settled {ao['n_labelled']:,} of {ao['n_pairs']:,} pairs ({pct(ao['n_labelled'] / ao['n_pairs'])}): {ao['labels']['Same']} *Same*, {ao['labels']['Different']} *Different* and {ao['labels']['Unclear']} *Unclear*. The other {ao['n_unresolved']} remained unresolved. All pairs were settled in {ao['n_blocks_resolved']} of {ao['n_blocks']:,} conflict blocks (Table 3).

### Human reference for automated curation

As a reference for automated curation, we compared each round 3 annotator with the other two whenever those two agreed. Annotators matched them in {pct(h['all_references']['accuracy'])} of {h['all_references']['n_comparisons']} comparisons (95% CI {pct(h['all_references']['ci95'][0])} to {pct(h['all_references']['ci95'][1])}). They gave the opposite label in {pct(h['all_references']['opposite_label'])} and *Unclear* in {pct(h['all_references']['said_unclear'])}. Pairs where the other two disagreed are left out, so this describes performance on the more clear-cut pairs.

### Limitations

- Most final labels rest on one annotator. Round 3 estimates their error rate but does not correct it outside the sample.
- Round 2 contains only pairs selected for being difficult, so its agreement does not describe the whole dataset.
- The labels were not checked against the guide afterwards, so some may not follow it.
- The study lead was also one of the annotators.
- The annotation screen did not repeat the guide, so annotators relied on the presentations.

## Figure captions

1. **Annotation workflow.** Number of pairs at each stage. Counts for rounds 1 and 2 are after exclusions.
2. **Inter-annotator agreement.** (A) Krippendorff's α by round and set of labels. (B) Agreement per label in round 3: how often another annotator of the same pair chose the same label; n is the number of labels given. Bars show 95% bootstrap confidence intervals.
3. **What makes a pair difficult.** (A) Share of pairs labelled *Unclear* or with low confidence in round 1, by link availability, with 95% confidence intervals. (B) How the three annotators of each round 3 pair divided, by link availability. (C) Outcome of comparisons between two annotators in round 3, by the lower of their two confidence levels.
4. **Round 1 labels against the round 3 majority**, for labels accepted from one confident annotator.

Tables 1 to 4: `tables/rounds`, `tables/agreement`, `tables/final_labels`, `tables/earlier_vs_round3`.
"""
    Path("paper/manual_annotation.md").write_text(text, encoding="utf-8")
    print("paper/manual_annotation.md written")


if __name__ == "__main__":
    main()
