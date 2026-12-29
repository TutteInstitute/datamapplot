"""Describing metadata columns, and writing them to the page."""

import json
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd
from pandas.api.types import (
    is_bool_dtype,
    is_datetime64_any_dtype,
    is_numeric_dtype,
)

FIELD_KINDS = ("number", "date", "category", "text")

# A string column with at most this many distinct values is taken to be
# categorical.
_MAX_CATEGORIES = 50


@dataclass(frozen=True)
class Field:
    """A metadata column, and how a widget should present it.

    Wherever a widget accepts a ``Field``, a plain column name works too.

    Parameters
    ----------
    name : str
        The column: ``"hover_text"``, or a column of ``extra_point_data``.

    label : str or None, optional
        The name to display. Default is None (the column name).

    kind : str or None, optional
        One of ``"number"``, ``"date"``, ``"category"`` or ``"text"``.
        Default is None (inferred from the data).

    format : str or None, optional
        A `d3 format <https://d3js.org/d3-format>`__ string for numbers, or a
        `d3 time format <https://d3js.org/d3-time-format>`__ string for dates.

    html : bool, optional
        Whether values are HTML to be rendered as such. Default is False:
        values are shown as plain text.
    """

    name: str
    label: Optional[str] = None
    kind: Optional[str] = None
    format: Optional[str] = None
    html: bool = False

    def __post_init__(self):
        if self.kind is not None and self.kind not in FIELD_KINDS:
            raise ValueError(
                f"Invalid field kind {self.kind!r}. "
                f"Must be one of: {', '.join(FIELD_KINDS)}"
            )

    @classmethod
    def of(cls, field):
        """Return ``field`` itself, or a ``Field`` for a column name."""
        return field if isinstance(field, cls) else cls(field)

    def resolve(self, metadata):
        """Check the column exists, and fill in the label and kind.

        Parameters
        ----------
        metadata : pd.DataFrame
            The point metadata.

        Returns
        -------
        Field

        Raises
        ------
        ValueError
            If there is no such column.
        """
        if self.name not in metadata.columns:
            available = ", ".join(str(name) for name in metadata.columns) or "none"
            raise ValueError(
                f"There is no metadata column {self.name!r}. "
                f"Available columns: {available}"
            )
        return replace(
            self,
            label=self.label if self.label is not None else str(self.name),
            kind=self.kind or infer_kind(metadata[self.name]),
        )

    def to_dict(self):
        """The field as passed to JavaScript."""
        return {
            "name": str(self.name),
            "label": self.label if self.label is not None else str(self.name),
            "kind": self.kind,
            "format": self.format,
            "html": self.html,
        }


def infer_kind(column):
    """Infer the kind of a metadata column from its values."""
    if isinstance(column.dtype, pd.CategoricalDtype) or is_bool_dtype(column.dtype):
        return "category"
    if is_datetime64_any_dtype(column.dtype):
        return "date"
    if is_numeric_dtype(column.dtype):
        return "number"
    values = column.dropna()
    try:
        n_unique = values.nunique()
    except TypeError:  # unhashable values, such as lists
        return "text"
    # Few distinct values, and each of them repeated on average.
    if n_unique <= _MAX_CATEGORIES and 2 * n_unique <= len(values):
        return "category"
    return "text"


# Enough colours to tell apart; the same as the first default colormap
_CATEGORY_COLORS = [
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#d62728",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#bcbd22",
    "#17becf",
]
_OTHER_COLOR = "#999999"


def column_as(column, kind):
    """Convert a metadata column to a kind, if it is not of that kind already."""
    if kind == infer_kind(column):
        return column
    if kind == "number":
        return pd.to_numeric(column)
    if kind == "date":
        return pd.to_datetime(column)
    if kind == "category" and not isinstance(column.dtype, pd.CategoricalDtype):
        return column.astype("category")
    return column


def read_values(values, metadata, name):
    """Get the values of an option that takes a column or an array.

    Parameters
    ----------
    values : str, Field or array-like
        A metadata column, or a value for each point.
    metadata : pd.DataFrame
        The point metadata.
    name : str
        The name of the option, for error messages.

    Returns
    -------
    pd.Series, Field or None
        The values, and the field they are from.
    """
    if isinstance(values, (str, Field)):
        field = Field.of(values).resolve(metadata)
        return column_as(metadata[field.name], field.kind), field
    values = pd.Series(values).reset_index(drop=True)
    if len(values) != len(metadata):
        raise ValueError(
            f"{name} has {len(values)} values, but there are {len(metadata)} points"
        )
    return values, None


def split_by_category(values, colors=None, max_categories=9):
    """Split points into categories with a colour each.

    Parameters
    ----------
    values : pd.Series
        The category of each point.
    colors : dict or None, optional
        The colour of each category. By default, colours are chosen.
    max_categories : int, optional
        The rest of the categories are combined into "Other". Default is 9.

    Returns
    -------
    dict
        ``names`` and ``colors`` of the categories, and the ``codes`` of the points.
    """
    values = values.reset_index(drop=True)
    if isinstance(values.dtype, pd.CategoricalDtype):
        present = values.cat.remove_unused_categories().cat.categories
    else:
        present = pd.Index(values.dropna().unique())
        try:
            present = present.sort_values()
        except TypeError:  # values of several types
            pass
    if is_numeric_dtype(values.dtype) and len(present) > _MAX_CATEGORIES:
        raise ValueError(
            f"Cannot tell apart {len(present)} different numbers by colour. "
            "Use a column of categories, or bin the values first."
        )
    names = list(present)
    if len(names) > max_categories:
        largest = set(values.value_counts().index[: max_categories - 1])
        names = [name for name in names if name in largest]
    positions = {name: i for i, name in enumerate(names)}
    colors = {str(key): value for key, value in (colors or {}).items()}
    page_names = [str(name) for name in names]
    page_colors = [
        colors.get(name, _CATEGORY_COLORS[i % len(_CATEGORY_COLORS)])
        for i, name in enumerate(page_names)
    ]
    codes = values.astype(object).map(positions).to_numpy(dtype=float, na_value=np.nan)
    for name, mask in [
        ("Other", np.isnan(codes) & values.notna().to_numpy()),
        ("Missing", values.isna().to_numpy()),
    ]:
        if mask.any():
            codes[mask] = len(page_names)
            page_names.append(name)
            page_colors.append(colors.get(name, _OTHER_COLOR))
    return {
        "names": page_names,
        "colors": page_colors,
        "codes": codes.astype(int).tolist(),
    }


def _json_default(value):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (np.ndarray, pd.Series, pd.Index)):
        return value.tolist()
    if isinstance(value, (set, frozenset)):
        return list(value)
    return str(value)


def _without_nan(value):
    """Replace NaN and infinities by None, also in nested containers."""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _without_nan(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset, np.ndarray)):
        return [_without_nan(item) for item in value]
    return value


def _date_strings(column):
    """ISO strings, without the time if there is none in the whole column."""
    if isinstance(column.dtype, pd.DatetimeTZDtype):
        column = column.dt.tz_localize(None)
    has_time = (column.dropna() != column.dropna().dt.normalize()).any()
    return column.dt.strftime("%Y-%m-%dT%H:%M:%S" if has_time else "%Y-%m-%d")


def _column_values(column):
    if is_datetime64_any_dtype(column.dtype):
        column = _date_strings(column)
    elif is_numeric_dtype(column.dtype) and not column.isna().any():
        values = column.to_numpy()
        if values.dtype.kind != "f" or np.isfinite(values).all():
            return column.tolist()
        column = column.replace([np.inf, -np.inf], np.nan)
    missing = column.isna().to_numpy()
    return [
        None if is_missing else value
        for value, is_missing in zip(column.tolist(), missing)
    ]


def metadata_to_json(metadata, chunk_size=None, n_chunks=1):
    """Write point metadata as JSON that browsers can parse.

    Missing and infinite values become ``null``, and dates ISO strings.

    Parameters
    ----------
    metadata : pd.DataFrame
        The point metadata.
    chunk_size : int or None, optional
        The number of rows in each chunk. Default is None (all of them).
    n_chunks : int, optional
        The number of chunks, the last of which may be empty. Default is 1.

    Yields
    ------
    bytes
        A JSON object with a list of values per column, for each chunk.
    """
    # Positional access, as column names may not be unique.
    columns = {
        str(name): _column_values(metadata.iloc[:, i])
        for i, name in enumerate(metadata.columns)
    }
    if chunk_size is None:
        chunk_size = len(metadata)
    for i in range(n_chunks):
        rows = slice(i * chunk_size, (i + 1) * chunk_size)
        chunk = {name: values[rows] for name, values in columns.items()}
        try:
            text = json.dumps(chunk, default=_json_default, allow_nan=False)
        except (TypeError, ValueError):
            text = json.dumps(
                _without_nan(chunk),
                default=lambda value: _without_nan(_json_default(value)),
            )
        yield text.encode()


def _naive_dates(column):
    column = column_as(column, "date")
    if isinstance(column.dtype, pd.DatetimeTZDtype):
        column = column.dt.tz_localize(None)
    return column


def _page_categories(column):
    """The distinct values of a column as they are on the page, with their counts.

    Categories keep their order; numbers, dates and booleans are sorted, and other
    values start with the most frequent one. Missing values (None) come last.
    """
    try:
        counts = Counter(_column_values(column))
    except TypeError:  # unhashable values, such as lists
        raise ValueError(
            f"The values in {column.name!r} are not categories to choose from"
        ) from None
    n_missing = counts.pop(None, 0)
    if isinstance(column.dtype, pd.CategoricalDtype):
        order = _column_values(pd.Series(column.cat.categories))
        values = [value for value in order if value in counts]
    elif is_datetime64_any_dtype(column.dtype) or is_numeric_dtype(column.dtype):
        values = sorted(counts)
    else:
        values = sorted(counts, key=lambda value: (-counts[value], str(value)))
    result = [(value, counts[value]) for value in values]
    return result + ([(None, n_missing)] if n_missing else [])


def filter_field(field, metadata):
    """Describe a column for a control to filter by it.

    Parameters
    ----------
    field : Field
        The column.
    metadata : pd.DataFrame
        The point metadata.

    Returns
    -------
    dict
        The field for JavaScript. For categories, it also has the ``values`` and
        their ``counts``. For numbers and dates, there are the ``min`` and
        ``step`` of a slider and the number of steps, ``n_steps``; dates are in
        milliseconds. ``point_values`` has the value of each point, if they are
        not those of the metadata.
    """
    field = field.resolve(metadata)
    column = metadata[field.name]
    result = field.to_dict()
    if field.kind == "category":
        categories = _page_categories(column)
        result["values"] = [value for value, _ in categories]
        result["counts"] = [count for _, count in categories]
        return result
    if field.kind == "text":
        return result

    is_date = field.kind == "date"
    if is_date:
        dates = _naive_dates(column)
        numbers = (dates - pd.Timestamp(0)) / pd.Timedelta(milliseconds=1)
        numbers = numbers.to_numpy(dtype=float)
    else:
        numbers = column_as(column, "number").to_numpy(dtype=float, na_value=np.nan)
        numbers = np.where(np.isfinite(numbers), numbers, np.nan)
    if field.kind != infer_kind(column):
        result["point_values"] = [None if np.isnan(x) else x for x in numbers.tolist()]
    present = numbers[~np.isnan(numbers)]
    if len(present) == 0:
        return {**result, "min": None}

    low, high = present.min(), present.max()
    if is_date:
        # Days, unless the dates are within a few of them
        units = [1000 * s for s in (1, 60, 600, 3600, 86400)]
        step = next((u for u in units if (high - low) / u <= 1000), units[-1])
        if (present % units[-1] == 0).all():
            step = units[-1]
        decimals = 0
    else:
        # A power of ten, for 200 to 2000 steps
        exponent = int(np.floor(np.log10((high - low) / 200))) if high > low else 0
        if (present == np.round(present)).all():
            exponent = max(exponent, 0)
        step = 10.0**exponent
        decimals = max(-exponent, 0)
    if high == low:
        return {**result, "min": low, "step": step, "n_steps": 0, "decimals": 20}
    start = np.floor(low / step + 1e-9) * step
    n_steps = int(np.ceil((high - start) / step - 1e-9))
    return {
        **result,
        "min": round(start, decimals),
        "step": step,
        "n_steps": n_steps,
        "decimals": decimals,
    }


def filter_for_page(field, value, metadata):
    """Check the filter of a field, and convert it for the page.

    Parameters
    ----------
    field : Field
        The column.
    value : tuple, list or str
        See ``initial`` of :class:`~datamapplot.FilterWidget`.
    metadata : pd.DataFrame
        The point metadata.

    Returns
    -------
    list or str
        A list of values, ``[from, to]``, or a text.
    """
    field = field.resolve(metadata)
    name = field.name
    if field.kind == "text":
        if not isinstance(value, str):
            raise ValueError(f"The filter of {name!r} must be a text, not {value!r}.")
        return value
    if field.kind == "category":
        given = (
            list(value)
            if isinstance(value, (list, tuple, set, np.ndarray))
            else [value]
        )
        values = [item for item, _ in _page_categories(metadata[name])]
        found = []
        for item in given:
            missing = item is None or (isinstance(item, float) and np.isnan(item))
            if isinstance(item, (pd.Timestamp, np.datetime64, date)):
                # Dates may be on the page with or without a time
                matches = [
                    v for v in values if v and pd.Timestamp(v) == pd.Timestamp(item)
                ]
            else:
                matches = [
                    v
                    for v in values
                    if (v is None if missing else v == item or str(v) == str(item))
                ]
            if not matches:
                shown = ", ".join(repr(v) for v in values[:10])
                more = ", ..." if len(values) > 10 else ""
                raise ValueError(
                    f"{name!r} has no value {item!r}. The values are: {shown}{more}"
                )
            found.append(matches[0])
        return found

    if isinstance(value, str) or not hasattr(value, "__len__") or len(value) != 2:
        raise ValueError(
            f"The filter of {name!r} must be (from, to), where either can be None, "
            f"not {value!r}."
        )
    convert = _page_date if field.kind == "date" else float
    try:
        low, high = [None if end is None else convert(end) for end in value]
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"The filter of {name!r} is not a range of {field.kind}s: {value!r}"
        ) from error
    if low is not None and high is not None and low > high:
        raise ValueError(f"The filter of {name!r} ends before it begins: {value!r}.")
    return [low, high]


def _page_date(value):
    timestamp = pd.Timestamp(value)
    if timestamp is pd.NaT:
        raise ValueError("not a date")
    timestamp = timestamp.tz_localize(None)
    has_time = timestamp != timestamp.normalize()
    return timestamp.strftime("%Y-%m-%dT%H:%M:%S" if has_time else "%Y-%m-%d")
