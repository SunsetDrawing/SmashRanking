import pytest

from ranking.audit_participants import audit_participant_counts


def test_audit_reports_matching_and_mismatching_counts():
    startgg = [
        {"eventId": "1", "tournament": "Major", "event": "Singles", "numEntrants": 162},
        {"eventId": "2", "tournament": "Regional", "event": "Singles", "numEntrants": 64},
    ]
    supermajor = [
        {"startgg_event_id": "1", "event": {"num_entrants": 152, "event_status": "COMPLETE"}},
        {"startgg_event_id": "2", "event": {"num_entrants": 64, "event_status": "COMPLETE"}},
    ]

    rows = audit_participant_counts(startgg, supermajor)

    assert rows[0]["status"] == "COUNT_MISMATCH"
    assert rows[0]["delta_startgg_minus_supermajor"] == 10
    assert rows[1]["status"] == "MATCH"
    assert rows[1]["delta_startgg_minus_supermajor"] == 0


def test_audit_reports_missing_supermajor_event_and_missing_counts():
    rows = audit_participant_counts(
        [
            {"eventId": "1", "numEntrants": 20},
            {"eventId": "2", "numEntrants": None},
        ],
        [
            {"startgg_event_id": "2", "event": {"num_entrants": None}},
        ],
    )

    assert rows[0]["status"] == "SUPERMAJOR_MISSING"
    assert rows[1]["status"] == "BOTH_COUNTS_MISSING"


@pytest.mark.parametrize(
    ("startgg", "supermajor", "message"),
    [
        ([{"event": "Missing ID"}], [], "missing eventId"),
        ([{"eventId": "1"}, {"eventId": "1"}], [], "Duplicate Start.gg"),
        ([], [{"event": {}}], "missing startgg_event_id"),
        ([], [{"startgg_event_id": "1"}, {"startgg_event_id": "1"}], "Duplicate Supermajor"),
    ],
)
def test_audit_rejects_invalid_or_duplicate_event_ids(startgg, supermajor, message):
    with pytest.raises(ValueError, match=message):
        audit_participant_counts(startgg, supermajor)


@pytest.mark.parametrize("value", [-1, 1.5, True, "32"])
def test_audit_rejects_invalid_participant_counts(value):
    with pytest.raises(ValueError, match="Invalid Start.gg participant count"):
        audit_participant_counts(
            [{"eventId": "1", "numEntrants": value}],
            [],
        )
