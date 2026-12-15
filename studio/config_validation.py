"""Pure configuration policy helpers for ChronAura Studio (no I/O or runtime effects)."""

PCM_PRECISION_PAIRS = frozenset({
    (16, 16), (16, 24), (16, 32),
    (24, 24), (24, 32),
    (32, 32),
})


def pcm_precision_supported(valid_bits: object, container_bits: object) -> bool:
    """Whether the requested valid-bit/container combination is supported."""
    try:
        valid = int(valid_bits)
        container = int(container_bits)
    except (TypeError, ValueError):
        return False
    return (valid, container) in PCM_PRECISION_PAIRS


def canonical_profile(raw: str) -> str:
    """Normalize profile spelling without altering profile identity semantics."""
    return raw.strip().lower().replace("_", "-")
