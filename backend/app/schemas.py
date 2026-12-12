from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.strip().lower()


class RegisterRequest(Credentials):
    password: str = Field(min_length=10, max_length=128)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    created_at: datetime


class PredictRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    # Model key from GET /api/models; None = the default model.
    model: str | None = Field(default=None, max_length=16)
    # Explanation method; None = the model's default.
    method: str | None = Field(default=None, max_length=32)
    # Only has an effect for signed-in users.
    save: bool = True

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v


class TokenScore(BaseModel):
    word: str
    # Relative influence in [-1, 1]: > 0 pushes towards "sarcastic", < 0 towards "not sarcastic".
    # For the unsigned "attention" method it is the attention weight relative to the maximum (0..1).
    score: float
    # Not in the model's vocabulary (the model sees a generic <UNK> vector).
    unknown: bool = False


class Notice(BaseModel):
    code: str
    level: str  # "info" | "warn"
    message: str


class CueCheck(BaseModel):
    # Words in the text that are typical of TheOnion's house style.
    words: list[str]
    # Calibrated P(sarcastic) with those words removed.
    probability_without: float


class PredictResponse(BaseModel):
    id: int | None = None
    model: str
    model_name: str
    method: str
    # False for attention: scores say how much weight a word got, not which way it pushed.
    signed: bool
    label: str
    is_sarcastic: bool
    # Calibrated probability that the text is sarcastic.
    probability: float
    # Probability before calibration (equal to `probability` for uncalibrated models).
    raw_probability: float
    # Probability of the predicted class.
    confidence: float
    cleaned_text: str
    tokens: list[TokenScore]
    important_words: list[str]
    warnings: list[Notice] = []
    cue_check: CueCheck | None = None


class BatchRequest(BaseModel):
    texts: list[str] = Field(min_length=1)
    model: str | None = Field(default=None, max_length=16)


class BatchResult(BaseModel):
    text: str
    label: str | None
    is_sarcastic: bool | None
    probability: float | None
    confidence: float | None
    # Words whose removal moved the score most towards the verdict (occlusion).
    top_words: list[str]
    # Codes of reliability checks that fired: short, truncated, unknown_words, borderline, style_cue.
    flags: list[str]
    error: str | None = None


class BatchResponse(BaseModel):
    model: str
    results: list[BatchResult]


class MethodInfo(BaseModel):
    key: str
    label: str
    signed: bool


class ModelInfo(BaseModel):
    key: str
    name: str
    description: str
    default: bool
    methods: list[MethodInfo]
    default_method: str
    max_words: int
    calibrated: bool
    test_accuracy: float | None
    test_accuracy_std: float | None
    accuracy_note: str


class HistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    text: str
    cleaned_text: str
    is_sarcastic: bool
    probability: float
    tokens: list[TokenScore]
    important_words: list[str]
    model: str = "v1"
    method: str | None = None
    created_at: datetime

    @field_validator("tokens", mode="before")
    @classmethod
    def legacy_tokens(cls, v):
        # Rows saved by v1 stored {"word", "attention"}.
        return [
            {"word": t["word"], "score": t["attention"]} if isinstance(t, dict) and "score" not in t else t
            for t in v
        ]

    @field_validator("method", mode="before")
    @classmethod
    def legacy_method(cls, v, info):
        return v if v is not None else ("attention" if info.data.get("model", "v1") == "v1" else None)


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int


class Stats(BaseModel):
    total: int
    sarcastic: int
    not_sarcastic: int
