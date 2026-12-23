"""When does an outer loop pay for itself? A pilot break-even test at equal budget.

Follow-up to our rebuild of "Recurva" (arXiv 2612.29132): same machinery, new tasks, new seed.

  system     theta = the 65 weights of a linear yes/no classifier on real images of digits
  inner      a "propose, test, keep if better" loop that edits theta (no gradients)
  improver   psi = (how big an edit is, what share of the weights an edit touches)
  outer      edits psi, judges the edit by running the inner loop, carries the winner to the next task

Four arms. Each gets the same budget on every task: B scored versions on slice X and two looks at slice V.
  one long run       the starting improver, all B in one run (keeps its halfway or its final version)
  two frozen tries   the starting improver, two runs of B/2
  self-adjusting     one run of B that changes its own edit size as it goes; it forgets the size after each task
  nested             B/2 with the current improver, B/2 with an edited one; the better improver moves on.
                     The cost of testing improvers is therefore paid inside the budget.

Three things vary.
  start quality   36 improvers are graded on separate practice tasks, at the same budget, and cut into four quarters.
                  Each repeat starts once from each quarter and once from the single best improver ("tuned").
  budget B        50, 150 or 450 scored versions per task
  series length   1 to 16 tasks. No arm looks ahead, so the first L tasks of a series are a series of length L.

PASS / FAIL RULE, written before the first run and not changed afterwards
  Edge = accuracy on slice Y (seen by no loop) of nested minus one long run, averaged over the 16 tasks of a series.
  Intervals are 95% bootstrap intervals over the 60 repeats. "Above 0" or "below 0" means the whole interval is.

  Hypothesis 1, the claim. Three checks at each budget, nine in all:
    a  the edge of the weakest quarter is above 0
    b  the edge falls with start quality: its slope over the five quality steps is below 0,
       and the weakest quarter has the largest edge of the five
    c  the edge of the tuned start is below 0
  supports       all nine checks hold
  contradicts    at two or more budgets, the slope or the edge of the tuned start is above 0
  inconclusive   not contradicted, and fewer than five checks hold
  partly         anything else

  Hypothesis 2, reported but not part of the verdict. It holds if, at every budget,
    the edge on tasks 9-16 minus the edge on tasks 1-8 (mean of the four quarters) is above 0, and
    the break-even length never gets shorter from one quality step to the next better one.
    Break-even length = the shortest length from which the mean edge stays above 0 up to 16 tasks. "Never" is longest.

  Hypothesis 3, reported but not part of the verdict. Before a series starts, a probe tries 3 edited improvers on
    2 practice tasks. A two-number model fitted on other repeats turns this into a guess: will the edge be above 0?
    It holds if the probe is right more often on unseen repeats than always guessing the more common sign
    (difference above 0).

  The self-adjusting loop is the stronger rival. We count the cells (5 starts x 3 budgets) where nested is ahead of it.
  If there are none, the abstract must say so.

ADDED AFTER THE FIRST RUN, as description only. The rule above and every number it uses stayed the same.
  A simpler probe that looks only at the starting improver's own score on the same practice tasks.
  The change of the edge from early to late tasks for the tuned start alone.
  The range of accuracy of each arm across the five starts.
  How much of the spread in the improvers' practice grades comes from edit size alone.
"""
import os

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "2"

import json
import time
from itertools import combinations
from pathlib import Path

import numpy as np
from sklearn.datasets import load_digits
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 2                   # the rebuild that suggested the hypotheses used seeds 0 and 1
REPEATS = 60               # independent draws of 16 tasks
TASKS = 16
BUDGETS = (50, 150, 450)   # scored versions per task, identical for every arm
N_X, N_V, N_Y = 60, 60, 400
DIM = 65                   # 64 pixels + 1 constant
LOG_SIZE = (-2.5, 0.5)     # range of log10(edit size)
LOG_SHARE = (np.log10(1 / 64), 0.0)  # range of log10(share of weights touched)
OUTER_STEP = 0.5           # the outer loop's own edit size, in log10 units
PROBE_TASKS, PROBE_EDITS = 2, 3
GROUPS = ["Weakest quarter", "Second-weakest quarter", "Second-strongest quarter", "Strongest quarter", "Tuned (best of 36)"]
G = len(GROUPS)
GRID = np.array([(s, p) for s in np.linspace(*LOG_SIZE, 9) for p in np.linspace(*LOG_SHARE, 4)])  # the 36 improvers

# ---------- real data, cut into small tasks ----------
IMAGES, DIGIT = load_digits(return_X_y=True)
# a task: tell two digits from two others, for example {3, 8} from {1, 7}. The rebuild used one digit against one.
QUADS = [(p, q) for p, q in combinations(combinations(range(10), 2), 2) if not set(p) & set(q)]
_order = np.random.default_rng(12345).permutation(len(QUADS))
PRACTICE = [QUADS[i] for i in _order[:130]]  # only for grading improvers and for the probe
SERIES = [QUADS[i] for i in _order[130:]]    # only for the experiment


def make_task(quad, rng):
    """Three disjoint slices: X (visible to the inner loop), V (used only to choose), Y (only for the report)."""
    idx = rng.permutation(np.flatnonzero(np.isin(DIGIT, quad[0] + quad[1])))[:N_X + N_V + N_Y]
    X, y = IMAGES[idx] / 16.0, np.isin(DIGIT[idx], quad[1]).astype(np.float32)
    mu, sd = X[:N_X].mean(0), np.maximum(X[:N_X].std(0), 0.1)  # scaling learned on X only
    Z = np.ones((DIM, len(y)), np.float32)
    Z[:-1] = ((X - mu) / sd).T
    return Z, y


def make_batch(quads, rng):
    """One task per repeat, stacked, so that all repeats run side by side."""
    made = [make_task(q, rng) for q in quads]
    Z, y = np.stack([m[0] for m in made]), np.stack([m[1] for m in made])[:, None, :]
    cuts = {"X": slice(0, N_X), "V": slice(N_X, N_X + N_V), "Y": slice(N_X + N_V, None)}
    task = {k: (Z[:, :, c].copy(), y[:, :, c].copy()) for k, c in cuts.items()}
    task["theta0"] = (rng.normal(size=(len(quads), 1, DIM)) / np.sqrt(DIM)).astype(np.float32)
    return task


# theta always has the shape (repeats, lanes, weights); a lane is one loop, and lanes share the task and the random edits
def error(theta, part):
    """Mean squared gap between predicted probability and the true label (lower is better)."""
    Z, y = part
    p = 1 / (1 + np.exp(-np.clip(theta @ Z, -30, 30)))
    return ((p - y) ** 2).mean(-1)


def accuracy(theta, part):
    Z, y = part
    return ((theta @ Z > 0) == (y > 0.5)).mean(-1)


# ---------- inner loop: improves theta, using feedback from X only ----------
def inner(task, psi, evals, noise, adjust=None, save=None):
    """`evals` scored versions per lane, counting the starting one. psi: (repeats, lanes, 2).
    Returns the versions reached at the counts listed in `save` (by default only the last one)."""
    n, lanes = psi.shape[:2]
    theta = np.repeat(task["theta0"], lanes, axis=1)
    best = error(theta, task["X"])
    size, share = np.split((10.0 ** psi).astype(np.float32), 2, axis=2)
    adjust = np.zeros(lanes, bool) if adjust is None else adjust
    up = np.where(adjust, 1.5, 1).astype(np.float32)             # one-fifth rule: bigger edits after a success,
    down = np.where(adjust, 1.5 ** -0.25, 1).astype(np.float32)  # slightly smaller ones after a failure
    saved = {}
    for used in range(2, evals + 1):
        touched = noise.random((n, 1, DIM), dtype=np.float32) < share
        touched[np.arange(n), :, noise.integers(DIM, size=n)] = True  # always edit at least one weight
        trial = theta + size * touched * noise.standard_normal((n, 1, DIM), dtype=np.float32)
        e = error(trial, task["X"])
        won = e < best
        theta[won], best[won] = trial[won], e[won]
        size = size * np.where(won, up, down)[:, :, None]
        if used in (save or (evals,)):
            saved[used] = theta.copy()
    return saved


def retain(first, second, task):
    """Keep whichever version is better on slice V. Ties keep the first."""
    better = (error(second, task["V"]) < error(first, task["V"]))[:, :, None]
    return np.where(better, second, first), better


def edit(psi, noise):
    """The outer loop's move: a random step in both settings, kept inside the allowed range."""
    low, high = np.transpose([LOG_SIZE, LOG_SHARE])
    return np.clip(psi + OUTER_STEP * noise.normal(size=psi.shape), low, high)


def grade_improvers():
    """Accuracy of each of the 36 improvers after one long run on practice tasks. Shape (budgets, 36)."""
    rng = np.random.default_rng([SEED, 900])
    task = make_batch([PRACTICE[i] for i in rng.choice(len(PRACTICE), 60, replace=False)], rng)
    counts = {b // 2 for b in BUDGETS} | set(BUDGETS)
    run = inner(task, np.tile(GRID, (60, 1, 1)), max(BUDGETS), np.random.default_rng([SEED, 901]), save=counts)
    return np.stack([accuracy(retain(run[b // 2], run[b], task)[0], task["Y"]).mean(0) for b in BUDGETS])


# ---------- the four arms ----------
def run_series(start):
    """start: (budgets, repeats, starts, 2). Returns accuracy on Y per arm, shape (tasks, budgets, repeats, starts)."""
    rng = np.random.default_rng([SEED, 1])
    picks = np.stack([rng.choice(len(SERIES), TASKS, replace=False) for _ in range(REPEATS)])
    acc = {a: np.zeros((TASKS, len(BUDGETS), REPEATS, G)) for a in ("nested", "long", "tries", "adjusting")}
    psi = start.copy()  # the nested arm's current improver
    for t in range(TASKS):
        task = make_batch([SERIES[i] for i in picks[:, t]], rng)
        score = lambda theta: accuracy(theta, task["Y"])
        for b, budget in enumerate(BUDGETS):
            half = budget // 2
            noise = lambda slot: np.random.default_rng([SEED, 10, t, b, slot])  # same random edits for every arm
            # one long run (first G lanes) and the self-adjusting loop (last G lanes)
            run = inner(task, np.tile(start[b], (1, 2, 1)), budget, noise(0), np.arange(2 * G) >= G, (half, budget))
            s = score(retain(run[half], run[budget], task)[0])
            acc["long"][t, b], acc["adjusting"][t, b] = s[:, :G], s[:, G:]
            # nested: half the budget with the current improver, half with an edited one
            edited = edit(psi[b], noise(2))
            first = inner(task, psi[b], half, noise(0))[half]
            second = inner(task, np.concatenate([edited, start[b]], 1), half, noise(1))[half]
            kept, better = retain(first, second[:, :G], task)
            acc["nested"][t, b] = score(kept)
            psi[b] = np.where(better, edited, psi[b])  # the outer update: the better improver moves on
            # two frozen tries: the first try equals the first half of the long run, so it is not computed again
            acc["tries"][t, b] = score(retain(run[half][:, :G], second[:, G:], task)[0])
    return acc


# ---------- the probe: a few edited improvers on a few practice tasks, before the series starts ----------
def run_probe(start):
    """Three numbers per series: what the best edited improver gains at half budget, what halving the budget costs,
    and (added later, used on its own) the start's plain score at full budget."""
    rng = np.random.default_rng([SEED, 2])
    edited = edit(np.repeat(start[:, :, :, None, :], PROBE_EDITS, axis=3), rng)
    at_half, at_full, others = np.zeros(start.shape[:3]), np.zeros(start.shape[:3]), np.zeros(edited.shape[:4])
    for m in range(PROBE_TASKS):
        task = make_batch([PRACTICE[i] for i in rng.integers(len(PRACTICE), size=REPEATS)], rng)
        for b, budget in enumerate(BUDGETS):
            half = budget // 2
            noise = lambda slot: np.random.default_rng([SEED, 20, m, b, slot])
            run = inner(task, start[b], budget, noise(0), save=(half, budget))
            other = inner(task, edited[b].reshape(REPEATS, -1, 2), half, noise(1))[half]
            at_half[b] += accuracy(run[half], task["Y"]) / PROBE_TASKS
            at_full[b] += accuracy(retain(run[half], run[budget], task)[0], task["Y"]) / PROBE_TASKS
            others[b] += accuracy(other, task["Y"]).reshape(REPEATS, G, PROBE_EDITS) / PROBE_TASKS
    return np.stack([others.max(-1) - at_half, at_full - at_half, at_full], -1)


def test_probe(features, pays, folds=6):
    """Was the guess right? Models are fitted per budget on five sixths of the repeats and checked on the rest."""
    probe, common, k = np.zeros(pays.shape), np.zeros(pays.shape), features.shape[-1]
    fold = np.arange(REPEATS) % folds
    for b in range(len(BUDGETS)):
        for f in range(folds):
            new, old = fold == f, fold != f
            seen, truth = pays[b, old].ravel(), pays[b, new]
            usual = seen.mean() > 0.5
            guess = np.full(truth.shape, usual)
            if 0 < seen.mean() < 1:
                model = make_pipeline(StandardScaler(), LogisticRegression()).fit(features[b, old].reshape(-1, k), seen)
                guess = model.predict(features[b, new].reshape(-1, k)).reshape(truth.shape)
            probe[b, new], common[b, new] = guess == truth, usual == truth
    return probe, common


# ---------- statistics ----------
_draws = np.random.default_rng(7).integers(REPEATS, size=(10_000, REPEATS))
RESAMPLE = np.stack([np.bincount(d, minlength=REPEATS) for d in _draws]) / REPEATS  # each row re-weights the repeats


def interval(x):
    """Mean over repeats with its 95% bootstrap interval."""
    lo, hi = np.percentile(RESAMPLE @ x, [2.5, 97.5])
    return float(x.mean()), float(lo), float(hi)


def slope(edges):
    """Change of the edge per quality step, from the weakest quarter to the tuned start (straight-line fit)."""
    return np.polyfit(np.arange(G), np.atleast_2d(edges).T, 1)[0]


def break_even_gap(gaps, edges):
    """How many points a start must trail the best improver before it and every weaker group gain from the outer loop.
    Straight-line interpolation between neighbouring groups; infinity if even the weakest quarter does not gain."""
    out = np.full(len(edges), np.inf)
    for i, (g, e) in enumerate(zip(gaps, edges)):
        loses = np.flatnonzero(e <= 0)  # groups run from weakest (0) to tuned (4)
        if len(loses) == 0:
            out[i] = 0.0
        elif loses[0] > 0:
            j = loses[0]
            out[i] = g[j] + (g[j - 1] - g[j]) * -e[j] / (e[j - 1] - e[j])
    return out


def break_even_length(edge_by_task):
    """Shortest length from which the mean edge stays above 0 up to the last task; None if it never does."""
    mean_so_far = np.cumsum(edge_by_task) / np.arange(1, len(edge_by_task) + 1)
    below = np.flatnonzero(mean_so_far <= 0)
    first = int(below[-1]) + 2 if len(below) else 1
    return first if first <= len(edge_by_task) else None


def main():
    t0 = time.time()
    # grade the improvers, then give every repeat one start from each quarter and the tuned one, at each budget
    grades = 100 * grade_improvers()
    rng = np.random.default_rng([SEED, 3])
    cell = np.zeros((len(BUDGETS), REPEATS, G), int)
    for b in range(len(BUDGETS)):
        quarters = np.argsort(grades[b], kind="stable").reshape(4, 9)
        cell[b, :, :4] = np.stack([quarters[q][rng.integers(9, size=REPEATS)] for q in range(4)], 1)
        cell[b, :, 4] = grades[b].argmax()
    start = GRID[cell]
    gap = np.stack([grades[b].max() - grades[b][cell[b]] for b in range(len(BUDGETS))])  # points behind the best improver

    features = run_probe(start)
    acc = run_series(start)
    by_task = {r: 100 * (acc["nested"] - acc[r]) for r in ("long", "tries", "adjusting")}  # nested minus rival, in points
    edge = by_task["long"].mean(0)  # (budgets, repeats, starts)

    # ---- hypothesis 1: the rule from the top of the file ----
    cells = [[interval(edge[b][:, g]) for g in range(G)] for b in range(len(BUDGETS))]
    slopes = []
    for b in range(len(BUDGETS)):
        lo, hi = np.percentile(slope(RESAMPLE @ edge[b]), [2.5, 97.5])
        slopes.append((float(slope(edge[b].mean(0))[0]), float(lo), float(hi)))
    checks = {}
    for b, budget in enumerate(BUDGETS):
        checks[f"a at {budget}"] = cells[b][0][1] > 0
        checks[f"b at {budget}"] = slopes[b][2] < 0 and edge[b].mean(0).argmax() == 0
        checks[f"c at {budget}"] = cells[b][4][2] < 0
    held = sum(checks.values())
    reversed_at = sum(slopes[b][1] > 0 or cells[b][4][1] > 0 for b in range(len(BUDGETS)))
    verdict = ("supports" if held == 9 else "contradicts" if reversed_at >= 2 else "inconclusive" if held < 5 else "partly")

    # ---- hypothesis 2: series length ----
    late_minus_early = by_task["long"][8:].mean(0) - by_task["long"][:8].mean(0)
    growth = [interval(late_minus_early[b][:, :4].mean(1)) for b in range(len(BUDGETS))]
    lengths = [[break_even_length(by_task["long"][:, b, :, g].mean(1)) for g in range(G)] for b in range(len(BUDGETS))]
    ordered = [all(np.diff([n or 99 for n in row]) >= 0) for row in lengths]
    h2 = all(g[1] > 0 for g in growth) and all(ordered)

    # ---- hypothesis 3: the probe ----
    right, usual = test_probe(features[..., :2], edge > 0)
    probe, common, better = (interval(100 * x.mean((0, 2))) for x in (right, usual, right - usual))
    h3 = better[1] > 0
    probe_cost = 100 * PROBE_TASKS * (1 + PROBE_EDITS / 2) / TASKS  # share of a 16-task series budget

    # ---- added after the first run: description only ----
    own, _ = test_probe(features[..., 2:], edge > 0)  # guess from the start's own score, no edited improvers tried
    own_score = interval(100 * own.mean((0, 2)))
    own_cost = 100 * PROBE_TASKS / TASKS
    tuned_growth = interval(late_minus_early[:, :, 4].mean(0))
    levels = {a: 100 * x[:, 1].mean((0, 1)) for a, x in acc.items()}  # accuracy per start at the middle budget
    size_role = 100 * grades[1].reshape(9, 4).mean(1).var() / grades[1].var()  # 9 edit sizes x 4 shares, middle budget

    # ---- the stronger rival ----
    versus = [interval(by_task["adjusting"].mean(0)[b][:, g]) for b in range(len(BUDGETS)) for g in range(G)]
    ahead, behind = sum(v[1] > 0 for v in versus), sum(v[2] < 0 for v in versus)
    open_at = sorted({BUDGETS[i // G] for i, v in enumerate(versus) if v[1] <= 0 <= v[2]})  # budgets with undecided cells

    # ---- where the edge crosses zero, after 4 and after 16 tasks ----
    crossing = {}
    for length in (4, TASKS):
        for b, budget in enumerate(BUDGETS):
            e = by_task["long"][:length, b].mean(0)
            draws = np.sort(break_even_gap(RESAMPLE @ gap[b], RESAMPLE @ e))
            value = break_even_gap(gap[b].mean(0)[None], e.mean(0)[None])[0]
            crossing[length, budget] = (value, draws[250], draws[9749])

    report(locals())  # hand every number computed above to the report


def report(r):
    """Turn the numbers into result.json. All wording that depends on the outcome is derived from the numbers."""
    pp = lambda v: f"{v[0]:+.1f} [{v[1]:+.1f}, {v[2]:+.1f}]"
    slash = lambda vs: " / ".join(pp(v) for v in vs)
    point = lambda x, v: {"x": x, "y": round(v[0], 2), "lo": round(v[1], 2), "hi": round(v[2], 2)}
    finite = lambda v: round(float(v), 2) if np.isfinite(v) else None

    def metric(name, v, unit="points"):
        return {"name": name, "value": round(float(v[0]), 2), "unit": unit, "lo": finite(v[1]), "hi": finite(v[2])}

    cells, by_task, budgets = r["cells"], r["by_task"], range(len(BUDGETS))
    failed = [k for k, ok in r["checks"].items() if not ok]
    reason = (f"{r['held']} of 9 checks held{'; failed: ' + ', '.join(failed) if failed else ''}. "
              f"Edge over one long run at budgets {' / '.join(map(str, BUDGETS))}: weakest quarter {slash([c[0] for c in cells])}; "
              f"tuned start {slash([c[4] for c in cells])}; slope per quality step {slash(r['slopes'])}. "
              f"Against the self-adjusting loop, nested was ahead in {r['ahead']} of 15 cells and behind in {r['behind']}. "
              f"Hypothesis 2 (series length) {'held' if r['h2'] else 'did not fully hold'}; for the tuned start alone, "
              f"later tasks changed the edge by {pp(r['tuned_growth'])}. "
              f"Hypothesis 3 (probe) {'held' if r['h3'] else 'did not hold'}: right on {r['probe'][0]:.0f}% of unseen series, "
              f"against {r['common'][0]:.0f}% for always guessing the more common sign. "
              f"The start's own score alone (added later): {r['own_score'][0]:.0f}%.")

    crossing = r["crossing"]
    reached = [(b, crossing[TASKS, b][0]) for b in BUDGETS if np.isfinite(crossing[TASKS, b][0])]
    title1 = (f"Nested beats one long run once the start trails the best improver by {' / '.join(f'{v:.1f}' for _, v in reached)} points "
              f"(budgets {' / '.join(str(b) for b, _ in reached)})") if reached else "Nested never beats one long run"
    so_far = lambda n, g: interval(by_task["long"][:n, 1, :, g].mean(0))
    title2 = (f"Budget {BUDGETS[1]}: from the weakest quarter the mean edge goes from {so_far(1, 0)[0]:+.1f} points after 1 task "
              f"to {so_far(TASKS, 0)[0]:+.1f} after 16")
    rivals = {"Versus one long run": "long", "Versus two frozen tries": "tries", "Versus the self-adjusting loop": "adjusting"}
    pooled = {k: by_task[a].mean((0, 1)) for k, a in rivals.items()}  # mean over tasks and budgets: (repeats, starts)
    lost = sum(interval(pooled["Versus the self-adjusting loop"][:, g])[2] < 0 for g in range(G))
    span = lambda a: f"{r['levels'][a].min():.0f}-{r['levels'][a].max():.0f}%"
    show = lambda row: ", ".join("never" if n is None else str(n) for n in row)

    result = {
        "claim": "At equal token cost, the outer loop's edge shrinks as the starting procedure gets better, and turns negative "
                 "for a well-tuned one.",
        "built": f"Real nested loops on real data. The system is a linear classifier with {DIM} weights that tells two digits from "
                 f"two others. The inner loop edits the weights and keeps edits that score better on a visible slice. The improver "
                 f"is two settings: edit size and share of weights touched. Slices: {N_X} visible, {N_V} sealed, {N_Y} report images. Four arms get the same budget per task: one long run, "
                 f"two frozen tries, a loop that adjusts its own edit size, and nested loops that spend half the budget on an "
                 f"edited improver. We vary the start (four quality quarters of {len(GRID)} graded improvers, plus the best), the "
                 f"budget ({', '.join(map(str, BUDGETS))} scored versions per task) and the series length (1 to {TASKS} tasks), in "
                 f"{REPEATS} repeats: {REPEATS * G * len(BUDGETS)} series. A probe tries {PROBE_EDITS} edited improvers on "
                 f"{PROBE_TASKS} practice tasks to guess who wins. It costs {r['probe_cost']:.0f}% of a {TASKS}-task budget; scoring "
                 f"only the start costs {r['own_cost']:g}%.",
        "differences": [
            "No language model or agent: the improver is two numbers, not a prompt or a library of lessons.",
            "Small digit-sorting tasks from scikit-learn's bundled data, not agent task series such as CyberGym.",
            "The budget counts scored versions, not tokens. Caching and tool time are not priced.",
            "One simple outer loop: one edited improver per task, on half the budget. Other splits and cleverer outer loops are untested.",
            "Starting quality is a grade on practice tasks, not three improver prompts. The cost of finding the tuned start is not charged.",
            "Tasks within a series are alike and reuse the same images, which favours carrying an improver forward.",
            "The probe is checked on new repeats from the same family of tasks, and its cost is not charged to the nested arm.",
            "The rule was written before this run but after our earlier rebuild had shown a similar pattern on one-against-one digit "
            "tasks. New tasks and a new seed, but not a blind test.",
        ],
        "verdict": r["verdict"],
        "verdict_reason": reason,
        "metrics": [metric(f"Break-even gap behind the best improver, {n} tasks, budget {b}", crossing[n, b])
                    for n, b in crossing if np.isfinite(crossing[n, b][0])] + [
            metric("Edge on tasks 9-16 minus tasks 1-8, four quarters, all budgets",
                   interval(r["late_minus_early"][:, :, :4].mean((0, 2)))),
            metric("Edge on tasks 9-16 minus tasks 1-8, tuned start, all budgets (added later)", r["tuned_growth"]),
            metric("Nested minus self-adjusting loop, mean of all cells", interval(by_task["adjusting"].mean((0, 1, 3)))),
            metric("Probe: sign of the edge called right on unseen series", r["probe"], "%"),
            metric("Probe minus always guessing the more common sign", r["better"]),
            metric("The start's own score alone: sign called right (added later)", r["own_score"], "%"),
        ],
        "charts": [
            {"title": title1, "kind": "line", "x_label": "Points the starting improver trails the best one on practice tasks",
             "y_label": "Nested minus one long run (points)", "unit": "points",
             "series": [{"name": f"Budget {budget}", "points": [point(round(float(r["gap"][b][:, g].mean()), 2), cells[b][g])
                                                                for g in range(G)]} for b, budget in enumerate(BUDGETS)],
             "source": "Our pilot", "note": f"Series of {TASKS} tasks. From right to left: weakest quarter to tuned start. "
                                            f"Above zero, the outer loop pays. 95% bootstrap intervals over {REPEATS} repeats."},
            {"title": title2, "kind": "line", "x_label": "Tasks in the series so far", "y_label": "Mean edge over one long run (points)",
             "unit": "points", "series": [{"name": GROUPS[g], "points": [point(n, so_far(n, g)) for n in range(1, TASKS + 1)]}
                                          for g in range(4)],
             "source": "Our pilot", "note": "Break-even length in tasks, weakest quarter to tuned start. " + ". ".join(
                 f"Budget {budget}: {show(r['lengths'][b])}" for b, budget in enumerate(BUDGETS)) + "."},
            {"title": f"Averaged over budgets, nested loops trail the self-adjusting loop in {lost} of {G} starting groups",
             "kind": "dot", "x_label": "Starting improver", "y_label": "Nested minus rival (points)", "unit": "points",
             "series": [{"name": k, "points": [point(GROUPS[g], interval(v[:, g])) for g in range(G)]} for k, v in pooled.items()],
             "source": "Our pilot", "note": f"By single cell, nested was ahead of the self-adjusting loop in {r['ahead']} of 15, behind in {r['behind']} and "
                                            f"undecided in {15 - r['ahead'] - r['behind']} (budget {', '.join(map(str, r['open_at']))}). "
                                            f"Accuracy across starts at budget {BUDGETS[1]}: one long run "
                                            f"{span('long')}, nested {span('nested')}, self-adjusting {span('adjusting')}. Edit size alone "
                                            f"explains {r['size_role']:.0f}% of the spread in practice grades."},
            {"title": f"Sign of the edge called right: planned probe {r['probe'][0]:.0f}%, always the more common sign "
                      f"{r['common'][0]:.0f}%, the start's own score {r['own_score'][0]:.0f}%",
             "kind": "bar", "x_label": "Budget per task", "y_label": "Series with the sign of the edge called right", "unit": "%",
             "series": [{"name": name, "points": [point(f"Budget {budget}", interval(100 * hits[b].mean(1)))
                                                  for b, budget in enumerate(BUDGETS)]}
                        for name, hits in (("Planned probe", r["right"]), ("Always the more common sign", r["usual"]),
                                           ("Start's own score only (added later)", r["own"]))],
             "source": "Our pilot", "note": "Each guess comes from a model fitted on other repeats. 95% bootstrap intervals over repeats."},
        ],
        "seed": SEED,
        "runtime_s": round(time.time() - r["t0"], 1),
    }
    out = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(result["verdict"], "|", reason, "|", result["runtime_s"], "s")


if __name__ == "__main__":
    main()
