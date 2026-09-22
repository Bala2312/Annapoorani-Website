def calculate_variance(planned: float, actual: float) -> float:
    return actual - planned


def calculate_waste_ratio(actual: float, planned: float) -> float:
    if planned == 0:
        return 0.0
    return (planned - actual) / planned
