"""Tests ported from pandas/tests/tslibs/test_parsing.py."""

import locale
import os
import re
import time
import warnings
from datetime import datetime

import pytest

from guess_datetime_format import guess_datetime_format
from guess_datetime_format._strptime import _ISO_FORMAT_RE


@pytest.fixture
def c_locale():
    # Month and weekday names are locale-dependent.
    old = locale.setlocale(locale.LC_TIME)
    locale.setlocale(locale.LC_TIME, "C")
    try:
        yield
    finally:
        locale.setlocale(locale.LC_TIME, old)


@pytest.fixture
def set_timezone():
    if not hasattr(time, "tzset"):
        pytest.skip("requires time.tzset to set the system timezone")
    old = os.environ.get("TZ")

    def _set(tz):
        os.environ["TZ"] = tz
        time.tzset()

    yield _set
    if old is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = old
    time.tzset()


@pytest.mark.usefixtures("c_locale")
@pytest.mark.parametrize(
    "string,fmt",
    [
        ("20111230", "%Y%m%d"),
        ("201112300000", "%Y%m%d%H%M"),
        ("20111230000000", "%Y%m%d%H%M%S"),
        ("20111230T00", "%Y%m%dT%H"),
        ("20111230T0000", "%Y%m%dT%H%M"),
        ("20111230T000000", "%Y%m%dT%H%M%S"),
        ("2011-12-30", "%Y-%m-%d"),
        ("2011", "%Y"),
        ("2011-01", "%Y-%m"),
        ("30-12-2011", "%d-%m-%Y"),
        ("2011-12-30 00:00:00", "%Y-%m-%d %H:%M:%S"),
        ("2011-12-30T00:00:00", "%Y-%m-%dT%H:%M:%S"),
        ("2011-12-30T00:00:00UTC", "%Y-%m-%dT%H:%M:%S%Z"),
        ("2011-12-30T00:00:00GMT", "%Y-%m-%dT%H:%M:%S%Z"),
        ("2011-12-30T00:00:00Z", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00+9", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00+09", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00+090", None),
        ("2011-12-30T00:00:00+0900", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00-0900", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00+09:00", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00+09:000", None),
        ("2011-12-30T00:00:00+9:0", "%Y-%m-%dT%H:%M:%S%z"),
        ("2011-12-30T00:00:00+09:", None),
        ("2011-12-30T00:00:00.000000UTC", "%Y-%m-%dT%H:%M:%S.%f%Z"),
        ("2011-12-30T00:00:00.000000GMT", "%Y-%m-%dT%H:%M:%S.%f%Z"),
        ("2011-12-30T00:00:00.000000Z", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000+9", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000+09", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000+090", None),
        ("2011-12-30T00:00:00.000000+0900", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000-0900", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000+09:00", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000+09:000", None),
        ("2011-12-30T00:00:00.000000+9:0", "%Y-%m-%dT%H:%M:%S.%f%z"),
        ("2011-12-30T00:00:00.000000+09:", None),
        ("2011-12-30 00:00:00.000000", "%Y-%m-%d %H:%M:%S.%f"),
        ("Tue 24 Aug 2021 01:30:48", "%a %d %b %Y %H:%M:%S"),
        ("Tuesday 24 Aug 2021 01:30:48", "%A %d %b %Y %H:%M:%S"),
        ("Tue 24 Aug 2021 01:30:48 AM", "%a %d %b %Y %I:%M:%S %p"),
        ("Tuesday 24 Aug 2021 01:30:48 AM", "%A %d %b %Y %I:%M:%S %p"),
        ("27.03.2003 14:55:00.000", "%d.%m.%Y %H:%M:%S.%f"),  # GH50317
        ("2023-11-09T20:23:46Z", "%Y-%m-%dT%H:%M:%S%z"),  # GH57452
    ],
)
def test_guess_datetime_format_with_parseable_formats(string, fmt):
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = guess_datetime_format(string)
    assert result == fmt
    should_warn = fmt is not None and re.search(r"%d.*%m", fmt) is not None
    assert bool(record) == should_warn


@pytest.mark.usefixtures("c_locale")
@pytest.mark.parametrize("tzname", ["UTC", "GMT"])
@pytest.mark.parametrize(
    "template, fmt",
    [
        # RFC 1123 / HTTP date, zone in the last token
        ("Wed, 15 Jan 2020 08:30:00 {tz}", "%a, %d %b %Y %H:%M:%S %Z"),
        # unix `date` / java Date.toString(), zone before the year
        ("Wed Jan 15 08:30:00 {tz} 2020", "%a %b %d %H:%M:%S %Z %Y"),
    ],
)
def test_guess_datetime_format_utc_alias(tzname, template, fmt):
    # GH#68193
    assert guess_datetime_format(template.format(tz=tzname)) == fmt


@pytest.mark.parametrize("tzname", ["UTC", "GMT"])
@pytest.mark.parametrize("system_tz", ["US/Eastern", "Europe/London", "Africa/Abidjan"])
def test_utc_tzname_not_tzlocal(tzname, system_tz, set_timezone):
    # GH#66827 these denote a zero offset regardless of the system timezone,
    # even when they match time.tzname (e.g. "GMT" under Europe/London)
    set_timezone(system_tz)
    assert guess_datetime_format(f"2004-01-15 03:00 {tzname}") == "%Y-%m-%d %H:%M %Z"


def test_local_tzname_is_not_guessed(set_timezone):
    # GH#50791 a local zone name would make the result system-dependent
    set_timezone("US/Eastern")
    assert guess_datetime_format("2004-01-15 03:00 EST") is None


@pytest.mark.parametrize("dayfirst,expected", [(True, "%d/%m/%Y"), (False, "%m/%d/%Y")])
def test_guess_datetime_format_with_dayfirst(dayfirst, expected):
    ambiguous_string = "01/01/2011"
    result = guess_datetime_format(ambiguous_string, dayfirst=dayfirst)
    assert result == expected


@pytest.mark.usefixtures("c_locale")
@pytest.mark.parametrize(
    "string,fmt",
    [
        ("30/Dec/2011", "%d/%b/%Y"),
        ("30/December/2011", "%d/%B/%Y"),
        ("30/Dec/2011 00:00:00", "%d/%b/%Y %H:%M:%S"),
    ],
)
def test_guess_datetime_format_with_locale_specific_formats(string, fmt):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = guess_datetime_format(string)
    assert result == fmt


@pytest.mark.parametrize(
    "invalid_dt",
    [
        "01/2013",
        "12:00:00",
        "1/1/1/1",
        "this_is_not_a_datetime",
        "51a",
        "13/2019",
        "202001",  # YYYYMM isn't ISO8601
        "2020/01",  # YYYY/MM isn't ISO8601 either
        "87156549591102612381000001219H5",
        "",
        "2011-02-30",
        "1994 Jan 15 05:16 FOO",
    ],
)
def test_guess_datetime_format_invalid_inputs(invalid_dt):
    # A datetime string must include a year, month and a day for it to be
    # guessable, in addition to being a string that looks like a datetime.
    assert guess_datetime_format(invalid_dt) is None


@pytest.mark.parametrize("invalid_type_dt", [9, datetime(2011, 1, 1)])
def test_guess_datetime_format_wrong_type_inputs(invalid_type_dt):
    with pytest.raises(
        TypeError,
        match=r"^Argument 'dt_str' has incorrect type \(expected str, got .*\)$",
    ):
        guess_datetime_format(invalid_type_dt)


@pytest.mark.parametrize(
    "string,fmt,dayfirst,warns",
    [
        ("2011-1-1", "%Y-%m-%d", False, False),
        ("2011-1-1", "%Y-%d-%m", True, False),
        ("1/1/2011", "%m/%d/%Y", False, False),
        ("1/1/2011", "%d/%m/%Y", True, False),
        ("30-1-2011", "%d-%m-%Y", False, True),
        ("30-1-2011", "%d-%m-%Y", True, False),
        ("2011-1-1 0:0:0", "%Y-%m-%d %H:%M:%S", False, False),
        ("2011-1-1 0:0:0", "%Y-%d-%m %H:%M:%S", True, False),
        ("2011-1-3T00:00:0", "%Y-%m-%dT%H:%M:%S", False, False),
        ("2011-1-3T00:00:0", "%Y-%d-%mT%H:%M:%S", True, False),
        ("2011-1-1 00:00:00", "%Y-%m-%d %H:%M:%S", False, False),
        ("2011-1-1 00:00:00", "%Y-%d-%m %H:%M:%S", True, False),
    ],
)
def test_guess_datetime_format_no_padding(string, fmt, dayfirst, warns):
    # see gh-11142
    msg = (
        rf"Parsing dates in {fmt} format when dayfirst=False \(the default\) "
        "was specified. "
        "Pass `dayfirst=True` or specify a format to silence this warning."
    )
    if warns:
        with pytest.warns(UserWarning, match=msg):
            result = guess_datetime_format(string, dayfirst=dayfirst)
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            result = guess_datetime_format(string, dayfirst=dayfirst)
    assert result == fmt


def test_dayfirst_warning_points_at_caller():
    with pytest.warns(UserWarning) as record:
        guess_datetime_format("30-1-2011")
    assert record[0].filename == __file__


@pytest.mark.parametrize(
    "fmt,expected",
    [
        ("%Y %m %d %H:%M:%S", True),
        ("%Y/%m/%d %H:%M:%S", True),
        (r"%Y\%m\%d %H:%M:%S", True),
        ("%Y-%m-%d %H:%M:%S", True),
        ("%Y.%m.%d %H:%M:%S", True),
        ("%Y%m%d %H:%M:%S", True),
        ("%Y-%m-%dT%H:%M:%S", True),
        ("%Y-%m-%dT%H:%M:%S%z", True),
        ("%Y-%m-%dT%H:%M:%S%Z", False),
        ("%Y-%m-%dT%H:%M:%S.%f", True),
        ("%Y-%m-%dT%H:%M:%S.%f%z", True),
        ("%Y-%m-%dT%H:%M:%S.%f%Z", False),
        ("%Y%m%d", True),
        ("%Y%m", False),
        ("%Y", True),
        ("%Y-%m-%d", True),
        ("%Y-%m", True),
    ],
)
def test_is_iso_format(fmt, expected):
    # see gh-41047
    result = _ISO_FORMAT_RE.match(fmt) is not None and fmt != "%Y%m"
    assert result == expected


@pytest.mark.parametrize(
    "input",
    [
        "2018-01-01T00:00:00.123456789",
        "2018-01-01T00:00:00.123456",
        "2018-01-01T00:00:00.123",
    ],
)
def test_guess_datetime_format_f(input):
    # https://github.com/pandas-dev/pandas/issues/49043
    result = guess_datetime_format(input)
    expected = "%Y-%m-%dT%H:%M:%S.%f"
    assert result == expected


def test_leap_day():
    assert guess_datetime_format("2024-02-29") == "%Y-%m-%d"


def test_comma_decimal():
    # Python's default logging format
    assert guess_datetime_format("2003-07-08 16:49:45,896") is None


@pytest.mark.parametrize(
    "string,fmt",
    [
        # More than 9 fractional digits are fine for ISO8601 formats...
        ("2000-01-01T00:00:00.123456789012345678", "%Y-%m-%dT%H:%M:%S.%f"),
        # ...but not more than 18.
        ("2000-01-01T00:00:00.1234567890123456789", None),
        # Offsets must be under 24 hours.
        ("2000-01-01T00:00:00+23:59", "%Y-%m-%dT%H:%M:%S%z"),
        ("2000-01-01T00:00:00+24:00", None),
    ],
)
def test_iso8601_edge_cases(string, fmt):
    assert guess_datetime_format(string) == fmt


@pytest.mark.parametrize(
    "string,fmt",
    [
        # Up to 6 fractional digits: microsecond resolution, wide bounds.
        ("2294-07-15T02:54:20.123456", "%Y-%m-%dT%H:%M:%S.%f"),
        ("2294/07/15 02:54:20.123456", "%Y/%m/%d %H:%M:%S.%f"),
        # More: nanosecond resolution, which only covers 1677 to 2262.
        ("2294-07-15T02:54:20.1234567", None),
        ("2294/07/15 02:54:20.1234567", None),
        ("2262-04-11 23:47:16.854775807", "%Y-%m-%d %H:%M:%S.%f"),
        ("2262-04-11 23:47:16.854775808", None),
        ("2262-04-11 23:47:16.854775807+01:00", "%Y-%m-%d %H:%M:%S.%f%z"),
        ("2262-04-11 23:47:16.854775807-01:00", None),
        # The smallest int64 is NaT.
        ("1677-09-21 00:12:43.145224192", None),
        ("1677-09-21 00:12:43.145224193", "%Y-%m-%d %H:%M:%S.%f"),
        ("1677-09-21 00:12:43.145224192-01:00", "%Y-%m-%d %H:%M:%S.%f%z"),
    ],
)
def test_nanosecond_bounds(string, fmt):
    assert guess_datetime_format(string) == fmt


@pytest.mark.parametrize(
    "string,fmt",
    [
        ("15/01/2020 08:30:00 +2359", "%d/%m/%Y %H:%M:%S %z"),
        ("15/01/2020 08:30:00 +2500", None),
    ],
)
def test_strptime_offset_bounds(string, fmt):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert guess_datetime_format(string) == fmt
