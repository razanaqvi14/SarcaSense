# Model card

The site serves two models. **v2 is the default**; v1 stays selectable for comparison.

# SarcaSense-RNN v2 (default)

Source: [`ml/notebooks/sarcasense-v2-research.ipynb`](../../ml/notebooks/sarcasense-v2-research.ipynb) (Kaggle GPU run; outputs in `ml/notebooks_output/`, git-ignored). Exported with `ml/export_v2_for_serving.py` to `backend/artifacts/rnn_v2/`.

| | |
|---|---|
| Task | Binary classification of an English news headline: sarcastic (1) / not sarcastic (0) |
| Data | News Headlines Dataset for Sarcasm Detection v2, 28,395 headlines after removing label conflicts, case/space-insensitive duplicates and < 3-word headlines |
| Protocol | 3 seeded, stratified 80 / 10 / 10 splits shared by every model in the notebook; all choices made on validation |
| Tokens | "minimal" cleaning (NFKC, lowercase, words and single punctuation marks kept), chosen over 4 other pipelines by validation accuracy. First 24 tokens, right-padded, packed (the RNN never reads padding) |
| Embeddings | GloVe 6B-300d (best of random / Word2Vec / FastText / GloVe), **fine-tuned**; vocabulary 26,216 incl. `<PAD>`=0, `<UNK>`=1 (mean vector) |
| Architecture | Embedding → BiLSTM(104) → BiGRU(104) → **mean pooling** (masked) → dropout 0.38 → linear → logit |
| Training | Optuna (30 trials, log-scale lr / weight decay) → AdamW lr 1.33e-3, wd 9.9e-5, batch 64; early stopping on validation loss |
| Parameters | ≈ 8.40 M, all trainable (7.86 M of them in the embedding table) |
| **Test result** (mean ± std, 3 seeds) | **accuracy 88.3 % ± 0.6**, macro-F1 0.883, MCC 0.765, ROC-AUC 0.954, ECE 0.027 |
| Calibration | temperature scaling fitted on the seed-0 validation logits: T = 1.033 (the model is already close to calibrated) |

**Serving check.** The export script re-scores the 2,840 seed-0 test headlines with the app's own code (tokeniser + encoder + model): maximum logit difference vs. the notebook 1.4e-6, identical verdicts on all 2,840.

## Why this model (and not a transformer) is served

From the same notebook (test accuracy, mean of 3 seeds): DeBERTa-v3-base 93.7 %, RoBERTa-base 92.6 %, DistilBERT 91.4 %, **v2 RNN 88.3 %**, TF-IDF linear models 87.1–87.5 %, v1 architecture re-run under the same protocol 87.3 %, majority class 52.4 %. The fine-tuned transformers are 257–712 MB on disk and need the `transformers` library; the site runs on Render's free plan (512 MB RAM, 0.1 CPU) alongside nginx, so they do not fit. The v2 RNN is the most accurate model that does.

Honest note: an untuned BiLSTM+BiGRU+attention with GloVe scored 89.1 % in the same run, slightly above the tuned model; Optuna optimised validation loss on seed 0, and that gain did not carry over to the test splits. Only the tuned model's weights were exported.

## What the app adds on top of the notebook

| Feature | How |
|---|---|
| Explanations | Integrated Gradients (32 steps, zero-vector baseline for real tokens; default), occlusion (score change when a word is removed), gradient × input. All signed: > 0 pushes towards "sarcastic". v2 has no attention layer (mean pooling), so attention is offered for v1 only |
| Calibrated probability | `sigmoid(logit / T)`; the raw score is returned too |
| Unknown words | marked per token; warning when ≥ 30 % of tokens are unknown |
| Style-cue check | the notebook's 15 TheOnion "source cue" words (weighted log-odds on the seed-0 training split: man, area, nation, report, study, finds, woman, into, only, local, …). If a sarcastic verdict contains any, the text is re-scored without them; a warning appears if the verdict then flips (the notebook's shortcut test) |
| Borderline flag | calibrated confidence < 65 % |
| Batch | up to 100 texts per request (the page sends up to 1,000 in chunks); top words come from occlusion |

# SarcaSense v1 (original, still selectable)

Source: [`ml/notebooks/sarcasm-detection-using-attention-mechanism-87.ipynb`](../../ml/notebooks/sarcasm-detection-using-attention-mechanism-87.ipynb) (trained on Kaggle, Python 3.11, GPU).
## At a glance

| | |
|---|---|
| Task | Binary classification of an English news headline: sarcastic (1) / not sarcastic (0) |
| Data | News Headlines Dataset for Sarcasm Detection v2: 28,619 headlines (14,985 not sarcastic / 13,634 sarcastic); 28,407 after cleaning |
| Split | random 80 / 10 / 10 → 22,725 train / 2,840 validation / 2,842 test (no seed, not stratified) |
| Input | first 20 cleaned tokens, left-padded; vocabulary 23,228 (incl. `<PAD>`=0, `<UNK>`=1) |
| Embeddings | Word2Vec skip-gram, 300-d, window 10, 10 negative samples, 20 epochs, trained on the same 298,747-token corpus; **frozen** |
| Architecture | Embedding → BiLSTM(91) → BiGRU(91) → attention pooling → linear → logit |
| Parameters | 7,405,020 total; **436,620 trainable**; 6,968,400 frozen (embeddings) |
| Loss / optimiser | `BCEWithLogitsLoss`; AdamW, lr 0.0093, batch 128 (found by Optuna) |
| Stopping | early stopping on validation loss, patience 3 → stopped at epoch 5, **checkpoint from epoch 2** |
| **Test result** | **accuracy 86.5 %** (2459 / 2842; 95 % CI ≈ 85.2–87.7 %), macro-F1 0.865, MCC 0.730 |
| Majority-class baseline | 51.7 % on the test split |
| Inference cost | ≈ 0.7 ms per headline on one CPU thread (cleaning + model) |

Test confusion matrix (rows = truth):

| | pred. not sarcastic | pred. sarcastic |
|---|---|---|
| **not sarcastic** (1469) | 1304 | 165 |
| **sarcastic** (1373) | 218 | 1155 |

Sarcastic class: precision 0.875, recall 0.841, F1 0.858. Not-sarcastic: precision 0.857, recall 0.888, F1 0.872.

## Preprocessing (identical in training and in the app)

lowercase → keep only ASCII letters/digits/punctuation (accents stripped, emoji dropped) → normalise numbers (`$1,500`→`1500 dollars`, `50%`→`50 percent`, decimals rounded) → expand contractions (a custom map, then the `contractions` library; any remaining `'s` becomes ` has`) → delete punctuation → collapse whitespace → WordNet lemmatisation (`has`, `us` protected). Headlines with fewer than 3 words and exact duplicates are dropped.

Code: `backend/app/ml/preprocess.py` (ported unchanged).

## Inference in this app

`backend/app/ml/predictor.py` reproduces the notebook's `get_predicted_class_and_important_words`, with deliberate differences:

| Notebook | App |
|---|---|
| Crashes (`IndexError`) for headlines longer than 20 tokens | Uses the first 20 tokens, as in training, and warns |
| Label + important words only | Also returns probability, confidence and per-token attention (relative to the top word) |
| — | Warnings for < 3 words, > 20 words, mostly out-of-vocabulary words |

Everything else (cleaning, left-padding, `<UNK>` = 1, 0.5 threshold, "important" = attention ≥ 50 % of the maximum) is identical. A test reproduces the notebook's saved example exactly (`['exhausting', 'weekend', 'of', 'doing', 'absolutely']`).

Because the attention softmax runs over all 20 slots **including padding** (as trained), the raw weights over real words do not sum to 1 (for a 1-word input, 47 % of the mass sits on padding). The API therefore reports attention relative to the top word.

## Known limitations

- **Domain:** trained on headlines (The Onion vs HuffPost). Conversational or social-media sarcasm is out of distribution (e.g. "I just love waiting two hours for a five minute appointment." → 0.10).
- **Source-style confound:** the model partly learns *which publication* a headline resembles ("Local man…" → 1.00; "Trump signs executive order on trade" → 0.09).
- **Closed vocabulary:** unseen words map to one fixed random vector with ~8× the norm of a real word, so gibberish can be scored with high confidence (`"Zxqv blorp flarn quux"` → 0.98). The app warns when most words are unknown.
- **Preprocessing losses:** punctuation, capitalisation and tense are discarded; possessive `'s` becomes "has" (`"Trump's tariffs"` → `trump has tariff`).
- **Attention ≠ explanation:** a moderate correlation (Spearman 0.51 on a 24-sentence check) between attention and the effect of deleting a word.
- **Reproducibility:** no seed was set; one run; no cross-validation.

In the app, v1 also offers Integrated Gradients, occlusion and gradient × input (baseline: zero vectors on the real tokens, padding unchanged), and the same style-cue, unknown-word and borderline checks. It is not calibrated.

## Updating the models

- **v2:** rerun the v2 notebook, download its `outputs/` folder, then `python ml/export_v2_for_serving.py --src <outputs> --data <dataset json>`. It refuses to export if the serving code does not reproduce the notebook's test logits.
- **v1:** see [ml/README.md](../../ml/README.md): retrain, run `python ml/export_for_serving.py`.

Rebuild the image afterwards. If an architecture or cleaning step changes, update `backend/app/ml/` and its tests.
