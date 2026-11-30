from pathlib import Path


def test_prototype_uses_smashranking_api():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "https://smashranking-api.onrender.com" in html
    assert '"/api/players?q="' in html
    assert "fetch(API_BASE +" in html


def test_prototype_exposes_loading_empty_and_unavailable_states():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "RECHERCHE EN COURS" in html
    assert "AUCUNE CORRESPONDANCE" in html
    assert "API TEMPORAIREMENT INDISPONIBLE" in html


def test_prototype_does_not_claim_search_is_simulated():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "Les recherches sont simulées" not in html
    assert "API connectée." in html


def test_prototype_escapes_values_before_inserting_them_into_html():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "function escapeHTML(value)" in html
    assert "replace(/[" in html
    assert "']/g" in html
