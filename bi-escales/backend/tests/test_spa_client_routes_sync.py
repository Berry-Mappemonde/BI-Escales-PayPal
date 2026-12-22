"""Keep backend known SPA paths aligned with frontend Root.tsx."""
from __future__ import annotations

from pathlib import Path

from app.main import is_known_spa_path


def test_root_tsx_documents_backend_known_paths():
    root = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "Root.tsx").read_text(encoding="utf-8")
    assert "is_known_spa_path" in root
    assert "/escales/wishlists" in root
    assert "projects" in root and "onboarding" in root


def test_known_spa_paths_match_root_routes():
    assert is_known_spa_path("")
    assert is_known_spa_path("/")
    assert is_known_spa_path("escales/wishlists")
    assert is_known_spa_path("/escales/wishlists")
    assert is_known_spa_path("projects/demo/onboarding")
    assert is_known_spa_path("/projects/demo/onboarding/return")
    assert not is_known_spa_path("not-a-real-page")
    assert not is_known_spa_path("en")
    assert not is_known_spa_path("fr")
