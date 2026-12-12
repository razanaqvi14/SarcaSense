# ml/ — the research side

Everything here is about *training and studying* the model. The web service in `backend/` only needs the two files that `export_for_serving.py` produces.

```
ml/
├── notebooks/sarcasm-detection-using-attention-mechanism-87.ipynb   end-to-end experiment (Kaggle, Python 3.11, GPU)
├── artifacts/                  outputs of the notebook (large; not meant for Git)
│   ├── best_model.pt           trained weights (state_dict, incl. frozen embeddings)
│   ├── word_to_index.pkl       vocabulary
│   ├── word2vec.model          gensim Word2Vec model (only needed to retrain/inspect embeddings)
│   └── embedding_matrix.pkl    the 23,228 × 300 matrix (redundant: it is inside best_model.pt)
├── notebooks/sarcasense-v2-research.ipynb   v2 study: cleaning, embeddings, RNNs vs transformers, explainability (Kaggle GPU)
├── notebooks_output/            Kaggle outputs of the v2 notebook (~1.5 GB, git-ignored)
├── export_for_serving.py       copies best_model.pt and converts the vocabulary to JSON for backend/artifacts/
├── export_v2_for_serving.py    exports the v2 RNN to backend/artifacts/rnn_v2/ (+ calibration, style cues, parity check)
└── analysis/                   scripts that measure the deployed model (probes, faithfulness, corpus stats); see "Running the analysis scripts" below
```

## What the notebook does, in order

| Step | Notebook cells | Summary |
|---|---|---|
| Load | 8–15 | News Headlines Sarcasm Dataset v2, 28,619 labelled headlines |
| Clean | 20–36 | lowercase → ASCII → numbers/currency → contractions → punctuation → lemmatize; drop < 3 words and duplicates → 28,407 |
| Explore | 37–47 | class balance, word clouds, frequent words, length histograms |
| Vectorise | 48–87 | Word2Vec (skip-gram, 300-d) on the corpus; vocabulary + embedding matrix; left-pad to 20 tokens |
| Split | 88–95 | random 80/10/10 → 22,725 / 2,840 / 2,842 |
| Tune | 106–114 | Optuna, 100 trials × 5 epochs (batch size, hidden size, optimizer, learning rate) |
| Train | 115–122 | best config, early stopping on validation loss (patience 3) |
| Evaluate | 123–127 | test set: accuracy 86.5% (2459 / 2842) |
| Infer | 128–130 | `get_predicted_class_and_important_words` — label plus high-attention words |

## Replacing the deployed models

**v2 (default):** run the v2 notebook on Kaggle, download its `outputs/` into `ml/notebooks_output/sarcasense-v2-research/`, then
`python ml/export_v2_for_serving.py --data <the dataset .json the notebook used>`. It fits the temperature, recomputes the style-cue words, and refuses to export unless the app's code reproduces the notebook's seed-0 test logits.

**v1:**


1. Retrain in the notebook, so that `best_model.pt` and `word_to_index.pkl` land in `ml/artifacts/`.
2. From the project root: `python ml/export_for_serving.py` (checks that the vocabulary and the embedding table agree).
3. `docker compose up -d --build backend`.

If you change the architecture, update `backend/app/ml/model.py`; if you change the text cleaning, update `backend/app/ml/preprocess.py` and the expected values in `backend/tests/test_preprocess.py`. The service loads weights by parameter name, so layer names must match.

## Running the analysis scripts

The scripts in `analysis/` import the service code (`app.ml...`) and use fixed container paths: the deployed artifacts at `/srv/artifacts/` (already in the backend image) and the notebook outputs at `/ml/` (mount `ml/artifacts/` there). Build the backend image first (`docker compose build backend`), then from the project root:

```bash
docker run --rm -e PYTHONPATH=/srv \
  -v "$PWD/ml/analysis:/analysis:ro" -v "$PWD/ml/artifacts:/ml:ro" \
  sarcasense-backend:1.0.0 python /analysis/probe_model.py
```

Swap in `cleaning_examples.py` or `faithfulness_check.py` the same way (`faithfulness_check.py` needs `embedding_matrix.pkl` in `ml/artifacts/`). `corpus_stats.py` needs `word2vec.model` and gensim, which the image does not include:

```bash
docker run --rm -u root -e PYTHONPATH=/srv \
  -v "$PWD/ml/analysis:/analysis:ro" -v "$PWD/ml/artifacts:/ml:ro" \
  sarcasense-backend:1.0.0 sh -c "pip install -q gensim && python /analysis/corpus_stats.py"
```

## Reproducibility notes

- The notebook sets **no random seed**, so the 80/10/10 split, weight initialisation, batch order and the random `<UNK>` vector differ on every run. The saved artifacts are therefore the only exact record of the reported results. To make runs repeatable, seed `random`, `numpy` and `torch` (and Word2Vec) before splitting and training, and save the split indices.
- The notebook paths (`/kaggle/input/...`) and `fireducks` pandas backend are Kaggle-specific; to rerun locally, download the dataset JSON and swap the path.
- Training ran on Python 3.11 (Kaggle); the service runs on Python 3.12.10. Weights are plain tensors and load identically.
