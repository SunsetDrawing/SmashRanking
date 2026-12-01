from analysis.event_qualification import qualify_event_for_review


def test_singles_name_is_only_a_candidate():
    result = qualify_event_for_review("Ultimate Singles", "Local Weekly", 100, 200)
    assert result["format_label"] == "singles"
    assert result["review_disposition"] == "review_singles_candidate"
    assert result["ranking_approved"] == "no"


def test_clear_non_singles_format_is_not_a_singles_candidate():
    result = qualify_event_for_review("Ultimate Doubles", "Local Weekly", 100, 200)
    assert result["review_disposition"] == "exclude_non_singles_candidate"
    assert result["ranking_approved"] == "no"


def test_unknown_format_stays_in_manual_review():
    result = qualify_event_for_review("Super Smash Bros. Ultimate", "Local Weekly", 100, 200)
    assert result["review_disposition"] == "review_unknown_format"


def test_tournament_flags_take_precedence():
    result = qualify_event_for_review("Ultimate Singles", "Canceled Local Major", 100, 200)
    assert result["review_disposition"] == "review_tournament"
    assert "cancellation_name" in result["tournament_flags"]
