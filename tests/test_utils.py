import datetime as dt
from io import StringIO
from zoneinfo import ZoneInfo

from vobjectx.base import fold_one_line
from vobjectx.datatypes import DateTime
from vobjectx.icalendar import to_string
from vobjectx.vcard import to_list

from .common import UTC_TZ


def test_to_list():
    assert to_list("") == [""]
    assert to_list("Knudson") == ["Knudson"]


def test_date_to_string():
    tc = {dt.date(2007, 5, 1): "20070501", dt.date(1997, 3, 17): "19970317"}
    for _date, out in tc.items():
        assert to_string(_date) == out


def test_datetime_to_string():
    tz_0_offset = ZoneInfo("Africa/Dakar")
    tc = {
        (dt.datetime(2000, 10, 29, 3, 0), False): "20001029T030000",
        (dt.datetime(2007, 3, 13, 12, 34, 32, tzinfo=UTC_TZ), True): "20070313T123432Z",
        (dt.datetime(2000, 10, 29, 3, 0, tzinfo=tz_0_offset), False): "20001029T030000Z",
    }
    for inp, out in tc.items():
        assert to_string(*inp) == out


def test_fold_one_line():
    test_input = (
        "DESCRIPTION:Классное событие Классное событие Классное событие Классное событие Классное "
        "событие Классsdssdное событие"
    )
    expected = (
        "DESCRIPTION:Классное событие Классное событие\r\n  Классное событие Классное событие "
        "Клас\r\n сное событие Классsdssdное событие\r\n"
    )
    buf = StringIO()
    fold_one_line(buf, test_input)
    assert buf.getvalue() == expected


def test_leap_second_string_to_datetime():
    for strict in (False, True):
        assert DateTime("19970630T235960Z", strict=strict).value.second == 59
