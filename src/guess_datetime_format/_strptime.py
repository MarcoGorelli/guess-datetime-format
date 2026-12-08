"""Check whether a string can be parsed with a given format.

pandas validates guessed formats with its own ``array_strptime``, which differs
from :meth:`datetime.datetime.strptime` in a few ways that matter here:

- ``%f`` accepts up to 9 digits (nanoseconds), not just 6;
- ``%Z`` accepts IANA time zone names;
- formats that look like ISO8601 are first tried with a lenient ISO8601 parser
  (ported in ``_iso8601.py``) which, for example, accepts offsets such as ``+9``
  or ``+9:0``, and more than 9 fractional-second digits;
- values with more than 6 fractional-second digits are stored with nanosecond
  resolution, so must lie within roughly 1677-09-21 to 2262-04-11 UTC.

This module reproduces that behaviour for the directives that
``guess_datetime_format`` can produce.
"""

from __future__ import annotations

import calendar
import re
import time
import zoneinfo
from collections.abc import Hashable, Iterable
from datetime import datetime, timedelta
from functools import lru_cache

from guess_datetime_format._iso8601 import parse_iso8601

# Same as pandas._libs.tslibs.strptime._iso_format_re
_ISO_FORMAT_RE = re.compile(
    r"""
    ^                     # start of string
    %Y                    # Year
    (?:([-/ \\.]?)%m      # month with or without separators
    (?: \1%d              # day with same separator as for year-month
    (?:[ T]%H             # hour with separator
    (?:\:%M               # minute with separator
    (?:\:%S               # second with separator
    (?:%z|\.%f(?:%z)?     # timezone or fractional second
    )?)?)?)?)?)?          # optional
    $                     # end of string
    """,
    re.VERBOSE,
)

# Offsets accepted by CPython's (and pandas') regex-based strptime.
_STRPTIME_OFFSET = r"(?P<z>[+-]\d\d:?[0-5]\d(?::?[0-5]\d(?:\.\d{1,6})?)?|(?-i:Z))"

_EPOCH = datetime(1970, 1, 1)
_INT64_MAX = 2**63 - 1
_NAT = -(2**63)


def _seq_to_re(values: Iterable[str], name: str) -> str:
    ordered = sorted({v for v in values if v}, key=len, reverse=True)
    return f"(?P<{name}>{'|'.join(re.escape(v) for v in ordered)})"


@lru_cache(maxsize=1)
def _tz_names() -> dict[str, str]:
    # Like pandas' TimeRE: %Z matches any IANA time zone name.
    names = {name.lower(): name for name in zoneinfo.available_timezones()}
    names.setdefault("utc", "UTC")
    names.setdefault("gmt", "GMT")
    return names


def _pm() -> str:
    return time.strftime("%p", (1999, 3, 17, 22, 44, 55, 2, 76, 0)).lower()


def _directive_regexes() -> dict[str, str]:
    # Mostly the same as CPython's _strptime.TimeRE, with pandas' overrides.
    am_pm = {time.strftime("%p", (1999, 3, 17, h, 44, 55, 2, 76, 0)) for h in (1, 22)}
    return {
        "Y": r"(?P<Y>\d\d\d\d)",
        "m": r"(?P<m>1[0-2]|0[1-9]|[1-9])",
        "d": r"(?P<d>3[01]|[12]\d|0[1-9]|[1-9]| [1-9])",
        "H": r"(?P<H>2[0-3]|[0-1]\d|\d)",
        "I": r"(?P<I>1[0-2]|0[1-9]|[1-9])",
        "M": r"(?P<M>[0-5]\d|\d)",
        "S": r"(?P<S>6[0-1]|[0-5]\d|\d)",
        "f": r"(?P<f>[0-9]{1,9})",
        "b": _seq_to_re((m.lower() for m in calendar.month_abbr[1:]), "b"),
        "B": _seq_to_re((m.lower() for m in calendar.month_name[1:]), "B"),
        "a": _seq_to_re((d.lower() for d in calendar.day_abbr), "a"),
        "A": _seq_to_re((d.lower() for d in calendar.day_name), "A"),
        "p": _seq_to_re((p.lower() for p in am_pm), "p"),
        "z": _STRPTIME_OFFSET,
        "Z": _seq_to_re(_tz_names(), "Z"),
        "%": "%",
    }


@lru_cache(maxsize=32)
def _format_to_regex(fmt: str, _locale_key: Hashable) -> re.Pattern[str]:
    directives = _directive_regexes()
    out = []
    seen: set[str] = set()
    i = 0
    while i < len(fmt):
        char = fmt[i]
        if char == "%" and i + 1 < len(fmt):
            directive = fmt[i + 1]
            if directive not in directives:
                raise ValueError(f"Unsupported directive '%{directive}' in {fmt!r}")
            if directive in seen and directive != "%":
                raise ValueError(f"Repeated directive '%{directive}' in {fmt!r}")
            seen.add(directive)
            out.append(directives[directive])
            i += 2
        elif char.isspace():
            # Like CPython: any run of whitespace matches one or more spaces.
            while i < len(fmt) and fmt[i].isspace():
                i += 1
            out.append(r"\s+")
        else:
            out.append(re.escape(char))
            i += 1
    return re.compile("".join(out), re.IGNORECASE)


def _month_lookup(names: Iterable[str]) -> dict[str, int]:
    return {name.lower(): i for i, name in enumerate(names) if name}


def _parse_strptime(
    dt_str: str, fmt: str
) -> tuple[datetime, int, timedelta | None, bool] | None:
    """
    Emulate pandas' regex-based strptime (adapted from CPython's).

    Returns the naive datetime, extra nanoseconds, UTC offset and whether the
    result has nanosecond resolution, or None if the string doesn't match.
    """
    locale_key = (tuple(calendar.month_name), tuple(calendar.day_name), _pm())
    match = _format_to_regex(fmt, locale_key).fullmatch(dt_str)
    if match is None:
        return None
    found = {k: v for k, v in match.groupdict().items() if v is not None}

    year = int(found.get("Y", 1900))
    if "m" in found:
        month = int(found["m"])
    elif "B" in found:
        month = _month_lookup(calendar.month_name)[found["B"].lower()]
    elif "b" in found:
        month = _month_lookup(calendar.month_abbr)[found["b"].lower()]
    else:
        month = 1
    day = int(found.get("d", 1))
    try:
        dt = datetime(year, month, day)
    except ValueError:
        return None

    if "H" in found:
        hour = int(found["H"])
    elif "I" in found:
        hour = int(found["I"]) % 12
        if found.get("p", "").lower() == _pm():
            hour += 12
    else:
        hour = 0
    dt += timedelta(
        hours=hour, minutes=int(found.get("M", 0)), seconds=int(found.get("S", 0))
    )

    nanos = 0
    is_ns = False
    if "f" in found:
        frac = found["f"]
        is_ns = len(frac) > 6
        frac_ns = int(frac.ljust(9, "0"))
        dt += timedelta(microseconds=frac_ns // 1000)
        nanos = frac_ns % 1000

    offset = None
    if "z" in found:
        z = found["z"]
        if z == "Z":
            offset = timedelta(0)
        else:
            # Same as pandas' parse_timezone_directive
            digits = z[1:].replace(":", "")
            hours, minutes = int(digits[:2]), int(digits[2:4])
            seconds = int(digits[4:6] or 0)
            total_minutes = hours * 60 + minutes + seconds // 60
            if total_minutes >= 24 * 60:
                # pandas builds a datetime.timezone, which needs |offset| < 24h
                return None
            offset = timedelta(minutes=-total_minutes if z[0] == "-" else total_minutes)
    elif "Z" in found:
        zone = zoneinfo.ZoneInfo(_tz_names()[found["Z"].lower()])
        try:
            offset = dt.replace(tzinfo=zone).utcoffset()
        except (OverflowError, ValueError):
            return None
    return dt, nanos, offset, is_ns


def _in_ns_bounds(
    dt: datetime, nanos: int, offset: timedelta | None, *, fixed_offset: bool
) -> bool:
    """
    Whether pandas can store this as nanoseconds since the epoch.

    The wall time must fit in an int64. For naive values and fixed offsets, the
    UTC value must also fit and must not be the NaT sentinel; pandas doesn't
    check that for named time zones (``%Z``).
    """
    value = (dt - _EPOCH) // timedelta(microseconds=1) * 1000 + nanos
    if not _NAT <= value <= _INT64_MAX:
        return False
    if offset is None:
        return value != _NAT
    if fixed_offset:
        value -= offset // timedelta(microseconds=1) * 1000
        return _NAT < value <= _INT64_MAX
    return True


def can_parse(dt_str: str, fmt: str) -> bool:
    """
    Return whether ``dt_str`` can be parsed with ``fmt``.

    Mirrors pandas' ``array_strptime``: formats that look like ISO8601 are first
    tried with a lenient parser, and then with a regex-based one.
    """
    if _ISO_FORMAT_RE.match(fmt) is not None and fmt != "%Y%m":
        parsed_iso = parse_iso8601(dt_str, fmt)
        if parsed_iso is not None:
            if len(parsed_iso.fraction) <= 6:
                # Microsecond resolution: only years outside +/-292,000 overflow.
                return True
            if not 1 <= parsed_iso.year <= 9999:
                return False
            frac_ns = int(parsed_iso.fraction[:9].ljust(9, "0"))
            dt = datetime(
                parsed_iso.year, parsed_iso.month, parsed_iso.day
            ) + timedelta(
                hours=parsed_iso.hour,
                minutes=parsed_iso.minute,
                seconds=parsed_iso.second,
                microseconds=frac_ns // 1000,
            )
            offset = (
                None
                if parsed_iso.offset_minutes is None
                else timedelta(minutes=parsed_iso.offset_minutes)
            )
            # Overflow raises in pandas, rather than falling back to strptime.
            return _in_ns_bounds(dt, frac_ns % 1000, offset, fixed_offset=True)

    parsed = _parse_strptime(dt_str, fmt)
    if parsed is None:
        return False
    dt, nanos, offset, is_ns = parsed
    return not is_ns or _in_ns_bounds(dt, nanos, offset, fixed_offset="%z" in fmt)
