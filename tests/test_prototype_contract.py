from pathlib import Path


def test_prototype_uses_smashranking_api():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "https://smashranking-api.onrender.com" in html
    assert 'fetch("./data/player-index.json"' in html
    assert "getGlobalPlayerIndex()" in html


def test_prototype_exposes_loading_empty_and_unavailable_states():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "RECHERCHE EN COURS" in html
    assert "AUCUNE CORRESPONDANCE" in html
    assert "RECHERCHE INDISPONIBLE" in html
    assert "Index global et API indisponibles" in html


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


def test_player_search_has_accessible_live_suggestions():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert 'role="combobox"' in html
    assert 'role="listbox"' in html
    assert 'aria-autocomplete="list"' in html
    assert 'id="suggestions"' in html
    assert 'addEventListener("input", scheduleSuggestions)' in html


def test_player_search_debounces_and_cancels_stale_requests():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "setTimeout(() => loadSuggestions(query), 250)" in html
    assert "suggestionRequestId++" in html
    assert 'query.length < 2' in html


def test_player_suggestions_support_keyboard_selection():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert 'event.key === "ArrowDown"' in html
    assert 'event.key === "ArrowUp"' in html
    assert 'event.key === "Enter"' in html
    assert 'event.key === "Escape"' in html


def test_player_search_prefers_global_index_and_falls_back_to_configured_api():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert 'fetch("./data/player-index.json"' in html
    assert "getGlobalPlayerIndex()" in html
    assert "data.players" in html
    assert 'API_BASE + "/api/players?q="' in html
    assert "async function searchConfiguredPlayers(query)" in html
    assert 'source: "configured_roster"' in html
    assert "Index global momentanément indisponible" in html
    suggestions = html.split("async function loadSuggestions(query) {", 1)[1].split(
        "\nfunction scheduleSuggestions()", 1
    )[0]
    search = html.split("async function searchPlayers(query) {", 1)[1].split(
        "\nfunction addPlayer()", 1
    )[0]
    assert "await searchConfiguredPlayers(query)" in suggestions
    assert "await searchConfiguredPlayers(query)" in search
    assert "Index global et API indisponibles" in search


def test_global_player_index_is_published_by_collector_workflow():
    workflow = Path(".github/workflows/player-index-pilot.yml").read_text(encoding="utf-8")
    assert "collectors.export_player_search" in workflow
    assert "actions/configure-pages@v5" in workflow
    assert "actions/upload-pages-artifact@v3" in workflow
    assert "actions/deploy-pages@v4" in workflow


def test_trans_inclusive_brand_identity_is_visible_on_both_pages():
    index = Path("prototype/index.html").read_text(encoding="utf-8")
    review = Path("prototype/review.html").read_text(encoding="utf-8")
    for html in (index, review):
        assert "#5BCEFA" in html
        assert "#F5A9B8" in html
        assert "Les personnes trans ont toute leur place" in html
    assert 'aria-label="Drapeau transgenre"' in index
    assert "Fièrement inclusif" in index



def test_player_profile_displays_supermajor_match_and_character_summary():
    html = Path("prototype/index.html").read_text(encoding="utf-8")
    assert "player.supermajor_stats" in html
    assert "ACTIVITÉ SUPERMAJOR" in html
    assert "Matchs archivés" in html
    assert "sets</small>" in html


def test_player_index_workflow_restores_durable_supermajor_archives():
    workflow = Path(".github/workflows/player-index-pilot.yml").read_text(encoding="utf-8")
    assert "refs/heads/data-archives" in workflow
    assert "git archive FETCH_HEAD data/players" in workflow
    assert "--archives-dir data/players" in workflow


def test_supermajor_pilot_supports_derived_ids_without_verified_registry_entry():
    workflow = Path(".github/workflows/supermajor-player-pilot.yml").read_text(encoding="utf-8")
    assert "resolve_supermajor_player_id" in workflow
    assert "supermajor_player_id=supermajor_player_id" in workflow
    assert "load_verified_links().get" in workflow
    assert '--year "$YEAR"' in workflow
    assert "Supermajor player collection pilot" in workflow
