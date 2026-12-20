"""Targeted tests for Step 5B.6 static asset cache invalidation."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from backend.main import app


def test_index_serves_versioned_static_assets() -> None:
    client = TestClient(app)
    res = client.get("/")
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "no-cache"

    css_match = re.search(r'href="/static/styles\.css\?v=([0-9a-f]{10})"', res.text)
    js_match = re.search(r'src="/static/app\.js\?v=([0-9a-f]{10})"', res.text)
    assert css_match is not None, "styles.css must include a 10-char SHA-256 ?v= cache-buster"
    assert js_match is not None, "app.js must include a 10-char SHA-256 ?v= cache-buster"

    css_res = client.get(f"/static/styles.css?v={css_match.group(1)}")
    js_res = client.get(f"/static/app.js?v={js_match.group(1)}")
    assert css_res.status_code == 200
    assert js_res.status_code == 200
    assert ":root" in css_res.text
    assert "renderAnalysis" in js_res.text


def test_unversioned_static_routes_preserved() -> None:
    client = TestClient(app)
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200
