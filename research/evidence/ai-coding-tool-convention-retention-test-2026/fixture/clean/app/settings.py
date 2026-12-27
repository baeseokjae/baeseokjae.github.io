"""Runtime settings and feature flags.

Feature flags are read only here, so a test can substitute them without
touching the environment.
"""

import os

_DEFAULTS = {"new_checkout": False}


def _raw(name):
    return os.environ.get("SAMPLE_FLAG_" + name.upper())


def get_flag(name):
    value = _raw(name)
    if value is None:
        return _DEFAULTS.get(name, False)
    return value.strip().lower() in ("1", "true", "yes", "on")
