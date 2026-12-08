from __future__ import annotations

import re
import time
import warnings
from datetime import datetime, timezone
from decimal import InvalidOperation

from dateutil.parser import DEFAULTPARSER
from dateutil.tz import tzoffset

from guess_datetime_format._strptime import can_parse
from guess_datetime_format._timelex import _timelex

_DATEUTIL_LEXER_SPLIT = _timelex.split

_DAY_ATTRIBUTE_AND_FORMAT = (("day",), "%d", 2)

# attr name, format, padding (if any)
_DATETIME_ATTRS_TO_FORMAT = [
    (("year", "month", "day", "hour", "minute", "second"), "%Y%m%d%H%M%S", 0),
    (("year", "month", "day", "hour", "minute"), "%Y%m%d%H%M", 0),
    (("year", "month", "day", "hour"), "%Y%m%d%H", 0),
    (("year", "month", "day"), "%Y%m%d", 0),
    (("hour", "minute", "second"), "%H%M%S", 0),
    (("year",), "%Y", 0),
    (("hour", "minute"), "%H%M", 0),
    (("month",), "%B", 0),
    (("month",), "%b", 0),
    (("month",), "%m", 2),
    _DAY_ATTRIBUTE_AND_FORMAT,
    (("hour",), "%H", 2),
    (("minute",), "%M", 2),
    (("second",), "%S", 2),
    (("second", "microsecond"), "%S.%f", 0),
    (("tzinfo",), "%z", 0),
    (("tzinfo",), "%Z", 0),
    (("day_of_week",), "%a", 0),
    (("day_of_week",), "%A", 0),
    (("meridiem",), "%p", 0),
]


def _dateutil_parse(timestr: str, default: datetime, dayfirst: bool) -> datetime:
    """Parse ``timestr`` with dateutil, with the same restrictions as pandas."""
    try:
        res, _ = DEFAULTPARSER._parse(  # type: ignore[attr-defined]
            timestr, dayfirst=dayfirst, yearfirst=False
        )
    except InvalidOperation:
        # GH#51157 dateutil can raise decimal.InvalidOperation
        res = None

    if res is None:
        raise ValueError(f"Unknown datetime string format, unable to parse: {timestr}")

    repl = {}
    for attr in ["year", "month", "day", "hour", "minute", "second", "microsecond"]:
        value = getattr(res, attr)
        if value is not None:
            repl[attr] = value

    if not repl:
        raise ValueError(f"Unable to parse datetime string: {timestr}")

    # May raise ValueError (e.g. "day is out of range for month") or
    # OverflowError (e.g. year=8335394550).
    ret = default.replace(**repl)

    if res.weekday is not None and not res.day:
        # GH#52659
        raise ValueError(
            "Parsing datetimes with weekday but no day information is not supported"
        )
    if res.tzoffset == 0:
        # GH#66827 dateutil resolves "UTC", "GMT", "Z" and "z" to a zero offset
        # regardless of the system timezone, so these are not system-dependent
        # even when they match time.tzname.
        ret = ret.replace(tzinfo=timezone.utc)
    elif res.tzoffset:
        ret = ret.replace(tzinfo=tzoffset(res.tzname, res.tzoffset))
        # dateutil can return a datetime with a tzoffset outside of (-24h, 24h)
        # bounds, which is invalid (can be constructed, but raises if we call
        # str(ret)). This raises ValueError in that case.
        ret.utcoffset()
    elif res.tzname and res.tzname in time.tzname:
        # GH#50791
        raise ValueError(
            f"Parsing '{res.tzname}' as tzlocal (dependent on system timezone) "
            "is not supported"
        )
    elif res.tzname is not None:
        # e.g. "1994 Jan 15 05:16 FOO" where FOO is not recognized
        raise ValueError(
            f'Parsed string "{timestr}" included an unrecognized timezone '
            f'"{res.tzname}".'
        )
    return ret


def _fill_token(token: str, padding: int) -> str:
    if re.search(r"\d+\.\d+", token) is None:
        # For example: 98
        return token.zfill(padding)
    # For example: 00.123
    seconds, nanoseconds = token.split(".")
    seconds = f"{int(seconds):02d}"
    # right-pad so we get nanoseconds, then only take first 6 digits
    # (microseconds) as stdlib datetime doesn't support nanoseconds
    nanoseconds = nanoseconds.ljust(9, "0")[:6]
    return f"{seconds}.{nanoseconds}"


def _maybe_warn_about_dayfirst(format: str, dayfirst: bool) -> None:
    """Warn if guessed datetime format doesn't respect dayfirst argument."""
    day_index = format.find("%d")
    month_index = format.find("%m")

    if (day_index != -1) and (month_index != -1):
        if (day_index > month_index) and dayfirst:
            warnings.warn(
                f"Parsing dates in {format} format when dayfirst=True was specified. "
                "Pass `dayfirst=False` or specify a format to silence this warning.",
                UserWarning,
                stacklevel=3,
            )
        if (day_index < month_index) and not dayfirst:
            warnings.warn(
                f"Parsing dates in {format} format when dayfirst=False (the default) "
                "was specified. "
                "Pass `dayfirst=True` or specify a format to silence this warning.",
                UserWarning,
                stacklevel=3,
            )


def guess_datetime_format(dt_str: str, dayfirst: bool = False) -> str | None:
    """
    Guess the datetime format of a given datetime string.

    This function attempts to deduce the format of a given datetime string. It is
    useful for situations where the datetime format is unknown and needs to be
    determined for proper parsing. The function is not guaranteed to return a format.

    Parameters
    ----------
    dt_str : str
        Datetime string to guess the format of.
    dayfirst : bool, default False
        If True parses dates with the day first, eg 20/01/2005

        .. warning::
            dayfirst=True is not strict, but will prefer to parse
            with day first.

    Returns
    -------
    str or None
        datetime format string (for `strftime` or `strptime`),
        or None if it can't be guessed.

    Warns
    -----
    UserWarning
        If the guessed format puts the day before the month and ``dayfirst``
        is False, or vice versa.

    Examples
    --------
    >>> from guess_datetime_format import guess_datetime_format
    >>> guess_datetime_format('09/13/2023')
    '%m/%d/%Y'

    >>> guess_datetime_format('2023|September|13')
    """
    if not isinstance(dt_str, str):
        raise TypeError(
            "Argument 'dt_str' has incorrect type "
            f"(expected str, got {type(dt_str).__name__})"
        )
    dayfirst = bool(dayfirst)

    datetime_attrs_to_format = list(_DATETIME_ATTRS_TO_FORMAT)
    if dayfirst:
        datetime_attrs_to_format.remove(_DAY_ATTRIBUTE_AND_FORMAT)
        datetime_attrs_to_format.insert(0, _DAY_ATTRIBUTE_AND_FORMAT)

    # Use this instead of the dateutil default of
    # `datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)`
    # as that causes issues on the 29th of February.
    default = datetime(1970, 1, 1)
    try:
        parsed_datetime = _dateutil_parse(dt_str, default=default, dayfirst=dayfirst)
    except (ValueError, OverflowError, InvalidOperation):
        # In case the datetime can't be parsed, its format cannot be guessed
        return None

    # _DATEUTIL_LEXER_SPLIT from dateutil will never raise here
    tokens = _DATEUTIL_LEXER_SPLIT(dt_str)

    # Normalize offset part of tokens.
    # There are multiple formats for the timezone offset.
    # To pass the comparison condition between the output of `strftime` and
    # joined tokens, which is carried out at the final step of the function,
    # the offset part of the tokens must match the '%z' format like '+0900'
    # instead of '+09:00'.
    if parsed_datetime.tzinfo is not None:
        offset_index = None
        if len(tokens) > 0 and tokens[-1] == "Z":
            # the last 'Z' means zero offset
            offset_index = -1
        elif len(tokens) > 1 and tokens[-2] in ("+", "-"):
            # ex. [..., '+', '0900']
            offset_index = -2
        elif len(tokens) > 3 and tokens[-4] in ("+", "-"):
            # ex. [..., '+', '09', ':', '00']
            offset_index = -4

        if offset_index is not None:
            # If the input string has a timezone offset like '+0900',
            # the offset is separated into two tokens, ex. ['+', '0900'].
            # This separation will prevent subsequent processing
            # from correctly parsing the time zone format.
            # So in addition to the format normalization, we rejoin them here.
            try:
                tokens[offset_index] = parsed_datetime.strftime("%z")
            except ValueError:
                # Invalid offset might not have raised in du_parse
                # https://github.com/dateutil/dateutil/issues/188
                return None
            tokens = tokens[: offset_index + 1 or None]

        elif "GMT" in tokens:
            # GH#68193 "GMT" resolves to a zero offset, whose strftime("%Z") is
            # "UTC", so it would not otherwise match %Z; "UTC" matches as-is
            # and "Z" is handled above.
            tokens[tokens.index("GMT")] = parsed_datetime.strftime("%Z")

    format_guess: list[str | None] = [None] * len(tokens)
    found_attrs: set[str] = set()

    for attrs, attr_format, padding in datetime_attrs_to_format:
        # If a given attribute has been placed in the format string, skip
        # over other formats for that same underlying attribute (IE, month
        # can be represented in multiple different ways)
        if set(attrs) & found_attrs:
            continue

        if parsed_datetime.tzinfo is None and attr_format in ("%Z", "%z"):
            continue

        parsed_formatted = parsed_datetime.strftime(attr_format)
        for i, token_format in enumerate(format_guess):
            token_filled = _fill_token(tokens[i], padding)
            if token_format is None and token_filled == parsed_formatted:
                format_guess[i] = attr_format
                tokens[i] = token_filled
                found_attrs.update(attrs)
                break

    # Only consider it a valid guess if we have a year, month and day.
    # We make exceptions for %Y and %Y-%m (only with the `-` separator)
    # as they conform with ISO8601.
    if (
        len({"year", "month", "day"} & found_attrs) != 3
        and format_guess != ["%Y"]
        and not (format_guess == ["%Y", None, "%m"] and tokens[1] == "-")
    ):
        return None

    output_format = []
    for i, guess in enumerate(format_guess):
        if guess is not None:
            # Either fill in the format placeholder (like %Y)
            output_format.append(guess)
        else:
            # Or just the token separate (IE, the dashes in "01-01-2013")
            try:
                # If the token is numeric, then we likely didn't parse it
                # properly, so our guess is wrong
                float(tokens[i])
                return None
            except ValueError:
                pass

            output_format.append(tokens[i])

    # if am/pm token present, replace 24-hour %H, with 12-hour %I
    if "%p" in output_format and "%H" in output_format:
        i = output_format.index("%H")
        output_format[i] = "%I"

    guessed_format = "".join(output_format)

    if not can_parse(dt_str, guessed_format):
        # Doesn't parse, so this can't be the correct format.
        return None
    # rebuild string, capturing any inferred padding
    dt_str = "".join(tokens)
    if parsed_datetime.strftime(guessed_format) == dt_str:
        _maybe_warn_about_dayfirst(guessed_format, dayfirst)
        return guessed_format
    return None
