"""Feature engineering helpers for kitchen analytics."""


def build_history_features(records: list[dict]) -> list[dict]:
    output: list[dict] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        item = dict(record)
        item.setdefault("day_of_week", item.get("day_of_week", 0))
        item.setdefault("value", item.get("value", item.get("actual_value", 0.0)))
        output.append(item)
    return output
