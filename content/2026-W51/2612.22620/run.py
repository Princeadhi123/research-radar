"""How strong is the evidence in "Do AI Learning Modes Improve Learning Outcomes?" (arXiv 2612.22620)?

A re-analysis of the published summary table plus a simulation. NOT a replication: no students were involved.

The design, as the paper describes it: two intact cohorts, A and B, taught by the same instructor.
    Study 1:  A = Guided Learning (n=26)    B = instructor-led  (n=28)
    Study 2:  A = General Mode    (n=27)    B = Guided Learning (n=27)
So each study has ONE cohort per condition. The paper's t tests treat the 54 students as independent. If students in
the same room resemble each other (same meeting time, same questions asked, same mood that day), they are not.
The intraclass correlation (ICC) measures that: 0 = no resemblance, 0.10 = a tenth of all variation sits between cohorts.

PASS/FAIL RULE, written before the simulation was run.
(Honesty note: the break-even ICCs in part 2 are pencil-and-paper arithmetic, and rough values were known when the rule
was written. The thresholds therefore come from outside: Hedges & Hedberg (2006, IPR working paper 06-12) describe
0.05 to 0.15 as the guideline often used to plan school trials. We use that range, and its middle, 0.10.)
  supports     : at ICC 0.10 each gap ON ITS OWN still has a 95% interval that excludes zero, and the paper's t test
                 gives a false alarm in at most 10% of no-effect worlds.
  partly       : that fails, but over the whole range 0.05-0.15 chance alone gives two same-direction gaps at least as
                 large as the reported ones in under 5% of no-effect worlds, even if cohort effects change by session.
  contradicts  : chance gives such a pair in more than 5% of no-effect worlds already at ICC 0.05.
  inconclusive : anything else.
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
N_SEEDS, REPS = 10, 2000          # 10 independent repeats of 2,000 simulated pairs of studies
ICCS = [0.0, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30]
Z = stats.norm.ppf(0.975)

# Table 2 of the paper: (label, study, guided mean, sd, comparison mean, sd, reported difference, reported g)
TABLE2 = [
    ("Pretest", 1, 48.6, 13.6, 41.9, 24.5, 6.7, 0.33),
    ("Worksheet", 1, 65.4, 21.0, 52.1, 18.7, 13.2, 0.66),
    ("Post-test", 1, 67.4, 14.7, 80.5, 15.2, -13.0, -0.86),
    ("Repeated questions", 1, 72.0, 15.8, 79.2, 17.3, -7.2, -0.43),
    ("New-context questions", 1, 61.1, 25.1, 82.1, 27.5, -21.1, -0.79),
    ("Pretest", 2, 38.1, 24.0, 18.9, 23.8, 19.3, 0.79),
    ("Worksheet", 2, 84.7, 19.7, 70.4, 23.0, 14.4, 0.66),
    ("Post-test", 2, 35.4, 15.1, 51.9, 17.1, -16.5, -1.01),
]
N = {1: (26, 28), 2: (27, 27)}            # (guided, comparison)
ADJUSTED = {1: -13.5, 2: -16.5}           # the paper's pretest-adjusted post-test gaps
ROW = {(label, study): r for r in TABLE2 for label, study in [(r[0], r[1])]}


# ---------- 1. Can the published statistics be reproduced from the published means and SDs? ----------
def rebuild(row):
    _, study, m1, s1, m2, s2, diff, g = row
    n1, n2 = N[study]
    se2 = s1**2 / n1 + s2**2 / n2                                            # squared standard error, Welch
    df = se2**2 / ((s1**2 / n1) ** 2 / (n1 - 1) + (s2**2 / n2) ** 2 / (n2 - 1))
    within = ((n1 - 1) * s1**2 + (n2 - 1) * s2**2) / (n1 + n2 - 2)           # pooled variance inside a cohort
    my_g = (m1 - m2) / np.sqrt(within) * (1 - 3 / (4 * (n1 + n2 - 2) - 1))
    return dict(se2=se2, within=within, g=my_g, p=2 * stats.t.sf(abs(diff) / np.sqrt(se2), df), diff=diff, rep_g=g,
                ok=abs((m1 - m2) - diff) <= 0.15 + 1e-9 and abs(my_g - g) <= 0.015)


# ---------- 2. What happens to a gap's margin of error when cohorts are allowed to differ? ----------
def var_with_icc(r, icc):
    """Student noise plus the difference between two cohort effects, each with variance within * icc/(1-icc)."""
    return r["se2"] + 2 * r["within"] * icc / (1 - icc)


def break_even(diffs, variances_at):
    """Smallest ICC at which the 95% interval reaches zero (the ICC is taken as known, which favours the paper)."""
    f = lambda icc: abs(diffs) - Z * np.sqrt(variances_at(icc))
    return 0.0 if f(0) <= 0 else optimize.brentq(f, 0, 0.99)


# ---------- 3. Simulate both studies in a world where the learning mode does nothing ----------
def welch(a, b):
    va, vb = a.var(1, ddof=1) / a.shape[1], b.var(1, ddof=1) / b.shape[1]
    d = a.mean(1) - b.mean(1)
    df = (va + vb) ** 2 / (va**2 / (a.shape[1] - 1) + vb**2 / (b.shape[1] - 1))
    return d, 2 * stats.t.sf(np.abs(d) / np.sqrt(va + vb), df)


def adjusted(ya, yb, xa, xb):
    """The paper's second analysis: post-test ~ condition + pretest, HC3 robust standard errors."""
    y, x = np.hstack([ya, yb]), np.hstack([xa, xb])
    g = np.hstack([np.ones_like(xa), np.zeros_like(xb)])
    X = np.stack([np.ones_like(x), g, x], axis=2)
    bread = np.linalg.inv(np.einsum("rni,rnj->rij", X, X))
    beta = np.einsum("rij,rnj,rn->ri", bread, X, y)
    lever = np.einsum("rni,rij,rnj->rn", X, bread, X)
    e = (y - np.einsum("rni,ri->rn", X, beta)) / (1 - lever)
    w = np.einsum("rj,rnj->rn", bread[:, 1, :], X)                           # weight of each student in the gap
    se = np.sqrt((w**2 * e**2).sum(1))
    return beta[:, 1], 2 * stats.t.sf(np.abs(beta[:, 1]) / se, y.shape[1] - 3)


def simulate(rng, icc, stable, slope, student_r=0.0, with_adjusted=False):
    """`stable` = share of the cohort effect that is the same in both studies (1) rather than new each session (0).
    `student_r` = how alike one student's two post-test scores are (the same people sat both studies)."""
    fixed = rng.standard_normal((REPS, 2))                                   # lasting effect of cohort A, B
    person = rng.standard_normal((REPS, 2, 28))                              # lasting effect of each student
    out = {}
    for s in (1, 2):
        post, pre = ROW["Post-test", s], ROW["Pretest", s]
        spread = np.sqrt(RESULT[s]["within"] * icc / (1 - icc))              # SD of cohort effects on the post-test
        spread_pre = np.sqrt(rebuild(pre)["within"] * icc / (1 - icc))
        session = rng.standard_normal((REPS, 2))
        effect = spread * (np.sqrt(stable) * fixed + np.sqrt(1 - stable) * session)
        guided_cohort = 0 if s == 1 else 1                                   # the rotation: A first, then B
        ys, xs = [], []
        for arm, cohort in ((0, guided_cohort), (1, 1 - guided_cohort)):
            n, sd_y, sd_x = N[s][arm], post[3 + 2 * arm], pre[3 + 2 * arm]
            x = spread_pre * rng.standard_normal((REPS, 1)) + sd_x * rng.standard_normal((REPS, n))
            noise = np.sqrt(student_r) * person[:, cohort, :n] + np.sqrt(1 - student_r) * rng.standard_normal((REPS, n))
            left = np.sqrt(sd_y**2 - (slope[s] * sd_x) ** 2)                 # keeps the published SD in each cohort
            ys.append(effect[:, [cohort]] + slope[s] * x + left * noise)
            xs.append(x)
        out[s] = welch(*ys) + (adjusted(*ys, *xs) if with_adjusted else ())
    return out


def repeat(fn):
    """Run once per seed; return the mean and a 95% t interval across seeds, in percent."""
    v = 100 * np.array([fn(np.random.default_rng([SEED, i])) for i in range(N_SEEDS)])
    half = stats.t.ppf(0.975, N_SEEDS - 1) * v.std(0, ddof=1) / np.sqrt(N_SEEDS)
    return v.mean(0), np.maximum(0, v.mean(0) - half), np.minimum(100, v.mean(0) + half)


def false_alarms(icc, stable, slope, student_r=0.0):
    """Shares of no-effect worlds with: a significant study (raw), (adjusted), both significant in the same direction,
    and both gaps in the same direction and at least as large as the ones the paper reports."""
    def one(rng):
        o = simulate(rng, icc, stable, slope, student_r, with_adjusted=stable == 0)   # adjusted only where we report it
        (d1, p1), (d2, p2) = o[1][:2], o[2][:2]
        q1, q2 = o[1][-1], o[2][-1]
        same = np.sign(d1) == np.sign(d2)
        big = same & (np.abs(d1) >= abs(RESULT[1]["diff"])) & (np.abs(d2) >= abs(RESULT[2]["diff"]))
        return [((p1 < .05).mean() + (p2 < .05).mean()) / 2, ((q1 < .05).mean() + (q2 < .05).mean()) / 2,
                (same & (p1 < .05) & (p2 < .05)).mean(), big.mean()]
    return repeat(one)


# ---------- 4. How many cohorts would a fair test need? ----------
def cohort_power(k, icc, effect, within, n=27):
    """k cohorts of 27 per condition, compared with a t test on cohort averages (valid whatever the ICC)."""
    sd = np.sqrt(within * icc / (1 - icc) + within / n)
    def one(rng):
        a, b = rng.normal(effect, sd, (REPS, k)), rng.normal(0, sd, (REPS, k))
        return (stats.ttest_ind(a, b, axis=1).pvalue < .05).mean()
    return repeat(one)


def split_class_power(effect, within, n=54):
    """The same 54 students, half of EACH cohort at random in each condition: cohort effects cancel out."""
    def one(rng):
        a, b = rng.normal(effect, np.sqrt(within), (REPS, n // 2)), rng.normal(0, np.sqrt(within), (REPS, n // 2))
        return (welch(a, b)[1] < .05).mean()
    return repeat(one)


def pts(xs, triples, i=None, scale=1):
    pick = (lambda v: v) if i is None else (lambda v: v[i])
    return [dict(x=x, y=round(float(pick(m)) * scale, 2), lo=round(float(pick(l)) * scale, 2),
                 hi=round(float(pick(h)) * scale, 2)) for x, (m, l, h) in zip(xs, triples)]


if __name__ == "__main__":
    t0 = time.time()
    checks = [rebuild(r) for r in TABLE2]
    n_ok = sum(c["ok"] for c in checks)
    for r, c in zip(TABLE2, checks):
        print(f"study {r[1]} {r[0]:<22} g {c['g']:+.3f} (paper {r[7]:+.2f})  p {c['p']:.4f}  match={c['ok']}")
    RESULT = {s: rebuild(ROW["Post-test", s]) for s in (1, 2)}

    # OLS identity: adjusted gap = raw gap - slope * pretest gap. So the paper's own numbers reveal the slope.
    slope = {s: (RESULT[s]["diff"] - ADJUSTED[s]) / ROW["Pretest", s][6] for s in (1, 2)}
    print("implied pretest slopes", slope)

    # Part 2: break-even ICCs, one per outcome, and for the average of the two post-test gaps.
    even = {(r[0], r[1]): break_even(c["diff"], lambda i, c=c: var_with_icc(c, i)) for r, c in zip(TABLE2, checks)}
    mean_gap = (RESULT[1]["diff"] + RESULT[2]["diff"]) / 2
    var_mean = lambda icc: (var_with_icc(RESULT[1], icc) + var_with_icc(RESULT[2], icc)) / 4   # cohort effects new each session
    even_mean = break_even(mean_gap, var_mean)
    print("break-even ICC", {k: round(v, 3) for k, v in even.items()}, "average of both", round(even_mean, 3))

    # A test that needs no assumed ICC: the two cohort-level gaps as two observations (1 degree of freedom).
    two = stats.ttest_1samp([RESULT[1]["diff"], RESULT[2]["diff"]], 0)
    print("cohort-level t test on two gaps: p =", round(two.pvalue, 4))

    # What do the paper's two PRETEST gaps say about how different these cohorts were? (chi-square with 2 df)
    pre = [rebuild(ROW["Pretest", s]) for s in (1, 2)]
    q = lambda icc: sum(c["diff"] ** 2 / var_with_icc(c, icc) for c in pre)
    solve = lambda target: 0.0 if q(0) <= target else optimize.brentq(lambda i: q(i) - target, 0, 0.9999)
    pre_icc = solve(2.0), solve(stats.chi2.ppf(.975, 2)), solve(stats.chi2.ppf(.025, 2))
    print("ICC implied by pretest gaps", np.round(pre_icc, 3), "p(no cohort difference) =", round(stats.chi2.sf(q(0), 2), 4))

    # Part 3: false alarms when the mode has no effect.
    session = {i: false_alarms(i, 0.0, slope) for i in ICCS}
    lasting = {i: false_alarms(i, 1.0, slope) for i in ICCS}
    for i in ICCS:
        print(f"ICC {i:.2f} session-specific", np.round(session[i][0], 2), " lasting", np.round(lasting[i][0], 2))
    linked = false_alarms(0.10, 0.0, slope, student_r=0.5)
    print("sensitivity, same students correlated 0.5 across studies:", np.round(linked[0], 2))

    # Part 4: power of better designs for a true gap as large as the average reported one.
    within = (RESULT[1]["within"] + RESULT[2]["within"]) / 2
    KS = [2, 3, 4, 5, 6, 8, 10]
    power = {i: [cohort_power(k, i, abs(mean_gap), within) for k in KS] for i in (0.05, 0.10, 0.15)}
    need = next((k for k, p in zip(KS, power[0.10]) if p[0] >= 80), None)
    split = split_class_power(abs(mean_gap), within)
    print("power", {i: [round(float(p[0]), 1) for p in v] for i, v in power.items()}, "split class", split)

    # The rule from the top of the file.
    ci = lambda gap, var: (gap - Z * np.sqrt(var), gap + Z * np.sqrt(var))
    at10 = {s: ci(RESULT[s]["diff"], var_with_icc(RESULT[s], 0.10)) for s in (1, 2)}
    fpr10, pair = session[0.10][0][0], {i: session[i][0][3] for i in (0.05, 0.10, 0.15)}
    if all(hi < 0 for _, hi in at10.values()) and fpr10 <= 10:
        verdict = "supports"
    elif max(pair.values()) < 5:
        verdict = "partly"
    elif pair[0.05] > 5:
        verdict = "contradicts"
    else:
        verdict = "inconclusive"

    e1, e2 = even["Post-test", 1], even["Post-test", 2]
    reason = (f"One study at a time, the evidence is fragile: the 95% interval reaches zero once the ICC hits {e1:.2f} (Study 1) "
              f"or {e2:.2f} (Study 2). At ICC 0.10 the paper's t test finds a gap in {fpr10:.0f}% of worlds with no effect, "
              f"not 5%. Two such gaps in the same direction are harder to blame on chance: {pair[0.10]:.1f}% of no-effect worlds "
              f"at ICC 0.10 and {pair[0.15]:.1f}% at 0.15, and nearly none if a cohort's edge is lasting, because the authors "
              f"swapped the cohorts. This covers chance differences between cohorts only. It cannot rule out carry-over from "
              f"Study 1 or an instructor effect.")

    names = {("Worksheet", 1): "Worksheet, Study 1", ("Worksheet", 2): "Worksheet, Study 2",
             ("Post-test", 1): "Post-test, Study 1", ("Post-test", 2): "Post-test, Study 2"}
    shown = [0.0, 0.05, 0.10, 0.15]
    dots = lambda gap, var: [dict(x=f"ICC {i:.2f}", y=round(gap, 2), lo=round(ci(gap, var(i))[0], 2),
                                  hi=round(ci(gap, var(i))[1], 2)) for i in shown]
    metric = lambda name, v, unit="", d=1: dict(name=name, value=round(float(v[0]), d), unit=unit,
                                                lo=round(float(v[1]), d), hi=round(float(v[2]), d))
    col = lambda t, j: tuple(a[j] for a in t)
    result = dict(
        claim="In both classroom studies the Guided Learning cohort scored lower on the unaided post-test (13.0 and 16.5 points "
              "lower; Welch t tests p=.002 and p<.001), and both gaps held after adjusting for pretest scores.",
        built="A re-analysis and simulation, not a replication with students. The script (1) recomputes the paper's Table 2 "
              f"statistics from its means and SDs ({n_ok} of {len(TABLE2)} rows match within rounding); (2) widens each gap's margin of "
              "error to allow students in the same cohort to resemble each other, and finds the resemblance (ICC) at which "
              f"the gap stops being distinguishable from zero; (3) simulates {N_SEEDS * REPS:,} pairs of studies per setting in which the mode "
              "has no effect, with the paper's cohort sizes, spreads and cohort swap, and counts how often the paper's two "
              "analyses (Welch t test, pretest-adjusted regression) still report a gap; (4) estimates how many cohorts a fair "
              "test would need.",
        differences=[
            "No students, no AI tutor and no raw scores: everything is rebuilt from published means, SDs and sample sizes.",
            "The true ICC is unknown. With one cohort per condition the post-tests cannot reveal it, so we scan a range. The 0.05-0.15 "
            "yardstick (Hedges & Hedberg, 2006 working paper) comes from US schools, not master's cohorts.",
            f"The paper's two pretest gaps hint at an ICC near {pre_icc[0]:.2f}, but the interval runs from {pre_icc[1]:.2f} to {pre_icc[2]:.2f}, "
            "and the second pretest may also reflect what each cohort did in Study 1.",
            "Simulated scores are bell-shaped and not cut off at 0 and 100.",
            "Scores from the same student in the two studies are treated as unrelated. Assuming a correlation of 0.5 "
            f"changes the two-study false-alarm rate at ICC 0.10 from {session[0.10][0][2]:.1f}% to {linked[0][2]:.1f}%.",
            "The paper calls its results exploratory and not causal, and lists the intact cohorts as a limit. We put numbers on that "
            "limit; we do not correct an overclaim.",
        ],
        verdict=verdict, verdict_reason=reason,
        metrics=[
            dict(name="ICC at which the Study 1 post-test gap reaches zero", value=round(e1, 3)),
            dict(name="ICC at which the Study 2 post-test gap reaches zero", value=round(e2, 3)),
            dict(name="Same, average of both gaps (cohort edge new each session)", value=round(even_mean, 3)),
            metric("False alarms at ICC 0.10, one study, t test", col(session[0.10], 0), "%"),
            metric("False alarms at ICC 0.10, one study, pretest-adjusted", col(session[0.10], 1), "%"),
            metric("Both studies falsely significant, same direction, ICC 0.10", col(session[0.10], 2), "%"),
            metric("Both gaps as large as reported by chance, ICC 0.10", col(session[0.10], 3), "%", 2),
            dict(name="p value treating the two gaps as two observations", value=round(float(two.pvalue), 3)),
            metric("ICC implied by the paper's two pretest gaps", pre_icc, "", 2),
            dict(name="Pretest slope implied by the Study 2 adjustment", value=round(slope[2], 3) + 0.0, unit="pts per pt"),
            metric("Power, same 54 students, randomised inside each class", tuple(float(v) for v in split), "%"),
            metric(f"Power, {need or KS[-1]} cohorts per condition, ICC 0.10", power[0.10][KS.index(need or KS[-1])], "%"),
        ],
        charts=[
            dict(title=f"If classmates resemble each other even a little, one study alone raises false alarms: {fpr10:.0f}% at ICC 0.10",
                 kind="line", x_label="Resemblance within a cohort (ICC)", y_label="No-effect worlds that look significant", unit="%",
                 series=[dict(name="One study, t test", points=pts(ICCS, session.values(), 0)),
                         dict(name="One study, pretest-adjusted", points=pts(ICCS, session.values(), 1)),
                         dict(name="Both studies, cohort edge changes by session", points=pts(ICCS, session.values(), 2)),
                         dict(name="Both studies, cohort edge is lasting", points=pts(ICCS, lasting.values(), 2))],
                 source="Our rebuild (simulation)",
                 note="A sound test stays at 5% for one study. 'Both' means both significant in the same direction."),
            dict(title="Taken alone, neither gap is clear of zero at ICC 0.10; the average of the two still is at 0.15" if
                 all(hi > 0 for _, hi in at10.values()) and ci(mean_gap, var_mean(0.15))[1] < 0 else
                 "Post-test gaps with margins that allow for resemblance within cohorts",
                 kind="dot", x_label="Assumed resemblance within a cohort", y_label="Post-test gap, Guided minus comparison", unit="points",
                 series=[dict(name="Study 1 (vs instructor)", points=dots(RESULT[1]["diff"], lambda i: var_with_icc(RESULT[1], i))),
                         dict(name="Study 2 (vs General Mode)", points=dots(RESULT[2]["diff"], lambda i: var_with_icc(RESULT[2], i))),
                         dict(name="Average of the two", points=dots(mean_gap, var_mean))],
                 source="Our rebuild, from Table 2 of the paper",
                 note="95% intervals with the ICC taken as known. The average mixes two different comparisons and assumes cohort effects are "
                      "new each session, the less favourable of our two cases."),
            dict(title="The worksheet advantage is even easier to explain away than the post-test gap",
                 kind="bar", y_label="ICC at which the 95% interval reaches zero",
                 series=[dict(name="Break-even ICC", points=[dict(x=v, y=round(even[k], 3)) for k, v in names.items()])],
                 source="Our rebuild, from Table 2 of the paper", note="Higher bars mean sturdier evidence. A common planning range is 0.05 to 0.15."),
            dict(title=f"A fair test at ICC 0.10 needs about {need or 'more than ' + str(KS[-1])} cohorts per condition; the paper had one",
                 kind="line", x_label="Cohorts of 27 students per condition", y_label="Chance of detecting a 14.75-point gap", unit="%",
                 series=[dict(name=f"ICC {i:.2f}", points=pts(KS, v)) for i, v in power.items()],
                 source="Our rebuild (simulation)", note="t test on cohort averages, no cohort swap. Power of 80% is the usual target."),
        ],
        seed=SEED, runtime_s=round(time.time() - t0, 1))
    out = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(verdict, "|", reason, f"| {result['runtime_s']}s")
