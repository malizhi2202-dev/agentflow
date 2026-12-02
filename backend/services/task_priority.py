"""Canonical five-level task priority with a compatible integer score."""

PRIORITY_LEVELS: tuple[str, ...] = ("urgent", "high", "medium", "low", "none")
PRIORITY_DISPLAY_ORDER: tuple[str, ...] = ("urgent", "high", "medium", "low", "none")

# The old API stores an integer in [0, 100]. These representatives keep the
# previous high/normal/low buckets meaningful for legacy clients. `none` uses
# the old default score so older clients still see an ordinary numeric value.
PRIORITY_SCORE_BY_LEVEL: dict[str, int] = {
    "urgent": 100,
    "high": 80,
    "medium": 50,
    "low": 20,
    "none": 50,
}


def validate_priority_level(value: object) -> str:
    if not isinstance(value, str) or value not in PRIORITY_LEVELS:
        raise ValueError("priority_level 必须是 urgent、high、medium、low 或 none")
    return value


def validate_priority_score(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("优先级必须是 0 到 100 的整数")
    try:
        score = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("优先级必须是 0 到 100 的整数") from exc
    if isinstance(value, float) and value != score:
        raise ValueError("优先级必须是 0 到 100 的整数")
    if score < 0 or score > 100:
        raise ValueError("优先级必须是 0 到 100 的整数")
    return score


def priority_level_from_score(score: int) -> str:
    if score >= 70:
        return "high"
    if score >= 30:
        return "medium"
    return "low"


def priority_score_for_level(level: str) -> int:
    return PRIORITY_SCORE_BY_LEVEL[validate_priority_level(level)]
