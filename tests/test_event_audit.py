from analysis.event_audit import classify_event, tournament_flags


def test_classifies_common_formats_conservatively():
    assert classify_event("Ultimate Singles") == "singles"
    assert classify_event("Smash Ultimate Doubles") == "doubles"
    assert classify_event("Squad Strike") == "squad_strike"
    assert classify_event("Ultimate Redemption Bracket") == "redemption"
    assert classify_event("Waiting List") == "waiting_list"
    assert classify_event("Super Smash Bros. Ultimate") == "unknown"


def test_specific_format_takes_precedence():
    assert classify_event("Ultimate Singles Ladder") == "ladder"
    assert classify_event("Ultimate Singles Amateur Bracket") == "amateur"


def test_tournament_flags_are_review_only():
    flags = tournament_flags("**CANCELED** Local Major", 100, 200)
    assert "cancellation_name" in flags
    assert tournament_flags("Long Online Series", 0, 15 * 86400) == ["duration_over_14_days"]
    assert "missing_date" in tournament_flags("Unknown dates", None, 200)
