"""Does being good at subtraction make a network good at naming a pupil's subtraction mistake?

RULE, WRITTEN BEFORE THE FIRST FULL RUN
We train many small networks. They differ in size (3 widths) and in how long they practised solving
(4 amounts). Every one then gets the same short training in naming mistakes. We compare pairs of networks
whose solving accuracy differs by at least 5 points and ask: is the better solver also the better diagnoser?
"Agreement" is the share of pairs where the answer is yes (0.5 = coin flip, 1 = solving is a perfect guide).
We compute it once per seed for pairs that differ only in SIZE and pairs that differ only in PRACTICE.
A solving score is called a reliable guide if the 95% interval over seeds lies at or above 0.90,
and an unreliable one if the whole interval lies below 0.90.
  supports      unreliable for both size and practice (solving well does not carry over)
  partly        unreliable for exactly one of them
  contradicts   reliable for both
  inconclusive  anything else
The main test uses 120 diagnosis steps; the same count after 240 steps is reported as a check, not used in the rule.
Part B (a recount of the paper's own published table) is reported next to this and does not change the verdict.

What we had seen before that run: solving accuracy, and naming accuracy for one middle setting, both on another seed.
We used them only to choose how long to train. Edits after it changed speed and wording, and added the --check option
and the count of ambiguous answers.
"""
import json
import os
import sys
import time
from math import comb
from pathlib import Path

import numpy as np
import torch
from scipy import stats

T0 = time.time()
SEED = 2026
torch.set_num_threads(2)

WIDTHS = [16, 32, 64]                # network size (units per layer)
SIZE_NAMES = ["Small (16 units per layer)", "Medium (32 units)", "Large (64 units)"]
PRACTICE = [0, 200, 500, 1200]       # solving steps done before the diagnosis training starts
SEEDS = 6                            # independent repeats: own data, own starting weights
SOLVE_BATCH, DIAG_CASES, DIAG_BATCH = 128, 3000, 128
DIAG_STEPS = [120, 240]              # main test, longer check
MIN_GAP = 0.05                       # pairs must differ by 5 points in solving
RELIABLE = 0.90

BUGS = ["smaller from larger", "never pays back", "writes 0 if short", "0 - n = n", "skips over zero", "stops at zero"]


# ---------- the pupils: column subtraction with a named, consistent mistake ----------
# All six are documented pupil errors (the "BUGGY" studies of Brown and Burton, 1978, and later work).
def subtract(A, B, bug=None):
    """Right-to-left column subtraction on digit arrays of shape (n, 3). Returns digits; invalid ones are < 0."""
    top, out = A.copy(), np.zeros_like(A)
    for c in (2, 1, 0):
        t, b = top[:, c], B[:, c]
        short = t < b                                     # the top digit is too small: borrowing needed
        if bug == "smaller from larger":                  # takes the smaller digit from the larger, never borrows
            out[:, c] = abs(t - b)
            continue
        if bug == "writes 0 if short":
            out[:, c] = np.maximum(t - b, 0)
            continue
        zero = A[:, c] == 0
        if bug == "0 - n = n":                            # a zero on top: just copies the bottom digit
            short = short & ~zero
        out[:, c] = np.where((bug == "0 - n = n") & zero, b, (t - b) % 10)
        if c == 0:
            out[:, 0] = t - b                             # nothing left to borrow from: may go negative = invalid
        elif bug == "never pays back":
            pass                                          # adds ten but leaves the next column unchanged
        elif bug == "skips over zero" and c == 2:         # next digit is 0, so it borrows from the one after
            left_zero = A[:, 1] == 0
            top[:, 0] -= short & left_zero
            top[:, 1] -= short & ~left_zero
        elif bug == "stops at zero" and c == 2:           # turns the 0 into 9 and forgets to carry on borrowing
            left_zero = A[:, 1] == 0
            top[:, 1] = np.where(short & left_zero, 9, top[:, 1] - (short & ~left_zero))
        else:
            top[:, c - 1] -= short
    return out


def digits(n):
    return np.stack([n // 100, n // 10 % 10, n % 10], 1)


a, b = np.meshgrid(np.arange(100, 1000), np.arange(1, 1000), indexing="ij")
keep = b < a
A, B = digits(a[keep]), digits(b[keep])
RIGHT = subtract(A, B)
assert (RIGHT == digits(a[keep] - b[keep])).all()
WRONG = np.stack([subtract(A, B, bug) for bug in BUGS], 1)           # (problems, bugs, 3)
# Diagnosis uses only problems where all six mistakes give valid, different, wrong answers.
# So the problem alone gives nothing away (guessing = 1 in 6) and problem + answer always settles it.
codes = np.concatenate([RIGHT[:, None], WRONG], 1) @ np.array([100, 10, 1])
s = np.sort(codes, 1)
CLEAR = (WRONG >= 0).all((1, 2)) & (s[:, 1:] != s[:, :-1]).all(1)


def ambiguous_share():
    """Over all problems: how often a pupil's wrong answer fits two or more of the six mistakes."""
    right, w = codes[:, 0], codes[:, 1:]
    real = (WRONG >= 0).all(2) & (w != right[:, None])
    fits = sum((w == w[:, [k]]).astype(int) for k in range(len(BUGS)))
    return (fits[real] >= 2).mean()


# ---------- the networks: SEEDS copies trained side by side ----------
OFFSET = np.arange(9) * 11 + np.arange(SEEDS)[:, None, None] * 99


def encode(A, B, answer=None):
    """Nine digit slots with 11 symbols each (0-9 and 'blank'), as row numbers into the first weight matrix."""
    ans = np.full_like(A, 10) if answer is None else answer
    return torch.from_numpy(np.concatenate([A, B, ans], -1) + OFFSET)


def layer(n_in, n_out, g):
    w = torch.randn(SEEDS, n_in, n_out, generator=g) * (2 / n_in) ** 0.5
    return [w.requires_grad_(), torch.zeros(SEEDS, 1, n_out, requires_grad=True)]


def body(p, x):
    """Two hidden layers. The first adds up one weight row per digit (same as a one-hot input, but faster)."""
    first = torch.nn.functional.embedding_bag(x.flatten(0, 1), p[0].flatten(0, 1), mode="sum")
    h = torch.relu(first.unflatten(0, x.shape[:2]) + p[1])
    return torch.relu(torch.baddbmm(p[3], h, p[2]))


def forward(p, head, x):
    return torch.baddbmm(head[1], body(p, x), head[0])


class Adam:
    """The usual Adam optimiser. It calls torch's one-line update directly, because importing torch.optim's
    wrapper takes several seconds of our one-minute budget."""

    def __init__(self, params, lr):
        self.params, self.lr = params, lr
        self.mean, self.square = [torch.zeros_like(p) for p in params], [torch.zeros_like(p) for p in params]
        self.steps = [torch.zeros(()) for _ in params]

    def step(self, loss):
        grads = torch.autograd.grad(loss, self.params)
        with torch.no_grad():
            for t in self.steps:
                t += 1
            torch._fused_adam_(self.params, grads, self.mean, self.square, [], self.steps, lr=self.lr, beta1=0.9,
                               beta2=0.999, weight_decay=0.0, eps=1e-8, amsgrad=False, maximize=False)


def pick(rng_list, pools, n):
    return np.stack([p[r.integers(0, len(p), n)] for r, p in zip(rng_list, pools)])


def solve_accuracy(p, head, test):
    with torch.no_grad():
        out = forward(p, head, encode(A[test], B[test])).unflatten(-1, (3, 10)).argmax(-1).numpy()
    return (out == RIGHT[test]).all(-1).mean(-1)


def train_diagnosis(p, train_idx, train_bug, test_idx, test_bug, rngs, g):
    """The same short training for every network: name the mistake from the problem and the pupil's answer."""
    p = [t.detach().clone().requires_grad_() for t in p]
    head = layer(p[2].shape[-1], len(BUGS), g)
    opt = Adam(p + head, lr=5e-3)
    X, Y = encode(A[train_idx], B[train_idx], WRONG[train_idx, train_bug]), torch.from_numpy(train_bug)
    row = torch.arange(SEEDS)[:, None]
    test_x, scores = encode(A[test_idx], B[test_idx], WRONG[test_idx, test_bug]), []
    batches = torch.from_numpy(np.stack([r.integers(0, DIAG_CASES, (max(DIAG_STEPS), DIAG_BATCH)) for r in rngs], 1))
    for step, i in enumerate(batches, 1):
        loss = torch.nn.functional.cross_entropy(forward(p, head, X[row, i]).flatten(0, 1), Y[row, i].flatten()) * SEEDS
        opt.step(loss)
        if step in DIAG_STEPS:
            with torch.no_grad():
                scores.append((forward(p, head, test_x).argmax(-1).numpy() == test_bug).mean(-1))
    return scores                                         # one row of seeds per entry of DIAG_STEPS


def part_a(seed, fill_slots=False):
    rngs = [np.random.default_rng([seed, k]) for k in range(SEEDS)]
    g, noise = torch.Generator().manual_seed(seed), np.random.default_rng([seed, 999])
    # Each seed holds out its own 20% of problems; no test problem is seen in either kind of training.
    held = [r.random(len(A)) < 0.2 for r in rngs]
    solve_pool, solve_test = [np.flatnonzero(~h) for h in held], pick(rngs, [np.flatnonzero(h) for h in held], 1500)
    d_train = pick(rngs, [np.flatnonzero(~h & CLEAR) for h in held], DIAG_CASES)
    d_test = pick(rngs, [np.flatnonzero(h & CLEAR) for h in held], 1500)
    b_train = np.stack([r.integers(0, len(BUGS), DIAG_CASES) for r in rngs])
    b_test = np.stack([r.integers(0, len(BUGS), 1500) for r in rngs])
    solve = np.zeros((len(WIDTHS), len(PRACTICE), SEEDS))
    diag = np.zeros((len(DIAG_STEPS), *solve.shape))
    for wi, width in enumerate(WIDTHS):
        p, head = layer(99, width, g) + layer(width, width, g), layer(width, 30, g)
        opt = Adam(p + head, lr=5e-3)
        for step in range(max(PRACTICE) + 1):
            if step in PRACTICE:
                pi = PRACTICE.index(step)
                solve[wi, pi] = solve_accuracy(p, head, solve_test)
                diag[:, wi, pi] = train_diagnosis(p, d_train, b_train, d_test, b_test, rngs, g)
            if step == max(PRACTICE):
                break
            i = pick(rngs, solve_pool, SOLVE_BATCH)
            filler = noise.integers(0, 10, A[i].shape) if fill_slots else None
            out = forward(p, head, encode(A[i], B[i], filler)).unflatten(-1, (3, 10))
            loss = torch.nn.functional.cross_entropy(out.flatten(0, 2), torch.from_numpy(RIGHT[i]).flatten()) * SEEDS
            opt.step(loss)
        print(f"width {width}: solving {solve[wi].mean(-1).round(3)} naming {diag[0, wi].mean(-1).round(3)} "
              f"({time.time() - T0:.0f}s)", flush=True)
    return solve, diag


def r(v, n=1):
    return round(float(v), n)


def interval(x, clip=True):
    """Mean and 95% t interval over seeds."""
    x = np.asarray(x, float)
    half = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / len(x) ** 0.5
    lo, hi = x.mean() - half, x.mean() + half
    return (x.mean(), max(lo, 0.0), min(hi, 1.0)) if clip else (x.mean(), lo, hi)


def agreement(solve, diag, differ_in):
    """Per seed: how often the better solver of a pair is also the better diagnoser (ties count half)."""
    if differ_in == "practice":
        solve, diag = solve.swapaxes(0, 1), diag.swapaxes(0, 1)
    hits, n_pairs = [], 0
    for k in range(SEEDS):
        h = []
        for i in range(solve.shape[0]):                   # the two networks sit in rows i and j of the same column
            for j in range(i):
                ds, dd = solve[i, :, k] - solve[j, :, k], diag[i, :, k] - diag[j, :, k]
                ok = np.abs(ds) >= MIN_GAP
                h += list(0.5 + 0.5 * np.sign(ds[ok]) * np.sign(dd[ok]))
        hits.append(np.mean(h))
        n_pairs += len(h)
    return np.array(hits), n_pairs


# ---------- Part B: is "Llama explains best" stable if the 29 questions had been different ones? ----------
# Questions where at least 16 of 30 teachers did not accept the explanation, copied from the paper's Table 7.
FAILED = {
    "Llama": {2, 5, 8, 14, 17, 18, 23, 25},
    "Qwen": {4, 12, 13, 15, 16, 17, 18, 24, 26, 27, 28, 29},
    "Phi": {2, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 24, 26, 27, 28, 29},
}
IN_TEXT = {"Llama": 8, "Qwen": 13, "Phi": 24}             # the Discussion counts one more for Qwen and for Phi


def sign_test(x, y):
    """Exact two-sided test on the questions where exactly one of two models was accepted."""
    n, k = int((x != y).sum()), int((x & ~y).sum())
    return min(1.0, 2 * sum(comb(n, m) for m in range(max(k, n - k), n + 1)) / 2 ** n)


def part_b():
    rng = np.random.default_rng(SEED)
    draws = rng.integers(0, 29, (4000, 29))
    ok = {m: np.array([q not in f for q in range(1, 30)]) for m, f in FAILED.items()}
    # Table 7 does not say which question is the missing one, so try every possibility and report the range.
    first, p_qwen, p_phi = [], [], []
    for q in [None, *np.flatnonzero(ok["Qwen"])]:
        for f in [None, *np.flatnonzero(ok["Phi"])]:
            L, Q, P = ok["Llama"], ok["Qwen"].copy(), ok["Phi"].copy()
            if q is not None:
                Q[q] = False
            if f is not None:
                P[f] = False
            best_other = np.maximum(Q[draws].sum(1), P[draws].sum(1))
            first.append((L[draws].sum(1) > best_other).mean())
            p_qwen.append(sign_test(L, Q))
            p_phi.append(sign_test(L, P))
    return first, p_qwen, p_phi


def main():
    solve, diag = part_a(SEED)
    res = {(d, k): agreement(solve, diag[k], d) for d in ("size", "practice") for k in range(2)}
    ag = {key: interval(v[0]) for key, v in res.items()}
    guide = {d: "reliable" if ag[d, 0][1] >= RELIABLE else "unreliable" if ag[d, 0][2] < RELIABLE else "unclear"
             for d in ("size", "practice")}
    states = list(guide.values())
    verdict = ("supports" if states.count("unreliable") == 2 else "contradicts" if states.count("reliable") == 2
               else "partly" if states.count("unreliable") == 1 else "inconclusive")
    # What practice at solving does to naming mistakes, same size, most practice minus none.
    gain = interval((diag[0][:, -1] - diag[0][:, 0]).mean(0), clip=False)
    first, p_qwen, p_phi = part_b()

    def curve(y):
        out = []
        for wi, name in enumerate(SIZE_NAMES):
            rows = [interval(y[wi, pi]) for pi in range(len(PRACTICE))]
            out.append(dict(name=name, points=[
                dict(x=x, y=r(100 * m), lo=r(100 * lo), hi=r(100 * hi))
                for x, (m, lo, hi) in zip(PRACTICE, rows)]))
        return out

    def dot(label, t, scale=100):
        return dict(x=label, y=r(scale * t[0]), lo=r(scale * t[1]), hi=r(scale * t[2]))

    def pct(name, t, unit="%"):
        return dict(name=name, value=r(100 * t[0]), unit=unit, lo=r(100 * t[1]), hi=r(100 * t[2]))

    passes = []
    for m, f in IN_TEXT.items():
        ci = stats.binomtest(29 - f, 29).proportion_ci(method="wilson")
        passes.append(dot(m, ((29 - f) / 29, ci.low, ci.high), 29))
    out = dict(
        claim="Being good at solving maths problems does not mean being good at explaining the misconception behind a "
              "wrong answer, so a solving benchmark is a poor way to choose a model for diagnosis.",
        built=TEXT_BUILT,
        differences=TEXT_DIFFERENCES,
        verdict=verdict,
        verdict_reason=reason(ag, guide, gain, first, p_qwen, p_phi),
        metrics=[
            pct("Better solver is better diagnoser, pairs differing in size", ag["size", 0]),
            pct("Better solver is better diagnoser, pairs differing in practice", ag["practice", 0]),
            pct("Same, size, after twice the diagnosis training", ag["size", 1]),
            pct("Same, practice, after twice the diagnosis training", ag["practice", 1]),
            pct("Change in naming accuracy from solving practice (most minus none)", gain, "points"),
            dict(name="Wrong answers that fit two or more of the six mistakes (left out of our test)", value=r(100 * ambiguous_share()), unit="%"),
            dict(name="Recount: lowest share of redrawn 29-question sets with Llama first", value=r(100 * min(first)), unit="%"),
            dict(name="Recount: highest share of redrawn 29-question sets with Llama first", value=r(100 * max(first)), unit="%"),
            dict(name="Recount: smallest p-value, Llama against Qwen over questions", value=r(min(p_qwen), 3)),
            dict(name="Recount: largest p-value, Llama against Phi over questions", value=r(max(p_phi), 4)),
        ],
        charts=[
            dict(title=TITLES[2], kind="dot", x_label="What the two networks differ in", y_label="Better solver also diagnoses better",
                 unit="%", source="Our rebuild", series=[
                     dict(name=("Normal diagnosis training", "Twice as long")[k], points=[dot("Different size", ag["size", k]), dot("Different practice", ag["practice", k])])
                     for k in range(len(DIAG_STEPS))],
                 note="Pairs of networks that differ in size only, or in solving practice only. 50% is a coin flip. We set 90% as the bar for a reliable guide before running. 95% intervals over 6 seeds; "
                      "after normal training every size pair agreed in every seed, so that interval has no width."),
            dict(title=TITLES[0], kind="line", x_label="Solving practice (training steps)", y_label="Solved correctly", unit="%",
                 series=curve(solve), source="Our rebuild", note="Held-out problems. Bars are 95% intervals over 6 seeds."),
            dict(title=TITLES[1], kind="line", x_label="Solving practice before the diagnosis training (steps)",
                 y_label="Mistakes named correctly", unit="%", series=curve(diag[0]), source="Our rebuild",
                 note="All networks got the same 120 steps of diagnosis training. Guessing gives 16.7%. 95% intervals over 6 seeds."),
            dict(title=TITLES[3], kind="dot", x_label="Model in the paper", y_label="Questions accepted, out of 29",
                 source="Our recount of the paper's Table 7 and Discussion", series=[dict(name="Accepted by at least half the teachers", points=passes)],
                 note="Intervals (Wilson, 95%) treat the 29 questions as a sample from a larger pool of questions."),
        ],
        seed=SEED, runtime_s=round(time.time() - T0, 1))
    path = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(verdict, guide, f"{out['runtime_s']}s")
    for m in out["metrics"]:
        print(m)
    print("pairs compared:", {k: v[1] for k, v in res.items()})


TEXT_BUILT = (
    "We trained small neural networks on three-digit subtraction, in three sizes, and saved each one after four amounts of "
    "solving practice (including none). With six repeats that gives 72 networks. Every one then got the same short training on "
    "a second task: read a problem and a pupil's wrong answer, and say which of six documented subtraction mistakes produced "
    "it. Both skills were scored on problems never seen in training. We then compared pairs of networks and counted how often "
    "the better solver was also the better diagnoser. Separately, we recounted the paper's Table 7 to ask whether its ranking "
    "of the three models would survive a different set of 29 questions. That part re-uses published counts; it is not a new test."
)
TEXT_DIFFERENCES = [
    "Tiny networks trained from scratch on subtraction, not 3 to 7 billion parameter language models fine-tuned on word problems.",
    "A diagnosis here is a choice from six named mistakes with one right answer. The paper has free-text explanations judged by teachers.",
    "The pupils are simulated and follow one mistake perfectly. We used only problems where the six mistakes give six different "
    "answers; all of these have a zero in the middle of the top number.",
    "Our networks practised solving first and then learned diagnosis. The paper fine-tuned a separate copy of each model for each task.",
    "A solver never sees a pupil's answer, so those inputs stay blank during practice. In a check added afterwards we filled them "
    "with random digits (`python run.py --check`), and naming fell by the same 16 points.",
    "We did not test why practice hurts. Long training on any other task might do the same.",
    "The recount knows only whether at least half the teachers accepted each explanation. The raw ratings are available only on "
    "request. The paper's text counts one more failure for Qwen and for Phi than its Table 7 lists, so we tried every place for it.",
]
TITLES = [
    "Bigger networks and longer practice both raise solving accuracy",
    "Bigger networks name mistakes better, but more solving practice makes them worse",
    "Solving is a good guide between sizes and a misleading one between amounts of practice",
    "With 29 questions, Llama's lead over Phi is clear but its lead over Qwen is not",
]


def reason(ag, guide, gain, first, p_qwen, p_phi):
    s, p, longer = ag["size", 0], ag["practice", 0], ag["size", 1]
    return (
        f"Our bar for a reliable guide was 90%. Between sizes, the better solver was the better diagnoser in {100 * s[0]:.0f}% of "
        f"pairs ({guide['size']}; {100 * longer[0]:.0f}% after longer training, interval {100 * longer[1]:.0f} to "
        f"{100 * longer[2]:.0f}%). Between amounts of practice it was {100 * p[0]:.0f}% ({guide['practice']}): the most practised "
        f"networks named mistakes {abs(100 * gain[0]):.0f} points {'worse' if gain[0] < 0 else 'better'} than unpractised ones. So the "
        f"skills can come apart, depending on why one model solves better. In the paper's own counts, Llama's lead over Phi "
        f"holds across questions (p at most {max(p_phi):.3f}); its lead over Qwen cannot be confirmed (p at least {min(p_qwen):.2f})."
    )


if __name__ == "__main__":
    if "--check" in sys.argv:
        _, d = part_a(SEED, fill_slots=True)              # solving is still scored with blank slots, so it reads low here
        print("random digits in the answer slots; change in naming accuracy (mean, 95% interval):",
              interval((d[0][:, -1] - d[0][:, 0]).mean(0), clip=False))
    else:
        main()
