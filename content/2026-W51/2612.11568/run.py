"""Does moving the line a reader cares about to the top help a reader who stops early?

A small test of arXiv 2612.11568. Real people (SciQ crowd workers) read a science passage and then asked a question
about one part of it. So, for each passage we know which sentence a person really picked up on.
    passage  = the assistant's reply          question = the user's follow-up
    focus    = the one sentence that holds the answer to that question
A simple reader sees only the first 40% of the words and must answer the question. We change nothing but the order.

PASS/FAIL RULE, written before any result was seen. Differences are paired, in points of reader success, with 95%
bootstrap intervals over passages.
  A. the reading limit hurts:            full text - original order            interval above 0
  B. the right sentence first helps:     true focus first - original order     interval above 0, and it wins back at
                                                                               least half of what the limit cost
  C. a real prediction helps:            trained predictor first - original    interval above 0
  D. careless reordering does not help:  random first, and last first          neither interval above 0
  supports     = A, B, C and D
  partly       = A and B, but C or D fails
  contradicts  = A or B fails and that interval stays below +3 points (no useful effect)
  inconclusive = anything else, or fewer than 500 usable passages
B is close to guaranteed by how the focus is defined. C and D are the parts that can really fail.

Changed after the first run, with the rule and all arms untouched: the encoder subset went from 400 to 200 passages to
fit the time limit, and one diagnostic was added (how good the trained predictor is when it actually moves something).
The encoder is written out below instead of imported, for speed; it matched the transformers library to about 1e-6.

Needs two things already in the local Hugging Face cache: the SciQ dataset and all-MiniLM-L6-v2. Downloads nothing.
"""
import os
import time

START = time.time()
os.environ.update(OMP_NUM_THREADS="2", TOKENIZERS_PARALLELISM="false")

import json
import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from threadpoolctl import threadpool_limits
from tokenizers import Tokenizer

torch.set_num_threads(2)
SEED, N_SEEDS, FOLDS, BUDGET, N_ENCODER, BOOT = 0, 5, 5, 0.40, 200, 2000


# ---------- data: passages where exactly one sentence holds the answer ----------
def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def content(text):
    return set(words(text)) - ENGLISH_STOP_WORDS


def load():
    root = Path.home() / ".cache/huggingface/hub/datasets--sciq/snapshots"
    files = sorted(root.glob("*/data/*.parquet"))
    if not files:
        raise SystemExit("SciQ is not in the local Hugging Face cache, and this script downloads nothing.")
    rows = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True).drop_duplicates("support")
    items = []
    for r in rows.itertuples():
        sents = [s for s in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"(])', (r.support or "").strip()) if s]
        if not 4 <= len(sents) <= 12 or len(r.support.split()) > 150:
            continue
        answer = f" {' '.join(words(r.correct_answer))} "
        holds = [i for i, s in enumerate(sents) if answer in f" {' '.join(words(s))} "]
        # keep clear cases only: one sentence has the answer and shares a content word with the question
        if len(holds) == 1 and content(r.question) & content(sents[holds[0]]):
            items.append(dict(sents=sents, focus=holds[0], question=r.question,
                              choices=[r.correct_answer, r.distractor1, r.distractor2, r.distractor3]))
    return items


# ---------- the reader: sees some words, picks the choice best backed by one visible sentence ----------
def move_first(n, k):
    return [k] + [i for i in range(n) if i != k]


def read(item, order, budget, idf):
    """Chance of a right answer (ties are shared). Reading stops at the word budget, even mid-sentence."""
    left = math.ceil(budget * sum(len(s.split()) for s in item["sents"]))
    done = item.setdefault("cache", {})  # the same piece of text always gets the same scores
    seen = []
    for i in order:
        part = item["sents"][i].split()[:left]
        if (i, len(part)) not in done:
            piece, q = set(words(" ".join(part))), content(item["question"])
            done[i, len(part)] = [sum(idf[w] for w in sorted((q | set(words(c))) & piece)) for c in item["choices"]]
        seen.append(done[i, len(part)])
        left -= len(part)
        if left <= 0:
            break
    score = [max(column) for column in zip(*seen)]  # each choice keeps its best visible sentence
    tied = [i for i, v in enumerate(score) if v > max(score) - 1e-9]
    return 1 / len(tied) if 0 in tied else 0.0


# ---------- the trained predictor: sees the passage only, never the question ----------
CUES = ("called", "known as", "is a ", "is the ", "are the ", "because", "example", "however")


def features(item, idf):
    sents, n = item["sents"], len(item["sents"])
    bags = [content(s) for s in sents]
    all_words = Counter(w for b in bags for w in b)
    rows = []
    for i, (s, b) in enumerate(zip(sents, bags)):
        w = [idf[x] for x in b] or [0]
        rows.append([i, i / (n - 1), n, i == n - 1, len(s.split()), len(s.split()) / sum(len(x.split()) for x in sents),
                     np.mean(w), np.max(w), np.mean([all_words[x] for x in b] or [0]),
                     len(b & bags[i - 1]) if i else 0, s.count(","), s.count("("), sum(ch.isdigit() for ch in s),
                     *[c in s.lower() for c in CUES]])
    return np.array(rows, float)


def trained_picks(items, feats, seed):
    """Each passage is predicted by a model that never saw it (5 folds)."""
    fold = np.random.default_rng(seed).permutation(len(items)) % FOLDS
    picks = np.zeros(len(items), int)
    for f in range(FOLDS):
        train = np.flatnonzero(fold != f)
        x = np.vstack([feats[i] for i in train])
        y = np.concatenate([np.arange(len(feats[i])) == items[i]["focus"] for i in train])
        model = HistGradientBoostingClassifier(max_iter=60, learning_rate=0.08, max_leaf_nodes=15,
                                               early_stopping=False, random_state=seed).fit(x, y)
        test = np.flatnonzero(fold == f)
        p = model.predict_proba(np.vstack([feats[i] for i in test]))[:, 1]
        ends = np.cumsum([len(feats[i]) for i in test])
        for i, a, b in zip(test, np.r_[0, ends[:-1]], ends):
            picks[i] = int(np.argmax(p[a:b]))
    return picks


# ---------- two untrained predictors from one pass of a real language encoder ----------
def encoder_forward(w, ids, mask):
    """MiniLM (a 6-layer BERT) written out: returns the word vectors and every layer's real attention weights."""
    def linear(x, name):
        return F.linear(x, w[name + ".weight"], w[name + ".bias"])

    def norm(x, name):
        return F.layer_norm(x, x.shape[-1:], w[name + ".weight"], w[name + ".bias"], eps=1e-12)
    rows, length = ids.shape
    e = "embeddings."
    x = w[e + "word_embeddings.weight"][ids] + w[e + "position_embeddings.weight"][:length] + w[e + "token_type_embeddings.weight"][0]
    x = norm(x, e + "LayerNorm")
    hide = (mask[:, None, None, :] == 0) * -1e9  # padding gets no attention
    layers = []
    for i in range(6):
        p = f"encoder.layer.{i}."
        q, k, v = (linear(x, p + "attention.self." + part).view(rows, length, 12, 32).transpose(1, 2)
                   for part in ("query", "key", "value"))
        att = torch.softmax(q @ k.transpose(-1, -2) / math.sqrt(32) + hide, dim=-1)  # rows look at columns
        layers.append(att)
        x = norm(x + linear((att @ v).transpose(1, 2).reshape(rows, length, 384), p + "attention.output.dense"),
                 p + "attention.output.LayerNorm")
        x = norm(x + linear(F.gelu(linear(x, p + "intermediate.dense")), p + "output.dense"), p + "output.LayerNorm")
    return x, torch.stack(layers, 1)


def encoder_picks(items):
    """attention: sentence whose words receive the most attention. gist: sentence closest to the whole passage."""
    root = Path.home() / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2"
    folder = root / "snapshots" / (root / "refs/main").read_text().strip()
    w = load_file(folder / "model.safetensors")
    tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tok.enable_truncation(400)
    tok.enable_padding()
    order = sorted(range(len(items)), key=lambda i: sum(map(len, items[i]["sents"])))
    att, gist = np.zeros(len(items), int), np.zeros(len(items), int)
    for start in range(0, len(order), 16):
        batch = order[start:start + 16]
        enc = tok.encode_batch([" ".join(items[i]["sents"]) for i in batch])
        mask = torch.tensor([e.attention_mask for e in enc])
        offsets = np.array([e.offsets for e in enc])
        with torch.inference_mode():
            hidden, attention = encoder_forward(w, torch.tensor([e.ids for e in enc]), mask)
        # attention received by each token: mean over layers and heads, summed over the tokens that look at it
        got = (attention * mask[:, None, None, :, None]).sum(3).mean((1, 2))
        for row, i in enumerate(batch):
            ends = np.cumsum([len(s) + 1 for s in items[i]["sents"]])
            a, b = offsets[row, :, 0], offsets[row, :, 1]
            sent_of = np.where(b > a, np.searchsorted(ends, a, side="right"), -1)  # -1 = padding and special tokens
            h = hidden[row]
            whole = h[torch.tensor(sent_of >= 0)].mean(0)
            s_att, s_gist = [], []
            for k in range(len(ends)):
                m = torch.tensor(sent_of == k)
                s_att.append(float(got[row][m].mean()))
                s_gist.append(float(torch.cosine_similarity(h[m].mean(0), whole, dim=0)))
            att[i], gist[i] = int(np.argmax(s_att)), int(np.argmax(s_gist))
    return att, gist


# ---------- statistics ----------
@lru_cache
def resamples(n):
    return np.random.default_rng(SEED).integers(0, n, (BOOT, n))


def interval(values):
    """Mean and 95% bootstrap interval over passages, in percent."""
    v = np.asarray(values, float) * 100
    means = v[resamples(len(v))].mean(1)
    return float(v.mean()), float(np.quantile(means, .025)), float(np.quantile(means, .975))


def main():
    items = load()
    n = len(items)
    df = Counter(w for it in items for w in set(words(" ".join(it["sents"]))))
    idf = Counter({w: math.log(1 + n / c) for w, c in df.items()})  # a Counter gives 0 for words never seen
    focus = np.array([it["focus"] for it in items])
    size = np.array([len(it["sents"]) for it in items])
    print(f"{n} passages, {time.time() - START:.0f}s")

    def success(picks, budget=BUDGET):
        return np.array([read(it, range(len(it["sents"])) if k is None else move_first(len(it["sents"]), k), budget, idf)
                         for it, k in zip(items, picks)])

    # arms that do not depend on a seed
    full, original = success([None] * n, 1.0), success([None] * n)
    last, right = success(size - 1), success(focus)

    # arms that do: average each passage over the seeds, keep the per-seed gain to show the spread
    feats = [features(it, idf) for it in items]
    with threadpool_limits(1), ThreadPoolExecutor(2) as pool:  # two fits side by side, one thread each
        all_picks = list(pool.map(lambda s: trained_picks(items, feats, s), range(N_SEEDS)))
    rand_s, wrong_s, train_s, train_hit, train_moved, seed_gain = [], [], [], [], [], []
    for s in range(N_SEEDS):
        rng = np.random.default_rng(100 + s)
        rand_s.append(success(rng.integers(0, size)))
        wrong_s.append(success((focus + rng.integers(1, size)) % size))  # any sentence but the right one
        picks = all_picks[s]
        train_s.append(success(picks))
        train_hit.append(picks == focus)
        train_moved.append(picks != 0)  # picking the opening sentence changes nothing
        seed_gain.append(100 * (train_s[-1] - original).mean())
    rand, wrong, trained, hit = (np.mean(x, 0) for x in (rand_s, wrong_s, train_s, train_hit))
    print(f"trained predictor done, {time.time() - START:.0f}s")

    # encoder predictors on a random subset, because a real forward pass is slow on two threads
    sub = np.sort(np.random.default_rng(SEED).permutation(n)[:N_ENCODER])
    sub_items = [items[i] for i in sub]
    att, gist = encoder_picks(sub_items)
    att_ok = np.array([read(it, move_first(len(it["sents"]), k), BUDGET, idf) for it, k in zip(sub_items, att)])
    print(f"encoder done, {time.time() - START:.0f}s")

    # diagnostic added after the first run: is the predictor right when it really moves a sentence?
    moved = np.mean(train_moved, 0)
    moved_right = np.mean(np.array(train_moved) & np.array(train_hit), 0)
    boot = resamples(n)
    ratio = 100 * moved_right[boot].sum(1) / moved[boot].sum(1)
    when_moved = (100 * moved_right.sum() / moved.sum(), float(np.quantile(ratio, .025)), float(np.quantile(ratio, .975)))
    late_hit = 100 * hit[focus != 0].mean()

    # the rule from the top of the file
    limit, best, real = interval(full - original), interval(right - original), interval(trained - original)
    d_rand, d_last = interval(rand - original), interval(last - original)
    back = best[0] / limit[0] if limit[0] > 0 else 0.0
    a, b, c = limit[1] > 0, best[1] > 0 and back >= .5, real[1] > 0
    d = d_rand[1] <= 0 and d_last[1] <= 0
    if n < 500:
        verdict = "inconclusive"
    elif a and b:
        verdict = "supports" if c and d else "partly"
    else:
        verdict = "contradicts" if (not a and limit[2] < 3) or (not b and best[2] < 3) else "inconclusive"

    # how often must the pick be right before moving it pays? success is a straight mix of "right" and "wrong" picks
    def break_even(ix):
        return 100 * (original[ix].mean() - wrong[ix].mean()) / (right[ix].mean() - wrong[ix].mean())
    r = np.random.default_rng(SEED)
    be_boot = [break_even(r.integers(0, n, n)) for _ in range(BOOT)]
    be = (float(break_even(np.arange(n))), float(np.quantile(be_boot, .025)), float(np.quantile(be_boot, .975)))

    def yes(ok):
        return "holds" if ok else "fails"
    reason = (
        f"Rule fixed in advance. A {yes(a)}: reading only 40% costs {limit[0]:.1f} points. "
        f"B {yes(b)}: putting the right sentence first changes success by {best[0]:+.1f} points ({100 * back:.0f}% of the loss). "
        f"C {yes(c)}: a trained predictor, right {100 * hit.mean():.0f}% of the time, changes it by {real[0]:+.1f} "
        f"[{real[1]:.1f}, {real[2]:.1f}]. D {yes(d)}: random first {d_rand[0]:+.1f}, last first {d_last[0]:+.1f}. "
        f"Why C {yes(c)}: the predictor mostly names the opening sentence, which is already on top. It moves a sentence in "
        f"{100 * moved.mean():.0f}% of passages and is right {when_moved[0]:.0f}% of those times.")

    def metric(name, t, unit="points"):
        return dict(name=name, value=round(t[0], 2), unit=unit, lo=round(t[1], 2), hi=round(t[2], 2))

    def point(x, t):
        return dict(x=x, y=round(t[0], 1), lo=round(t[1], 1), hi=round(t[2], 1))
    first_hit, last_hit = interval(focus == 0), interval(focus == size - 1)
    att_hit, gist_hit = interval(att == focus[sub]), interval(gist == focus[sub])
    chance, hit_i = interval(1 / size), interval(hit)
    source = "Our rebuild"
    result = dict(
        claim="When a user reads only part of each reply, moving the part they care about to the top, with no change of "
              "wording, wins back most of the lost success. This works only if the prediction of that part is precise.",
        built=f"{n} SciQ science passages, each with a question a crowd worker wrote after reading it. The sentence holding the "
              "answer stands for the user's focus. A word-matching reader sees the first 40% of the words and picks one of four "
              "answers. We compare the original order with one sentence moved to the top: random, last, a trained predictor's "
              f"pick, or the true focus. The predictor sees layout and wording cues only, never the question, and is tested on "
              f"passages it was not trained on ({N_SEEDS} seeds, {FOLDS} folds). On {N_ENCODER} passages we also take picks from the "
              "real attention weights of a small language encoder (MiniLM).",
        differences=[
            "One passage and one question, not a multi-turn chat. The reader cannot ask again, so we measure no saved turns.",
            "The people are crowd workers writing exam questions about textbook passages, not users replying to an assistant.",
            "The reader matches words. It is not a language model, and it does no task beyond answering one question.",
            "The predictor is a small tree model on surface cues, not one of the eight large models in the paper.",
            "The focus is the only sentence with the answer, so 'true focus first' is close to a guaranteed win. Tests C and D are the informative ones.",
            "MiniLM is a sentence encoder and is not chat-tuned. Its attention weights are the model's own, not human attention.",
        ],
        verdict=verdict, verdict_reason=reason,
        metrics=[
            metric("Success lost by reading only the first 40%", limit),
            metric("Gain from true focus first, against original order", best),
            metric("Gain from trained predictor's pick first", real),
            metric("Gain from a random sentence first", d_rand),
            metric("Gain from the last sentence first", d_last),
            metric("Break-even: how often a random pick must be right before moving it pays", be, "%"),
            metric("Trained predictor: picks the true focus", hit_i, "%"),
            metric("Trained predictor when it moves a sentence: is right (added after first run)", when_moved, "%"),
            metric("Always the first sentence: picks the true focus", first_hit, "%"),
            metric(f"MiniLM attention: picks the true focus ({N_ENCODER} passages)", att_hit, "%"),
            metric(f"Gain from MiniLM attention's pick first ({N_ENCODER} passages)", interval(att_ok - original[sub])),
            dict(name="Trained predictor's gain, mean of seeds (interval = lowest and highest seed)",
                 value=round(float(np.mean(seed_gain)), 2), unit="points", lo=round(min(seed_gain), 2), hi=round(max(seed_gain), 2)),
        ],
        charts=[
            dict(title="Only the true focus beats leaving the text alone; a trained guess gains almost nothing", kind="dot", x_label="What the reader sees", y_label="Questions answered correctly", unit="%",
                 series=[dict(name="Reader success", points=[
                     point("Full text", interval(full)), point("40%, original order", interval(original)),
                     point("40%, last first", interval(last)), point("40%, random first", interval(rand)),
                     point("40%, predicted first", interval(trained)), point("40%, true focus first", interval(right))])],
                 source=source, note="Bars are 95% intervals over passages. Guessing with no evidence scores 25%."),
            dict(title=f"If hits and misses were random, a pick would have to be right about {be[0]:.0f}% of the time to pay", kind="line", x_label="How often the moved sentence is the right one (%)",
                 y_label="Questions answered correctly", unit="%",
                 series=[dict(name="One sentence moved to the top", points=[
                             point(float(p), interval(p / 100 * right + (1 - p / 100) * wrong)) for p in (0, 25, 50, 75, 100)]),
                         dict(name="Original order", points=[point(float(p), interval(original)) for p in (0, 100)])],
                 source=source, note="The ends (always wrong, always right) are measured. Points between are the exact mix of the two."),
            dict(title=f"Without seeing the question, the best guess finds the focus only {100 * hit.mean():.0f}% of the time", kind="dot", x_label="Way of guessing", y_label="Guess is the true focus", unit="%",
                 series=[dict(name="Top guess is right", points=[
                     point("Random", chance), point("Always last", last_hit), point("Always first", first_hit),
                     point("MiniLM attention", att_hit), point("MiniLM gist", gist_hit), point("Trained predictor", hit_i)])],
                 source=source, note=f"MiniLM rows use {N_ENCODER} passages, the rest all {n}. No method sees the question. "
                      f"When the focus is not the opening sentence, the trained predictor finds it {late_hit:.0f}% of the time."),
        ],
        seed=SEED, runtime_s=round(time.time() - START, 1))
    out = Path(os.environ.get("RADAR_OUT") or Path(__file__).with_name("result.json"))
    if out.is_dir():
        out = out / "result.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(verdict, "|", reason, f"| {result['runtime_s']}s")


if __name__ == "__main__":
    main()
