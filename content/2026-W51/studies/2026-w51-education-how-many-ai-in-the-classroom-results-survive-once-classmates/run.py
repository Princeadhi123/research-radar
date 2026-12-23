"""How many AI-in-the-classroom results survive once classmates are allowed to resemble each other?

A pilot audit. It re-reads summary numbers printed in open arXiv papers. No student data, no new experiment.

THE PROBLEM. Many studies give an AI tool to one whole class and compare it with another class. The usual t test treats
every student as independent. Classmates are not: they share a room, an hour and a teacher. The intraclass correlation
(ICC) says how alike they are: 0 = no more than strangers, 0.10 = a tenth of all variation in scores sits between classes.

Everything from here to the end of this note was written before the first search and before any number was extracted.

WHAT COUNTS. A paper qualifies if all of these hold.
 1. On arXiv, in English, first submitted from 1 December 2022 (ChatGPT's release) to 23 December 2026.
 2. Learners (pupils, students or trainees, not paid crowd workers) used a chat tool or tutor built on a large language
    model: software that answers or coaches them in response to what they type or say.
 3. A group that had the tool is compared with a separate group that did not, or that had a different version of it.
    Groups were formed by the researchers or the timetable. Left out: groups students chose for themselves, groups
    formed afterwards by how much they used the tool, comparisons of a person with themselves, and assignment of pairs
    or small teams. A crossover study enters with its first period only.
 4. The outcome is a score for what learners know or can do, taken after the learning: a test, exam, quiz or marked
    task. Opinions, confidence, time, and work done with the tool open do not count. If a paper does not say whether AI
    was allowed, something called a post-test, exam or quiz is taken to be without AI.
 5. The paper prints, for both groups, the number of learners, the mean and the SD (or a standard error or 95% interval
    of the mean, which give the SD). Or it prints the group sizes and an exact t, or an F with one numerator degree of
    freedom. Percentages passed, medians, rank tests and p values alone are not enough.

WHO WAS ASSIGNED. "class": existing classes, sections, year groups or schools were given one condition as a whole.
 "student": learners were assigned one by one, at random or by matching. "unstated": the paper does not say.
 The number of classes per condition is the printed one. A course offering is one class unless the paper says it had
 sections. If the number is not printed, we assume one class per 30 learners (at least one) and say so.

WHICH RESULT. One lead result per independent comparison (different learners = a new comparison).
 Outcome: the total score on the first test after the learning. A test the paper says was taken without AI goes first;
 tests go ahead of course grades; if there is no total, the first part printed.
 Groups: AI against no AI. If every group had AI, the new or guided version against the plain one. With several AI
 groups, the one named first in the results table. With several groups without AI, ordinary teaching.
 Numbers: post-test means and SDs; if not printed, gain scores; if neither, the printed t or F.
 Up to two more results per comparison are stored as extras, plus any printed t or F for the lead outcome. Extras are
 used in checks only.
 A row is marked doubtful if the printed test and the printed means disagree, if a size or SD had to be derived, or if
 the text is unclear about who was assigned. Doubtful rows stay in the count; the share is also given without them.

SEARCH. Nine arXiv searches (SEARCHES below), first 200 records each by relevance. Every record whose abstract fits points
 2 to 4 is opened, in search order, with no early stop, except that papers assigning students one by one stop counting
 after ten: they are the yardstick, not the subject. One spare search is kept in case fewer than 12 papers qualify.

THE CORRECTION. Each group's squared standard error is multiplied by a design effect that depends on the ICC and on how
 many classes the group had. The 95% interval uses the t distribution with the usual Welch degrees of freedom. The ICC is
 treated as known, which favours the papers: with one class per condition nobody can estimate it from the data.
 The break-even ICC is the value at which the interval first touches zero. We look at 0.05, 0.10 and 0.15, a range that
 Hedges & Hedberg (2006, Northwestern IPR working paper 06-12) describe as a common guideline for planning school trials.
 For papers that assigned students one by one the correction does not apply: their p values stand as they are. We only show,
 as a yardstick, what the same numbers would be worth had whole classes of 30 been assigned.

PASS/FAIL RULE.
 The set: lead results from papers that assigned whole classes, with one or two classes in each condition as printed,
 where the gap is significant when students are treated as independent (two-sided p < 0.05, recomputed from the printed
 numbers). arXiv 2612.22620 is not counted: the hypothesis came from it and its break-even points were already known.
 The share: the part of that set whose 95% interval includes zero at ICC 0.10.
   supports     : at least 5 results, share above 50%, and the exact 95% interval of the share lies wholly above 50%.
   partly       : at least 5 results and a share above 50%, but its interval reaches 50% or lower.
   contradicts  : at least 5 results and the interval of the share lies wholly below 50%.
   inconclusive : fewer than 5 results, or a share of 50% or less whose interval reaches 50% or higher.

HONESTY NOTE. The arithmetic makes failure likely before any paper is read. With one class of 30 per condition a gap must exceed
 about 1.08 SD to survive at ICC 0.10, and even with endless students in each class it must exceed 0.92 SD. So the open
 question is how often AI studies with so few classes report gaps that large.

REPORTED WITHOUT A VERDICT. The same shares for all whole-class papers, for "unstated", and for the yardstick group; the share
 using all stored results, using whichever printed test is strongest for the paper, and without doubtful rows; the
 typical gap by kind of assignment; and how many whole-class papers mention the class problem (they say classmates are
 alike, report an ICC, group students by class in the model or standard errors, or name whole-class assignment as a limit).
"""
import json
import os
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
import numpy as np
from scipy import optimize, stats

SEED = 20261223
ICCS = (0.05, 0.10, 0.15)
HYPOTHESIS_SOURCE = "2612.22620"
CLASS_SIZE = 30                     # assumed when a paper does not print its number of classes

AI = ('(abs:ChatGPT OR abs:GPT OR abs:"generative AI" OR abs:GenAI OR abs:"large language model" OR abs:"large language models" OR '
      'abs:LLM OR abs:LLMs OR abs:chatbot OR abs:"AI tutor" OR abs:"AI tutors" OR abs:"AI tutoring" OR abs:"AI assistant" OR '
      'abs:"conversational agent")')
WHO = "(abs:students OR abs:pupils OR abs:learners OR abs:undergraduates)"
WHEN = "submittedDate:[202212010000 TO 202612232359]"
SEARCHES = {
    "S1": '(abs:"quasi-experimental" OR abs:"quasi-experiment" OR abs:"intact classes" OR abs:nonequivalent)',
    "S2": '(abs:"control group" OR abs:"control class" OR abs:"control groups") AND (abs:"post-test" OR abs:posttest OR abs:"test '
          'scores" OR abs:exam OR abs:"learning outcomes" OR abs:"learning gains" OR abs:"learning performance" OR abs:"academic '
          'performance")',
    "S3": '(abs:"randomized controlled trial" OR abs:"randomised controlled trial" OR abs:"randomized control trial" OR '
          'abs:"randomly assigned" OR abs:"randomized experiment") AND abs:learning',
    "S4": '(abs:"experimental group" OR abs:"experimental class" OR abs:"treatment group" OR abs:"comparison group")',
    "S5": '(abs:classes OR abs:sections OR abs:cohorts OR abs:classrooms) AND (abs:compared OR abs:comparing OR abs:comparison) AND '
          '(abs:"post-test" OR abs:posttest OR abs:exam OR abs:"learning gains" OR abs:"test scores" OR abs:grades)',
    "S6": '(abs:programming OR abs:"computer science") AND (abs:"control group" OR abs:randomized OR abs:"controlled experiment" OR '
          'abs:"between-subjects" OR abs:"semester-long")',
    "S7": '(abs:physics OR abs:mathematics OR abs:math OR abs:chemistry OR abs:biology OR abs:engineering OR abs:statistics OR '
          'abs:medical) AND (abs:"pre-test" OR abs:pretest OR abs:"post-test" OR abs:posttest OR abs:"learning gains")',
    "S8": '(abs:EFL OR abs:ESL OR abs:"second language" OR abs:"foreign language" OR abs:writing OR abs:vocabulary OR abs:speaking OR '
          'abs:reading) AND (abs:"control group" OR abs:"post-test" OR abs:posttest OR abs:"quasi-experimental" OR abs:randomized)',
    "S9": '(ti:tutor OR ti:tutoring OR ti:chatbot OR ti:"learning companion" OR ti:ChatGPT) AND (abs:"significantly higher" OR '
          'abs:"significantly outperformed" OR abs:"effect size" OR abs:"Cohen\'s d" OR abs:"Hedges\' g")',
}   # each one is sent as: AI AND WHO AND WHEN AND (the terms above)

# ---------- The data: every row can be checked against the table or section it names ----------
# Filled in after the note above was written. Each paper is at https://arxiv.org/abs/<id>.
# Judgement calls made while reading, all inside the rule above:
#  - "participants were assigned" without saying how is "unstated".
#  - A regression coefficient with its error, or an effect size with a p value, is not the exact t or F that point 5 asks for.
#  - Volunteers paid for their time are learners. People recruited through Prolific are paid crowd workers.
#  - A re-analysis of someone else's trial counts if it prints what point 5 asks for. Its own test, if that already groups pupils by
#    class, is not corrected a second time.
# On the range in the note: Hedges & Hedberg write that guidelines of 0.05 to 0.15 "have sometimes been used". "Common" was our word.
def study(id, where, what, assign, classes, n, ai, other, tests=(), extras=(), doubt="", mentions=None):
    """One comparison, with the AI group (or the newer version of the tool) first. ai and other are (mean, SD).
    tests: printed t values, or square roots of F, signed like the gap, each with its degrees of freedom (None = not printed).
    extras: other results of the same comparison, given as whatever differs from the lead result."""
    row = dict(id=id, where=where, what=what, assign=assign, classes=classes, n=n, ai=ai, other=other, t=None, df=None,
               doubt=doubt, mentions=mentions)
    return dict(row, tests=[dict(row, t=t, df=df) for t, df in tests], extras=[dict(row, **e) for e in extras])


def pool(*parts):
    """Mean and SD of a group that the paper prints in parts, each (n, mean, SD)."""
    n = sum(k for k, _, _ in parts)
    mean = sum(k * m for k, m, _ in parts) / n
    return mean, (sum((k - 1) * s**2 + k * (m - mean) ** 2 for k, m, s in parts) / (n - 1)) ** 0.5


STUDIES = [
    # --- whole classes were given one condition ---
    study("2506.19364", "Table 2; sizes in 3.1, tests in 4.1", "writing-knowledge test: AI chat plus dashboard / AI chat only", "class", (1, 1),
          (27, 25), (90.00, 6.90), (82.70, 14.4), tests=[(2.69, None), (4.477**0.5, 50), (5.616**0.5, 50)], mentions=False,
          doubt="Table 2 swaps the two sizes; the printed t is 2.69 but the means give 2.30; 2506.16312, by the same first author, prints "
                "the same AI-group score for students assigned one by one"),
    study("2608.04892", "Tables 3, 4, 7, 8 (pages 127-128); classes on page 57", "fraction test: chatbot in a 5th-grade class / usual lessons "
          "in a 4th-grade class", "class", (1, 1), (13, 9), (5.31, 2.213), (7.22, 0.67), tests=[(-(5.604**0.5), None), (0.0, None)],
          mentions=False),
    study("2312.02422", "Tables 4, 5", "physics course grade: semester with ChatGPT / semester before", "class", (1, 1),
          (36, 40), (3.35, 0.77111), (3.79, 0.56522), tests=[(-2.88133, 74), (-2.83542, 63.67)], mentions=False),
    study("2612.02860", "Table 6, a re-analysis of a published trial file", "unaided maths exam: GPT Base classes / books and notes",
          "class", (13, 17), (242, 320), (28.7, 23.3), (32.1, 27.7), mentions=True,
          extras=[dict(where="Table 6, GPT Tutor", classes=(14, 17), n=(277, 320), ai=(31.5, 28.1))],
          doubt="the SDs are over pupil-sessions, not pupils. The paper's own test (Table 7: t = -2.42, df 43, p = .020, or .059 after its "
                "correction for six tests) already groups pupils by class, so it is not stored"),
    # --- the paper does not say who was assigned ---
    study("2611.09898", "Table 2", "English speaking test: ChatGPT practice / pair work with people", "unstated", None, (190, 190),
          pool((95, 13.50, 2.90), (95, 12.40, 3.00)), pool((95, 11.40, 3.00), (95, 10.60, 3.10)),
          tests=[(124.86**0.5, 377), (48.73**0.5, 376)], extras=[dict(where="Section 3.2, gains", ai=(2.35, 1.60), other=(0.50, 1.65))],
          doubt="whole-group means and SDs pooled by us from the rows for women and men; the abstract prints other gains than Section 3.2"),
    study("2504.00636", "Table 2", "music-theory test: AI pupil that the student teaches / study alone", "unstated", None, (16, 12),
          (57.30, 6.72), (50.07, 8.30), tests=[(19.98**0.5, None)],
          doubt="the printed F of 19.98 and adjusted means of 59.65 and 46.94 do not follow from the printed means"),
    # --- students were assigned one by one: the yardstick ---
    study("2611.34956", "Tables 1, 3", "writing score: ChatGPT feedback with explanations / without", "student", None, (25, 25),
          (2.84, 0.69), (2.76, 0.72), tests=[(0.40, 48)]),
    study("2507.07357", "Table 4, sizes in 4.3", "privacy-law quiz 1: ChatGPT / no tool", "student", None, (38, 31),
          (82.6, 17.8), (60.2, 17.6), extras=[dict(where="Table 4, task 2", ai=(67.9, 20.0), other=(47.7, 19.8)),
                                              dict(where="Table 4, task 3", ai=(41.2, 14.8), other=(46.0, 14.7))]),
    study("2409.15843", "Tables 1, 2, pilot study only", "quiz on a video lecture: with AI chat / without", "student", None, (14, 11),
          (23.9, 2.7), (23.5, 1.6)),
    study("2407.09975", "Table 1, sizes in 3.2", "optional coding exam: offered GPT-4 / not offered", "student", None, (1579, 1089),
          (87.0, 18.7), (86.1, 20.0)),
    study("2606.22328", "Results text, adjusted means", "test after seven weeks: AI practice that adapts / AI study the student steers",
          "student", None, (27, 34), (78.19, 2.37 * 27**0.5), (67.28, 2.12 * 34**0.5),
          extras=[dict(where="Results text, fixed practice", n=(28, 34), ai=(74.55, 2.33 * 28**0.5))],
          doubt="SDs worked out from the standard errors of adjusted means"),
    study("2412.20951", "Tables 2, 3", "test on pendulum data: GPT chatbot / Excel", "student", None, (25, 25), (9.92, 2.96), (8.96, 3.51),
          extras=[dict(where="Tables 2, 3, TP", ai=(3.72, 1.40), other=(3.16, 1.77)),
                  dict(where="Tables 2, 3, SP", ai=(2.20, 1.29), other=(1.96, 1.54))]),
    study("2403.16687", "Table II", "retention test: ChatGPT dialogue / human teacher", "student", None, (17, 17), (32.29, 5.42),
          (32.53, 4.87), tests=[(-0.133, None)], extras=[dict(where="Table II, transfer", ai=(28.59, 8.54), other=(33.06, 7.60))]),
    study("2609.21194", "Table 4, sizes in Table 2", "recall quiz after coding tasks: ChatGPT / web search", "student", None, (29, 26),
          (0.41, 0.17), (0.53, 0.15), tests=[(-2.68, 53.0), (-(8.14**0.5), 53)],
          extras=[dict(where="Table 4, 48 hours later", ai=(0.39, 0.19), other=(0.52, 0.16))]),
    study("2410.08922", "Section 4.3, study 1", "coding without AI: assistant that reveals code step by step / plain assistant", "student",
          None, (10, 11), (58.3, 39.8), (31.5, 28.2), extras=[dict(where="Section 4.3, code puzzle", ai=(54.1, 38.2)),
                                                              dict(where="Section 4.3, trace and predict", ai=(54.1, 37.9))]),
    study("2610.40031", "Section 4.1.2", "gain on a law test: AI role-play scenes / plain AI chat", "student", None, (37, 37),
          (22.8, 12.1), (15.7, 12.9), tests=[(2.42, 71.8)], extras=[dict(where="Section 4.1.2, AI as teacher", ai=(18.5, 12.7))]),
    study("2610.40031", "Section 4.2.2, sizes in 4.2", "coding test: AI role-play scenes / plain AI chat (other learners)", "student",
          None, (19, 17), (68.0, 32.3), (61.5, 28.1), extras=[dict(where="Section 4.2.2, AI as teacher", n=(18, 17), ai=(49.8, 31.7))]),
]

# Opened but left out, by reason. A star marks papers that gave whole classes, semesters or cohorts one condition.
# Four of these (2605.05410, 2605.12923, 2608.05171, 2310.01420) were opened in a second pass over the abstracts we had ruled out.
LEFT_OUT = {
    "Numbers our check needs are not printed":
        "2510.00946* 2605.21374* 2611.19099* 2512.12306* 2605.05410* 2509.16262 2509.16778 2602.18807 2504.00408 2507.07767 2510.16019 "
        "2609.29995 2505.22526 2409.15981 2505.08672 2607.08849 2511.15504 2609.16784 2404.13414 2610.27881 2310.13712 2406.07571 2612.21169",
    "No test of what learners can do without the tool":
        "2508.06254* 2605.12923* 2608.05171* 2606.30547 2512.04630 2603.24940 2403.12737 2307.00150 2309.14534 2501.09210 2309.10419",
    "Groups formed by use, or same people in both": "2606.01375 2512.23633 2602.08893 2309.13060 2506.17006 2607.03023",
    "Paid crowd workers": "2409.11645 2604.07469 2404.17460 2604.02221 2610.26411 2310.01420",
    "Not an AI chat tool or tutor": "2507.21536 2409.10446",
    "Study plan without results": "2403.19506 2308.10454",
    "Assigned one by one, after the first ten": "2609.28470 2603.28596",
    "Probably the same learners as 2506.19364": "2506.16312",
}
FOUND = dict(hits=279, papers=219)      # records the nine searches returned on 23 December 2026, and different papers among them


# ---------- The correction ----------
def classes(row, side):
    """Classes in one condition: the printed number, or one per 30 learners when the paper gives none."""
    return row["classes"][side] if row["classes"] else max(1, int(row["n"][side] / CLASS_SIZE + 0.5))


def design_effect(n, k, icc):
    """How much the squared standard error of a group mean grows when its n learners sit in k classes.
    The bottom line corrects the printed SD, which with several classes already holds part of the class differences."""
    r = icc / (1 - icc)                                   # variance between classes relative to variance inside a class
    return (1 + n * r / k) / (1 + r * (n - n / k) / (n - 1))


def summary(row):
    """Gap, squared standard errors of the two means, degrees of freedom and Hedges' g, students treated as independent."""
    n1, n2 = row["n"]
    if row["t"] is None:
        (m1, s1), (m2, s2) = row["ai"], row["other"]
        a, b, gap = s1**2 / n1, s2**2 / n2, m1 - m2
        df = (a + b) ** 2 / (a**2 / (n1 - 1) + b**2 / (n2 - 1))
        sd = np.sqrt(((n1 - 1) * s1**2 + (n2 - 1) * s2**2) / (n1 + n2 - 2))
    else:                                                 # only a t (or the root of an F) was printed: work in SD units
        a, b, sd, df = 1 / n1, 1 / n2, 1.0, row["df"] or n1 + n2 - 2
        gap = row["t"] * np.sqrt(a + b)
    g = gap / sd * (1 - 3 / (4 * (n1 + n2 - 2) - 1))
    return gap, a, b, df, g, sd


def interval(row, icc):
    """95% interval of the gap when classmates resemble each other by `icc`."""
    gap, a, b, df, _, _ = summary(row)
    se = np.sqrt(a * design_effect(row["n"][0], classes(row, 0), icc) + b * design_effect(row["n"][1], classes(row, 1), icc))
    half = stats.t.ppf(0.975, df) * se
    return gap - half, gap + half


def clear_of_zero(row, icc):
    lo, hi = interval(row, icc)
    return lo > 0 or hi < 0


def break_even(row):
    """Smallest ICC at which the interval touches zero: 0 if it does already, 1 if it never does."""
    margin = lambda icc: abs(summary(row)[0]) - (interval(row, icc)[1] - interval(row, icc)[0]) / 2
    if margin(0) <= 0:
        return 0.0
    return 1.0 if margin(0.999) > 0 else optimize.brentq(margin, 0, 0.999)


def share(hits, total):
    """A share in percent with its exact (Clopper-Pearson) 95% interval."""
    lo = 0.0 if hits == 0 else stats.beta.ppf(0.025, hits, total - hits + 1)
    hi = 1.0 if hits == total else stats.beta.ppf(0.975, hits + 1, total - hits)
    return 100 * hits / total, 100 * lo, 100 * hi


def verdict_for(hits, total):
    """The pass/fail rule from the note at the top."""
    if total < 5:
        return "inconclusive"
    s, lo, hi = share(hits, total)
    if s > 50:
        return "supports" if lo > 50 else "partly"
    return "contradicts" if hi < 50 else "inconclusive"


# ---------- Does the correction work? Try it on made-up classes with a known ICC and no true gap ----------
def false_alarms(k, icc, n_class=30, seeds=10, reps=2000):
    """Share of no-effect trials called significant: plain Welch test, and the corrected interval. Mean and 95% interval."""
    out = []
    for i in range(seeds):
        rng = np.random.default_rng([SEED, k, i])
        room = np.sqrt(icc) * rng.standard_normal((reps, 2, k, 1))                       # what classmates share
        y = (room + np.sqrt(1 - icc) * rng.standard_normal((reps, 2, k, n_class))).reshape(reps, 2, -1)
        n = k * n_class
        gap, v = y[:, 0].mean(1) - y[:, 1].mean(1), y.var(2, ddof=1) / n
        t = stats.t.ppf(0.975, v.sum(1) ** 2 / (v**2 / (n - 1)).sum(1))
        out.append([(np.abs(gap) > t * np.sqrt(v.sum(1) * d)).mean() for d in (1, design_effect(n, k, icc))])
    out = 100 * np.array(out)
    half = stats.t.ppf(0.975, seeds - 1) * out.std(0, ddof=1) / np.sqrt(seeds)
    return [(m, m - h, m + h) for m, h in zip(out.mean(0), half)]


# ---------- Counting ----------
def everything(s):
    """The lead result, the printed tests of the same outcome, and the extras."""
    return [s, *s["tests"], *s["extras"]]


def kindest(s):
    """The lead numbers or a printed test of the same outcome, whichever stands the highest ICC."""
    return max([s, *s["tests"]], key=break_even)


def reach_zero(rows, icc):
    """Of the results that are significant with students treated as independent, how many include zero at this ICC?"""
    sig = [r for r in rows if clear_of_zero(r, 0)]
    return sum(not clear_of_zero(r, icc) for r in sig), len(sig)


def gap_needed(k, icc):
    """The smallest gap, in SDs, that stays clear of zero with k classes of 30 in each condition."""
    n = k * CLASS_SIZE
    return stats.t.ppf(0.975, 2 * n - 2) * np.sqrt(2 / n * design_effect(n, k, icc))


def results_needed(true_share=0.8, chance=0.8, most=60):
    """How many results the rule needs to say "supports" in 80% of studies, if 80% of such results really reach zero."""
    says_yes = lambda n: sum(stats.binom.pmf(h, n, true_share) for h in range(n + 1) if verdict_for(h, n) == "supports")
    return max(n for n in range(1, most) if says_yes(n) < chance) + 1


# ---------- Shapes for result.json ----------
def metric(name, value, unit, *ends):
    return dict(name=name, value=round(float(value), 2), unit=unit, **{k: round(float(v), 2) for k, v in zip(("lo", "hi"), ends)})


def share_metric(name, hits, total):
    s, lo, hi = share(hits, total)
    return metric(name, s, "%", lo, hi)


def dot(name, row, icc):
    """The gap and its 95% interval in standard deviations (Hedges' g)."""
    gap, *_, g, _ = summary(row)
    lo, hi = interval(row, icc)
    return dict(x=name, y=round(float(g), 2), lo=round(float(lo * g / gap), 2), hi=round(float(hi * g / gap), 2))


def bars(rows):
    """Break-even ICC of every significant lead result, sturdiest first."""
    rows = sorted([s for s in rows if clear_of_zero(s, 0)], key=break_even, reverse=True)
    return [dict(x=f"{s['id']}: {s['n'][0]} + {s['n'][1]} learners, {summary(s)[4]:+.2f} SD".replace("-", "\u2212"), y=round(break_even(s), 3))
            for s in rows]


if __name__ == "__main__":
    t0 = time.time()
    # Self-test on the paper the hypothesis came from: break-even points should be close to 0.058 and 0.090.
    known = [dict(classes=(1, 1), n=(26, 28), ai=(67.4, 14.7), other=(80.5, 15.2), t=None),
             dict(classes=(1, 1), n=(27, 27), ai=(35.4, 15.1), other=(51.9, 17.1), t=None)]
    print("self-test:", [round(break_even(r), 3) for r in known])
    alarms = {k: false_alarms(k, 0.10) for k in (1, 2)}
    for k, v in alarms.items():
        print(k, "class(es) per condition, ICC 0.10, no true gap:", [[round(float(x), 1) for x in y] for y in v])

    # Every lead result
    for s in STUDIES:
        gap, a, b, df, g, _ = summary(s)
        t = gap / np.sqrt(a + b)
        print(f"{s['id']}  {s['assign']:8}  {g:+.2f} SD  t {t:+.2f}  p {2 * stats.t.sf(abs(t), df):.4f}  "
              f"break-even ICC {break_even(s):.3f}  {s['what']}")

    # The three kinds of assignment stay apart. "few" is the set the pass/fail rule is about.
    group = {a: [s for s in STUDIES if s["assign"] == a] for a in ("class", "unstated", "student")}
    few = [s for s in group["class"] if max(s["classes"]) <= 2 and s["id"] != HYPOTHESIS_SOURCE]
    few.sort(key=break_even, reverse=True)
    count = {a: [reach_zero(rows, icc) for icc in ICCS] for a, rows in dict(group, few=few).items()}
    hits, total = reach_zero(few, 0.10)
    verdict = verdict_for(hits, total)
    strongest = reach_zero([kindest(s) for s in few], 0.10)
    no_doubt = reach_zero([s for s in few if not s["doubt"]], 0.10)
    stored = reach_zero([r for s in few for r in everything(s)], 0.10)
    print("reach zero at ICC 0.05, 0.10, 0.15:", count)
    print("checks at ICC 0.10: strongest printed test", strongest, "| without doubtful papers", no_doubt, "| every stored test", stored)

    # Numbers for the text and the charts
    left = {why: ids.split() for why, ids in LEFT_OUT.items()}
    papers = {s["id"] for s in STUDIES}
    opened = len(papers) + sum(len(ids) for ids in left.values())
    unprinted = left["Numbers our check needs are not printed"]
    unprinted_class = sum(i.endswith("*") for i in unprinted)
    typical = {a: np.median([abs(summary(s)[4]) for s in rows]) for a, rows in group.items()}
    sizes = sorted(abs(summary(s)[4]) for s in few)
    need = results_needed()
    hurdle = gap_needed(1, 0.10)                               # what a gap must beat with one class of 30 per condition
    endless = 1.96 * np.sqrt(2 * 0.10 / (1 - 0.10))            # the same with endless students in each class
    plain, corrected = alarms[1]
    subject = {"2608.04892": "Fractions, grade 5 against grade 4", "2312.02422": "Physics course, one semester against another",
               "2506.19364": "Writing knowledge, one class against another"}
    dots = lambda icc: [dot(f"{subject[s['id']]} ({s['id']})", s, icc) for s in few]
    clear = lambda a: ", ".join(str(n - h) for h, n in count[a]) + f" of {count[a][0][1]}"
    print("opened", opened, "| median size of gap", {a: round(float(v), 2) for a, v in typical.items()}, "| results needed", need)

    result = dict(
        claim="More than half of the significant results from studies with one or two classes per condition include zero at ICC 0.10.",
        built="An audit of printed numbers: no student data, no new experiment. Nine arXiv searches (December 2022 to December 2026) returned "
              f"{FOUND['hits']} records of {FOUND['papers']} papers. We opened {opened}; {len(papers)} qualified, giving {len(STUDIES)} comparisons. "
              "In each, one group had an AI chat tool or tutor, a separate group had none or another version, and both took a test afterwards. "
              f"{len(group['class'])} papers gave whole classes one condition, {len(group['unstated'])} do not say who was assigned and "
              f"{len({s['id'] for s in group['student']})} assigned students one by one. These three kinds are kept apart. For each significant gap the "
              "script widens the 95% interval to allow for classmates being alike and finds the ICC at which it reaches zero. Every number is in the "
              "script with its table or section. The inclusion and pass/fail rules were written before the first search and not changed.",
        differences=[
            f"Only {total} results of the kind in question. If the true share is 80%, an 80% chance of a clear answer takes about {need}.",
            "arXiv only. The full study also searches ERIC and the main learning-technology venues.",
            "One AI reader chose the papers and copied the numbers, reading each number twice. The full study has two people working separately.",
            "The rules were fixed in the script before the first search, not filed in a public registry.",
            "The ICC is assumed, not measured. The full study asks authors for class-level scores to estimate it.",
            "Where a paper does not print its number of classes, one class per 30 learners is assumed. The full study asks the authors.",
            "Too few results to split by number of classes, or by whether AI helped or hurt.",
            "The table is in this script. There is no calculator for authors and reviewers yet."],
        verdict=verdict,
        verdict_reason=f"The rule asks for at least 5 significant results from papers with one or two whole classes per condition. Only {total} "
                       f"turned up in {opened} opened papers, so the pilot can neither confirm nor reject the hypothesis. {hits} of {total} reach zero "
                       f"at ICC 0.10. That is the predicted direction, but the true share could be anywhere from {share(hits, total)[1]:.0f}% to "
                       f"{share(hits, total)[2]:.0f}%. At ICC 0.05, {count['few'][0][0]} of {total} reach zero. Much of this is arithmetic: with one "
                       f"class of 30 per condition a gap must exceed {hurdle:.2f} SD to survive ICC 0.10, and these gaps are {sizes[0]:.2f} to "
                       f"{sizes[-1]:.2f} SD.",
        metrics=[
            metric("Papers that qualified", len(papers), "papers"),
            metric("Main set: significant results, one or two whole classes per condition (5 needed)", total, "results"),
            share_metric("Main set: share that reaches zero at ICC 0.05", *count["few"][0]),
            share_metric("Main set: share that reaches zero at ICC 0.10 (decides the verdict)", *count["few"][1]),
            share_metric("Main set: share that reaches zero at ICC 0.15", *count["few"][2]),
            share_metric("Not stated who was assigned: share that reaches zero at ICC 0.10", *count["unstated"][1]),
            share_metric("Assigned one by one: share that would reach zero at ICC 0.10, had it been classes", *count["student"][1]),
            share_metric("Whole-class papers that mention the class problem", sum(s["mentions"] for s in group["class"]), len(group["class"])),
            metric("Median size of the gap, whole classes", typical["class"], "SD"),
            metric("Median size of the gap, students assigned one by one", typical["student"], "SD"),
            metric("False alarms at ICC 0.10, one class per condition: usual t test (simulated)", plain[0], "%", *plain[1:]),
            metric("False alarms at ICC 0.10, one class per condition: corrected (simulated)", corrected[0], "%", *corrected[1:])],
        charts=[
            dict(title=f"{hits} of {total} significant whole-class gaps reach zero at ICC 0.10, but {total} results are too few for a verdict",
                 kind="dot", x_label="Whole-class comparison", y_label="Gap in scores, AI group minus the other group (SD)", unit="SD",
                 series=[dict(name="Students treated as independent", points=dots(0)), dict(name="Classmates alike (ICC 0.10)", points=dots(0.10))],
                 source="Means, SDs and sizes printed in the three papers, our calculation",
                 note=f"95% intervals, one class per condition. Also reaching zero at ICC 0.10: {strongest[0]} of {strongest[1]} with each paper's "
                      f"strongest printed test, {no_doubt[0]} of {no_doubt[1]} without the doubtful 2506.19364, and {stored[0]} of {stored[1]} if "
                      "every significant printed test of these same gaps is counted."),
            dict(title=f"{count['few'][0][0]} of {total} whole-class gaps include zero before the ICC reaches 0.05, the low end of the range we test",
                 kind="bar", x_label="Paper, learners in each group and gap", y_label="ICC at which the 95% interval reaches zero", unit="",
                 series=[dict(name="Whole classes", points=bars(group["class"])), dict(name="Not stated", points=bars(group["unstated"])),
                         dict(name="One by one, had it been classes of 30", points=bars(group["student"]))],
                 source="Every significant lead result, our calculation",
                 note=f"Clear of zero at ICC 0.05, 0.10, 0.15: whole classes {clear('class')}; not stated {clear('unstated')}. Papers that assigned "
                      "students one by one need no class correction. Their bars only show what the same numbers would be worth in whole classes "
                      f"({clear('student')})."),
            dict(title=f"Of {opened} papers opened, {len(unprinted)} do not print the numbers our check needs", kind="bar",
                 x_label="What happened to the paper", y_label="Papers", unit="",
                 series=[dict(name="Papers", points=[dict(x="Qualified", y=len(papers))] + [dict(x=why, y=len(ids)) for why, ids in left.items()])],
                 source="Our reading of the papers; their ids are listed in the script",
                 note=f"{unprinted_class + len(group['class'])} papers gave whole classes one condition and compared learning; {unprinted_class} of "
                      f"them are among the {len(unprinted)}. Some of the {len(unprinted)} report sound results in another form, such as medians, odds "
                      "ratios or standardised effects."),
            dict(title=f"With one class of 30 per condition, only gaps above {hurdle:.2f} SD survive an ICC of 0.10", kind="line",
                 x_label="How alike classmates are (ICC)", y_label="Smallest gap whose 95% interval stays clear of zero (SD)", unit="SD",
                 series=[dict(name=f"{k} class{'es' * (k > 1)} per condition",
                              points=[dict(x=icc, y=round(float(gap_needed(k, icc)), 2)) for icc in (0, .025, .05, .075, .1, .125, .15, .2, .25)])
                         for k in (1, 2, 5, 10)],
                 source="Our calculation, classes of 30, equal groups",
                 note=f"Endless students in one class would only lower {hurdle:.2f} to {endless:.2f} SD. 2612.02860, with 13 and 17 classes, groups "
                      "pupils by class in its own test of a gap of 5.43 points: p = .020, or .059 after its correction for six tests."),
        ],
        seed=SEED, runtime_s=round(time.time() - t0, 1))
    out = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(verdict, "|", result["verdict_reason"], f"| {result['runtime_s']}s")
