"""Promote the v2 research notebook's tuned RNN to backend/artifacts/rnn_v2/ (what the web service loads).

Input: the notebook's Kaggle output folder, which contains
  rnn_v2/{model.pt, vocab.json, config.json}   the seed-0 tuned RNN
  results_raw.json                             every model's validation/test logits + the splits
  summary_metrics.csv                          mean/std test metrics over 3 seeds
and the dataset file the notebook was trained on.

What it adds to config.json (under "serving"), all computed from the notebook's own outputs:
  temperature        temperature scaling fitted on the seed-0 validation logits (calibrated probabilities)
  style_cues         the notebook's TheOnion "source cue" words (weighted log-odds on the seed-0 training split)
  test_accuracy(_std) mean/std test accuracy over the 3 seeds

It then checks that the serving code reproduces the notebook: it re-scores the seed-0 test split with
backend/app/ml (tokeniser + encoder + model) and compares the logits to results_raw.json.

Usage (from the project root, in an environment with torch + numpy):
    python ml/export_v2_for_serving.py --src ml/notebooks_output/sarcasense-v2-research/outputs \
                                       --data path/to/Sarcasm_Headlines_Dataset_v2.json
"""
import argparse
import csv
import json
import math
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.ml.predictor import V2Model  # noqa: E402
from app.ml.preprocess_v2 import minimal_tokens  # noqa: E402

MODEL_NAME = "SarcaSense-RNN v2 (tuned)"


def load_dataset(path: Path) -> tuple[list[str], np.ndarray]:
    """The notebook's Section 2 cleaning: drop label conflicts and duplicates (case/space-insensitive), keep 3+ words."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    texts = [str(r["headline"]).strip() for r in rows]
    labels = [int(r["is_sarcastic"]) for r in rows]
    keys = [re.sub(r"\s+", " ", t.lower()) for t in texts]
    seen_labels: dict[str, set] = {}
    for k, y in zip(keys, labels):
        seen_labels.setdefault(k, set()).add(y)
    out_t, out_y, seen = [], [], set()
    for t, y, k in zip(texts, labels, keys):
        if len(seen_labels[k]) > 1 or k in seen:
            continue
        seen.add(k)
        if len(t.split()) >= 3:
            out_t.append(t)
            out_y.append(y)
    return out_t, np.array(out_y)


def log_odds_z(docs_a, docs_b, min_count=20):
    """Weighted log-odds with an informative Dirichlet prior (Monroe et al., 2008), as in the notebook."""
    ca, cb = Counter(w for d in docs_a for w in d), Counter(w for d in docs_b for w in d)
    prior = ca + cb
    na, nb, a0 = sum(ca.values()), sum(cb.values()), sum(prior.values())
    rows = []
    for w, aw in prior.items():
        if aw < min_count:
            continue
        ya, yb = ca[w], cb[w]
        delta = math.log((ya + aw) / (na + a0 - ya - aw)) - math.log((yb + aw) / (nb + a0 - yb - aw))
        rows.append((w, delta / math.sqrt(1 / (ya + aw) + 1 / (yb + aw))))
    return sorted(rows, key=lambda r: r[1], reverse=True)


def fit_temperature(z: np.ndarray, y: np.ndarray) -> float:
    """Minimise validation log-loss of sigmoid(z / T) over T in [0.05, 20] (golden-section on log T)."""
    def nll(log_t):
        p = np.clip(1 / (1 + np.exp(-z / math.exp(log_t))), 1e-7, 1 - 1e-7)
        return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
    a, b = math.log(0.05), math.log(20)
    g = (math.sqrt(5) - 1) / 2
    c, d = b - g * (b - a), a + g * (b - a)
    for _ in range(100):
        if nll(c) < nll(d):
            b = d
        else:
            a = c
        c, d = b - g * (b - a), a + g * (b - a)
    return math.exp((a + b) / 2)


def read_summary(path: Path, model: str) -> tuple[float, float]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    for r in rows[3:]:
        if r and r[0] == model:
            return float(r[2]), float(r[3])  # acc mean, acc std
    raise KeyError(model)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=ROOT / "ml" / "notebooks_output" / "sarcasense-v2-research" / "outputs")
    ap.add_argument("--data", type=Path, required=True, help="Sarcasm_Headlines_Dataset(_v2).json used by the notebook")
    ap.add_argument("--out", type=Path, default=ROOT / "backend" / "artifacts" / "rnn_v2")
    args = ap.parse_args()

    raw = json.loads((args.src / "results_raw.json").read_text(encoding="utf-8"))
    split = {k: np.array(v) for k, v in raw["splits"]["0"].items()}
    run = raw["results"][MODEL_NAME]["0"]
    texts, y = load_dataset(args.data)
    n_split = sum(len(v) for v in split.values())
    assert len(texts) == n_split, f"dataset gives {len(texts)} rows but the notebook's splits cover {n_split}: wrong file?"

    cfg = json.loads((args.src / "rnn_v2" / "config.json").read_text(encoding="utf-8"))
    assert cfg["clean"] == raw["clean"] == "minimal", "the serving tokeniser implements the 'minimal' variant only"

    T = fit_temperature(np.array(run["val"]), y[split["val"]])
    tr = split["train"]
    toks_tr = [minimal_tokens(texts[i]) for i in tr]
    lo = log_odds_z([t for t, l in zip(toks_tr, y[tr]) if l == 1], [t for t, l in zip(toks_tr, y[tr]) if l == 0])
    cues = [w for w, _ in lo[:40] if w.isalpha() and len(w) > 2][:15]
    acc, acc_std = read_summary(args.src / "summary_metrics.csv", MODEL_NAME)
    cfg["serving"] = dict(temperature=round(T, 4), style_cues=cues, test_accuracy=round(acc, 4),
                          test_accuracy_std=round(acc_std, 4),
                          accuracy_note="mean of 3 seeded 80/10/10 splits, v2 research notebook")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name in ("model.pt", "vocab.json"):
            shutil.copyfile(args.src / "rnn_v2" / name, tmp / name)
        (tmp / "config.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
        model = V2Model(tmp)
        test_tokens = [model.tokenize(texts[i]) for i in split["test"]]
        ours = np.array(model._logits(test_tokens))
        theirs = np.array(run["test"])
        diff = np.abs(ours - theirs).max()
        agree = ((ours > 0) == (theirs > 0)).mean()
        acc0 = ((ours > 0) == y[split["test"]]).mean()
        print(f"parity on {len(ours)} seed-0 test headlines: max |logit diff| {diff:.2e}, "
              f"same verdict {agree:.2%}, accuracy {acc0:.2%}")
        assert diff < 1e-3, "serving code does not reproduce the notebook's logits"

        args.out.mkdir(parents=True, exist_ok=True)
        for name in ("model.pt", "vocab.json", "config.json"):
            shutil.copyfile(tmp / name, args.out / name)

    print(f"temperature T = {T:.3f}  |  style cues: {', '.join(cues)}")
    print(f"test accuracy {acc:.2%} ± {acc_std:.2%} (3 seeds)")
    print(f"exported to {args.out}\nnow rebuild the service:  docker compose up -d --build backend")


if __name__ == "__main__":
    main()
