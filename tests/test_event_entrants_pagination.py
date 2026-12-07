import pytest

from collectors.event_entrants import collect_paginated_events


def make_user(page, total, nodes):
    return {
        "events": {
            "pageInfo": {"page": page, "total": total},
            "nodes": nodes,
        }
    }


def test_continues_after_short_page_and_accepts_shifted_final_page():
    first = make_user(1, 5, [{"id": "1"}, {"id": "2"}])

    def request_page(_session, page, _user_id, per_page):
        assert per_page == 2
        if page == 2:
            return make_user(2, 5, [{"id": "3"}])
        if page == 3:
            # The final page can contain one extra item when the API's
            # offset sequence shifts after an underfilled earlier page.
            return make_user(3, 5, [{"id": "4"}, {"id": "5"}])
        raise AssertionError(f"Unexpected page: {page}")

    events, metadata = collect_paginated_events(
        session=None,
        user_id="123",
        first_user=first,
        total_events=5,
        total_pages=3,
        request_page_fn=request_page,
        per_page=2,
        max_attempts=1,
        sleep_fn=lambda _seconds: None,
        fallback_page_sizes=(),
        allow_partial=True,
        return_metadata=True,
    )

    assert set(events) == {"1", "2", "3", "4", "5"}
    assert metadata["complete"] is True
    assert metadata["retrieved_event_count"] == 5
    assert metadata["missing_event_count"] == 0


def test_retries_underfilled_page_and_completes_collection():
    first = make_user(1, 3, [{"id": "1"}])
    responses = {
        1: [make_user(1, 3, [{"id": "1"}, {"id": "2"}])],
        2: [make_user(2, 3, [{"id": "3"}])],
    }
    calls = []

    def request_page(_session, page, _user_id, _per_page=50):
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

    def request_page(_session, page, _user_id, _per_page=50):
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
            fallback_page_sizes=(),
        )


def test_rejects_duplicate_event_ids_across_pages():
    first = make_user(1, 3, [{"id": "1"}, {"id": "2"}])

    def request_page(_session, page, _user_id, _per_page=50):
        assert page == 2
        return make_user(2, 3, [{"id": "2"}])

    with pytest.raises(RuntimeError, match=r"Doublons détectés entre les pages"):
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
            fallback_page_sizes=(),
        )

def test_restarts_full_collection_with_smaller_page_size_after_underfilled_page():
    first = make_user(1, 4, [{"id": "1"}, {"id": "2"}])
    calls = []

    def request_page(_session, page, _user_id, per_page):
        calls.append((per_page, page))
        if per_page == 2:
            if page == 2:
                return make_user(2, 4, [{"id": "3"}])
            return make_user(page, 4, [])
        if per_page == 1:
            return make_user(page, 4, [{"id": str(page)}])
        raise AssertionError(f"Unexpected page size: {per_page}")

    result = collect_paginated_events(
        session=None,
        user_id="123",
        first_user=first,
        total_events=4,
        total_pages=2,
        request_page_fn=request_page,
        per_page=2,
        max_attempts=1,
        sleep_fn=lambda _seconds: None,
        fallback_page_sizes=(1,),
    )

    assert set(result) == {"1", "2", "3", "4"}
    assert calls == [(2, 2), (1, 1), (1, 2), (1, 3), (1, 4)]


def test_rejects_page_info_with_unexpected_page_size():
    first = {
        "events": {
            "pageInfo": {"page": 1, "total": 2, "perPage": 99},
            "nodes": [{"id": "1"}, {"id": "2"}],
        }
    }

    with pytest.raises(RuntimeError, match="Taille de page incorrecte"):
        collect_paginated_events(
            session=None,
            user_id="123",
            first_user=first,
            total_events=2,
            total_pages=1,
            per_page=2,
            max_attempts=1,
            fallback_page_sizes=(),
            sleep_fn=lambda _seconds: None,
        )




def test_returns_best_partial_collection_with_explicit_metadata():
    first = make_user(1, 4, [{"id": "1"}, {"id": "2"}])

    def request_page(_session, page, _user_id, per_page):
        if per_page == 2:
            return make_user(2, 4, [{"id": "3"}])
        if per_page == 1:
            return make_user(page, 4, [] if page == 2 else [{"id": str(page)}])
        raise AssertionError(f"Unexpected page size: {per_page}")

    events, metadata = collect_paginated_events(
        session=None,
        user_id="123",
        first_user=first,
        total_events=4,
        total_pages=2,
        request_page_fn=request_page,
        per_page=2,
        max_attempts=1,
        sleep_fn=lambda _seconds: None,
        fallback_page_sizes=(1,),
        allow_partial=True,
        return_metadata=True,
    )

    assert set(events) == {"1", "2", "3"}
    assert metadata["complete"] is False
    assert metadata["expected_event_count"] == 4
    assert metadata["retrieved_event_count"] == 3
    assert metadata["missing_event_count"] == 1
    assert metadata["page_size"] == 2
    assert len(metadata["pagination_errors"]) == 2

def test_recovers_missing_slot_with_single_item_probes():
    first = make_user(1, 4, [{"id": "1"}, {"id": "2"}])
    calls = []

    def request_page(_session, page, _user_id, per_page):
        calls.append((per_page, page))
        if per_page == 2:
            assert page == 2
            return make_user(2, 4, [{"id": "3"}])
        if per_page == 1:
            if page == 3:
                return make_user(3, 4, [{"id": "3"}])
            if page == 4:
                return make_user(4, 4, [{"id": "4"}])
        raise AssertionError(f"Unexpected request: per_page={per_page}, page={page}")

    events, metadata = collect_paginated_events(
        session=None,
        user_id="123",
        first_user=first,
        total_events=4,
        total_pages=2,
        request_page_fn=request_page,
        per_page=2,
        max_attempts=1,
        sleep_fn=lambda _seconds: None,
        fallback_page_sizes=(),
        allow_partial=True,
        return_metadata=True,
    )

    assert set(events) == {"1", "2", "3", "4"}
    assert metadata["complete"] is True
    assert metadata["retrieved_event_count"] == 4
    assert metadata["missing_event_count"] == 0
    assert metadata["page_size"] == 1
    assert metadata["pagination_errors"] == []
    assert len(metadata["pagination_warnings"]) == 1
    assert calls == [(2, 2), (1, 3), (1, 4)]

