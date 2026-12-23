# When Does an Outer Loop Pay for Itself? A Pilot Break-Even Test at Equal Budget

Author names to be added.

## Abstract

Some AI systems now improve their own way of improving. An outer loop edits the improvement procedure, tests the edit and keeps it if it works. Those tests cost budget that a single loop could spend on the task. When does the outer loop earn that back? This is a pilot on small image-sorting tasks, with no language model. Every arm gets the same budget, tests of improvers included. Over 900 series, we vary the quality of the starting improver, the budget and the series length. The main hypothesis held: 9 of 9 checks, written before the first run, passed. From the weakest quarter of starts, nested loops beat one long run by 11.2 to 17.5 points of accuracy. From the best start they lost by 1.4 to 6.2. But a single loop that adjusts its own step size was the stronger rival: nested loops were clearly ahead of it in 0 of 15 settings and clearly behind in 12. A planned probe called the winner right on 70% of unseen series, against 60% for always guessing the more common result. Simply scoring the starting improver, a check added after the first run, reached 81%.

## 1 Introduction

A loop that proposes a change, tests it and keeps what helps can improve many things that have a score. Recurva [1], STOP [2] and AIDE² [3] put a second loop around the first. This outer loop changes the improver itself: its prompts, stored lessons or search settings.

To judge a new improver, the outer loop must run it. With a poor starting improver, that can be money well spent. With a good one, little is left to gain and the cost remains. Published gains often cannot settle this, because the budgets of the arms are not matched [4]. In Recurva's main comparison, the two-loop system tries several candidates per task and the baseline makes one attempt. In our small rebuild at equal budget, the outer loop helped a random starting improver and hurt a tuned one. That led to three hypotheses:

1. At equal token cost, the outer loop's edge shrinks as the starting procedure gets better, and turns negative for a well-tuned one.
2. The edge grows with series length, and the break-even length is longer when the starting procedure is stronger.
3. A short probe predicts the sign of the edge better than always guessing the more common sign.

The first is no surprise in direction. What is open is where the line falls, and whether the outer loop is still needed once a single loop can adjust itself.

## 2 Related work

**Improving the improver.** STOP [2] shows that an improved improver can beat its seed on new tasks, and names a closer study of seed improvers as future work. AIDE² [3] tests whether its evolved agent is also a better improver, and calls the result inconclusive. A census [4] finds that few such studies compare an earlier and a later improver from the same start at a matched budget. ErrorBook-RSI [5] does compare from one start: the evolved improver beats the original, yet both leave the agent worse than it began.

**When does it pay?** The closest study [6] lets a language model rewrite the rule that decides what to test next. It charges for the rewrite and derives how many rounds are needed to break even: the more room the fixed rule leaves below the best one, the fewer. Rewriting loses where the fixed rule already fits. Our first hypothesis is the same idea for a different object. Three things differ. Their rewrite is paid for once, while our outer loop pays for a test on every task. They change the room through the tasks and the budget, while we start from improvers of graded quality. We also test a probe on unseen series. In turn, they use real language models and we do not. Break-even questions have also been studied for reusable tools [7] and for teams of agents [8].

**Fair budgets.** A fair comparison of optimisers counts the cost of tuning them [9]. Work on search heuristics separates tuning settings before a run from controlling them during it [10]. Our outer loop tunes across tasks. Our self-adjusting loop controls within one.

## 3 Method

**System.** A linear classifier with 65 weights tells images of two digits from images of two others. Each task has 60 visible images, 60 sealed ones and 400 for the report. The inner loop makes a random edit to the weights and keeps it if the visible score improves. Sealed images only decide between finished versions. The improver has two settings: how big an edit is, and what share of the weights it touches.

**Arms.** Each gets the same number of scored versions and two looks at the sealed images per task.

- One long run with the starting improver.
- Two frozen tries with it, each on half the budget.
- Self-adjusting loop: one run with bigger steps after a success and slightly smaller ones after a failure (the one-fifth rule [10]). Nothing carries over between tasks.
- Nested loops: half the budget for the current improver, half for an edited one. The better one moves on to the next task.

**What varies.** At each budget (50, 150 or 450 scored versions per task), we graded 36 improvers on separate practice tasks and cut them into four quality quarters. Each of 60 repeats starts once from each quarter and once from the best improver. Series have 16 tasks. No arm looks ahead, so the first tasks also show what a shorter series gives.

**Rule.** The edge is the accuracy of nested loops minus that of one long run, in points, averaged over the series. A difference is clear when its whole 95% bootstrap interval is past zero. We wrote the rule before the first run and did not change it. At each budget there are three checks. The edge is clearly above zero for the weakest quarter. It clearly falls with starting quality, and is largest for the weakest quarter. It is clearly below zero for the best start. "Supports" needs all 9. Hypotheses 2 and 3 have their own rules in the script and do not affect the verdict.

**Probe.** Before a series, we try 3 edited improvers on 2 practice tasks. We note what the best edit gains at half budget and what halving the budget costs. A simple model fitted on other repeats turns this into a guess.

## 4 Pilot results

**Hypothesis 1 held.** All 9 checks passed. Reruns with other random seeds, not stored in the result file, gave the same verdict.

| Starting improver | Points behind the best (budget 150) | Edge, budget 50 | Edge, budget 150 | Edge, budget 450 | Break-even length (50 / 150 / 450) | Nested minus self-adjusting (mean of budgets) |
|---|---|---|---|---|---|---|
| Weakest quarter | 32.4 | +15.3 [13.9, 16.8] | +17.5 [15.6, 19.5] | +11.2 [9.1, 13.4] | 2 / 2 / 4 | −8.4 [−9.6, −7.3] |
| Second-weakest | 7.0 | +5.3 [3.8, 6.9] | +0.9 [0.2, 1.5] | +1.1 [0.8, 1.4] | 4 / 10 / 6 | −2.9 [−3.5, −2.4] |
| Second-strongest | 3.2 | −2.1 [−2.8, −1.3] | −1.0 [−1.3, −0.6] | −0.8 [−1.1, −0.5] | never | −1.6 [−1.8, −1.3] |
| Strongest quarter | 1.0 | −5.8 [−6.7, −5.0] | −3.1 [−3.5, −2.7] | −1.5 [−1.7, −1.3] | never | −2.5 [−2.8, −2.2] |
| Best improver | 0.0 | −6.2 [−7.1, −5.4] | −3.6 [−4.0, −3.3] | −1.4 [−1.6, −1.2] | never | −2.5 [−2.8, −2.2] |

*Accuracy points with 95% intervals, series of 16 tasks. Break-even length: the shortest series from which the mean edge stays above zero. "Never" means not within 16.*

Between groups, the edge crosses zero where the start trails the best improver by 6.9 points [5.8, 7.9] at budget 50, 5.2 [4.5, 6.2] at 150 and 2.5 [2.3, 2.8] at 450. Part of this fall is scale: a larger budget brings all starts closer together. After only 4 tasks the line sits at 14.8, 13.1 and 10.7 points, with wide intervals.

From the best start, nested loops trail one long run by 3.7 points on average. They trail two frozen tries, which split the budget the same way, by only 1.3. So most of the loss is the cost of splitting the budget.

**Hypothesis 2 held by its rule, with a catch.** Averaged over quarters and budgets, the edge was 3.8 points [3.2, 4.3] higher on tasks 9-16 than on tasks 1-8. But weak starts produced that growth. At budget 150, the weakest quarter went from −1.0 after 1 task to +17.5 after 16, while the strongest quarter stayed near −3.1. For the best start, the edge fell by 0.8 points [0.3, 1.3]. A longer series does not rescue a good start here, because this outer loop never stops paying for tests.

**The stronger rival.** The self-adjusting loop led nested loops by 3.6 points [3.3, 3.9] on average. It was clearly ahead in 12 of 15 settings and clearly behind in 0. The 3 undecided ones were all at budget 450. At budget 150 its accuracy stays between 89% and 91% whatever the start, while one long run ranges from 61% to 92%. It has a home advantage: edit size alone explains 80% of the spread in our practice grades, and edit size is what it adjusts.

**Hypothesis 3 held, but a simpler check did better.** The probe was right on 70.4% of unseen series [68.0, 73.0], 10.0 points [7.6, 12.6] above always guessing the more common sign. It costs 31% of a 16-task budget. After the first run we also tried the start's own score on the same practice tasks, with no edits. That was right on 80.8% [78.4, 83.0] and costs 12.5%. Its lead was small at budget 450 (74.3% against 72.7%). It was unplanned and needs a fresh test. It may also rely on our tasks being alike: elsewhere, a low score may only mean a hard task.

## 5 Limits

- There is no language model. The line may fall elsewhere, or not exist, for prompts and code.
- The self-adjusting rule fits this improver unusually well. Agents may have no such ready-made rule.
- The best start was chosen with the same kind of run as the "one long run" arm, which favours that arm. The cost of finding it is not charged.
- We tested one simple outer loop, which judges each edit once on few images. A more careful one could move the line.
- Tasks in a series are alike and share images, which favours carrying an improver forward.
- The rule came before this run but after our rebuild had shown a similar pattern on related tasks, so this is not a blind test.
- Comparing an evolving improver with a frozen one does not show that late improvers beat early ones from the same start [4].

## 6 What the full study needs

1. **Agent tasks in series**, with an open model and a budget in tokens, counted the same way in every arm.
2. **Three starting procedures**: minimal, published default, and tuned on separate tasks, each graded on practice tasks not used again.
3. **The four arms above, plus an outer loop that stops testing** once edits no longer win.
4. **A strong self-adjusting single loop for agents**, such as one that revises its own instructions within a task.
5. **Both probes registered in advance**, checked on new kinds of tasks, with their cost charged.
6. **Several full runs per arm**, and a same-start comparison of early and late improvers.

If the line exists for agents, teams can check their starting procedure before paying for a second loop. If a self-adjusting loop wins there too, they may not need one.

## References

1. Explicit Recursive Self-Improvement via Nested Loops (Recurva). [arXiv 2612.29132](https://arxiv.org/abs/2612.29132)
2. Self-Taught Optimizer (STOP): Recursively Self-Improving Code Generation. [arXiv 2310.02304](https://arxiv.org/abs/2310.02304)
3. Recursive self-improvement of AI research agents. [arXiv 2609.26457](https://arxiv.org/abs/2609.26457)
4. Auditing the Product, Not the Recursion: The Evaluation Evidence Behind Recursive Self-Improvement Claims. [arXiv 2610.27610](https://arxiv.org/abs/2610.27610)
5. Better at Tasks, Better at Self-Improvement? Controlling Collateral Regressions in Recursive Self-Improvement via Error Books. [arXiv 2612.16674](https://arxiv.org/abs/2612.16674)
6. When Does Evaluation-Policy Self-Rewriting Pay Off? Scheduling Dominance, Structural-Prior Erosion, and Guarded Code Adaptation. [arXiv 2612.13251](https://arxiv.org/abs/2612.13251)
7. When Should Agents Build Reusable Tools? [arXiv 2612.17463](https://arxiv.org/abs/2612.17463)
8. Do AI Agent Teams Earn Their Keep? What Recursive Collective Intelligence Can Take Over from Human Oversight. [arXiv 2612.09314](https://arxiv.org/abs/2612.09314)
9. Optimizer Benchmarking Needs to Account for Hyperparameter Tuning. [arXiv 1910.11758](https://arxiv.org/abs/1910.11758)
10. Theory of Parameter Control for Discrete Black-Box Optimization: Provable Performance Gains Through Dynamic Parameter Choices. [arXiv 1804.05650](https://arxiv.org/abs/1804.05650)
