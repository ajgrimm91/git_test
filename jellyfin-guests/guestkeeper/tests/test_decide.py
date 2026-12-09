from datetime import datetime, timedelta, timezone

from guestkeeper.cleanup import WatchState, decide
from guestkeeper.common import only_guests_requested, parse_dt, sign, verify

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)
d = lambda days: NOW - timedelta(days=days)


def test_watched_kept_until_7_days():
    assert not decide(d(20), [WatchState(True, d(6))], NOW)[0]
    assert decide(d(20), [WatchState(True, d(7))], NOW)[0]


def test_unwatched_removed_after_30_days():
    assert not decide(d(29), [], NOW)[0]
    assert decide(d(30), [], NOW)[0]


def test_partial_watch_resets_30_day_clock():
    assert not decide(d(40), [WatchState(False, d(10))], NOW)[0]
    assert decide(d(80), [WatchState(False, d(31))], NOW)[0]


def test_any_requester_finishing_starts_7_day_clock():
    assert decide(d(10), [WatchState(False, d(1)), WatchState(True, d(8))], NOW)[0]


def test_non_guest_request_protects_media():
    reqs = [{"requestedBy": {"jellyfinUserId": "g"}}, {"requestedBy": {"jellyfinUserId": "me"}}]
    assert not only_guests_requested(reqs, {"g"})
    assert only_guests_requested(reqs[:1], {"g"})


def test_parse_jellyfin_dates():
    assert parse_dt("2026-12-01T10:00:00.1234567Z") == datetime(2026, 12, 1, 10, 0, 0, 123456, tzinfo=timezone.utc)


def test_signed_links():
    assert verify("s", 42, sign("s", 42))
    assert not verify("s", 43, sign("s", 42))
