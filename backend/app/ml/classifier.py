import csv
from functools import lru_cache
import hashlib
import inspect
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline


ML_DIRECTORY = Path(__file__).resolve().parent
DATASET_PATH = ML_DIRECTORY / "training_data.csv"
MODEL_PATH = ML_DIRECTORY / "severity_model.joblib"
SEVERITIES = ["Low", "Medium", "High", "Critical"]
# Below this, a suggestion was right only about one time in three in evaluation.
LOW_CONFIDENCE = 0.4


def combine_text(title: str, description: str, incident_type: str) -> str:
    return f"{incident_type} {title} {description}"


def load_training_data() -> tuple[list[str], list[str]]:
    texts: list[str] = []
    labels: list[str] = []
    with DATASET_PATH.open("r", encoding="utf-8", newline="") as dataset:
        for row in csv.DictReader(dataset):
            texts.append(combine_text(row["title"], row["description"], row["incident_type"]))
            labels.append(row["severity"])
    if set(labels) != set(SEVERITIES):
        raise ValueError("Training data must contain exactly the four severity labels.")
    return texts, labels


def regularization() -> dict[str, float]:
    """scikit-learn 1.10 renamed C to alpha (alpha = 1 / C), and 1.14 removes C."""
    if "alpha" in inspect.signature(LogisticRegression).parameters:
        return {"alpha": 0.1}
    return {"C": 10}


def build_pipeline() -> Pipeline:
    return Pipeline(
        [
            ("vectorizer", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("classifier", LogisticRegression(**regularization(), max_iter=2000)),
        ]
    )


def model_fingerprint() -> str:
    """Identify what a saved model was built from, so that a stale one is retrained."""
    digest = hashlib.sha256(sklearn.__version__.encode())
    digest.update(DATASET_PATH.read_bytes())
    digest.update(Path(__file__).read_bytes())
    return digest.hexdigest()


def train_model(model_path: Path = MODEL_PATH) -> Pipeline:
    model = build_pipeline().fit(*load_training_data())
    joblib.dump({"fingerprint": model_fingerprint(), "model": model}, model_path)
    return model


def evaluate_model(repeats: int = 3) -> dict[str, Any]:
    """Score the model only on examples that were held out of its training (5-fold)."""
    texts, labels = load_training_data()
    actual = np.array([SEVERITIES.index(label) for label in labels])
    matrix = np.zeros((4, 4), dtype=int)
    for seed in range(repeats):
        folds = StratifiedKFold(5, shuffle=True, random_state=seed)
        matrix += confusion_matrix(
            actual, cross_val_predict(build_pipeline(), texts, actual, cv=folds)
        )
    distance = np.abs(np.subtract.outer(np.arange(4), np.arange(4)))
    return {
        "examples": len(labels),
        "accuracy": matrix.trace() / matrix.sum(),
        "within_one_level": matrix[distance <= 1].sum() / matrix.sum(),
        "confusion_matrix": matrix,
    }


@lru_cache(maxsize=1)
def load_model() -> Pipeline:
    if MODEL_PATH.exists():
        saved = joblib.load(MODEL_PATH)
        if isinstance(saved, dict) and saved.get("fingerprint") == model_fingerprint():
            return saved["model"]
    return train_model(MODEL_PATH)


def predict_severity(title: str, description: str, incident_type: str) -> tuple[str, float]:
    model = load_model()
    text = combine_text(title, description, incident_type)
    prediction = str(model.predict([text])[0])
    confidence = float(max(model.predict_proba([text])[0]))
    return prediction, round(confidence, 4)
