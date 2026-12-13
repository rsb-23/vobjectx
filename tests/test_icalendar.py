import datetime as dt
import re
import zoneinfo
from random import sample

import pytest
from dateutil import tz
from dateutil.rrule import MONTHLY, WEEKLY, rrule, rruleset
from dateutil.tz import tzical

from vobjectx import new_from_behavior, read_one
from vobjectx.base import Component, text_line_to_content_line
from vobjectx.datatypes import Period
from vobjectx.exceptions import ValidateError
from vobjectx.icalendar import (
    RecurringComponent,
    TimezoneComponent,
    VCalendar2_0,
    delta_to_offset,
    parse_dtstart,
    string_to_text_values,
    to_string,
)
from vobjectx.patterns import line_re, patterns
from vobjectx.registry import TzidRegistry

from .common import TEST_FILE_DIR, UTC_TZ, _make_cal, get_test_file, two_hours


def test_parse_dtstart():
    """Should take a content line and return a datetime object."""
    assert parse_dtstart(text_line_to_content_line("DTSTART:20060509T000000")) == dt.datetime(  # inline
        2006, 5, 9, 0, 0
    )


def test_regexes():
    """Test regex patterns"""
    assert re.findall(patterns["name"], "12foo-bar:yay") == ["12foo-bar", "yay"]
    assert re.findall(patterns["safe_char"], 'a;b"*,cd') == ["a", "b", "*", "c", "d"]
    assert re.findall(patterns["qsafe_char"], 'a;b"*,cd') == ["a", ";", "b", "*", ",", "c", "d"]
    # fmt:off
    assert re.findall(
        patterns["param_value"], '"quoted";not-quoted;start"after-illegal-quote', re.VERBOSE  # inline
    ) == ['"quoted"', "", "not-quoted", "", "start", "", "after-illegal-quote", ""]
    # fmt:on

    match = line_re.match('TEST;ALTREP="http://www.wiz.org":value:;"')
    assert match.group("value") == 'value:;"'
    assert match.group("name") == "TEST"
    assert match.group("params") == ';ALTREP="http://www.wiz.org"'


def test_string_to_text_values():
    """Test string lists"""
    assert string_to_text_values("") == [""]
    assert string_to_text_values("abcd,efgh") == ["abcd", "efgh"]


def test_string_to_period():
    """Test datetime strings"""
    assert Period("19970101T180000Z/19970102T070000Z").value == (
        dt.datetime(1997, 1, 1, 18, 0, tzinfo=UTC_TZ),
        dt.datetime(1997, 1, 2, 7, 0, tzinfo=UTC_TZ),
    )

    assert Period("19970101T180000Z/PT1H").value == (
        dt.datetime(1997, 1, 1, 18, 0, tzinfo=UTC_TZ),
        dt.timedelta(0, 3600),
    )


def test_timedelta_to_string():
    """Test timedelta strings"""
    assert to_string(two_hours) == "PT2H"
    assert to_string(dt.timedelta(minutes=20)) == "PT20M"


def test_delta_to_offset():
    """Test delta_to_offset() function."""

    # Sydney
    delta = dt.timedelta(hours=10)
    assert delta_to_offset(delta) == "+1000"

    # New York
    delta = dt.timedelta(hours=-5)
    assert delta_to_offset(delta) == "-0500"

    # Adelaide (see https://github.com/py-vobject/vobject/pull/12)
    delta = dt.timedelta(hours=9, minutes=30)
    assert delta_to_offset(delta) == "+0930"


@pytest.mark.parametrize(
    ("seconds", "encoded"), [(1234, "+002034"), (-2670, "-004430"), (-1, "-000001"), (3600, "+0100"), (0, "+0000")]
)
def test_generated_vtimezone_preserves_offset_seconds(seconds, encoded):
    offset = dt.timedelta(seconds=seconds)
    assert delta_to_offset(offset) == encoded
    # Use the recorded offsets of historical local mean times as fixed rules.
    zone = TimezoneComponent(tzinfo=tz.tzoffset("Historical offset", seconds))
    wire = zone.serialize()
    assert f"TZOFFSETTO:{encoded}" in wire
    assert f"TZOFFSETFROM:{encoded}" in wire
    assert zone.tzinfo.utcoffset(dt.datetime(1905, 1, 1)) == offset


@pytest.mark.parametrize("offset", [dt.timedelta(days=1), dt.timedelta(microseconds=-1)])
def test_unrepresentable_offset_is_rejected(offset):
    with pytest.raises(ValueError, match="UTC-OFFSET"):
        delta_to_offset(offset)


def test_vtimezone_creation():
    """Test timezones"""
    tzs = tzical(f"{TEST_FILE_DIR}/timezones.ics")
    pacific = TimezoneComponent(tzs.get("US/Pacific"))
    assert str(pacific) == "<VTIMEZONE | <TZID{}US/Pacific>>"
    santiago = TimezoneComponent(tzs.get("Santiago"))
    assert str(santiago) == "<VTIMEZONE | <TZID{}Santiago>>"
    for year in range(2001, 2010):
        for month in (2, 9):
            _dt = dt.datetime(year, month, 15, tzinfo=tzs.get("Santiago"))
            assert _dt.replace(tzinfo=tzs.get("Santiago")) == _dt


def test_timezone_serializing():
    """Serializing with timezones test"""
    tzs = tzical(f"{TEST_FILE_DIR}/timezones.ics")
    pacific = tzs.get("US/Pacific")
    cal = Component("VCALENDAR")
    cal.set_behavior(VCalendar2_0)
    ev = cal.add("vevent")
    ev.add("dtstart").value = dt.datetime(2005, 10, 12, 9, tzinfo=pacific)
    evruleset = rruleset()
    evruleset.rrule(rrule(WEEKLY, interval=2, byweekday=[2, 4], until=dt.datetime(2005, 12, 15, 9)))
    evruleset.rrule(rrule(MONTHLY, bymonthday=[-1, -5]))
    evruleset.exdate(dt.datetime(2005, 10, 14, 9, tzinfo=pacific))
    ev.rruleset = evruleset
    ev.add("duration").value = dt.timedelta(hours=1)

    apple = tzs.get("America/Montreal")
    ev.dtstart.value = dt.datetime(2005, 10, 12, 9, tzinfo=apple)


def test_zoneinfo_timezone_serializing():
    """Serializing with timezones from zoneinfo test"""

    TzidRegistry.reset()  # Start with clean registry

    eastern = zoneinfo.ZoneInfo("US/Eastern")
    cal = Component("VCALENDAR")
    cal.set_behavior(VCalendar2_0)
    ev = cal.add("vevent")
    ev.add("dtstart").value = dt.datetime(2008, 10, 12, 9, tzinfo=eastern)
    serialized = cal.serialize()

    expected_vtimezone = get_test_file("tz_us_eastern.ics")
    assert expected_vtimezone.replace("\r\n", "\n") in serialized.replace("\r\n", "\n")

    # Randomly test k zones (just looking for no errors)
    for tzname in sample(list(zoneinfo.available_timezones()), k=50):
        tz = TimezoneComponent(tzinfo=zoneinfo.ZoneInfo(tzname))
        tz.serialize()

    # Clear registry to avoid test conflict
    TzidRegistry.reset()


def _add_tags(comp, uid, dtstamp, dtstart, dtend):
    comp.add("uid").value = uid
    comp.add("dtstamp").value = dtstamp
    comp.add("dtstart").value = dtstart
    comp.add("dtend").value = dtend


def test_free_busy():
    """Test freebusy components"""
    test_cal = get_test_file("freebusy.ics")

    vfb = new_from_behavior("VFREEBUSY")
    _add_tags(
        vfb,
        uid="test",
        dtstamp=dt.datetime(2006, 2, 15, 0, tzinfo=UTC_TZ),
        dtstart=dt.datetime(2006, 2, 16, 1, tzinfo=UTC_TZ),
        dtend=None,
    )
    vfb.dtend.value = vfb.dtstart.value + two_hours
    vfb.add("freebusy").value = [(vfb.dtstart.value, two_hours / 2)]
    vfb.add("freebusy").value = [(vfb.dtstart.value, vfb.dtend.value)]

    assert vfb.serialize().replace("\r\n", "\n") == test_cal.replace("\r\n", "\n")


def test_availability():
    """Test availability components"""
    test_cal = get_test_file("availablity.ics")

    vcal = new_from_behavior("VAVAILABILITY")
    _add_tags(
        vcal,
        uid="test",
        dtstamp=dt.datetime(2006, 2, 15, 0, tzinfo=UTC_TZ),
        dtstart=dt.datetime(2006, 2, 16, 0, tzinfo=UTC_TZ),
        dtend=dt.datetime(2006, 2, 17, 0, tzinfo=UTC_TZ),
    )
    vcal.add("busytype").value = "BUSY"

    av = new_from_behavior("AVAILABLE")
    _add_tags(
        av,
        uid="test1",
        dtstamp=dt.datetime(2006, 2, 15, 0, tzinfo=UTC_TZ),
        dtstart=dt.datetime(2006, 2, 16, 9, tzinfo=UTC_TZ),
        dtend=dt.datetime(2006, 2, 16, 12, tzinfo=UTC_TZ),
    )
    av.add("summary").value = "Available in the morning"

    vcal.add(av)

    assert vcal.serialize().replace("\r\n", "\n") == test_cal.replace("\r\n", "\n")


def get_dates_of_first_component(arg0):
    test_file = get_test_file(arg0)
    cal = read_one(test_file)
    return list(cal.vevent.rruleset)


def test_recurrence():
    """
    Ensure date valued UNTILs in rrules are in a reasonable timezone, and include that day (12/28 in this test)
    """
    dates = get_dates_of_first_component("recurrence.ics")
    assert dates[0] == dt.datetime(2006, 1, 26, 23, 0, tzinfo=UTC_TZ)
    assert dates[1] == dt.datetime(2006, 2, 23, 23, 0, tzinfo=UTC_TZ)
    assert dates[-1] == dt.datetime(2006, 12, 28, 23, 0, tzinfo=UTC_TZ)


def test_recurring_component():
    """Test recurring events"""
    vevent = RecurringComponent(name="VEVENT")

    # init
    assert vevent.is_native

    # rruleset should be None at this point.
    # No rules have been passed or created.
    assert vevent.rruleset is None

    # Now add start and rule for recurring event
    vevent.add("dtstart").value = dt.datetime(2005, 1, 19, 9)
    vevent.add("rrule").value = "FREQ=WEEKLY;COUNT=2;INTERVAL=2;BYDAY=TU,TH"
    assert list(vevent.rruleset) == [dt.datetime(2005, 1, 20, 9), dt.datetime(2005, 2, 1, 9)]
    assert list(vevent.getrruleset(add_rdate=True)) == [dt.datetime(2005, 1, 19, 9), dt.datetime(2005, 1, 20, 9)]

    # Also note that dateutil will expand all-day events (dt.date values)
    # to dt.datetime value with time 0 and no timezone.
    vevent.dtstart.value = dt.date(2005, 3, 18)
    assert list(vevent.rruleset) == [dt.datetime(2005, 3, 29), dt.datetime(2005, 3, 31)]
    assert list(vevent.getrruleset(add_rdate=True)) == [dt.datetime(2005, 3, 18), dt.datetime(2005, 3, 29)]


def test_getrruleset_rdate_period():
    cal = read_one(_make_cal("RDATE;VALUE=PERIOD:19960403T020000Z/19960403T040000Z"))
    rs = cal.vevent.getrruleset()
    assert rs is not None


def _recurrence_test(file_name):
    dates = get_dates_of_first_component(file_name)
    assert dates[0] == dt.datetime(2013, 1, 17)
    assert dates[1] == dt.datetime(2013, 1, 24)
    assert dates[-1] == dt.datetime(2013, 3, 28)


def test_recurrence_without_tz():
    """Test recurring vevent missing any time zone definitions."""
    _recurrence_test("recurrence-without-tz.ics")


def test_recurrence_offset_naive():
    """Ensure recurring vevent missing some time zone definitions is parsing. See issue #75."""
    _recurrence_test("recurrence-offset-naive.ics")


NEW_YORK_VTIMEZONE = (
    "BEGIN:VTIMEZONE\r\n"
    "TZID:America/New_York\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19671029T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZOFFSETTO:-0500\r\n"
    "TZNAME:EST\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19870405T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=2SU;BYMONTH=3\r\n"
    "TZOFFSETFROM:-0500\r\n"
    "TZOFFSETTO:-0400\r\n"
    "TZNAME:EDT\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
)


def new_york_weekly_event(date_property, vtimezone=True):
    """A weekly 09:00 America/New_York event that starts before and runs past the DST change."""
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:test\r\n" + (NEW_YORK_VTIMEZONE if vtimezone else "") + "BEGIN:VEVENT\r\n"
        "UID:test\r\n"
        "DTSTART;TZID=America/New_York:20260107T090000\r\n"
        "DTSTAMP:20260101T000000Z\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=30\r\n" + date_property + "\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


@pytest.mark.parametrize(
    "exdate, vtimezone",
    [("EXDATE:20260708T090000", True), ("EXDATE:20260708T090000", False), ("EXDATE:20260708T130000Z", True)],
)
def test_recurrence_exdate_datetime_value_with_zoned_dtstart(exdate, vtimezone):
    """A floating DATE-TIME EXDATE is read in DTSTART's time zone, as a floating UNTIL is."""
    days = [dt_.date() for dt_ in read_one(new_york_weekly_event(exdate, vtimezone)).vevent.getrruleset()]
    assert len(days) == 29
    assert dt.date(2026, 7, 8) not in days


def test_recurrence_rdate_floating_datetime_value_with_zoned_dtstart():
    """A floating DATE-TIME RDATE is read in DTSTART's time zone."""
    cal = read_one(new_york_weekly_event("RDATE:20260710T090000"))
    occurrences = list(cal.vevent.getrruleset())
    assert len(occurrences) == 31
    assert dt.datetime(2026, 7, 10, 13, tzinfo=UTC_TZ) in occurrences
    assert occurrences == sorted(occurrences)


@pytest.mark.parametrize(
    "dtstart, exdate",
    [
        # An all-day event, as in https://github.com/eventable/vobject/issues/139
        ("DTSTART;VALUE=DATE:20260107", "EXDATE:20260708T000000Z"),
        ("DTSTART:20260107T090000", "EXDATE:20260708T090000Z"),
    ],
)
def test_recurrence_zoned_exdate_datetime_value_with_floating_dtstart(dtstart, exdate):
    """A zoned DATE-TIME EXDATE is read as floating when DTSTART is a DATE or floating, as UNTIL is."""
    raw = new_york_weekly_event(exdate, vtimezone=False).replace(
        "DTSTART;TZID=America/New_York:20260107T090000", dtstart
    )
    days = [dt_.date() for dt_ in read_one(raw).vevent.getrruleset(add_rdate=True)]
    assert len(days) == 29
    assert dt.date(2026, 7, 8) not in days


def test_issue50():
    """
    Ensure leading spaces in a DATE-TIME value are ignored when not in strict mode.

    See https://github.com/py-vobject/vobject/issues/50
    """
    test_file = get_test_file("vobject_0050.ics")
    cal = read_one(test_file)
    assert dt.datetime(2024, 8, 12, 22, 30, tzinfo=UTC_TZ) == cal.vevent.dtend.value


def test_vevent_dtstart_recurrence_id_type_mismatch():
    """
    Test that VEVENT validation fails when DTSTART and RECURRENCE-ID have different types.

    DTSTART and RECURRENCE-ID must both be either datetime.date or datetime.datetime objects.
    This test verifies the validation logic catches type mismatches.
    """
    # TODO: may simplify into simple test after redesign
    # Create a VEVENT with DTSTART as datetime and RECURRENCE-ID as date (should fail)
    vevent = new_from_behavior("VEVENT")
    vevent.add("dtstart").value = dt.datetime(2024, 1, 15, 10, 0)
    vevent.add("dtstamp").value = dt.datetime(2024, 1, 15, 10, 0)
    vevent.add("recurrence_id").value = dt.date(2024, 1, 22)
    vevent.add("uid").value = "dfvbdfvbdfljb"

    # Validation should raise a ValidateError
    with pytest.raises(ValidateError, match="RECURRENCE-ID and DTSTART must be of same type"):
        vevent.validate(raise_exception=True)

    # Create a VEVENT with DTSTART as date and RECURRENCE-ID as datetime (should fail)
    vevent2 = new_from_behavior("VEVENT")
    vevent2.add("dtstart").value = dt.date(2024, 1, 15)
    vevent2.add("recurrence_id").value = dt.datetime(2024, 1, 22, 10, 0)

    # Validation should raise a ValidateError
    with pytest.raises(ValidateError, match="RECURRENCE-ID and DTSTART must be of same type"):
        vevent2.validate()

    # Create a VEVENT with both as datetime (should pass)
    # vevent3 = new_from_behavior("VEVENT")
    vevent.dtstart.value = dt.datetime(2024, 1, 15, 10, 0)
    vevent.recurrence_id.value = dt.datetime(2024, 1, 22, 10, 0)

    # Validation should pass
    vevent.validate()

    # Create a VEVENT with both as date (should pass)
    vevent4 = new_from_behavior("VEVENT")
    vevent4.add("dtstart").value = dt.date(2024, 1, 15)
    vevent4.add("recurrence_id").value = dt.date(2024, 1, 22)

    # Validation should pass
    vevent4.validate()


# --- tests/test_vtimezone_multi_value_rdate.py ---

# Italy's 1971 and 1972 clock changes, written the way icalendar's
# add_missing_timezones() writes them: one RDATE line per observance, with
# every transition date on it.
SOURCE = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
    "BEGIN:VTIMEZONE\r\nTZID:Europe/Rome\r\n"
    "BEGIN:DAYLIGHT\r\nDTSTART:19710523T000000\r\n"
    "RDATE:19710523T000000,19720528T000000\r\n"
    "TZNAME:CEST\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nEND:DAYLIGHT\r\n"
    "BEGIN:STANDARD\r\nDTSTART:19710926T010000\r\n"
    "RDATE:19710926T010000,19721001T010000\r\n"
    "TZNAME:CET\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nEND:STANDARD\r\n"
    "END:VTIMEZONE\r\nEND:VCALENDAR\r\n"
)

ONE_HOUR = dt.timedelta(hours=1)
TWO_HOURS = dt.timedelta(hours=2)


def _offsets(tzinfo):
    return [
        tzinfo.utcoffset(dt.datetime(1971, 7, 1, 12)),
        tzinfo.utcoffset(dt.datetime(1971, 12, 1, 12)),
        # Only the second value on each RDATE line gives these two.
        tzinfo.utcoffset(dt.datetime(1972, 5, 27, 12)),
        tzinfo.utcoffset(dt.datetime(1972, 7, 1, 12)),
        tzinfo.utcoffset(dt.datetime(1972, 9, 30, 12)),
        tzinfo.utcoffset(dt.datetime(1972, 10, 2, 12)),
    ]


EXPECTED = [TWO_HOURS, ONE_HOUR, ONE_HOUR, TWO_HOURS, TWO_HOURS, ONE_HOUR]


def test_every_rdate_value_of_an_observance_is_a_transition():
    vtimezone = read_one(SOURCE).vtimezone
    assert _offsets(vtimezone.tzinfo) == EXPECTED


def test_the_vtimezone_parses_to_native():
    calendar = read_one(SOURCE)
    calendar.vtimezone.transform_to_native()
    assert _offsets(calendar.vtimezone.tzinfo) == EXPECTED


def test_multi_value_rdate_survives_a_round_trip():
    calendar = read_one(SOURCE)
    reparsed = read_one(calendar.serialize())
    assert _offsets(reparsed.vtimezone.tzinfo) == EXPECTED
