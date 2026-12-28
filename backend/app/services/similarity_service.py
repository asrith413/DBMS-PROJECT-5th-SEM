"""Find past incidents whose text resembles a given incident (TF-IDF and cosine similarity)."""

from collections import Counter
from functools import lru_cache
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.ml.classifier import combine_text, load_training_data
from app.models import Action, Incident, IncidentStatus, Role, User
from app.services.permission_service import visible_incidents
from app.services.sla_service import as_utc


MIN_SIMILARITY = 0.25
MAX_CANDIDATES = 500  # the most recent ones
MAX_TEXT_LENGTH = 2000
FINISHED = (IncidentStatus.RESOLVED, IncidentStatus.CLOSED)

# Pieces of words, so that "encrypt" also matches "encrypted" and "encryption".
_vectorizer_options = {"analyzer": "char_wb", "ngram_range": (3, 5), "sublinear_tf": True}
_split_words = TfidfVectorizer(
    stop_words="english", token_pattern=r"(?u)\b[^\W\d]\w{2,}\b"
).build_analyzer()


def _text(incident: Incident) -> str:
    text = combine_text(incident.title, incident.description, incident.incident_type.name)
    return text[:MAX_TEXT_LENGTH]


@lru_cache(maxsize=1)
def _word_counts() -> Counter[str]:
    texts, _ = load_training_data()
    return Counter(word for text in texts for word in set(_split_words(text)))


def shared_words(first: str, second: str, *, limit: int = 6) -> list[str]:
    """Return words found in both texts, the most unusual ones first."""
    common = set(_split_words(first)) & set(_split_words(second))
    return sorted(common, key=lambda word: (_word_counts()[word], word))[:limit]


def rank_by_similarity(target: str, candidates: list[str]) -> list[float]:
    """Return the cosine similarity (0 to 1) of each candidate to the target."""
    if not candidates:
        return []
    # The training incidents teach the vectorizer which wording is common, which a
    # user who can only see a few incidents could not provide.
    background, _ = load_training_data()
    vectorizer = TfidfVectorizer(**_vectorizer_options).fit([*background, target, *candidates])
    scores = vectorizer.transform(candidates) @ vectorizer.transform([target]).T
    return scores.toarray().ravel().tolist()


def find_similar_incidents(
    db: Session, incident: Incident, user: User, *, limit: int = 5
) -> list[dict[str, Any]]:
    candidates = db.scalars(
        select(Incident)
        .options(joinedload(Incident.incident_type), joinedload(Incident.severity))
        .where(visible_incidents(user), Incident.incident_id != incident.incident_id)
        .order_by(Incident.reported_date.desc(), Incident.incident_id.desc())
        .limit(MAX_CANDIDATES)
    ).all()
    target = _text(incident)
    scores = rank_by_similarity(target, [_text(item) for item in candidates])
    matches = sorted(
        (pair for pair in zip(scores, candidates) if pair[0] >= MIN_SIMILARITY),
        key=lambda pair: (-pair[0], -pair[1].incident_id),
    )[:limit]

    last_actions: dict[int, str] = {}
    finished_ids = [item.incident_id for _, item in matches if item.status in FINISHED]
    if finished_ids and user.role != Role.REPORTER:  # reporters never see actions
        rows = db.execute(
            select(Action.incident_id, Action.description)
            .where(Action.incident_id.in_(finished_ids))
            .order_by(Action.action_date, Action.action_id)
        )
        last_actions = {incident_id: description for incident_id, description in rows}

    results = []
    for score, item in matches:
        hours = None
        if item.resolved_date is not None:
            elapsed = as_utc(item.resolved_date) - as_utc(item.reported_date)
            hours = round(elapsed.total_seconds() / 3600, 1)
        results.append(
            {
                "incident_id": item.incident_id,
                "title": item.title,
                "status": item.status,
                "severity": item.severity.level,
                "incident_type": item.incident_type.name,
                "similarity": round(min(score, 1.0), 2),
                "shared_words": shared_words(target, _text(item)),
                "resolution_hours": hours,
                "last_action": last_actions.get(item.incident_id),
            }
        )
    return results
