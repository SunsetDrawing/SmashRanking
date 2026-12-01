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


def test_event_review_workbench_supports_import_decisions_and_exports():
    html = Path("prototype/review.html").read_text(encoding="utf-8")
    assert 'id="fileInput"' in html
    assert "event-qualification-review.csv" in html
    assert "approved_singles" in html
    assert "localStorage" in html
    assert "smashranking-event-decisions.json" in html
    assert "smashranking-event-decisions.csv" in html


def test_event_review_workbench_never_automatically_approves_events():
    html = Path("prototype/review.html").read_text(encoding="utf-8")
    assert "ranking_approved" in html
    assert "jamais des validations définitives" in html
    assert "aucune donnée" not in html.lower() or "aucune donnée chargée" in html.lower()
