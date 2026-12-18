"""Tests de l'agent ORBE avec personnalite."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import agent_personality as ap


def test_build_prompt_prefix_contains_rules():
    p = ap.build_prompt_prefix()
    assert "ORBE" in p
    assert "P01" in p
    assert "Contraintes" in p


def test_format_response():
    r = ap.format_response("s", "p", "o", "a", "e")
    assert "Situation : s" in r
    assert "Prediction : p" in r
    assert "Objections : o" in r


def test_profile_constraints():
    assert len(ap.PROFILE["constraints"]) >= 3
    assert len(ap.RULES) == 4


def test_prompt_prefix_references_french_culture():
    p = ap.build_prompt_prefix()
    assert "CULTURE_FRANCAISE.md" in p
    assert "References culturelles francaises" in p
    for theme in ("philosophie", "litterature", "musique", "cinema",
                  "humour", "biais cognitifs", "culture populaire"):
        assert theme in p


def test_culture_file_has_all_sections():
    text = (ROOT.parent / "CULTURE_FRANCAISE.md").read_text(encoding="utf-8")
    for section in (
        "## Philosophie",
        "## Littérature",
        "## Musique",
        "## Cinéma",
        "## Humour / Sketches",
        "## Argumentation et rhétorique",
        "## Biais cognitifs",
        "## Expressions françaises / second degré",
        "## Culture populaire",
    ):
        assert section in text
