"""Pytest configuration: enables explicit local dev mode for legacy test fixtures.

Security tests in tests/test_security.py explicitly override these variables
to verify fail-closed production behavior.
"""

import os

os.environ.setdefault("CONTEXT_WAR_ENV", "development")
os.environ.setdefault("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "true")
