"""Shared pytest configuration."""

from __future__ import annotations

import os

# Allows Qt widget tests to run on headless CI agents and Linux containers.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
