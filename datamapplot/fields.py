"""Describing metadata columns, and writing them to the page."""

import json
from dataclasses import dataclass, replace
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
