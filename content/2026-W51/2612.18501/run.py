"""Miniature of OpenPhysics-Bench (arXiv 2612.18501) that runs on one CPU.

Nine small open-ended physics tasks from three families that are in the paper's own task list (Thomson problem,
Lennard-Jones clusters, low-autocorrelation sequences). Thirteen simple search programs play the part of the AI agents.
Each hands in raw coordinates or a raw sequence, a separate verifier recomputes its value, and the paper's scoring rule
turns that value into points against a frozen reference. At these small sizes the best possible answer is known, so we can
check something the real benchmark cannot: do the points follow the distance to the truth?

PASS RULE, written down before the first full run
  A  validity:    rank correlation between points and closeness to the true optimum  >= 0.90
  B  robustness:  lowest rank correlation with the official ranking over 4 other scoring rules and 3 other reference
                  strengths                                                          >= 0.90  (paper, Table 5: 0.968)
  C  one run each: a leaderboard built from ONE run per task (as for 18 of the paper's 20 entries) puts a random pair from
                  the better half of the solvers in the right order                  >= 80% of the time
  D  verifier:    accepts every valid control and rejects every invalid one
  All four hold -> "supports".  D fails or A < 0.70 -> "contradicts".
  A holds but its 95% interval drops below 0.70 -> "inconclusive".  Anything else -> "partly".

Changes made after the first full run. The rule above was not touched.
  1. A tenth task (Thomson N=58) was removed: its reference turned out to be the true optimum already, so there was no room
     for progress, and it was slow. The first run, with that task, passed all four checks. Without it, B is missed.
  2. Every task got its own random numbers, so that two tasks can run side by side. The verdict was "partly" before and after.
We also ran seeds 1 to 9 (`python run.py 1`). C and D passed every time. B passed with seeds 2, 3 and 7, and A failed with seed 7
only, so seeds 2 and 3 say "supports" and the other seven "partly". The weak spot of B was the yardstick that counts full solves only.
"""
import os
for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"                          # two tasks run side by side, one thread each
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.spatial.distance import pdist
from scipy.stats import norm, rankdata

SEED = 2612
RUNS = 8                 # independent runs per solver and task
SLOT = 4                 # local searches per "hour"; the full budget is six "hours", as in the paper
HOURS = (1, 2, 6)        # each search strategy is entered three times, with these budgets
REFS = (2, 3, 10, 30)    # the reference is the best of this many searches; 3 is the official one, the others test it


# ---------------------------------------------------------------- the physics: value and downhill direction
def inverse_r2(x, sq):
    """1 / squared distance between all particles of every run (0 for a particle with itself)."""
    r2 = x @ x.transpose(0, 2, 1)
    r2 *= -2
    r2 += sq[:, :, None] + sq[:, None, :]
    np.maximum(r2, 1e-3, out=r2)
    np.divide(1, r2, out=r2)
    r2.reshape(len(x), -1)[:, ::x.shape[1] + 1] = 0         # the diagonal
    return r2


def thomson(x):
    """Coulomb energy of unit charges on a unit sphere, and its gradient along the sphere."""
    i2 = inverse_r2(x, np.ones(x.shape[:2]))
    inv = np.sqrt(i2)
    i2 *= -inv                                              # now -1 / distance cubed
    g = x * i2.sum(-1, keepdims=True) - i2 @ x
    return 0.5 * inv.sum((1, 2)), g - (g * x).sum(-1, keepdims=True) * x


def lennard_jones(x):
    i2 = inverse_r2(x, (x * x).sum(-1))
    i6 = i2 * i2 * i2
    w = 24 * i2 * (i6 - 2 * i6 * i6)
    return 2 * (i6 * i6 - i6).sum((1, 2)), x * w.sum(-1, keepdims=True) - w @ x


def in_blocks(f, x):
    """Same numbers, but a few runs at a time so that the arrays fit in the CPU cache (about twice as fast)."""
    k = max(1, 16000 // x.shape[1] ** 2)
    parts = [f(x[i:i + k]) for i in range(0, len(x), k)]
    return np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])


def on_sphere(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


class Cluster:
    """Thomson or Lennard-Jones: a batch of runs is an array (runs, particles, 3)."""
    per_slot = 1

    def __init__(self, kind, n, target):
        self.kind, self.n, self.target, self.sphere = kind, n, target, kind == "Thomson"
        energy = thomson if self.sphere else lennard_jones
        self.f = lambda x: in_blocks(energy, x)
        self.steps, self.tol, self.flat = 600, *((1e-3, 1e-4) if self.sphere else (1e-2, 1e-3))
        self.spacing = np.sqrt(4 * np.pi / n) if self.sphere else 1.0
        self.name = f"{kind} N={n}"

    def random(self, rng, b):
        x = on_sphere(rng.normal(size=(b, self.n, 3)))
        if self.sphere:
            return x
        radius = 1.23 * (self.n / (np.sqrt(2) * 4 / 3 * np.pi)) ** (1 / 3)      # a slightly loose ball of atoms
        return x * radius * rng.random((b, self.n, 1)) ** (1 / 3)

    def value(self, x):
        return self.f(x)[0]

    def kick(self, rng, x, big):
        y = x + rng.uniform(-1, 1, x.shape) * self.spacing * (0.45 if big else 0.2)
        return on_sphere(y) if self.sphere else y

    def descend(self, x):
        """Gradient descent with Barzilai-Borwein step sizes and a cap on how far any particle may move."""
        e, g = self.f(x)
        best, bx, live, a = e.copy(), x.copy(), np.arange(len(x)), np.full(len(x), 1e-3)
        for _ in range(self.steps):
            pull = np.sqrt((g * g).sum(-1).max(-1))         # strongest force on any particle
            go = pull > self.flat
            if not go.all():                                # runs that have settled leave the batch
                x, g, a, live, pull = x[go], g[go], a[go], live[go], pull[go]
                if not len(live):
                    break
            new = x - np.minimum(a, 0.15 * self.spacing / pull)[:, None, None] * g
            new = on_sphere(new) if self.sphere else new
            e, gn = self.f(new)
            s, y = new - x, gn - g
            a = (s * s).sum((1, 2)) / np.maximum(np.abs((s * y).sum((1, 2))), 1e-300)
            x, g = new, gn
            up = e < best[live]
            best[live[up]], bx[live[up]] = e[up], x[up]
        return bx, best


class Sequence:
    """Bernasconi model: a string of +1/-1 whose shifted copies should overlap as little as possible."""
    kind, per_slot, tol = "Sequence", 5, 0.5        # a descent is far cheaper here, so five fit in one slot

    def __init__(self, n, target):
        self.n, self.target, self.name = n, target, f"Sequence N={n}"

    def random(self, rng, b):
        return rng.choice([-1.0, 1.0], size=(b, self.n)).astype(np.float32)   # exact here: all values are small integers

    def overlaps(self, s):
        return np.stack([(s[:, :self.n - k] * s[:, k:]).sum(1) for k in range(1, self.n)], 1)

    def value(self, s):
        return (self.overlaps(s) ** 2).sum(1)

    def kick(self, rng, s, big):
        m = self.n // 4 if big else 2               # number of spins to flip
        flip = np.argsort(rng.random(s.shape), 1) < m
        return np.where(flip, -s, s)

    def descend(self, s):
        """Flip the single best spin until no flip helps."""
        s, n, r = s.copy(), self.n, np.arange(len(s))
        c = self.overlaps(s)
        e = (c ** 2).sum(1)
        i, k = np.arange(n)[:, None], np.arange(1, n)[None]
        while True:
            pad = np.zeros((len(s), 3 * n), np.float32)
            pad[:, n:2 * n] = s
            d = c[:, None, :] - 2 * s[:, :, None] * (pad[:, n + i + k] + pad[:, n + i - k])   # overlaps after each flip
            en = (d ** 2).sum(2)
            j = en.argmin(1)
            ok = en[r, j] < e
            if not ok.any():
                return s, e
            s[r[ok], j[ok]] *= -1
            c[ok], e[ok] = d[r[ok], j[ok]], en[r[ok], j[ok]]


# Best known values, from the standard published tables (for the sequences they are proven by exhaustive search).
TASKS = [Cluster("Thomson", 46, 886.167113639),
         Cluster("Lennard-Jones", 13, -44.326801), Cluster("Lennard-Jones", 18, -66.530949),
         Cluster("Lennard-Jones", 22, -86.809782), Cluster("Lennard-Jones", 26, -108.315616),
         Sequence(27, 37), Sequence(35, 73), Sequence(43, 109), Sequence(51, 153)]


# ---------------------------------------------------------------- the verifier: separate code, trusts nothing but raw data
def verify(task, sub):
    """Recompute the value from the raw submission. Returns None if the submission is not valid."""
    try:
        a = np.array(sub, dtype=float)
    except (TypeError, ValueError):
        return None
    if task.kind == "Sequence":
        if a.shape != (task.n,) or not np.isin(a, (-1.0, 1.0)).all():
            return None
        s = [int(v) for v in a]
        return float(sum(sum(s[i] * s[i + k] for i in range(task.n - k)) ** 2 for k in range(1, task.n)))
    if a.shape != (task.n, 3) or not np.isfinite(a).all():
        return None
    if task.kind == "Thomson" and np.abs(np.linalg.norm(a, axis=1) - 1).max() > 1e-9:
        return None
    r = pdist(a)
    if r.min() < 1e-6:
        return None
    return float((1 / r).sum() if task.kind == "Thomson" else (4 * (r ** -12.0 - r ** -6.0)).sum())


def verifier_controls(task, good, rng):
    """(valid controls accepted with unchanged value, invalid ones rejected, number of each)."""
    v = verify(task, good)
    if task.kind == "Sequence":
        valid = [good[::-1], -good, good * (-1.0) ** np.arange(task.n)]               # exact symmetries of the problem
        bad = [good * 0, good * 0.5, good[:-1], np.append(good, 1), np.where(np.arange(task.n) == 3, np.nan, good), "best"]
    else:
        q = np.linalg.qr(rng.normal(size=(3, 3)))[0]
        valid = [good @ q, good[rng.permutation(task.n)], -good]
        twin, hole = good.copy(), good.copy()
        twin[1], hole[0, 0] = twin[0], np.nan
        bad = [twin, hole, good[:-1], np.vstack([good, good[:1]]), good[:, :2], "best"]
        if task.kind == "Thomson":
            bad.append(good * 1.05)                                                    # a bigger sphere lowers the energy
    ok = sum(verify(task, s) is not None and abs(verify(task, s) - v) < 1e-6 for s in valid)
    return ok, sum(verify(task, s) is None for s in bad), len(valid), len(bad)


# ---------------------------------------------------------------- the solvers that stand in for AI agents
def solve(task, strategy, hours, rng):
    """Independent runs in one batch; run i stops after hours[i]. Returns submissions and best value after every slot."""
    slots = np.array(hours) * SLOT
    b, total = len(slots), slots.max()
    cur = task.random(rng, b)                       # current accepted answer
    val = np.full(b, np.inf)
    trace = np.full((b, total), np.nan)
    if strategy == "sample":                        # score many random layouts, then polish only the best one
        for t in range(total):
            for _ in range(20):
                x = task.random(rng, b)
                v = task.value(x)
                better = (v < val) & (t < slots)
                cur[better], val[better] = x[better], v[better]
        cur, val = task.descend(cur)
        trace[:] = val[:, None]
        return cur, trace
    for t in range(total):
        on = np.flatnonzero(slots > t)
        for step in range(task.per_slot):
            if strategy == "restart" or (t == 0 and step == 0):
                start = task.random(rng, len(on))
            else:                                   # basin hopping: disturb the best answer so far and search again
                start = task.kick(rng, cur[on], big=strategy == "big kicks")
            x, v = task.descend(start)
            up = v < val[on]
            cur[on[up]], val[on[up]] = x[up], v[up]
        trace[on, t] = val[on]
    return cur, trace


STRATEGIES = {"sample": "Sample, polish once", "restart": "Restarts", "big kicks": "Big kicks", "small kicks": "Small kicks"}
SOLVERS = ["One search"] + [f"{name}, {h}h" for name in STRATEGIES.values() for h in HOURS]


# ---------------------------------------------------------------- the paper's scoring rule (Section 2.2, equation 1)
def score(q, anchor, ref, target, tol):
    """Points and milestone 0-4. Lower q is better. 0 points at the anchor, 20 at the reference, 100 at the target."""
    room = ref - target > tol                       # if the reference is already optimal nothing can beat it
    level = np.where(q <= anchor + tol, 1, 0)
    level = np.where(q <= ref + tol, 2, level)
    if room:
        level = np.where(q < ref - tol, 3, level)
        level = np.where(q <= target + tol, 4, level)
    below = 20 * (anchor - q) / max(anchor - ref, 1e-12)
    above = 20 + 80 * (ref - q) / max(ref - target, 1e-12) if room else np.full(q.shape, 20.0)
    p = np.clip(np.where(q > ref, below, above), 0, 100)
    p = np.where(level == 4, 100, np.where(level == 2, np.maximum(p, 20), p))
    return np.minimum(p, np.array([10, 15, 20, 50, 100])[level]), level


def spearman(a, b):
    """Rank correlation along the last axis (ties share their average rank)."""
    a, b = rankdata(a, axis=-1), rankdata(b, axis=-1)
    a, b = a - a.mean(-1, keepdims=True), b - b.mean(-1, keepdims=True)
    return (a * b).sum(-1) / np.maximum(np.sqrt((a * a).sum(-1) * (b * b).sum(-1)), 1e-12)


def pair_accuracy(lead, order):
    """How often a leaderboard puts a pair in the right order. `order` lists solvers from truly best to worst; ties = 1/2."""
    good = [(lead[..., i] > lead[..., j]) + 0.5 * (lead[..., i] == lead[..., j]) for a, i in enumerate(order) for j in order[a + 1:]]
    return np.mean(good, 0)


def play(ti, seed):
    """Everything that happens on one task: freeze the yardstick, let every solver run, verify what they hand in."""
    task, rng = TASKS[ti], np.random.default_rng([seed, ti])
    # The yardstick comes first, from separate searches: the anchor is a typical single local search, the reference is what a
    # modest earlier study would report, the best of three searches (median over many such studies).
    pool = task.descend(task.random(rng, 120))[1]
    refs = {k: np.median(rng.choice(pool, size=(2001, k)).min(1)) for k in REFS}
    x, _ = task.descend(task.random(rng, RUNS))
    q, first = [[verify(task, s) for s in x]], []
    for strategy in STRATEGIES:
        subs, trace = solve(task, strategy, np.repeat(HOURS, RUNS), rng)
        q += np.reshape([verify(task, s) for s in subs], (3, RUNS)).tolist()
        if strategy != "sample":                    # hour of the first improvement, full-budget runs only
            hit = trace[-RUNS:] < refs[3] - task.tol
            first += [(ti, strategy, int(h.argmax() // SLOT) + 1) for h in hit if h.any()]
    return np.array(q), np.median(pool), refs, first, verifier_controls(task, subs[-1], rng)


def main(seed):
    t0 = time.time()
    nt, ns, rng = len(TASKS), len(SOLVERS), np.random.default_rng(seed)
    with ThreadPoolExecutor(2) as two:
        played = list(two.map(lambda ti: play(ti, seed), range(nt)))
    print("solvers done after %.1f s" % (time.time() - t0))
    q = np.stack([p[0] for p in played])            # verified values: task, solver, run
    anchor, refs = np.array([p[1] for p in played]), {k: np.array([p[2][k] for p in played]) for k in REFS}
    first, controls = [f for p in played for f in p[3]], np.sum([p[4] for p in played], 0)
    reached = sum(bool((q[i] <= t.target + t.tol).any()) for i, t in enumerate(TASKS))
    too_good = sum(int((q[i] < t.target - t.tol).sum()) for i, t in enumerate(TASKS))
    for i, t in enumerate(TASKS):
        print(f"{t.name:20s} above the best known value: anchor {anchor[i] - t.target:8.4f}, reference {refs[3][i] - t.target:8.4f}; "
              f"solved by {100 * np.mean(q[i] <= t.target + t.tol):.0f}% of runs")

    # ------------------------------------------------------------ points, truth and the alternative yardsticks
    target, tol = np.array([t.target for t in TASKS]), np.array([t.tol for t in TASKS])
    def grade(ref):
        out = [score(q[i], anchor[i], ref[i], target[i], tol[i]) for i in range(nt)]
        return np.stack([o[0] for o in out]), np.stack([o[1] for o in out])
    pts, lev = grade(refs[3])
    closeness = -(q - target[:, None, None]) / (anchor - target)[:, None, None]     # 0 = optimum, -1 = one typical search
    rules = {"Even milestones": np.array([0, 25, 50, 75, 100])[lev], "Reference-heavy": np.array([0, 0, 50, 80, 100])[lev],
             "Target rate only": 100 * (lev == 4), "Improvement rate only": 100 * (lev >= 3)}
    levels_by_ref = {k: grade(refs[k]) for k in refs}
    rules |= {f"Reference = best of {k}": levels_by_ref[k][0] for k in (2, 10, 30)}
    table = lambda a: a.mean((0, 2))                # mean over tasks and runs, one number per solver
    truth = table(closeness)
    order = list(np.argsort(-truth))
    A = float(spearman(table(pts), truth))
    alt = {name: float(spearman(table(pts), table(r))) for name, r in rules.items()}
    B, half = min(alt.values()), order[:(ns + 1) // 2]

    # leaderboards from ONE randomly drawn run per task and solver
    draw = lambda tasks, size: pts[tasks, np.arange(ns), rng.integers(RUNS, size=size)].mean(-2)
    boards = draw(np.arange(nt)[:, None], (4000, nt, ns))
    C = float(pair_accuracy(boards, half).mean())
    D = controls[0] == controls[2] and controls[1] == controls[3] and too_good == 0      # and nothing beats the optimum

    # 95% intervals: draw the tasks again with replacement, 600 times
    boot = rng.integers(nt, size=(600, nt))
    again = lambda a: a.mean(2)[boot].mean(1)       # the per-solver table for each redrawn set of tasks
    ci = lambda v: [float(z) for z in np.quantile(v, [0.025, 0.975])]
    Aci = ci(spearman(again(pts), again(closeness)))
    Bci = ci(np.min([spearman(again(pts), again(r)) for r in rules.values()], 0))
    Cci = ci(pair_accuracy(draw(boot[:, None, :, None], (600, 60, nt, ns)), half).mean(1))
    Pci = np.quantile(again(pts), [0.025, 0.975], axis=0)
    noise = float(boards.std(0).mean())             # run-to-run spread of a one-run score
    beat = {k: levels_by_ref[k][1] >= 3 for k in refs}                               # runs that improve on the reference
    improved = {k: 100 * float(v.mean()) for k, v in beat.items()}
    improved_ci = {k: ci(100 * again(v).mean(1)) for k, v in beat.items()}
    any_solver = {k: int(v.any((1, 2)).sum()) for k, v in beat.items()}              # tasks improved by at least one run
    count = np.array([[sum(f[0] == ti and a < f[2] <= b for f in first) for a, b in ((0, 1), (1, 3), (3, 6))] for ti in range(nt)])
    shares = 100 * count.sum(0) / count.sum()                                        # hour 1, hours 2-3, hours 4-6
    shares_ci = np.quantile(100 * count[boot].sum(1) / count[boot].sum((1, 2))[:, None], [0.025, 0.975], axis=0)
    restart_share = 100 * float(np.mean([f[2] == 1 for f in first if f[1] == "restart"]))

    # ------------------------------------------------------------ side check on the paper's own Table 4
    full = [50.9, 46.8, 45.9, 42.0, 41.8, 41.4, 38.6, 37.0, 35.2, 31.8, 27.1, 26.6, 24.7, 22.8, 21.3, 20.7, 20.7, 19.1, 17.8, 6.1]
    # Appendix D.2 gives a one-run noise of 1.3 points for rank 5 and 1.0 for rank 15. We assume 1.3 for scores above 30 and
    # 1.0 below; ranks 5 and 15 are averages of three runs, so their noise is smaller by the square root of three.
    sd = [(1.3 if s > 30 else 1.0) / (np.sqrt(3) if i in (4, 14) else 1) for i, s in enumerate(full)]
    swap = [100 * float(norm.cdf(-(full[i] - full[i + 1]) / np.hypot(sd[i], sd[i + 1]))) for i in range(19)]

    if not D or A < 0.70:
        verdict = "contradicts"
    elif A >= 0.90 and Aci[0] < 0.70:
        verdict = "inconclusive"
    elif A >= 0.90 and B >= 0.90 and C >= 0.80:
        verdict = "supports"
    else:
        verdict = "partly"
    print("A", A, Aci, "\nB", B, Bci, alt, "\nC", C, Cci, "\nD", D, controls, too_good, "\nnoise", noise, "\nimproved", improved,
          improved_ci, "tasks", any_solver, "\nfirst improvement", shares, shares_ci, len(first), "restarts only", restart_share,
          "\nswap", np.round(swap, 1), "\nverdict", verdict)
    for s in order:
        print(f"  {SOLVERS[s]:26s} points {table(pts)[s]:5.1f}  closeness {truth[s]:7.3f}  improved {100 * (lev[:, s] >= 3).mean():5.1f}%")

    # ------------------------------------------------------------ write result.json
    word = lambda ok: "passes" if ok else "fails"
    n_controls, n_swap, worst = int(controls[2] + controls[3]), sum(v > 10 for v in swap), min(alt, key=alt.get)
    repeats = "Of nine repeats with other random seeds, six failed robustness, one failed validity instead, and two passed everything. " if seed == SEED else ""
    metric = lambda name, value, unit="", iv=(None, None): {
        "name": name, "value": round(float(value), 3), "unit": unit, "lo": iv[0] and round(float(iv[0]), 3), "hi": iv[1] and round(float(iv[1]), 3)}
    dot = lambda x, y, iv: {"x": x, "y": round(float(y), 2), "lo": round(float(iv[0]), 2), "hi": round(float(iv[1]), 2)}
    result = {
        "claim": "Checking raw results by program and scoring them against a fixed reference measures research progress even when the best "
                 "answer is unknown. The resulting ranking separates systems and hardly depends on the scoring details "
                 "(Table 5: rank correlation of at least 0.968 with every alternative).",
        "built": "A miniature benchmark with nine tasks from three families in the paper's list: charges on a sphere, Lennard-Jones atom "
                 "clusters and low-overlap +1/-1 sequences. Thirteen simple search programs stand in for AI agents: four strategies with "
                 "three budgets each, plus a single search, eight runs per task. They hand in raw coordinates or sequences. A separate "
                 "verifier recomputes the value, and the paper's rule turns it into points: 20 for matching a reference frozen beforehand, "
                 "up to 50 for beating it, 100 for the advance target. At this size the best known answers are available, so we can test "
                 "whether points follow the distance to the truth, whether the ranking survives other scoring rules and references, and "
                 "how reliable a leaderboard with one run per task is. A side calculation applies the paper's run-to-run noise to its "
                 "Table 4.",
        "differences": [
            "The solvers are 13 short search programs that share code, not AI agents. They read nothing and cannot change their approach.",
            "Nine small tasks with known best answers replace 50 mostly open ones. All are searches for a better configuration. Proofs and "
            "certified computation, where the paper finds agents strongest, are not covered.",
            "Our references are what a short earlier search would typically find (the best of three tries), not published records.",
            f"An 'hour' is a fixed amount of work ({SLOT} local searches), not time. Our share of early progress can be compared with the "
            "paper's in shape only.",
            "Intervals come from redrawing the nine tasks. With three families they are probably too narrow.",
            f"The best known values come from published tables. No run beat them, and our programs reached them on {reached} of {nt} tasks.",
            "The swap chances for the paper's table are a calculation, not new runs. They assume that the noise the paper measured for two "
            "entries holds for all 20.",
            "A tenth task was dropped after the first full run because its reference was already optimal. That first run passed all four "
            "checks, so the robustness result depends on the choice of tasks."],
        "verdict": verdict,
        "verdict_reason":
            f"We set four checks in advance. Validity {word(A >= 0.9)}: points and true closeness to the best answer have a rank correlation of "
            f"{A:.2f}. Robustness {word(B >= 0.9)}: the lowest agreement with seven other yardsticks is {B:.2f} ('{worst}'), and we asked for "
            f"0.90. One run per task {word(C >= 0.8)}: such a leaderboard orders two good solvers correctly {100 * C:.0f}% of the time. The "
            f"verifier {word(D)}: {controls[0] + controls[1]} of {n_controls} controls judged correctly. {repeats}Also, a tougher "
            f"reference cuts the share of runs that 'improve' on it from {improved[2]:.0f}% to {improved[30]:.0f}%.",
        "metrics": [
            metric("Rank correlation between points and true closeness to the best answer", A, "", Aci),
            metric("Lowest rank correlation with the official ranking over 7 other yardsticks (paper: 0.968)", B, "", Bci),
            metric("Pairs of good solvers put in the right order by a one-run leaderboard", 100 * C, "%", [100 * v for v in Cci]),
            metric(f"Verifier controls judged correctly, out of {n_controls}", controls[0] + controls[1]),
            metric("Runs that beat the reference when it is the best of 3 searches (as scored)", improved[3], "%", improved_ci[3]),
            metric("Runs that beat the reference when it is the best of 30 searches", improved[30], "%", improved_ci[30]),
            metric("Run-to-run spread of a one-run score, nine tasks", noise, "points"),
            metric("First improvements that came in the first of six 'hours' (paper: 78%)", shares[0], "%", shares_ci[:, 0]),
            metric("The same for blind restarts, which cannot learn anything", restart_share, "%"),
            metric("Neighbouring places in the paper's Table 4 with a swap chance above 10%, out of 19", n_swap)],
        "charts": [
            {"title": f"A tougher reference cuts 'improvements' from {improved[2]:.0f}% to {improved[30]:.0f}% of runs with the same solvers",
             "kind": "dot", "x_label": "How hard the frozen reference is to beat", "y_label": "Runs that improve on the reference", "unit": "%",
             "source": "Our rebuild", "series": [{"name": "Runs that improve", "points": [
                 dot(f"Best of {k} searches", improved[k], improved_ci[k]) for k in refs]}],
             "note": "Tasks improved by at least one run: " + ", ".join(f"{any_solver[k]} of {nt} (best of {k})" for k in refs) + "."},
            {"title": f"Sorted by true closeness to the best answer, points fall almost in step (rank correlation {A:.2f})", "kind": "dot",
             "x_label": "Solver and budget, truly best first", "y_label": "Mean points (20 = reference)", "source": "Our rebuild",
             "series": [{"name": "Points", "points": [dot(SOLVERS[s], table(pts)[s], Pci[:, s]) for s in order]}],
             "note": "Bars are 95% intervals from redrawing the nine tasks. 'h' is the budget in units of four local searches."},
            {"title": f"The ranking holds under most yardsticks; the weakest agreement is {B:.2f}", "kind": "bar",
             "x_label": "Yardstick used instead of the official one", "y_label": "Rank correlation with the official ranking",
             "source": "Our rebuild", "series": [{"name": "Rank correlation", "points": [{"x": k, "y": round(v, 3)} for k, v in alt.items()]}],
             "note": f"Our pass mark was 0.90 for every bar. The official reference is the best of 3 searches. 'Target rate only' counts full "
                     f"solves and is a coarse measure here, because no program fully solved {nt - reached} of the {nt} tasks."},
            {"title": f"In the paper's table, {n_swap} of 19 neighbouring places would swap on a rerun more than one time in ten",
             "kind": "bar", "x_label": "Neighbouring places in Table 4", "y_label": "Chance that a rerun swaps them", "unit": "%",
             "source": "Our calculation from Table 4 and Appendix D.2 of the paper",
             "series": [{"name": "Swap chance", "points": [{"x": f"{i + 1} v {i + 2}", "y": round(v, 1)} for i, v in enumerate(swap)]}],
             "note": "Assumes a one-run noise of 1.3 points for scores above 30 and 1.0 below, the two values the paper gives. "
                     "This is noise from rerunning the same tasks, not from the choice of tasks."}],
        "seed": seed, "runtime_s": round(time.time() - t0, 1)}
    out = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("runtime", result["runtime_s"], "s ->", out)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else SEED)
