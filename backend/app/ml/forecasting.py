"""Demand forecasting utilities for kitchen ingredients and dishes."""


def moving_average_forecast(history: list[float], window: int = 7) -> float:
    if not history:
        return 0.0
    values = []
    for item in history:
        if isinstance(item, dict):
            values.append(float(item.get("value", item.get("actual_value", 0.0))))
        else:
            values.append(float(item))
    if not values:
        return 0.0
    if window <= 0:
        window = len(values)
    window = min(window, len(values))
    return sum(values[-window:]) / window
