"""Pytest fixtures for the gate tests. Helpers live in gatelib.py."""
from __future__ import annotations

import pytest

from gatelib import Gate, build_vcheck


@pytest.fixture(scope="session")
def gate() -> Gate:
    return Gate(build_vcheck())
