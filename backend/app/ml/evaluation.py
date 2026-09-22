"""Model health and evaluation helpers."""


def evaluate_model(predictions: list[float], actuals: list[float]) -> float:
    if not predictions or not actuals:
        return 0.0
    if len(predictions) != len(actuals):
        raise ValueError("Prediction and actual lists must be the same length.")
    errors = [abs(float(p) - float(a)) for p, a in zip(predictions, actuals)]
    if not errors:
        return 0.0
    return sum(errors) / len(errors)
