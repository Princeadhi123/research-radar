"""Does an outer loop that improves the improver beat a single loop on the SAME total budget?

A small rebuild of the nested-loops idea in "Recurva" (arXiv 2612.29132).

  system   theta = the 65 weights of a linear yes/no classifier on real data
  inner    a "propose, test, keep if better" loop that edits theta (no gradients)
  improver psi   = (how big an edit is, what share of the weights an edit touches)
  outer    a loop that edits psi, judges the edit by running the inner loop, and carries the winner to the next task

Three separate data slices per task, as in the paper's X / Y split:
  X  the inner loop sees its score on this slice after every edit
  V  only used after a run ends, to decide what to retain (sealed from the inner loop)
  Y  never used by any loop; only for the final report

PASS / FAIL RULE, written before the first run
  Score = accuracy on Y, averaged over the 8 tasks of a stream. Differences are paired by stream, 95% bootstrap intervals.
    A = nested minus "one long run"      (improver frozen, all edits in one run)        random starting improver
    B = nested minus "two frozen tries"  (same shape as nested, improver never changes) random starting improver
    T = nested minus "one long run"      starting from an improver tuned beforehand
  supports      A and B both have intervals above 0, and T is not entirely below 0
  partly        A or B is above 0, but the full "supports" condition fails
  contradicts   neither A nor B is above 0, and at least one is entirely below 0
  inconclusive  anything else
  The self-adjusting single loop and the mixed streams are reported but do not enter the rule.
  After the first run only the output wording and the number precision (for speed) were changed. The verdict did not move.
"""
import os

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "2"

import json
import time
from pathlib import Path

import numpy as np
from sklearn.datasets import load_breast_cancer, load_diabetes, load_digits

SEED = 0
STREAMS = 200           # independent repeats
TASKS = 8               # tasks per stream (the paper's longest streams also have eight)
BUDGET = 200            # scored edits per task, identical for every arm
N_X, N_V, N_Y = 60, 60, 200
DIM = 65                # 64 features (padded with zeros if a dataset has fewer) + 1 constant
LOG_SIZE = (-2.5, 0.5)  # range of log10(edit size) for a random starting improver
LOG_SHARE = (np.log10(1 / 64), 0.0)  # range of log10(share of weights touched)
OUTER_STEP = 0.5        # the outer loop's own edit size, in log10 units


# ---------- real data, cut into small tasks ----------
def unit(X):
    return (X - X.min(0)) / np.maximum(X.max(0) - X.min(0), 1e-9)


DIGITS, DIGIT_Y = load_digits(return_X_y=True)
DIGITS = DIGITS / 16.0
CANCER, CANCER_Y = load_breast_cancer(return_X_y=True)
DIABETES, DIABETES_Y = load_diabetes(return_X_y=True)
OTHER = {"cancer": (unit(CANCER), CANCER_Y), "diabetes": (unit(DIABETES), (DIABETES_Y > np.median(DIABETES_Y)) * 1),
         "digits 5-9": (DIGITS, (DIGIT_Y >= 5) * 1)}
PAIRS = [(a, b) for a in range(10) for b in range(a + 1, 10)]
_order = np.random.default_rng(12345).permutation(45)
PRACTICE_PAIRS = [PAIRS[i] for i in _order[:15]]  # only for tuning / grading improvers
STREAM_PAIRS = [PAIRS[i] for i in _order[15:]]    # only for the experiment


def make_task(kind, rng):
    """kind is a digit pair (a, b) or the name of another dataset. Returns three disjoint slices."""
    if isinstance(kind, tuple):
        keep = np.isin(DIGIT_Y, kind)
        X, y = DIGITS[keep], (DIGIT_Y[keep] == kind[1]) * 1
    else:
        X, y = OTHER[kind]
    idx = rng.permutation(len(y))[:N_X + N_V + N_Y]
    X, y = X[idx], y[idx].astype(np.float32)
    mu, sd = X[:N_X].mean(0), np.maximum(X[:N_X].std(0), 0.1)  # scaling learned on X only
    Z = np.zeros((len(y), DIM), np.float32)  # single precision keeps the run short
    Z[:, :X.shape[1]] = (X - mu) / sd
    Z[:, -1] = 1.0
    return Z, y


def make_batch(kinds, rng):
    """One task per stream, stacked, so that all streams run side by side."""
    made = [make_task(k, rng) for k in kinds]
    Z, y = np.stack([m[0] for m in made]), np.stack([m[1] for m in made])
    cut = (slice(0, N_X), slice(N_X, N_X + N_V), slice(N_X + N_V, None))
    theta0 = (rng.normal(size=(len(kinds), DIM)) / np.sqrt(DIM)).astype(np.float32)
    return {"X": (Z[:, cut[0]], y[:, cut[0]]), "V": (Z[:, cut[1]], y[:, cut[1]]),
            "Y": (Z[:, cut[2]], y[:, cut[2]]), "theta0": theta0}


def margin(theta, Z):
    return np.matmul(Z, theta[:, :, None])[:, :, 0]


def error(theta, part):
    """Mean squared gap between predicted probability and the true label (lower is better)."""
    Z, y = part
    p = 1 / (1 + np.exp(-np.clip(margin(theta, Z), -30, 30)))
    return ((p - y) ** 2).mean(1)


def accuracy(theta, part):
    Z, y = part
    return ((margin(theta, Z) > 0) == (y > 0.5)).mean(1)


# ---------- inner loop: improves theta, using feedback from X only ----------
def inner(task, psi, evals, rng, self_adjust=False, save_at=None):
    """`evals` scored versions in total, counting the starting one. psi has one row (log size, log share) per stream."""
    theta = task["theta0"].copy()
    best = error(theta, task["X"])
    size, share = (10 ** psi[:, :1]).astype(np.float32), 10 ** psi[:, 1:]
    n, saved, used = len(theta), None, 1
    while used < evals:
        touched = rng.random((n, DIM), dtype=np.float32) < share
        touched[np.arange(n), rng.integers(DIM, size=n)] = True  # always edit at least one weight
        trial = theta + size * touched * rng.standard_normal((n, DIM), dtype=np.float32)
        e = error(trial, task["X"])
        won = e < best
        theta[won], best[won] = trial[won], e[won]
        if self_adjust:  # classic one-fifth rule: bigger edits after a success, slightly smaller after a failure
            size = size * np.where(won, 1.5, 1.5 ** -0.25)[:, None].astype(np.float32)
        used += 1
        if used == save_at:
            saved = theta.copy()
    return (saved, theta) if save_at else theta


def retain(first, second, task):
    """Keep whichever version is better on the sealed slice V. Ties keep the first."""
    better = error(second, task["V"]) < error(first, task["V"])
    return np.where(better[:, None], second, first), better


# ---------- the four arms: each spends BUDGET scored edits and two looks at V per task ----------
def run_stream(tasks, psi0, tag):
    half = BUDGET // 2
    acc = {a: np.zeros((TASKS, len(psi0))) for a in ("nested", "one long run", "two frozen tries", "self-adjusting")}
    psi, psi_path = psi0.copy(), []
    for t, task in enumerate(tasks):
        # the same random edits are reused across arms, so differences come from the improver
        noise = lambda slot: np.random.default_rng([SEED, tag, t, slot])
        # 1. one loop, frozen improver, whole budget in one run (keeps its halfway or final version)
        a, b = inner(task, psi0, BUDGET, noise(0), save_at=half)
        acc["one long run"][t] = accuracy(retain(a, b, task)[0], task["Y"])
        # 2. one loop that adjusts its own edit size as it goes; nothing is carried between tasks
        a, b = inner(task, psi0, BUDGET, noise(0), self_adjust=True, save_at=half)
        acc["self-adjusting"][t] = accuracy(retain(a, b, task)[0], task["Y"])
        # 3. two half-budget tries, improver frozen: the nested arm without its outer update
        a, b = inner(task, psi0, half, noise(0)), inner(task, psi0, half, noise(1))
        acc["two frozen tries"][t] = accuracy(retain(a, b, task)[0], task["Y"])
        # 4. nested: one half-budget run with the current improver, one with an edited improver
        psi_path.append(psi.copy())
        edited = psi + OUTER_STEP * noise(2).normal(size=psi.shape)
        edited = np.clip(edited, (LOG_SIZE[0], LOG_SHARE[0]), (LOG_SIZE[1], LOG_SHARE[1]))
        a, b = inner(task, psi, half, noise(0)), inner(task, edited, half, noise(1))
        kept, better = retain(a, b, task)
        acc["nested"][t] = accuracy(kept, task["Y"])
        psi = np.where(better[:, None], edited, psi)  # the outer update: the better improver moves on
    return acc, np.stack(psi_path)


# ---------- grade improvers on separate practice tasks ----------
GRID_SIZE, GRID_SHARE = np.linspace(*LOG_SIZE, 7), np.linspace(*LOG_SHARE, 4)


def grade_grid():
    """Mean sealed accuracy of each improver setting on practice tasks no arm ever sees."""
    rng = np.random.default_rng([SEED, 900])
    reps = 60
    task = make_batch([PRACTICE_PAIRS[i % 15] for i in range(reps)], rng)
    grid = np.zeros((len(GRID_SIZE), len(GRID_SHARE)))
    for i, s in enumerate(GRID_SIZE):
        for j, p in enumerate(GRID_SHARE):
            theta = inner(task, np.tile([s, p], (reps, 1)), BUDGET // 2, np.random.default_rng([SEED, 901]))
            grid[i, j] = accuracy(theta, task["Y"]).mean()
    return grid


def grade(psi, grid):
    i = np.abs(psi[..., :1] - GRID_SIZE).argmin(-1)
    j = np.abs(psi[..., 1:] - GRID_SHARE).argmin(-1)
    return grid[i, j]


def interval(x, seed=7):
    """Mean and 95% bootstrap interval over streams."""
    x = np.asarray(x, float)
    draws = np.random.default_rng(seed).integers(len(x), size=(10_000, len(x)))
    m = x[draws].mean(1)
    return float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def point(x, values, scale=100):
    m, lo, hi = interval(values)
    return {"x": x, "y": round(m * scale, 2), "lo": round(lo * scale, 2), "hi": round(hi * scale, 2)}


def main():
    t0 = time.time()
    rng = np.random.default_rng([SEED, 1])
    grid = grade_grid()
    bi, bj = np.unravel_index(grid.argmax(), grid.shape)
    tuned = np.tile([GRID_SIZE[bi], GRID_SHARE[bj]], (STREAMS, 1))
    random_start = np.column_stack([rng.uniform(*LOG_SIZE, STREAMS), rng.uniform(*LOG_SHARE, STREAMS)])

    # related streams: eight different digit pairs. mixed streams: four unrelated problems, twice each, shuffled
    picks = [rng.choice(len(STREAM_PAIRS), TASKS, replace=False) for _ in range(STREAMS)]
    related = [make_batch([STREAM_PAIRS[picks[s][t]] for s in range(STREAMS)], rng) for t in range(TASKS)]
    kinds = []
    for s in range(STREAMS):
        row = ["pair", "pair", "cancer", "cancer", "diabetes", "diabetes", "digits 5-9", "digits 5-9"]
        row = [row[i] for i in rng.permutation(TASKS)]
        kinds.append([STREAM_PAIRS[rng.integers(len(STREAM_PAIRS))] if k == "pair" else k for k in row])
    mixed = [make_batch([kinds[s][t] for s in range(STREAMS)], rng) for t in range(TASKS)]

    rand, path_r = run_stream(related, random_start, 10)
    tun, path_t = run_stream(related, tuned, 10)
    mix, _ = run_stream(mixed, random_start, 11)

    diff = lambda res, other: (res["nested"] - res[other]).mean(0)
    A, B = interval(diff(rand, "one long run")), interval(diff(rand, "two frozen tries"))
    T, TB = interval(diff(tun, "one long run")), interval(diff(tun, "two frozen tries"))
    S, M = interval(diff(rand, "self-adjusting")), interval(diff(mix, "one long run"))

    # ---- the rule from the top of the file ----
    a_up, b_up = A[1] > 0, B[1] > 0
    if a_up and b_up and not T[2] < 0:
        verdict = "supports"
    elif a_up or b_up:
        verdict = "partly"
    elif A[2] < 0 or B[2] < 0:
        verdict = "contradicts"
    else:
        verdict = "inconclusive"

    # does the payoff depend on how poor the starting improver was? (graded on practice tasks, so not circular)
    start_grade = grade(random_start, grid)
    order = np.argsort(start_grade, kind="stable")
    thirds = np.array_split(order, 3)
    names = ["Weakest third", "Middle third", "Strongest third"]
    d_long, d_two = diff(rand, "one long run"), diff(rand, "two frozen tries")
    g0, g7 = grade(path_r[0], grid), grade(path_r[-1], grid)

    by_pos = lambda res: [point(t + 1, res["nested"][t] - res["one long run"][t]) for t in range(TASKS)]
    ahead = [p["x"] for p in by_pos(rand) if p["lo"] > 0]  # tasks where nested is clearly in front

    pp = lambda r: f"{100 * r[0]:+.1f} points [{100 * r[1]:+.1f}, {100 * r[2]:+.1f}]"
    reason = (f"From a random starting improver, nested beat one long frozen run by {pp(A)} and two frozen tries by {pp(B)}. "
              f"From a pre-tuned improver the difference to one long run was {pp(T)}. "
              f"A single loop that adjusts its own edit size, with no outer loop, did {'better' if S[0] < 0 else 'worse'} "
              f"than nested: nested minus self-adjusting was {pp(S)}. "
              + (f"Against one long run, nested first pulled clearly ahead on task {ahead[0]} of {TASKS}. " if ahead else "")
              + f"On mixed, unrelated tasks its edge over one long run was {pp(M)}.")

    metric = lambda name, r: {"name": name, "value": round(100 * r[0], 2), "unit": "points",
                              "lo": round(100 * r[1], 2), "hi": round(100 * r[2], 2)}
    level = lambda name, x: {**metric(name, interval(x)), "unit": "%"}
    arms = ["one long run", "two frozen tries", "nested", "self-adjusting"]
    label = {"one long run": "One long run", "two frozen tries": "Two frozen tries", "nested": "Nested loops",
             "self-adjusting": "Self-adjusting loop"}

    result = {
        "claim": "Improving the improver in an explicit outer loop, judged by running the inner loop, gives gains beyond "
                 "a loop whose improvement procedure is fixed. The paper compares with a single-pass baseline; "
                 "we test it with the total budget held equal.",
        "built": f"Real nested loops on real data. The system is a linear classifier with 65 weights. The inner loop edits the "
                 f"weights and keeps edits that score better on a visible slice. The improver is two settings: edit size and "
                 f"share of weights touched. The outer loop runs the inner loop with the current improver and with an edited one, "
                 f"keeps the better on a sealed slice, and carries it to the next task. Four arms each get {BUDGET} scored versions "
                 f"and two sealed looks per task, over {STREAMS} streams of {TASKS} tasks: one long run, two frozen tries, nested, and "
                 f"a loop that tunes its own edit size by the one-fifth rule. Accuracy is measured on a third slice no loop sees.",
        "differences": [
            "No language model or agent: the improver is two numbers, not a library of written lessons and harness edits.",
            "Tasks are small yes/no problems from scikit-learn's bundled data, not CyberGym, Harvey LAB or WorkBuddy Bench.",
            "All arms get the same number of scored versions. In the paper, the improved system runs four candidates per task "
            "and the baseline runs one.",
            "The outer loop here keeps an improver only if it wins on a sealed slice, closer to the paper's P2 policy than to the "
            "unconditional rule behind its main result.",
            "The tuned starting improver came from separate practice runs that are not charged to any arm's budget.",
            "We tested the nested-loop idea, not the Recurva software: no event log, recovery or cost ledger.",
            "Streams reuse the same few datasets, so intervals cover task draws, starting points and edits, not new kinds of data.",
        ],
        "verdict": verdict,
        "verdict_reason": reason,
        "metrics": [
            metric("Nested minus one long run, random start (A)", A),
            metric("Nested minus two frozen tries, random start (B)", B),
            metric("Nested minus one long run, tuned start (T)", T),
            metric("Nested minus two frozen tries, tuned start", TB),
            metric("Nested minus self-adjusting single loop, random start", S),
            metric("Nested minus one long run, mixed unrelated tasks, random start", M),
            level("Accuracy: nested, random start", rand["nested"].mean(0)),
            level("Accuracy: one long run, random start", rand["one long run"].mean(0)),
            level("Accuracy: self-adjusting, random start", rand["self-adjusting"].mean(0)),
            level("Accuracy: one long run, tuned start", tun["one long run"].mean(0)),
            metric("Improver's practice grade, task 8 minus task 1, nested, random start", interval(g7 - g0)),
        ],
        "charts": [  # titles are filled in by titles() from the numbers
            {"title": "", "kind": "dot", "x_label": "Same budget for every arm",
             "y_label": "Accuracy on data no loop saw", "unit": "%",
             "series": [{"name": "Random starting improver", "points": [point(label[a], rand[a].mean(0)) for a in arms]},
                        {"name": "Improver tuned beforehand", "points": [point(label[a], tun[a].mean(0)) for a in arms]}],
             "source": "Our rebuild", "note": f"Mean over {STREAMS} streams of {TASKS} digit-pair tasks, 95% bootstrap intervals."},
            {"title": "", "kind": "line", "x_label": "Position of the task in the stream",
             "y_label": "Nested minus one long run (points)", "unit": "points",
             "series": [{"name": "Random start, related tasks", "points": by_pos(rand)},
                        {"name": "Tuned start, related tasks", "points": by_pos(tun)},
                        {"name": "Random start, mixed tasks", "points": by_pos(mix)}],
             "source": "Our rebuild", "note": "Above zero means the outer loop helped. 95% bootstrap intervals over streams."},
            {"title": "", "kind": "dot", "x_label": "Quality of the starting improver, graded on separate practice tasks",
             "y_label": "Nested minus control (points)", "unit": "points",
             "series": [{"name": "Versus one long run", "points": [point(n, d_long[i]) for n, i in zip(names, thirds)]},
                        {"name": "Versus two frozen tries", "points": [point(n, d_two[i]) for n, i in zip(names, thirds)]}],
             "source": "Our rebuild", "note": "Random-start streams split into three equal groups."},
        ],
        "seed": SEED,
        "runtime_s": round(time.time() - t0, 1),
    }
    titles(result, A, B, T, S, d_long, thirds)
    out = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(verdict, "|", reason, "|", result["runtime_s"], "s")


def titles(result, A, B, T, S, d_long, thirds):
    """Chart titles are built from the numbers, so they cannot drift away from the data."""
    word = lambda r: "beats" if r[1] > 0 else "loses to" if r[2] < 0 else "ties with"
    c = result["charts"]
    c[0]["title"] = (f"Nesting {word(A)} a frozen loop from a random start, {word(T)} it from a tuned start, "
                     f"and {word(S)} a self-adjusting loop")
    first, last = (c[1]["series"][0]["points"][i]["y"] for i in (0, -1))
    c[1]["title"] = f"From a random start, the outer loop's edge goes from {first:+.1f} points on task 1 to {last:+.1f} on task 8"
    weak, strong = (100 * d_long[thirds[i]].mean() for i in (0, 2))
    c[2]["title"] = f"Edge over one long run: {weak:+.1f} points from the weakest starting improvers, {strong:+.1f} from the strongest"


if __name__ == "__main__":
    main()
