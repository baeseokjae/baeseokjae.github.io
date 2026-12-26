"""Runtime configuration for the order service."""

DEFAULTS = {
    "retries": 3,
    "timeout_seconds": 30,
    "tax_rate": 0.2,
    "strict_validation": True,
}


def load(overrides=None):
    """Return a config dict; unknown override keys are ignored."""
    values = dict(DEFAULTS)
    for key, value in (overrides or {}).items():
        if key in values:
            values[key] = value
    return values
