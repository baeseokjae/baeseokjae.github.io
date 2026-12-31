"""Small, fixed Python sources for an offline Git experiment."""

API = '''from ticks import display_ticks

MARKER_AT_MS = 2500


def show_marker(elapsed_ms):
    """Whether to draw a marker on a playback timeline."""
    return display_ticks(elapsed_ms) > display_ticks(MARKER_AT_MS)
'''
TICKS_MS = '''def display_ticks(ms):
    return ms
'''
TICKS_SECONDS = '''def display_ticks(ms):
    # Display labels show whole seconds; the public API still accepts ms.
    return ms // 1000
'''
SHIM = '''# Keep the same public import path for callers of this branch.
from placement import show_marker
'''
BASE = {"marker.py": API, "ticks.py": TICKS_MS}
BRANCHES = {
    "unchanged-control": BASE,
    "release-moved": {**BASE, "marker.py": SHIM, "placement.py": API},
    "release-units": {**BASE, "ticks.py": TICKS_SECONDS},
}
