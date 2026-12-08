"""Pure-Python port of pandas' ISO8601 parser, used only for validation.

Port of ``parse_iso_8601_datetime`` from pandas'
``pandas/_libs/src/vendored/numpy/datetime/np_datetime_strings.c`` (itself
derived from NumPy; see LICENSES/NUMPY_LICENSE), with ``format_requirement``
set to ``EXACT_MATCH``.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass

_VALID_YMD_SEP = "-./\\ "
_DAYS_PER_MONTH = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_DIGITS = frozenset("0123456789")
_SPACES = frozenset(" \t\n\v\f\r")


class _ParseError(Exception):
    pass


@dataclass
class ParsedISO:
    """Fields parsed from an ISO8601 string."""

    year: int
    month: int = 1
    day: int = 1
    hour: int = 0
    minute: int = 0
    second: int = 0
    fraction: str = ""  # fractional-second digits, as written
    offset_minutes: int | None = None


class _Parser:
    def __init__(self, string: str, fmt: str) -> None:
        self.s = string
        self.pos = 0
        self.fmt = fmt
        self.fpos = 0

    # -- helpers ------------------------------------------------------------
    @property
    def sublen(self) -> int:
        return len(self.s) - self.pos

    @property
    def format_len(self) -> int:
        return len(self.fmt) - self.fpos

    def char(self, offset: int = 0) -> str:
        i = self.pos + offset
        return self.s[i] if i < len(self.s) else ""

    def isdigit(self, offset: int = 0) -> bool:
        return self.char(offset) in _DIGITS

    def advance(self, n: int = 1) -> None:
        self.pos += n

    def compare_format(self, compare_to: str) -> None:
        n = len(compare_to)
        if self.format_len < n or self.fmt[self.fpos : self.fpos + n] != compare_to:
            raise _ParseError
        self.fpos += n

    def done(self) -> ParsedISO:
        """The string is exhausted: succeed only if the format is too."""
        if self.format_len:
            raise _ParseError
        return self.out

    def read_digits(self, max_digits: int) -> int:
        n = 0
        while n < max_digits and self.isdigit():
            self.advance()
            n += 1
        return n

    # -- the parser -----------------------------------------------------------
    def parse(self) -> ParsedISO:
        # Skip leading whitespace
        while self.sublen > 0 and self.char() in _SPACES:
            self.advance()
            self.compare_format(" ")

        # Leading '-' sign for negative year
        negative = self.char() == "-"
        if negative:
            self.advance()
        if self.sublen == 0:
            raise _ParseError

        # PARSE THE YEAR (4 digits)
        self.compare_format("%Y")
        if negative:
            # GH#55954: BC years may have 1-4 digits
            start = self.pos
            if self.read_digits(4) == 0:
                raise _ParseError
            year = -int(self.s[start : self.pos])
        elif self.sublen >= 4 and all(self.isdigit(i) for i in range(4)):
            year = int(self.s[self.pos : self.pos + 4])
            self.advance(4)
        else:
            year = 0
        is_leap = calendar.isleap(year)
        self.out = ParsedISO(year)

        # Next character must be a separator, start of month, or end of string
        if self.sublen == 0:
            return self.done()
        has_ymd_sep = False
        ymd_sep = ""
        if not self.isdigit():
            if self.char() not in _VALID_YMD_SEP:
                raise _ParseError
            has_ymd_sep = True
            ymd_sep = self.char()
            self.advance()
            self.compare_format(ymd_sep)
            # Cannot have trailing separator
            if self.sublen == 0 or not self.isdigit():
                raise _ParseError

        # PARSE THE MONTH
        self.compare_format("%m")
        month = self._one_or_two_digits(required_second=not has_ymd_sep)
        if not 1 <= month <= 12:
            raise _ParseError
        self.out.month = month

        # Next character must be the separator, start of day, or end of string
        if self.sublen == 0:
            # Forbid YYYYMM
            if not has_ymd_sep:
                raise _ParseError
            return self.done()
        if has_ymd_sep:
            # Must have separator, but cannot be trailing
            if self.char() != ymd_sep or self.sublen == 1:
                raise _ParseError
            self.advance()
            self.compare_format(ymd_sep)

        # PARSE THE DAY
        self.compare_format("%d")
        if not self.isdigit():
            raise _ParseError
        day = self._one_or_two_digits(required_second=not has_ymd_sep)
        days_in_month = _DAYS_PER_MONTH[month - 1] + (month == 2 and is_leap)
        if not 1 <= day <= days_in_month:
            raise _ParseError
        self.out.day = day

        # Next character must be a 'T', ' ', or end of string
        if self.sublen == 0:
            return self.done()
        if self.char() not in ("T", " ") or self.sublen == 1:
            raise _ParseError
        self.compare_format(self.char())
        self.advance()

        # PARSE THE HOURS
        self.compare_format("%H")
        if not self.isdigit():
            raise _ParseError
        hour_was_2_digits = self.isdigit(1)
        hour = self._one_or_two_digits(required_second=False)
        if hour >= 24:
            raise _ParseError
        self.out.hour = hour

        # Next character must be a ':' or the end of the string
        if self.sublen == 0:
            if not hour_was_2_digits:
                raise _ParseError
            return self.done()
        has_hms_sep = False
        if self.char() == ":":
            has_hms_sep = True
            self.advance()
            # Cannot have a trailing separator
            if self.sublen == 0 or not self.isdigit():
                raise _ParseError
            self.compare_format(":")
        elif not self.isdigit():
            if not hour_was_2_digits:
                raise _ParseError
            return self.parse_timezone()

        # PARSE THE MINUTES
        self.compare_format("%M")
        minute = self._one_or_two_digits(required_second=not has_hms_sep)
        if minute >= 60:
            raise _ParseError
        self.out.minute = minute
        if self.sublen == 0:
            return self.done()

        if has_hms_sep and self.char() == ":":
            self.compare_format(":")
            self.advance()
            # Cannot have a trailing ':'
            if self.sublen == 0 or not self.isdigit():
                raise _ParseError
        elif not has_hms_sep and self.isdigit():
            pass
        else:
            return self.parse_timezone()

        # PARSE THE SECONDS
        self.compare_format("%S")
        second = self._one_or_two_digits(required_second=not has_hms_sep)
        if second >= 60:
            raise _ParseError
        self.out.second = second

        # Next character may be a '.' indicating fractional seconds
        if self.sublen > 0 and self.char() == ".":
            self.advance()
            self.compare_format(".")
        else:
            return self.parse_timezone()

        # PARSE THE FRACTIONAL SECONDS: up to 6 digits each of micro-, pico-
        # and attoseconds.
        self.compare_format("%f")
        start = self.pos
        self.read_digits(6)
        if self.isdigit():
            self.read_digits(6)
            if self.isdigit():
                self.read_digits(6)
        self.out.fraction = self.s[start : self.pos]
        return self.parse_timezone()

    def _one_or_two_digits(self, *, required_second: bool) -> int:
        """First digit required, second digit optional unless ``required_second``."""
        value = int(self.char()) if self.isdigit() else ord(self.char() or "\0") - 48
        self.advance()
        if self.isdigit():
            value = 10 * value + int(self.char())
            self.advance()
        elif required_second:
            raise _ParseError
        return value

    def parse_timezone(self) -> ParsedISO:
        # trim any whitespace between time/timezone
        while self.sublen > 0 and self.char() in _SPACES:
            self.advance()
            self.compare_format(" ")

        if self.sublen == 0:
            # Unlike NumPy, treating no time zone as naive
            return self.done()

        if self.char() == "Z":
            # UTC specifier
            self.compare_format("%z")
            self.out.offset_minutes = 0
            if self.sublen == 1:
                return self.done()
            self.advance()
        elif self.char() in ("-", "+"):
            self.compare_format("%z")
            sign = -1 if self.char() == "-" else 1
            self.advance()
            # The hours offset
            if self.sublen >= 2 and self.isdigit() and self.isdigit(1):
                offset_hour = int(self.s[self.pos : self.pos + 2])
                if offset_hour >= 24:
                    raise _ParseError
                self.advance(2)
            elif self.sublen >= 1 and self.isdigit():
                offset_hour = int(self.char())
                self.advance()
            else:
                raise _ParseError
            offset_minute = 0

            # The minutes offset is optional
            if self.sublen > 0:
                # Optional ':'
                if self.char() == ":":
                    self.advance()
                # The minutes offset (at the end of the string)
                if self.sublen >= 2 and self.isdigit() and self.isdigit(1):
                    offset_minute = int(self.s[self.pos : self.pos + 2])
                    if offset_minute >= 60:
                        raise _ParseError
                    self.advance(2)
                elif self.sublen >= 1 and self.isdigit():
                    offset_minute = int(self.char())
                    self.advance()
                else:
                    raise _ParseError
            self.out.offset_minutes = sign * (60 * offset_hour + offset_minute)

        # Skip trailing whitespace
        while self.sublen > 0 and self.char() in _SPACES:
            self.advance()
            self.compare_format(" ")

        if self.sublen != 0 or self.format_len != 0:
            raise _ParseError
        return self.out


def parse_iso8601(dt_str: str, fmt: str) -> ParsedISO | None:
    """Parse like pandas' ISO8601 parser does; None if it would fail."""
    try:
        return _Parser(dt_str, fmt).parse()
    except _ParseError:
        return None
