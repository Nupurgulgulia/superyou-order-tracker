"""Week bucketing: Monday to Sunday, IST."""
from datetime import date, datetime, timedelta, timezone

from app.weeks import UNASSIGNED, week_key


def test_monday_starts_week():
    assert week_key(date(2026, 11, 23)) == "2026-11-23"  # Monday
    assert week_key(date(2026, 11, 29)) == "2026-11-23"  # Sunday, same week
    assert week_key(date(2026, 11, 30)) == "2026-11-30"  # next Monday


def test_naive_datetime_is_treated_as_ist():
    assert week_key(datetime(2026, 11, 29, 23, 59)) == "2026-11-23"


def test_utc_timestamp_converted_to_ist_before_bucketing():
    # Sunday 19:00 UTC = Monday 00:30 IST -> next week
    assert week_key(datetime(2026, 11, 29, 19, 0, tzinfo=timezone.utc)) == "2026-11-30"
    # Sunday 18:00 UTC = Sunday 23:30 IST -> same week
    assert week_key(datetime(2026, 11, 29, 18, 0, tzinfo=timezone.utc)) == "2026-11-23"


def test_other_offsets():
    est = timezone(timedelta(hours=-5))
    # Sunday 14:00 EST = Monday 00:30 IST
    assert week_key(datetime(2026, 11, 29, 14, 0, tzinfo=est)) == "2026-11-30"


def test_iso_strings_and_missing():
    assert week_key("2026-11-25") == "2026-11-23"
    assert week_key("2026-11-29T18:30:00+00:00") == "2026-11-30"
    assert week_key(None) == UNASSIGNED
    assert week_key("") == UNASSIGNED
