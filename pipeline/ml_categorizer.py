"""
Per-user ML categorizer (I012).

Uses TF-IDF on character n-grams + logistic regression trained from the
user_corrections table.  Falls back to the existing YAML rule-based
categorizer when there are fewer than MIN_CORRECTIONS corrections or when
the ML model returns confidence < MIN_CONFIDENCE.

The trained model is cached in-process (dict keyed by user_id + correction
count).  Invalidation is automatic: if count has grown since last training,
the next classify call retrains.  This is correct for a single-process
deployment and cheap — a typical 20–200 correction dataset trains in <50 ms.
"""

from __future__ import annotations

import threading
from typing import Any

from pipeline.categorizer import categorize

MIN_CORRECTIONS = 20
MIN_CONFIDENCE  = 0.60

# in-process cache: user_id → {"model": Pipeline, "count": int}
_cache: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


# ── model building ────────────────────────────────────────────────────────────

def _build_model(corrections: list[dict]):
    """Train a scikit-learn Pipeline on the given correction records."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.feature_extraction.text import TfidfVectorizer

    texts  = [c["description"].upper() for c in corrections]
    labels = [c["corrected_category"] for c in corrections]

    pipe = Pipeline([
        ("tfidf", TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(2, 4),
            max_features=8000,
            sublinear_tf=True,
        )),
        ("clf", LogisticRegression(max_iter=500, C=5.0, class_weight="balanced")),
    ])
    pipe.fit(texts, labels)
    return pipe


# ── public API ────────────────────────────────────────────────────────────────

def train_user_model(corrections: list[dict]):
    """
    Build a model from the given list of correction dicts
    ({description, corrected_category}).  Raises ValueError if there are
    fewer than MIN_CORRECTIONS records (not enough data to train reliably).
    """
    if len(corrections) < MIN_CORRECTIONS:
        raise ValueError(
            f"Need at least {MIN_CORRECTIONS} corrections to train (got {len(corrections)})"
        )
    return _build_model(corrections)


def _get_or_train(user_id: str, corrections: list[dict]):
    """Return cached model or retrain if the correction count has grown. Returns None if untrained."""
    count = len(corrections)
    with _lock:
        cached = _cache.get(user_id)
        if cached and cached["count"] == count:
            return cached["model"]
    try:
        model = _build_model(corrections)
    except ValueError:
        # Fewer than 2 distinct classes — can't train yet
        return None
    with _lock:
        _cache[user_id] = {"model": model, "count": count}
    return model


def classify(
    description: str,
    user_id: str | None = None,
    corrections: list[dict] | None = None,
    category_hint: str | None = None,
    amount: float = 0.0,
) -> dict:
    """
    Classify `description` for the given user.

    Returns:
        {
            "category":    str,
            "sub_category": str,
            "category_type": str,
            "confidence":  float,       # 1.0 for rule-based
            "source":      "ml" | "rules",
        }

    Parameters
    ----------
    corrections:
        Pre-fetched list of correction dicts.  Pass when the caller already
        has them (avoids a second DB round-trip).  If None and user_id is
        set, the caller should fetch corrections themselves before calling.
    category_hint:
        Existing YAML-derived category to pass to the YAML fallback.
    """
    # Try ML when enough corrections are available
    if corrections and len(corrections) >= MIN_CORRECTIONS and user_id:
        try:
            model = _get_or_train(user_id, corrections)
            if model is None:
                raise ValueError("model not available (too few classes)")
            proba  = model.predict_proba([description.upper()])[0]
            conf   = float(proba.max())
            if conf >= MIN_CONFIDENCE:
                cat = model.classes_[proba.argmax()]
                return {
                    "category":      cat,
                    "sub_category":  "",
                    "category_type": "expense",
                    "confidence":    conf,
                    "source":        "ml",
                }
        except Exception:
            pass  # fall through to YAML rules

    # YAML rule-based fallback
    cat, sub, ctype = categorize(description)
    return {
        "category":      cat,
        "sub_category":  sub or "",
        "category_type": ctype or "expense",
        "confidence":    1.0,
        "source":        "rules",
    }


def invalidate_cache(user_id: str) -> None:
    """Evict cached model for this user so the next classify call retrains."""
    with _lock:
        _cache.pop(user_id, None)
