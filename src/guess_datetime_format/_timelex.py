"""Tokenizer for datetime strings.

Class copied verbatim (modulo formatting) from
https://github.com/dateutil/dateutil/pull/732, by way of pandas.

We use this class to parse and tokenize date strings. However, as it is a
private class in the dateutil library, relying on backwards compatibility is
not practical. Thus, we port the class over.

Licence at LICENSES/DATEUTIL_LICENSE
"""

from __future__ import annotations

import re
from typing import Any

_TOKEN_RE = re.compile(
    r"\s|"
    r"(?<![\.\d])\d+\.\d+(?![\.\d])"
    r"|\d+"
    r"|[a-zA-Z]+"
    r"|[\./:]+"
    r"|[^\da-zA-Z\./:\s]+"
)


class _timelex:
    def __init__(self, instream: object) -> None:
        stream: Any = instream
        if getattr(stream, "decode", None) is not None:
            stream = stream.decode()

        if isinstance(stream, str):
            self.stream = stream
        elif getattr(stream, "read", None) is None:
            raise TypeError(
                "Parser must be a string or character stream, not "
                f"{type(stream).__name__}"
            )
        else:
            self.stream = stream.read()

    def get_tokens(self) -> list[str]:
        """
        Break the time string into lexical units (tokens).

        Lexical units are demarcated by changes in the character set, so any
        continuous string of letters is considered one unit, any continuous
        string of numbers is considered one unit.
        The main complication arises from the fact that dots ('.') can be used
        both as separators (e.g. "Sep.20.2009") or decimal points (e.g.
        "4:30:21.447"). As such, it is necessary to read the full context of
        any dot-separated strings before breaking it into tokens.
        """
        stream = self.stream.replace("\x00", "")

        tokens: list[str | None] = list(_TOKEN_RE.findall(stream))

        # Re-combine token tuples of the form ["59", ",", "456"] because
        # in this context the "," is treated as a decimal
        # (e.g. in python's default logging format)
        for n, token in enumerate(tokens[:-2]):
            # Have to check None b/c it might be replaced during the loop
            if (
                token is not None
                and token.isdigit()
                and tokens[n + 1] == ","
                and tokens[n + 2].isdigit()  # type: ignore[union-attr]
            ):
                tokens[n] = token + "." + tokens[n + 2]  # type: ignore[operator]
                tokens[n + 1] = None
                tokens[n + 2] = None

        return [x for x in tokens if x is not None]

    @classmethod
    def split(cls, s: object) -> list[str]:
        return cls(s).get_tokens()
