"""Registers the HTTP-layer fixtures (kept out of tests/conftest.py)."""

pytest_plugins = ["tests.api_support", "tests.queue_support"]
