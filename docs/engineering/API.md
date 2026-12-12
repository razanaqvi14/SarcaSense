# API reference

Base path `/api`. JSON in and out. Interactive OpenAPI docs are available at `/api/docs` only when `ENABLE_DOCS=true`.

**Requirements for every `POST`/`PUT`/`PATCH`/`DELETE`:** header `X-Requested-With: sarcasense` (else `403`) and `Content-Type: application/json`.

**Authentication:** a session cookie `access_token` (HttpOnly, set by register/login). Endpoints marked 🔒 return `401` without it.

Errors: `{"detail": "message"}`; validation errors use FastAPI's list form. `429` when rate-limited.

## Auth

| Method & path | Body | Success | Notes |
|---|---|---|---|
| `POST /auth/register` | `{email, password}` (password 10–128 chars) | `201` user, sets cookie | `409` if email exists. Limit 5/min/IP |
| `POST /auth/login` | `{email, password}` | `200` user, sets cookie | `401` generic message for any failure. Limit 10/min/IP |
| `POST /auth/logout` | – | `204` | Clears the cookie |
| `GET /auth/me` 🔒 | – | `200` user | `{id, email, created_at}` |
| `POST /auth/delete-account` 🔒 | `{password}` | `204` | Deletes user and all predictions |

## Models

### `GET /models`
The served models, default first: `[{key, name, description, default, methods: [{key, label, signed}], default_method, max_words, calibrated, test_accuracy, test_accuracy_std, accuracy_note}]`. Keys: `v2` (default), `v1`.

## Prediction

### `POST /predict`
Optional auth. Limit 30/min/IP.

Request: `{"text": "…", "model": "v2", "method": "integrated_gradients", "save": true}`
- `text` 1–500 chars; `model` / `method` optional (default model; that model's default method); `save` only matters when signed in.
- Methods: `integrated_gradients`, `occlusion`, `grad_x_input` (both models), `attention` (v1 only). `422` for an unknown model or a method the model does not support.

Response `200`:
```json
{
  "id": 12,                         // null when not saved
  "model": "v2", "model_name": "SarcaSense-RNN v2",
  "method": "integrated_gradients",
  "signed": true,                   // false for attention (weights, not directions)
  "label": "Sarcastic",
  "is_sarcastic": true,
  "probability": 0.983,             // calibrated P(sarcastic)
  "raw_probability": 0.985,         // before temperature scaling
  "confidence": 0.983,              // P(predicted class)
  "cleaned_text": "nation ' s coworkers agree …",
  "tokens": [{"word": "nation", "score": 1.0, "unknown": false}, …],  // score in [-1, 1], > 0 = towards sarcastic
  "important_words": ["nation", …], // pushed towards the verdict with |score| >= 0.5
  "warnings": [{"code": "style_cue", "level": "info", "message": "…"}],
  "cue_check": {"words": ["nation"], "probability_without": 0.91}      // null if no style-cue words
}
```
Warning codes: `short` (< 3 words), `truncated` (> 24 tokens for v2, 20 for v1), `unknown_words` (≥ 30 % unknown), `borderline` (confidence < 65 %), `style_cue` (`warn` if removing TheOnion-style words flips a sarcastic verdict, else `info`).

`422` if validation fails or the text has no analysable words (e.g. only emoji).

### `POST /predict/batch`
Optional auth, never saved. Limit 20/min/IP.

Request: `{"texts": ["…", …], "model": "v2"}` (1–100 texts, each ≤ 500 chars).

Response `200`: `{"model": "v2", "results": [{text, label, is_sarcastic, probability, confidence, top_words, flags, error}]}` in input order. `top_words`: up to 3 words whose removal moved the score most towards the verdict (occlusion). `flags`: the warning codes above. A text with no analysable words gets `error` and null verdict fields instead of failing the request.

## History 🔒

| Method & path | Result |
|---|---|
| `GET /history?limit=20&offset=0` | `{items: […], total}` newest first; `limit` 1–100. Items include `model` and `method` (entries saved before v2 read as `v1` / `attention`) |
| `GET /history/stats` | `{total, sarcastic, not_sarcastic}` |
| `DELETE /history/{id}` | `204`; `404` if it doesn't exist **or belongs to someone else** |
| `DELETE /history` | `204`; deletes all of the caller's entries |

## Meta

`GET /health` → `{"status":"ok","model_loaded":true}`; `500` if the database is unreachable. Used by the container health check.

`GET /live` → `{"status":"ok"}` without touching the database (Render health check).
