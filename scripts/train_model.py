from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ml.classifier import (  # noqa: E402
    MODEL_PATH,
    SEVERITIES,
    evaluate_model,
    train_model,
)


if __name__ == "__main__":
    train_model()
    print(f"Severity model saved to {MODEL_PATH}")
    result = evaluate_model()
    print(f"\nScores on held-out examples ({result['examples']} examples, 5-fold, 3 repeats)")
    print(f"  Correct level:       {result['accuracy']:.0%} (guessing: 25%)")
    print(f"  Within one level:    {result['within_one_level']:.0%}")
    print("\nRows are the true level, columns the suggested level:")
    print(" " * 10 + "".join(f"{name:>10}" for name in SEVERITIES))
    for name, row in zip(SEVERITIES, result["confusion_matrix"]):
        print(f"{name:<10}" + "".join(f"{count:>10}" for count in row))
