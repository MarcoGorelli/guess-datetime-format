# guess-datetime-format

Guess the `strftime`/`strptime` format of a datetime string.

This is the `guess_datetime_format` function from
[pandas](https://github.com/pandas-dev/pandas) (`pandas.tseries.api.guess_datetime_format`),
factored out into a small pure-Python package whose only dependency is
`python-dateutil`.

```python
>>> from guess_datetime_format import guess_datetime_format
>>> guess_datetime_format("2011-12-30T00:00:00+09:00")
'%Y-%m-%dT%H:%M:%S%z'
>>> guess_datetime_format("01/01/2011", dayfirst=True)
'%d/%m/%Y'
>>> guess_datetime_format("2023|September|13") is None
True

```

`None` is returned when no format can be guessed. A guess is only made when the
string contains a year, month and day (except for the ISO8601 forms `%Y` and
`%Y-%m`).

A `UserWarning` is emitted when the guessed format disagrees with `dayfirst`
(e.g. `"30-1-2011"` gives `%d-%m-%Y` even though `dayfirst=False`).

## Differences from pandas

pandas checks its guess by parsing the string with its own `array_strptime`.
This package does that check with a small regex-based parser instead, which
copies the relevant pandas behaviour: up to 9 fractional-second digits for `%f`,
IANA names for `%Z`, and lenient ISO8601 offsets such as `+9` or `+9:0` for `%z`.

Month and weekday names (`%b`, `%B`, `%a`, `%A`) are matched using the current
`LC_TIME` locale, as in pandas.

## License

BSD-3-Clause, same as pandas. The tokenizer in `_timelex.py` is derived from
dateutil; see `LICENSES/DATEUTIL_LICENSE`.
