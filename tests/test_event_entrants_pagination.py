import pytest

from collectors.event_entrants import collect_paginated_events


def make_user(page, total, nodes):
    return {
        "events": {
            "pageInfo": {"page": page, "total": total},
            "nodes": nodes,
        }
    }


def test_retries_underfilled_page_and_completes_collection():
    first = make_user(1, 3, [{"id": "1"}])
    responses = {
        1: [make_user(1, 3, [{"id": "1"}, {"id": "2"}])],
        2: [make_user(2, 3, [{"id": "3"}])],
    }
    calls = []

    def request_page(_session, page, _user_id):
        calls.append(page)
        return responses[page].pop(0)

    result = collect_paginated_events(
        session=None,
        user_id="123",
        first_user=first,
        total_events=3,
        total_pages=2,
        request_page_fn=request_page,
        per_page=2,
        max_attempts=2,
        sleep_fn=lambda _seconds: None,
    )

    assert set(result) == {"1", "2", "3"}
    assert calls == [1, 2]


def test_fails_with_page_diagnostic_after_retry_limit():
    first = make_user(1, 3, [{"id": "1"}, {"id": "2"}])

    def request_page(_session, page, _user_id):
        assert page == 2
        return make_user(2, 3, [])

    with pytest.raises(RuntimeError, match=r"Page 2 toujours incomplète.*0/1"):
        collect_paginated_events(
            session=None,
            user_id="123",
            first_user=first,
            total_events=3,
            total_pages=2,
            request_page_fn=request_page,
            per_page=2,
            max_attempts=2,
            sleep_fn=lambda _seconds: None,
        )


def test_rejects_duplicate_event_ids_across_pages():
    first = make_user(1, 3, [{"id": "1"}, {"id": "2"}])

    def request_page(_session, page, _user_id):
        assert page == 2
        return make_user(2, 3, [{"id": "2"}])

    with pytest.raises(RuntimeError, match=r"3 événements uniques|2/3 événements uniques"):
        collect_paginated_events(
            session=None,
            user_id="123",
            first_user=first,
            total_events=3,
            total_pages=2,
            request_page_fn=request_page,
            per_page=2,
            max_attempts=1,
            sleep_fn=lambda _seconds: None,
        )
