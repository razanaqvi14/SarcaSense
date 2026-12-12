from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_optional_user
from ..ml.predictor import METHOD_LABELS, SIGNED, EmptyTextError, ModelRegistry, ServedModel, UnknownMethodError
from ..models import Prediction, User
from ..ratelimit import limiter
from ..schemas import (
    BatchRequest,
    BatchResponse,
    BatchResult,
    CueCheck,
    MethodInfo,
    ModelInfo,
    Notice,
    PredictRequest,
    PredictResponse,
    TokenScore,
)

router = APIRouter(prefix="/api", tags=["predict"])
_settings = get_settings()


def _model(request: Request, key: str | None) -> ServedModel:
    registry: ModelRegistry = request.app.state.models
    try:
        return registry.get(key)
    except KeyError:
        raise HTTPException(422, f"Unknown model. Choose one of: {', '.join(registry.models)}")


@router.get("/models", response_model=list[ModelInfo])
def list_models(request: Request):
    registry: ModelRegistry = request.app.state.models
    return [
        ModelInfo(
            key=m.key,
            name=m.name,
            description=m.description,
            default=m.key == registry.default,
            methods=[MethodInfo(key=k, label=METHOD_LABELS[k], signed=SIGNED[k]) for k in m.methods],
            default_method=m.default_method,
            max_words=m.max_words,
            calibrated=m.calibrated,
            test_accuracy=m.test_accuracy,
            test_accuracy_std=m.test_accuracy_std,
            accuracy_note=m.accuracy_note,
        )
        for m in registry.models.values()
    ]


@router.post("/predict", response_model=PredictResponse)
@limiter.limit(_settings.rate_limit_predict)
def predict(
    request: Request,
    body: PredictRequest,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if len(body.text) > _settings.max_text_length:
        raise HTTPException(422, f"Text must be at most {_settings.max_text_length} characters")

    model = _model(request, body.model)
    try:
        result = model.analyse(body.text, body.method)
    except (EmptyTextError, UnknownMethodError) as exc:
        raise HTTPException(422, str(exc))

    tokens = [TokenScore(word=t.word, score=t.score, unknown=t.unknown) for t in result.tokens]
    saved_id = None
    if user is not None and body.save:
        row = Prediction(
            user_id=user.id,
            text=body.text,
            cleaned_text=result.cleaned_text,
            is_sarcastic=result.is_sarcastic,
            probability=result.probability,
            tokens=[t.model_dump() for t in tokens],
            important_words=result.important_words,
            model=result.model,
            method=result.method,
        )
        db.add(row)
        db.commit()
        saved_id = row.id

    p = result.probability
    return PredictResponse(
        id=saved_id,
        model=model.key,
        model_name=model.name,
        method=result.method,
        signed=result.signed,
        label="Sarcastic" if result.is_sarcastic else "Not Sarcastic",
        is_sarcastic=result.is_sarcastic,
        probability=p,
        raw_probability=result.raw_probability,
        confidence=p if result.is_sarcastic else 1 - p,
        cleaned_text=result.cleaned_text,
        tokens=tokens,
        important_words=result.important_words,
        warnings=[Notice(code=n.code, level=n.level, message=n.message) for n in result.warnings],
        cue_check=(
            CueCheck(words=result.cue_words, probability_without=result.probability_without_cues)
            if result.probability_without_cues is not None
            else None
        ),
    )


@router.post("/predict/batch", response_model=BatchResponse)
@limiter.limit(_settings.rate_limit_batch)
def predict_batch(request: Request, body: BatchRequest):
    """Verdicts for up to `max_batch_items` texts. Nothing is saved to history."""
    if len(body.texts) > _settings.max_batch_items:
        raise HTTPException(422, f"At most {_settings.max_batch_items} texts per request")
    texts = [t.strip() for t in body.texts]
    if any(len(t) > _settings.max_text_length for t in texts):
        raise HTTPException(422, f"Each text must be at most {_settings.max_text_length} characters")

    model = _model(request, body.model)
    items = model.analyse_batch(texts)
    results = []
    for text, it in zip(texts, items):
        if it.error:
            results.append(BatchResult(text=text, label=None, is_sarcastic=None, probability=None,
                                       confidence=None, top_words=[], flags=[], error=it.error))
            continue
        p = it.probability
        results.append(BatchResult(
            text=text,
            label="Sarcastic" if it.is_sarcastic else "Not Sarcastic",
            is_sarcastic=it.is_sarcastic,
            probability=p,
            confidence=p if it.is_sarcastic else 1 - p,
            top_words=it.top_words,
            flags=it.flags,
        ))
    return BatchResponse(model=model.key, results=results)
