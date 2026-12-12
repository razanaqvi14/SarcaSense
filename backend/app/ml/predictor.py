"""Serving wrappers for the two models, with explanations and reliability checks.

v2 = "SarcaSense-RNN v2 (tuned)" from ml/notebooks/sarcasense-v2-research.ipynb (default).
v1 = the original BiLSTM+BiGRU+attention model, kept so results can be compared.

Both expose the same interface, so the API code does not care which one it talks to.
"""
import json
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path

import torch

from .model import SarcasmClassifier
from .model_v2 import SeqClassifier
from .preprocess import clean_text
from .preprocess_v2 import CLEANERS, has_word

PAD_INDEX = 0
UNK_INDEX = 1
IG_STEPS = 32
# Relative score at or above which a word counts as "important".
IMPORTANT_RATIO = 0.5
# Below this (calibrated) confidence a verdict is flagged as borderline.
BORDERLINE = 0.65
# Share of unknown words at or above which a result is flagged as unreliable.
UNKNOWN_SHARE = 0.3

METHOD_LABELS = {
    "integrated_gradients": "Integrated Gradients",
    "occlusion": "Occlusion (leave one word out)",
    "grad_x_input": "Gradient × input",
    "attention": "Attention weights",
}
# Signed methods say which way a word pushed; attention only says how much weight it got.
SIGNED = {"integrated_gradients": True, "occlusion": True, "grad_x_input": True, "attention": False}


class EmptyTextError(ValueError):
    """The text has no analysable words once cleaned."""


class UnknownMethodError(ValueError):
    """The model does not support the requested explanation method."""


@dataclass
class Token:
    word: str
    score: float  # in [-1, 1]; > 0 pushes towards "sarcastic" (attention: in [0, 1], unsigned)
    unknown: bool


@dataclass
class Notice:
    code: str
    level: str  # "info" | "warn"
    message: str


@dataclass
class Analysis:
    model: str
    method: str
    signed: bool
    is_sarcastic: bool
    probability: float  # calibrated P(sarcastic)
    raw_probability: float  # uncalibrated sigmoid(logit)
    cleaned_text: str
    tokens: list[Token]
    important_words: list[str]
    warnings: list[Notice]
    cue_words: list[str] = field(default_factory=list)
    probability_without_cues: float | None = None


@dataclass
class BatchItem:
    is_sarcastic: bool
    probability: float
    top_words: list[str]
    flags: list[str]
    error: str | None = None


# One lock for all models: inference runs one request at a time, which bounds peak memory on small
# hosts (512 MB) and costs nothing on a fraction of a CPU.
_INFERENCE_LOCK = threading.Lock()


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z))


class ServedModel:
    """Common machinery. Subclasses define tokenisation, encoding and metadata."""

    key: str
    name: str
    description: str
    methods: list[str]
    default_method: str
    max_words: int
    temperature: float = 1.0
    calibrated: bool = False
    cues: frozenset[str] = frozenset()
    test_accuracy: float | None = None
    test_accuracy_std: float | None = None
    accuracy_note: str = ""

    model: torch.nn.Module
    stoi: dict[str, int]

    def __init__(self):
        self._lock = _INFERENCE_LOCK

    # ---- to implement ----
    def tokenize(self, text: str) -> list[str]:
        raise NotImplementedError

    def encode(self, token_lists: list[list[str]]) -> tuple[torch.Tensor, list[list[int]]]:
        """Ids [B, L] and, per row, the positions of the real (non-pad) tokens in order."""
        raise NotImplementedError

    # ---- shared ----
    def _freeze(self):
        self.model.eval()
        for p in self.model.parameters():
            p.requires_grad_(False)

    def _check(self, tokens: list[str]) -> None:
        if not tokens or not has_word(tokens):
            raise EmptyTextError("No analysable words found in the text.")

    def _logits(self, token_lists: list[list[str]], chunk: int = 64) -> list[float]:
        out = []
        for i in range(0, len(token_lists), chunk):
            ids, _ = self.encode(token_lists[i:i + chunk])
            with torch.inference_mode():
                out.extend(self.model(ids)[0].tolist())
        return out

    def probability(self, logit: float) -> float:
        return _sigmoid(logit / self.temperature)

    def _attributions(self, tokens: list[str], method: str) -> tuple[float, list[float]]:
        """Raw logit and one score per used token for the given method."""
        ids, positions = self.encode([tokens])
        pos = positions[0]
        mask = ids != PAD_INDEX
        if method == "occlusion":
            n = len(pos)
            logits = self._logits([tokens[:n]] + [tokens[:i] + tokens[i + 1:n] for i in range(n)])
            return logits[0], [logits[0] - z for z in logits[1:]]
        with torch.inference_mode():
            logit, weights = self.model(ids)
        logit = float(logit[0])
        if method == "attention":
            if weights is None:
                raise UnknownMethodError("This model has no attention layer.")
            return logit, weights[0, pos].tolist()
        emb = self.model.embedding(ids).detach()
        # Baseline: real positions set to the zero vector, padding left untouched.
        real = torch.zeros_like(mask)
        real[0, pos] = True
        r = real.unsqueeze(-1).float()
        baseline = emb * (1 - r)
        with torch.enable_grad():
            if method == "grad_x_input":
                e = emb.clone().requires_grad_(True)
                self.model.forward_embeds(e, mask)[0].sum().backward()
                attr = (e.grad * (emb - baseline)).sum(-1)[0]
            elif method == "integrated_gradients":
                alphas = torch.linspace(1 / IG_STEPS, 1, IG_STEPS).view(-1, 1, 1)
                path = (baseline + alphas * (emb - baseline)).requires_grad_(True)
                self.model.forward_embeds(path, mask.expand(IG_STEPS, -1))[0].sum().backward()
                attr = (path.grad.mean(0) * (emb - baseline)[0]).sum(-1)
            else:
                raise UnknownMethodError(f"Unknown explanation method: {method}")
        return logit, attr[pos].tolist()

    def analyse(self, text: str, method: str | None = None) -> Analysis:
        method = method or self.default_method
        if method not in self.methods:
            raise UnknownMethodError(
                f"{self.name} supports: {', '.join(self.methods)}"
            )
        tokens = self.tokenize(text)
        self._check(tokens)
        used = tokens[: self.max_words]

        with self._lock:
            logit, scores = self._attributions(used, method)
            p = self.probability(logit)
            sarcastic = p > 0.5
            cue_words = sorted({t for t in used if t in self.cues})
            p_wo = None
            if cue_words:
                rest = [t for t in used if t not in self.cues]
                if rest and has_word(rest):
                    p_wo = self.probability(self._logits([rest])[0])

        top = max((abs(s) for s in scores), default=0.0)
        rel = [s / top if top > 0 else 0.0 for s in scores]
        signed = SIGNED[method]
        unknown = [self.stoi.get(t, UNK_INDEX) == UNK_INDEX for t in used]
        toks = [Token(w, round(s, 4), u) for w, s, u in zip(used, rel, unknown)]
        direction = 1 if sarcastic else -1
        important = [
            t.word for t in toks
            if (t.score * direction if signed else t.score) >= IMPORTANT_RATIO
        ]

        notices: list[Notice] = []
        n_words = len([t for t in tokens if has_word([t])])
        if n_words < 3:
            notices.append(Notice("short", "warn",
                "Very short text: the model was trained on headlines of 3+ words, so this result is less reliable."))
        if len(tokens) > self.max_words:
            notices.append(Notice("truncated", "info",
                f"Only the first {self.max_words} tokens were analysed."))
        n_unknown = sum(unknown)
        if n_unknown and n_unknown / len(used) >= UNKNOWN_SHARE:
            notices.append(Notice("unknown_words", "warn",
                f"{n_unknown} of {len(used)} tokens are not in this model's vocabulary (shown underlined). "
                "Results on unfamiliar words are less reliable."))
        conf = p if sarcastic else 1 - p
        if conf < BORDERLINE:
            notices.append(Notice("borderline", "info",
                f"Borderline call: the model is only {round(conf * 100)}% sure either way."))
        if sarcastic and p_wo is not None:
            words = ", ".join(f"“{w}”" for w in cue_words)
            if p_wo <= 0.5:
                notices.append(Notice("style_cue", "warn",
                    f"This verdict leans on words typical of TheOnion’s house style ({words}). Without them the "
                    f"sarcasm score drops to {round(p_wo * 100)}%, so the model may be recognising the writing "
                    "style rather than the sarcasm."))
            else:
                notices.append(Notice("style_cue", "info",
                    f"Contains words typical of TheOnion’s house style ({words}). Without them the sarcasm "
                    f"score is still {round(p_wo * 100)}%, so the verdict does not rest on them alone."))

        return Analysis(
            model=self.key,
            method=method,
            signed=signed,
            is_sarcastic=sarcastic,
            probability=p,
            raw_probability=_sigmoid(logit),
            cleaned_text=" ".join(used),
            tokens=toks,
            important_words=important,
            warnings=notices,
            cue_words=cue_words,
            probability_without_cues=p_wo,
        )

    def analyse_batch(self, texts: list[str]) -> list[BatchItem]:
        """Verdicts for many texts at once; top words come from occlusion (one batched pass)."""
        prepared: list[list[str] | None] = []
        for text in texts:
            toks = self.tokenize(text)
            prepared.append(toks[: self.max_words] if toks and has_word(toks) else None)

        variants: list[list[str]] = []
        spans: list[tuple[int, int] | None] = []
        for toks in prepared:
            if toks is None:
                spans.append(None)
                continue
            start = len(variants)
            variants.append(toks)
            variants.extend(toks[:i] + toks[i + 1:] for i in range(len(toks)))
            spans.append((start, len(variants)))
        with self._lock:
            logits = self._logits(variants) if variants else []

        items = []
        for text, toks, span in zip(texts, prepared, spans):
            if toks is None:
                items.append(BatchItem(False, 0.0, [], [], error="No analysable words"))
                continue
            full = logits[span[0]]
            drops = [full - z for z in logits[span[0] + 1: span[1]]]
            p = self.probability(full)
            sarcastic = p > 0.5
            direction = 1 if sarcastic else -1
            ranked = sorted(zip(toks, drops), key=lambda wd: wd[1] * direction, reverse=True)
            top_words = []
            for w, d in ranked:
                if d * direction <= 0 or len(top_words) == 3:
                    break
                if has_word([w]) and w not in top_words:
                    top_words.append(w)
            flags = []
            if len([t for t in toks if has_word([t])]) < 3:
                flags.append("short")
            if len(self.tokenize(text)) > self.max_words:
                flags.append("truncated")
            n_unk = sum(self.stoi.get(t, UNK_INDEX) == UNK_INDEX for t in toks)
            if n_unk / len(toks) >= UNKNOWN_SHARE:
                flags.append("unknown_words")
            if (p if sarcastic else 1 - p) < BORDERLINE:
                flags.append("borderline")
            if sarcastic and any(t in self.cues for t in toks):
                flags.append("style_cue")
            items.append(BatchItem(sarcastic, p, top_words, flags))
        return items


class V2Model(ServedModel):
    key = "v2"
    name = "SarcaSense-RNN v2"
    description = ("Tuned BiLSTM + BiGRU with mean pooling over GloVe vectors, chosen by the v2 research "
                   "notebook (Optuna search, 3 seeds, leak-free splits). Calibrated with temperature scaling.")
    methods = ["integrated_gradients", "occlusion", "grad_x_input"]
    default_method = "integrated_gradients"

    def __init__(self, directory: Path):
        super().__init__()
        with open(directory / "config.json", encoding="utf-8") as f:
            cfg = json.load(f)
        with open(directory / "vocab.json", encoding="utf-8") as f:
            itos: list[str] = json.load(f)
        assert itos[PAD_INDEX] == "<PAD>" and itos[UNK_INDEX] == "<UNK>", "vocab must start with <PAD>, <UNK>"
        if cfg["clean"] not in CLEANERS:
            raise ValueError(f"Unsupported cleaning variant {cfg['clean']!r}")
        if cfg.get("left_pad"):
            raise ValueError("left-padded v2 models are not supported")
        self._tokenize = CLEANERS[cfg["clean"]]
        self.stoi = {w: i for i, w in enumerate(itos)}
        self.max_words = int(cfg["max_words"])

        state = torch.load(directory / "model.pt", map_location="cpu", weights_only=True)
        vocab_size, emb_dim = state["embedding.weight"].shape
        arch, hp = cfg["arch"], cfg["hp"]
        self.model = SeqClassifier(vocab_size, emb_dim, encoder=arch["encoder"], pooling=arch["pooling"],
                                   hidden=int(hp.get("hidden", 128)))
        self.model.load_state_dict(state)
        self._freeze()
        if arch["pooling"] == "attn":
            self.methods = self.methods + ["attention"]

        serving = cfg.get("serving", {})
        self.temperature = float(serving.get("temperature", 1.0))
        self.calibrated = "temperature" in serving
        self.cues = frozenset(serving.get("style_cues", []))
        self.test_accuracy = serving.get("test_accuracy")
        self.test_accuracy_std = serving.get("test_accuracy_std")
        self.accuracy_note = serving.get("accuracy_note", "")

    def tokenize(self, text: str) -> list[str]:
        return self._tokenize(text)

    def encode(self, token_lists):
        L = self.max_words
        ids = torch.zeros((len(token_lists), L), dtype=torch.long)
        positions = []
        for r, toks in enumerate(token_lists):
            row = [self.stoi.get(w, UNK_INDEX) for w in toks[:L]]
            if row:
                ids[r, :len(row)] = torch.tensor(row, dtype=torch.long)
            positions.append(list(range(len(row))))
        return ids, positions


class V1Model(ServedModel):
    key = "v1"
    name = "SarcaSense v1 (original)"
    description = ("The first model: BiLSTM + BiGRU + additive attention over frozen Word2Vec vectors, "
                   "with the original cleaning pipeline (lemmatised, punctuation removed). Not calibrated.")
    methods = ["attention", "integrated_gradients", "occlusion", "grad_x_input"]
    default_method = "attention"
    max_words = 20
    test_accuracy = 0.865
    accuracy_note = "single test split, original notebook"

    def __init__(self, model_path: Path, vocab_path: Path, style_cues: frozenset[str] = frozenset()):
        super().__init__()
        with open(vocab_path, encoding="utf-8") as f:
            self.stoi = json.load(f)
        # weights_only=True refuses to unpickle arbitrary objects from the file.
        state = torch.load(model_path, map_location="cpu", weights_only=True)
        vocab_size, embedding_dim = state["embedding.weight"].shape
        hidden_dim = state["attention.weight"].shape[1] // 2
        self.model = SarcasmClassifier(vocab_size, embedding_dim, hidden_dim)
        self.model.load_state_dict(state)
        self._freeze()
        self.cues = style_cues

    def tokenize(self, text: str) -> list[str]:
        return clean_text(text).split()

    def encode(self, token_lists):
        # Left-padded to a fixed length, as in training.
        L = self.max_words
        ids = torch.full((len(token_lists), L), PAD_INDEX, dtype=torch.long)
        positions = []
        for r, toks in enumerate(token_lists):
            row = [self.stoi.get(w, UNK_INDEX) for w in toks[:L]]
            if row:
                ids[r, L - len(row):] = torch.tensor(row, dtype=torch.long)
            positions.append(list(range(L - len(row), L)))
        return ids, positions


class ModelRegistry:
    def __init__(self, models: list[ServedModel], default: str):
        self.models = {m.key: m for m in models}
        assert default in self.models, f"default model {default!r} is not loaded"
        self.default = default

    def get(self, key: str | None) -> ServedModel:
        key = key or self.default
        if key not in self.models:
            raise KeyError(key)
        return self.models[key]


def load_registry(v2_dir: Path, v1_model: Path, v1_vocab: Path, default: str = "v2") -> ModelRegistry:
    torch.set_num_threads(1)  # inference is cheap; keep it from fighting the web server for cores
    v2 = V2Model(v2_dir)
    v1 = V1Model(v1_model, v1_vocab, style_cues=v2.cues)
    return ModelRegistry([v2, v1], default)
