"""Yield prediction utilities for planned vs actual output."""


def predict_yield(planned: float, observed: float | None = None) -> float:
    if planned is None:
        planned = 0.0
    planned = float(planned)
    if observed is None:
        return max(0.0, planned)
    return max(0.0, float(observed))
