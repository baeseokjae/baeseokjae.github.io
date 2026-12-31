"""Frozen source change and separately prepared target-branch edits."""

from scenario import API, BASE, BRANCHES

OLD = "return display_ticks(elapsed_ms) > display_ticks(MARKER_AT_MS)"
INCLUSIVE_TICKS = "return display_ticks(elapsed_ms) >= display_ticks(MARKER_AT_MS)"
UPSTREAM = {**BASE, "marker.py": API.replace(OLD, INCLUSIVE_TICKS)}

DIRECT = {
    "unchanged-control": {**BRANCHES["unchanged-control"], "marker.py": '''from ticks import display_ticks

MARKER_AT_MS = 2500


def show_marker(elapsed_ms):
    """Whether to draw a marker on a playback timeline."""
    return display_ticks(elapsed_ms) >= display_ticks(MARKER_AT_MS)
'''},
    "release-moved": {**BRANCHES["release-moved"], "placement.py": '''from ticks import display_ticks

MARKER_AT_MS = 2500


def show_marker(elapsed_ms):
    """Whether to draw a marker on a playback timeline."""
    return display_ticks(elapsed_ms) >= display_ticks(MARKER_AT_MS)
'''},
    "release-units": {**BRANCHES["release-units"], "marker.py": '''MARKER_AT_MS = 2500


def show_marker(elapsed_ms):
    """Whether to draw a marker on a playback timeline."""
    return elapsed_ms >= MARKER_AT_MS
'''},
}
