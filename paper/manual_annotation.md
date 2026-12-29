# Manual annotation: Methods and Results (draft)

## Methods

### Pairs

The automated identity-resolution step left 1,104 conflict blocks: groups of metadata records it suspected described the same tool but could not confirm. Each block was expanded into pairs of records, giving 1,157 pairs. After annotation, 33 pairs were excluded because a pairing error had created them, leaving 1,124 pairs for analysis.

### Annotation task and guide

Annotators saw the metadata of both records side by side and answered whether they described the same software (*Same*, *Different* or *Unclear*), with a confidence level (*High*, *Medium* or *Low*) and optional notes. The guide defined *Same* as the same software even if hosted separately, *Different* as distinct software projects, and *Unclear* as insufficient evidence. It covered forks that continue a project (*Same*), derived projects that diverge (*Different*), independent implementations (*Different*) and ambiguous forks (*Unclear*), and asked annotators to choose *Unclear* rather than guess. The criteria were written before the pilot, presented at the pilot, and repeated before later rounds.

### Annotation rounds

A pilot on 27 pairs, each labelled by 15 to 17 people, served as training and is not part of the dataset. Three rounds followed, with 16 annotators (Figure 1, Table 1). In round 1, one annotator labelled each pair. Pairs labelled *Unclear* or with low confidence went to round 2, where two other annotators labelled each one independently (294 pairs after exclusions). In round 3, a random sample of 170 pairs was labelled by three annotators each, none of whom had seen the pair before. Of these, 119 had been settled in round 1 and 51 had been through round 2.

### Agreement

We report percent agreement, Krippendorff's α and Gwet's AC1, with 95% confidence intervals from 2,000 bootstrap resamples of pairs. *Unclear* is an abstention rather than a third category of software identity, so we computed agreement on all three labels and again on *Same* and *Different* only. All agreement figures use the annotators' original labels. Intervals for proportions are Wilson intervals.

### Final labels

Each pair took its label from the strongest evidence available: the round 3 majority, then unanimous agreement in round 2, then the confident round 1 label. Pairs without any of these remained unresolved. No label was changed after annotation.

## Results

### Annotators agreed well when they committed to a label

In the random sample, α was 0.58 (95% CI 0.50 to 0.66) for the three labels and 0.78 (95% CI 0.69 to 0.86) for *Same* against *Different* (Table 2, Figure 2A). The three annotators were unanimous on 107 of 170 (63%, 95% CI 55% to 70%). In 40 pairs the disagreement involved only *Unclear*, and in 23 at least one annotator said *Same* and another *Different*.

*Unclear* was the least reproducible label. When one annotator chose it, another annotator of the same pair agreed 41% of the time, compared with 82% for *Same* and 78% for *Different* (Figure 2B). Its use ranged from 0% to 38% of labels across annotators.

### Difficult pairs remained difficult

Agreement on the pairs selected for round 2 was much lower, with α = 0.34 (95% CI 0.25 to 0.42). The round 3 pairs that had previously gone to round 2 gave a similar value with different annotators, α = 0.32 (95% CI 0.17 to 0.46), which suggests that the difficulty lies in the pairs rather than in who labelled them.

### Confident single annotations were mostly right

Round 3 tested 119 of the 830 labels accepted from a single confident annotator. The majority confirmed 106 of 119 (89%, 95% CI 82% to 94%), reversed 7 of 119 (6%, 95% CI 3% to 12%), and judged 6 *Unclear* (Table 4, Figure 4). Applied to all 830 such labels, this suggests about 49 reversals (95% CI 24 to 97). Labels from round 2 consensus were confirmed less often (16 of 27), as expected for pairs selected for being difficult.

### Pairs with missing links were harder to settle

Round 1 could not settle 131 of 169 (78%, 95% CI 71% to 83%) of the pairs in which at least one record had no repository or web page, compared with 163 of 955 (17%, 95% CI 15% to 20%) when both records had one (Figure 3A). Pairs with a Galaxy record were also harder overall (53% against 18%), but not when both records had a link (15% against 17%). The effect is therefore associated with missing links rather than with the source itself.

The type of disagreement also differed. In round 3, none of the 24 pairs with a missing link produced a *Same* against *Different* conflict, whereas 23 of the 146 pairs with links did (Figure 3B). Missing information led annotators to abstain, while direct contradictions arose when the evidence was available but open to interpretation.

Confidence was informative: two annotators gave the same label in 89% of comparisons when both reported high confidence, and in 58% when at least one reported low confidence (Figure 3C).

### Final dataset

Annotator labels alone settled 1,018 of 1,124 pairs (91%): 582 *Same*, 380 *Different* and 56 *Unclear*. The other 106 remained unresolved. All pairs were settled in 971 of 1,074 conflict blocks (Table 3).

### Human reference for automated curation

As a reference for automated curation, we compared each round 3 annotator with the other two whenever those two agreed. Annotators matched them in 84% of 380 comparisons (95% CI 80% to 88%). They gave the opposite label in 5% and *Unclear* in 7%. Pairs where the other two disagreed are left out, so this describes performance on the more clear-cut pairs.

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
