def hit_rate(retrieved_sources: list[str], expected: list[str]) -> float:
    """1.0 if any expected source was retrieved."""
    return float(any(e in retrieved_sources for e in expected))


def mrr(retrieved_sources: list[str], expected: list[str]) -> float:
    for i, s in enumerate(retrieved_sources, 1):
        if s in expected:
            return 1.0 / i
    return 0.0
