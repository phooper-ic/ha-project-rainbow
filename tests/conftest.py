"""Make the integration's HA-free modules importable on their own.

poster, messages, encoders and ipp don't import Home Assistant, so these tests
import them as top-level modules and don't need HA installed.
"""

import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "project_rainbow"
# Appended, not prepended: the package has HA platform files called time.py and
# select.py, which must not shadow the standard library modules.
sys.path.append(str(PACKAGE_DIR))

try:  # Home Assistant tests (tests/ha) run only where the HA test harness is installed.
    import pytest_homeassistant_custom_component  # noqa: F401

    pytest_plugins = "pytest_homeassistant_custom_component"
except ImportError:
    collect_ignore = ["ha"]
