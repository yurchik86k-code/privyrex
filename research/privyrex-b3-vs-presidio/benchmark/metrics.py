"""Evaluate columns, not rows or text spans. Unmapped labels remain explicit."""
from datasets import COMMON

ALIASES = {
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "CREDIT_CARD": "PAYMENT_CARD",
    "PERSON": "PERSON_NAME",
    "IP_ADDRESS": "IP_ADDRESS",
    # LOCATION is not a postal address, DATE_TIME is not specifically DOB.
}


def normalize(label):
    return ALIASES.get(label, label)


def score(expected, predicted):
    tp = len(expected & predicted)
    fp = len(predicted - expected)
    fn = len(expected - predicted)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision,
            "recall": recall, "f1": f1}


def evaluate(truth, predictions):
    if set(truth) != set(predictions):
        raise ValueError("Prediction columns do not match truth")
    expected = {(c, k) for c, ks in truth.items() for k in ks}
    predicted = {(c, normalize(k)) for c, ks in predictions.items() for k in ks}
    types = sorted({k for _, k in expected | predicted} | COMMON)
    tn = len(set(truth) - {c for c, _ in expected} - {c for c, _ in predicted})
    return {
        "true_negative_columns": tn,
        "binary_all": score({c for c, _ in expected}, {c for c, _ in predicted}),
        "typed_common": score({x for x in expected if x[1] in COMMON},
                              {x for x in predicted if x[1] in COMMON}),
        "typed_all": score(expected, predicted),
        "per_type": {k: score({x for x in expected if x[1] == k},
                              {x for x in predicted if x[1] == k}) for k in types},
        "false_negative_columns": sorted({c for c, _ in expected} - {c for c, _ in predicted}),
        "false_positive_columns": sorted({c for c, _ in predicted} - {c for c, _ in expected}),
    }
