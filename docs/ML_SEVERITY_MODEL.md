# Severity Suggestion Model

When someone reports an incident, CIMS can suggest a severity. It is only advice: the reporter always chooses the final severity. The model runs locally with scikit-learn, in [classifier.py](../backend/app/ml/classifier.py).

## How it works

1. The incident type, title and description are joined into one text.
2. TF-IDF turns the text into scores for single words and word pairs.
3. Logistic regression gives a probability for each severity and suggests the most likely one.

If the top probability is below 40%, the form says that the model is unsure. The trained model is cached in `severity_model.joblib` and retrained automatically when the training data or the model code changes.

## Training data

[training_data.csv](../backend/app/ml/training_data.csv) has 332 incidents, 83 per severity, across the five incident types. They are made up, not real incidents. The new examples follow these rules:

| Severity | Meaning |
|---|---|
| Low | Blocked, harmless or a false alarm, with no impact |
| Medium | Suspicious or limited, with no confirmed compromise |
| High | A confirmed compromise of some accounts, machines or data |
| Critical | Organisation-wide impact, administrator control or a mass data loss |

## Accuracy

Run `python scripts/train_model.py` to train the model and print these scores. Every score comes from examples that were held out of training (5-fold cross-validation, repeated 3 times).

| | Before (32 examples) | Now (332 examples) |
|---|---|---|
| Correct level | about 25% | 71% |
| Within one level | not measured | 96% |

Random guessing scores 25%. The two columns are not measured on the same examples, because each model is tested on its own dataset.

## Limits

- The held-out examples come from the same made-up dataset, so accuracy on real incidents is likely to be lower.
- On the 8 seeded demo incidents, the model picks the seeded severity only 2 times (the old model: 3). Those severities were not assigned with the rules above, and 8 incidents are too few to measure accuracy. They were not used for training or tuning.
- Low and Medium are confused most often, because the difference is often one detail such as whether an attempt was blocked.
- It learns from words, not meaning, so unusual wording can mislead it.
