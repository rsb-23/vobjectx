import datetime as dt
import io

import pytest

from vobjectx import read_one
from vobjectx.base import fold_one_line, parse_line, read_components
from vobjectx.behavior import new_from_behavior
from vobjectx.exceptions import ParseError
from vobjectx.registry import BehaviorRegistry

from .common import get_test_file


def test_vcard_creation():
    vcard = new_from_behavior("vcard", "3.0")
    assert str(vcard) == "<VCARD| []>"


VCARD_FILE = get_test_file("vcard_with_groups.ics")


def test_default_behavior():
    card = read_one(VCARD_FILE)
    assert BehaviorRegistry.get("note") is None
    expected = "The Mayor of the great city of Goerlitz in the great country of Germany.\nNext line."
    assert str(card.note.value) == expected


def test_with_groups():
    card = read_one(VCARD_FILE)
    assert str(card.group) == "home"
    assert str(card.tel.group) == "home"

    card.group = card.tel.group = "new"
    assert str(card.tel.serialize().strip()) == "new.TEL;TYPE=fax,voice,msg:+49 3581 123456"
    assert str(card.serialize().splitlines()[0]) == "new.BEGIN:VCARD"


def test_vcard_3_parsing():
    card = read_one(get_test_file("simple_3_0_test.ics"))
    assert card.org.value == ["University of Novosibirsk", "Department of Octopus Parthenogenesis"]

    for _ in range(3):
        new_card = read_one(card.serialize())
        assert new_card.org.value == card.org.value
        card = new_card


def test_read_components():
    cal = next(read_components(get_test_file("simple_test.ics")))

    assert str(cal) == "<VCALENDAR| [<VEVENT| [<SUMMARY{'BLAH': ['hi!']}Bastille Day Party>]>]>"
    assert str(cal.vevent.summary) == "<SUMMARY{'BLAH': ['hi!']}Bastille Day Party>"


def test_parse_line():
    assert parse_line("BLAH:") == ("BLAH", [], "", None)
    assert parse_line("RDATE:VALUE=DATE:19970304,19970504,19970704,19970904") == (
        "RDATE",
        [],
        "VALUE=DATE:19970304,19970504,19970704,19970904",
        None,
    )
    assert parse_line(
        'DESCRIPTION;ALTREP="http://www.wiz.org":The Fall 98 Wild Wizards Conference - - Las Vegas, NV, USA'
    ) == (
        "DESCRIPTION",
        [["ALTREP", "http://www.wiz.org"]],
        "The Fall 98 Wild Wizards Conference - - Las Vegas, NV, USA",
        None,
    )
    assert parse_line("EMAIL;PREF;INTERNET:john@nowhere.com") == (
        "EMAIL",
        [["PREF"], ["INTERNET"]],
        "john@nowhere.com",
        None,
    )
    assert parse_line('EMAIL;TYPE="blah",hah;INTERNET="DIGI",DERIDOO:john@nowhere.com') == (
        "EMAIL",
        [["TYPE", "blah", "hah"], ["INTERNET", "DIGI", "DERIDOO"]],
        "john@nowhere.com",
        None,
    )
    assert parse_line("item1.ADR;type=HOME;type=pref:;;Reeperbahn 116;Hamburg;;20359;") == (
        "ADR",
        [["type", "HOME"], ["type", "pref"]],
        ";;Reeperbahn 116;Hamburg;;20359;",
        "item1",
    )
    with pytest.raises(ParseError):
        parse_line(":")


def test_vtodo():
    obj = read_one(get_test_file("vtodo.ics"))
    obj.vtodo.add("completed")
    obj.vtodo.completed.value = dt.datetime(2015, 5, 5, 13, 30)
    assert obj.vtodo.completed.serialize()[:23] == "COMPLETED:20150505T1330"
    obj = read_one(obj.serialize())
    assert obj.vtodo.completed.value == dt.datetime(2015, 5, 5, 13, 30)


def _fold_char_by_char(line, length=75):
    """Fold line one character at a time: as many whole characters as fit."""
    out = []
    counter = 0
    for char in line:
        size = len(char.encode("utf-8"))
        if counter + size > length:
            out.append("\r\n ")
            counter = 1
        out.append(char)
        counter += size
    return "".join(out) + "\r\n"


@pytest.mark.parametrize(
    "line",
    [
        "A" * 74,
        "A" * 75,
        "A" * 76,
        "A" * 149,
        "A" * 150,
        "SUMMARY:" + "é" * 200,
        "NOTE:" + "a€😀é" * 120,
        "X:" + "😀" * 37 + "é" * 3 + "z" * 70,
        "ab😀😀😀",
        "😀😀😀abc",
    ],
)
@pytest.mark.parametrize("length", [75, 10, 4, 3, 2, 1])
def test_fold_one_line_matches_char_by_char(line, length):
    """Folding stops before the first character that would not fit, as it always has."""
    buf = io.StringIO()
    fold_one_line(buf, line, length)
    assert buf.getvalue() == _fold_char_by_char(line, length)


class _CountingWrites:
    """Mixin counting write() calls."""

    writes = 0

    def write(self, s):
        self.writes += 1
        return super().write(s)  # noqa: disable=no-member


class _CountingStringIO(_CountingWrites, io.StringIO):
    pass


def test_fold_one_line_writes_whole_physical_lines():
    """
    #114: a long value is written a physical line at a time.

    It used to be written one character per write() call, which made
    serializing a 10 MB base64 ATTACH take about 3 seconds.
    """
    line = "ATTACH;ENCODING=BASE64;VALUE=BINARY:" + "QUJD" * 25_000
    buf = _CountingStringIO()
    fold_one_line(buf, line)

    folded = buf.getvalue()
    physical = folded.split("\r\n")[:-1]
    assert folded.replace("\r\n ", "") == line + "\r\n"
    assert all(len(part) <= 75 for part in physical)
    assert buf.writes <= 2 * len(physical) + 1
