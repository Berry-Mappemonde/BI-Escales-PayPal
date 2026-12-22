"""SEO-HEAD-EN: HTTP 404 for unknown SPA paths; EN-default share meta and lang."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as main
from app.middleware.security_headers import (
    HSTS_VALUE,
    REFERRER_POLICY,
    X_CONTENT_TYPE_OPTIONS,
    build_csp_enforced,
    build_csp_report_only,
    install_security_headers,
)

FORBIDDEN_HEAD = (
    "Pay Only If We Sail",
    "si nous partons",
    "Payez seulement si nous partons",
)

_REAL_INDEX = (Path(__file__).resolve().parents[2] / "frontend" / "index.html").read_text(encoding="utf-8")


def _client(monkeypatch, tmp_path) -> TestClient:
    dist = tmp_path / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text(_REAL_INDEX, encoding="utf-8")
    monkeypatch.setattr(main, "frontend_dist", lambda: dist)
    application = FastAPI()
    install_security_headers(application)
    main.attach_frontend(application)
    return TestClient(application)


def _assert_security_headers(response) -> None:
    assert response.headers.get("strict-transport-security") == HSTS_VALUE
    assert response.headers.get("x-content-type-options") == X_CONTENT_TYPE_OPTIONS
    assert response.headers.get("referrer-policy") == REFERRER_POLICY
    assert response.headers.get("content-security-policy") == build_csp_enforced()
    assert response.headers.get("content-security-policy-report-only") == build_csp_report_only()


def _assert_no_forbidden_head(html: str) -> None:
    for needle in FORBIDDEN_HEAD:
        assert needle not in html


def test_known_spa_paths_return_200(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    for path in (
        "/",
        "/?lang=fr",
        "/?paypal=return",
        "/escales/wishlists",
        "/projects/demo/onboarding",
        "/projects/demo/onboarding/return",
    ):
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 200, path
        assert '<div id="root">' in res.text
        _assert_security_headers(res)


def test_language_prefixes_still_redirect(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    home = client.get("/en", follow_redirects=False)
    assert home.status_code == 302
    assert home.headers["location"] == "/?lang=en"
    french = client.get("/fr", follow_redirects=False)
    assert french.status_code == 302
    assert french.headers["location"] == "/?lang=fr"
    landed = client.get("/fr")
    assert landed.status_code == 200
    assert '<html lang="fr">' in landed.text


def test_unknown_spa_path_returns_404_with_shell(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    res = client.get("/not-a-real-page-seo-head-en", follow_redirects=False)
    assert res.status_code == 404
    assert res.headers.get("location") is None
    assert res.headers["content-type"].startswith("text/html")
    assert '<div id="root">' in res.text
    _assert_security_headers(res)
    _assert_no_forbidden_head(res.text)
    head = client.head("/not-a-real-page-seo-head-en", follow_redirects=False)
    assert head.status_code == 404


def test_unknown_api_path_stays_json_404(monkeypatch, tmp_path):
    isolated = _client(monkeypatch, tmp_path)
    res = isolated.get("/api/not-a-route-seo-head-en", follow_redirects=False)
    assert res.status_code == 404
    assert res.headers.get("location") is None
    assert "text/html" not in (res.headers.get("content-type") or "")
    assert '<div id="root">' not in res.text

    live = TestClient(main.app)
    health = live.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    missing = live.get("/api/does-not-exist-seo-head-en", follow_redirects=False)
    assert missing.status_code == 404
    assert missing.headers.get("location") is None
    assert '<div id="root">' not in missing.text
    assert missing.json().get("detail")


@pytest.mark.parametrize(
    "path,lang,og_locale",
    [
        ("/", "en", "en_US"),
        ("/?lang=fr", "fr", "fr_FR"),
    ],
)
def test_share_meta_and_lang(path, lang, og_locale, monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    res = client.get(path)
    assert res.status_code == 200
    text = res.text
    assert f'<html lang="{lang}">' in text
    assert "Pay only when we arrive" in text
    assert f'property="og:locale" content="{og_locale}"' in text
    assert 'property="og:locale:alternate"' in text
    assert 'hreflang="en"' in text and 'hreflang="fr"' in text
    assert 'hreflang="x-default"' in text
    _assert_no_forbidden_head(text)


def test_unknown_path_keeps_en_default_meta(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    res = client.get("/does-not-exist-seo-meta")
    assert res.status_code == 404
    assert '<html lang="en">' in res.text
    assert "Pay only when we arrive" in res.text
    _assert_no_forbidden_head(res.text)


def test_root_serves_en_default_share_meta(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    res = client.get("/")
    assert res.status_code == 200
    text = res.text
    assert '<html lang="en">' in text
    assert "Pay only when we arrive" in text
    assert 'property="og:locale" content="en_US"' in text
    assert 'property="og:locale:alternate" content="fr_FR"' in text
    _assert_no_forbidden_head(text)
