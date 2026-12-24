# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures for golden-model pytest."""

import sys
from pathlib import Path

import pytest

_TEST_DIR = Path(__file__).resolve().parents[1]
_ROOT = _TEST_DIR.parent
for path in (_ROOT, _TEST_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from host import GoldenHost


@pytest.fixture
def host():
    h = GoldenHost()
    h.reset()
    return h
