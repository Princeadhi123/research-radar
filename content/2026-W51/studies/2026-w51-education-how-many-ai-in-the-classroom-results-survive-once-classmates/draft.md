# How Many AI-in-the-Classroom Results Survive Once Classmates Are Allowed to Resemble Each Other? A Pilot Audit

Author names to be added.

## Abstract

Many studies of AI in education give a tool to one whole class and compare it with another class. The usual t test treats every student as independent, but classmates share a room, an hour and a teacher. How alike must classmates be before chance differences between classes could explain a reported gap? This is a pilot: it re-reads numbers printed in arXiv papers. Nine searches found 219 papers, we opened 69, and 16 qualified. Our hypothesis was that more than half of the significant results from one or two classes per condition include zero at an intraclass correlation (ICC) of 0.10. The pilot is inconclusive. Our rule, written before the first search, asks for at least 5 such results, and we found 3. All 3 include zero at 0.10, and 2 already at 0.05, but the true share could be anywhere from 29% to 100%. Two of the 3 gaps speak against AI, so the problem weakens claims of harm as well as claims of benefit. And 23 of the 69 papers do not print the numbers this check needs.

## 1 Introduction

One class learns with a chatbot, another as usual. The chatbot class does worse on the test. Was it the chatbot, or was it simply a different class?

The usual t test cannot say. It counts every student as a separate piece of evidence. The intraclass correlation (ICC) puts a number on how alike classmates are. At 0 they are no more alike than strangers. At 0.10, a tenth of all variation in scores sits between classes. That sounds small. Yet at ICC 0.10, with one simulated class per condition and no true gap, the t test raised a false alarm in 34% of trials.

This is an old lesson in education research [2, 3]. Our searches found no count of how often it matters for studies of AI chat tools. The question came from one such paper [1]. It says openly that with one intact cohort per condition, the effect cannot be separated from differences between cohorts. It does not say how much likeness its gaps could absorb.

We set three hypotheses before the search:

1. More than half of the significant results from studies with one or two classes per condition include zero at ICC 0.10.
2. Studies that randomise students inside a class report smaller average effects than studies that assign whole classes.
3. Fewer than one in four whole-class studies mention the problem or report an ICC.

Only the first has a pass/fail rule in this pilot.

## 2 Related work

**Planning values.** Hedges and Hedberg [2] compiled ICCs from American schools. They suggest using such values for this kind of check: would a significant result have held if clustering had been counted? They note that guidelines of 0.05 to 0.15 have sometimes been used, and that roughly 0.15 to 0.25 may fit better. The What Works Clearinghouse [3] assumes 0.20 for achievement scores, by default, when it corrects a study that ignored clustering.

**AI studies.** A recent meta-analysis finds that large language models have a positive but uneven effect on student learning [4]. A word search of its text found no mention of intact classes, nested data or ICCs.

**The same point elsewhere.** A comment on a trial of physics lessons [5] argues that its intervals were too narrow because the analysis ignored clustering. With one teacher in each group, it adds, the effect of the lessons could not be identified at all. Designs in which intact groups get a treatment, but not at random, are known as clustered observational studies [6].

**Done well.** A randomised trial across many universities [7] reports its learning gain at class level as well as student level. Both are clear of zero.

## 3 Method

**Which papers count.** arXiv papers in English, from December 2022 on. Learners used a chat tool or tutor built on a large language model. A separate group had none, or another version. Researchers or the timetable formed the groups. The outcome was a test, exam or marked task taken after the learning, without the tool. The paper prints sizes, means and SDs, or an exact t or F. Paid crowd workers do not count.

**Who was assigned.** We keep three kinds apart: whole classes, students one by one, and not stated. One semester of a course counts as one class. Papers that assigned students one by one are the yardstick, and we stopped counting them after ten. They need no class correction. We only show what their numbers would be worth had whole classes of 30 been assigned.

**The correction.** With one class per condition, likeness adds `r × (s1² + s2²)` to the squared standard error of the gap. Here `s1` and `s2` are the two SDs and `r = ICC / (1 − ICC)`. The version for several classes is in the script. The break-even ICC is the value at which the 95% interval first touches zero. We treat the ICC as known and keep the usual degrees of freedom. Both choices favour the papers. In simulated classes at ICC 0.10, the corrected interval raised false alarms in 4.8% of trials [4.5, 5.1], close to the intended 5%.

**The rule.** It was written into the script before the first search and not changed. The set: lead results of papers with one or two whole classes per condition, significant when students are treated as independent. The paper that prompted the question is not counted. The share: the part whose interval includes zero at ICC 0.10. Fewer than 5 results means "inconclusive", whatever the share. With 5 or more, "supports" needs the exact 95% interval of the share to lie wholly above 50%.

**Who did the work.** One AI reader chose the papers and copied the numbers, checking each number twice against the text.

## 4 Pilot results

**Too few results for a verdict.** The searches returned 279 records of 219 papers. We opened 69. The 16 that qualified give 17 comparisons: 4 papers assigned whole classes [8–11], 2 do not say [12, 13] and 10 assigned students one by one [14–23]. Of the 4 whole-class papers, 3 have a significant gap, each with one class per condition. All 3 gaps reach zero at ICC 0.10, and 2 of them already at 0.05. That is the predicted direction, but the exact interval for the share runs from 29% to 100%.

| Significant lead results | Learners | Gap in SD | Break-even ICC | Clear of zero at ICC 0.05 / 0.10 / 0.15 |
|---|---|---|---|---|
| **Whole classes** | | | | **1 / 0 / 0 of 3** |
| Fractions: chatbot in grade 5 against usual lessons in grade 4 [8] | 13 + 9 | −1.04 | 0.066 | yes / no / no |
| Physics: semester with ChatGPT against the one before [9] | 36 + 40 | −0.65 | 0.026 | no / no / no |
| Writing knowledge: AI chat with a dashboard against without [10] | 27 + 25 | +0.64 | 0.011 | no / no / no |
| **Not stated** | | | | **1 / 1 / 1 of 2** |
| Spoken English: ChatGPT against pair work [12] | 190 + 190 | +0.64 | 0.284 | yes / yes / yes |
| Music theory: teaching an AI pupil against studying alone [13] | 16 + 12 | +0.94 | 0.030 | no / no / no |
| **One by one, had it been classes of 30** | | | | **2 / 1 / 0 of 4** |
| Privacy law: ChatGPT against no tool [14] | 38 + 31 | +1.25 | 0.146 | yes / yes / no |
| Statistics: AI practice that adapts against AI study the student steers [15] | 27 + 34 | +0.87 | 0.060 | yes / no / no |
| Recall after coding: ChatGPT against web search [16] | 29 + 26 | −0.74 | 0.032 | no / no / no |
| Law: AI role-play scenes against plain AI chat [17] | 37 + 37 | +0.56 | 0.013 | no / no / no |

*Plus means the group with the AI tool, or with its newer version, scored higher. The four one-by-one results stand as they are; their last two columns are a what-if.*

**Checks.** The answer stays 3 of 3 with each paper's strongest printed test, and 2 of 2 without the whole-class paper we doubt most [10].

**Much of this is arithmetic.** With one class of 30 per condition, a gap must exceed 1.08 SD to survive ICC 0.10. Endless students in each class would only lower that to 0.92. More classes help far more: with 10 per condition, 0.32 is enough. Our three gaps lie between 0.64 and 1.04.

**The problem cuts both ways.** Two of the three gaps go against AI. So does the gap in the fourth whole-class paper [11], which re-analyses a school trial with 13 and 17 classes. Its raw means do not differ significantly. Its own test groups pupils by class and gives p = .020, or .059 after correcting for six tests.

**Hypotheses 2 and 3.** Ignoring direction, the median gap was 0.65 SD in whole-class papers and 0.29 SD where students were assigned one by one. One of the 4 whole-class papers mentions the class problem, which is exactly the line the hypothesis draws. The groups are too small to settle either.

**What papers do not print.** Of the 9 opened papers that gave whole classes one condition and compared learning, 5 lack the numbers our check needs. That is not always a fault. Some papers report medians, odds ratios or standardised effects, and one [7] already works at class level.

**Papers opened and left out, by reason:**

- Numbers our check needs are not printed (23). Whole classes: 2510.00946, 2605.21374, 2611.19099, 2512.12306, 2605.05410. Others: 2509.16262, 2509.16778, 2602.18807, 2504.00408, 2507.07767, 2510.16019, 2609.29995, 2505.22526, 2409.15981, 2505.08672, 2607.08849, 2511.15504, 2609.16784, 2404.13414, 2610.27881, 2310.13712, 2406.07571, 2612.21169.
- No test of what learners can do without the tool (11): 2508.06254, 2605.12923, 2608.05171, 2606.30547, 2512.04630, 2603.24940, 2403.12737, 2307.00150, 2309.14534, 2501.09210, 2309.10419.
- Groups formed by use, or the same people in both (6): 2606.01375, 2512.23633, 2602.08893, 2309.13060, 2506.17006, 2607.03023.
- Paid crowd workers (6): 2409.11645, 2604.07469, 2404.17460, 2604.02221, 2610.26411, 2310.01420.
- Not an AI chat tool or tutor (2): 2507.21536, 2409.10446.
- Study plan without results (2): 2403.19506, 2308.10454.
- Assigned one by one, read after the first ten (2): 2609.28470, 2603.28596.
- Probably the same learners as [10] (1): 2506.16312.

## 5 Limits

- **One archive, one reader.** We searched arXiv only, and no second person has checked the choices or the numbers. We screened on abstracts. A second pass over the abstracts we had ruled out added four papers to the opened pile, and none qualified.
- **The ICC is assumed.** With one class per condition nobody can estimate it. The published values we cite come from American schools. Short university lessons may differ in either direction.
- **Class counts are assumed where not printed.** The "not stated" rows use one class per 30 learners.
- **Shaky rows.** In [10] the text and Table 2 swap the two group sizes, and the printed t does not match the means. Another paper, probably on the same learners (2506.16312), says they were assigned at random. In [12] we pooled the rows for women and men. In [13] the printed F does not fit the printed means. In [15] we worked out the SDs from standard errors. In [11] the SDs cover pupil-sessions, not pupils.
- **Only chance differences are covered.** The fraction study compared two grades, and its gap was there before the lessons. The physics study compared two semesters. No ICC repairs that.
- **Including zero is not proof of no effect.** It means these data cannot tell.

## 6 What the full study needs

1. **More results.** If the true share is 80%, an 80% chance of a clear answer takes about 23 significant whole-class results. We found 3.
2. **More places to look:** ERIC and the main learning-technology venues as well as arXiv.
3. **Two people** who choose papers and copy numbers separately, with the rules filed in a public registry first.
4. **Real ICCs.** Ask authors for class-level scores and estimate how alike classmates are in short AI lessons at university.
5. **A finer split** by number of classes, and by whether AI helped or hurt.
6. **Something to use:** the open table and a small calculator for authors and reviewers.

Authors need not wait. They can print the sizes, means, SDs and number of classes, say who was assigned, and give the break-even ICC. With one class per condition that takes two lines: `r = ((gap / t)² − s1²/n1 − s2²/n2) / (s1² + s2²)` and `ICC = r / (1 + r)`, where `t` is the usual cut-off for a 95% interval.

## References

1. Do AI Learning Modes Improve Learning Outcomes? An Empirical Study in AI Education. [arXiv 2612.22620](https://arxiv.org/abs/2612.22620)
2. Hedges and Hedberg (2006). Intraclass Correlation Values for Planning Group Randomized Trials in Education. [Northwestern IPR working paper 06-12](https://www.ipr.northwestern.edu/documents/working-papers/2006/IPR-WP-06-12.pdf)
3. What Works Clearinghouse Procedures Handbook, Version 4.0. [Handbook, page 16](https://ies.ed.gov/ncee/wwc/docs/referenceresources/wwc_procedures_handbook_v4.pdf)
4. A Meta-Analysis of LLM Effects on Students across Qualification, Socialisation, and Subjectification. [arXiv 2509.22725](https://arxiv.org/abs/2509.22725)
5. Comment on "Examining the effect of counter-narratives about physics on women's physics career intentions". [arXiv 2305.14156](https://arxiv.org/abs/2305.14156)
6. Nonparametric identification of causal effects in clustered observational studies with differential selection. [arXiv 2206.10364](https://arxiv.org/abs/2206.10364)
7. Instructor-designed AI improves learning in a randomized trial across 19 universities. [arXiv 2611.19099](https://arxiv.org/abs/2611.19099)
8. Exploring Fraction Comprehension and Interest in Elementary Education Through AI-Powered Personalized Learning. [arXiv 2608.04892](https://arxiv.org/abs/2608.04892)
9. ChatGPT in the Classroom: Boon or Bane for Physics Students' Academic Performance? [arXiv 2312.02422](https://arxiv.org/abs/2312.02422)
10. Can theory-driven learning analytics dashboard enhance human-AI collaboration in writing learning? Insights from an empirical experiment. [arXiv 2506.19364](https://arxiv.org/abs/2506.19364)
11. Beyond the Implant: AI and the Burden of Reaching the Scientific Frontier. [arXiv 2612.02860](https://arxiv.org/abs/2612.02860)
12. Generative AI and Oral Proficiency: How ChatGPT Is Transforming English Language Speaking Practice. [arXiv 2611.09898](https://arxiv.org/abs/2611.09898)
13. Exploring the Impact of an LLM-Powered Teachable Agent on Learning Gains and Cognitive Load in Music Education. [arXiv 2504.00636](https://arxiv.org/abs/2504.00636)
14. Short-Term Gains, Long-Term Gaps: The Impact of GenAI and Search Technologies on Retention. [arXiv 2507.07357](https://arxiv.org/abs/2507.07357)
15. Do Gains from Generative AI-Enabled Adaptive Pretesting Persist? Evidence from a Retention Study. [arXiv 2606.22328](https://arxiv.org/abs/2606.22328)
16. Your Programming Students' Cognition with ChatGPT: Higher Performance, Lower Retention, and Reduced Ownership. [arXiv 2609.21194](https://arxiv.org/abs/2609.21194)
17. AI Cosmos: An Agentic Infra for Situated Learning. [arXiv 2610.40031](https://arxiv.org/abs/2610.40031)
18. Explanations from ChatGPT: Targeted Task Improvements but No Generalized Gains in Metacognitive Abilities for Intermediate Language Learners. [arXiv 2611.34956](https://arxiv.org/abs/2611.34956)
19. From Passive Watching to Active Learning: Empowering Proactive Participation in Digital Classrooms with AI Video Assistant. [arXiv 2409.15843](https://arxiv.org/abs/2409.15843)
20. The GPT Surprise: Offering Large Language Model Chat in a Massive Coding Class Reduced Engagement but Increased Adopters Exam Performances. [arXiv 2407.09975](https://arxiv.org/abs/2407.09975)
21. AI-supported data analysis boosts student motivation and reduces stress in physics education. [arXiv 2412.20951](https://arxiv.org/abs/2412.20951)
22. Investigation of the effectiveness of applying ChatGPT in Dialogic Teaching Using Electroencephalography. [arXiv 2403.16687](https://arxiv.org/abs/2403.16687)
23. Exploring the Design Space of Cognitive Engagement Techniques with AI-Generated Code for Enhanced Learning. [arXiv 2410.08922](https://arxiv.org/abs/2410.08922)
