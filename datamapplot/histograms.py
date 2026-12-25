import pandas as pd
import numpy as np
from pandas.api.types import is_datetime64_any_dtype
from typing import Tuple, Optional

# Calendar units: (accepted names, period alias, date_range frequency). Weeks
# start on a Monday.
_CALENDAR_UNITS = [
    (("year", "y"), "Y", "YS"),
    (("quarter", "Q", "q"), "Q", "QS"),
    (("month", "M"), "M", "MS"),
    (("week", "W", "w"), "W-SUN", "W-MON"),
    (("day", "d"), "D", "D"),
    (("hour", "h"), "h", "h"),
    (("minute", "min", "m"), "min", "min"),
    (("second", "sec", "s"), "s", "s"),
]
_CALENDAR_CODES = {
    name: (period, frequency)
    for names, period, frequency in _CALENDAR_UNITS
    for name in names
}

# Bin id of values that are in no bin, i.e. missing ones.
_NO_BIN = -1


def _as_series(data):
    """A copy of the data indexed by position, as bin indices refer to points."""
    data = pd.Series(data).reset_index(drop=True)
    if isinstance(data.dtype, pd.DatetimeTZDtype):
        # Bins and labels show the local (wall clock) time.
        data = data.dt.tz_localize(None)
    if data.isna().all():
        raise ValueError("Histogram data has no values that are not missing.")
    return data


def _as_timestamp(value):
    value = pd.Timestamp(value)
    return value.tz_localize(None) if value.tzinfo is not None else value


def _collect_bins(bin_ids, n_bins):
    """Count and list the points of each bin.

    Parameters
    ----------
    bin_ids : np.ndarray
        The bin of each point, as floats; NaN for points in no bin.
    n_bins : int
        The number of bins.

    Returns
    -------
    pd.DataFrame, pd.Series
        A frame with the columns id, count and indices, and the bin ids.
    """
    bin_ids = np.where(np.isnan(bin_ids), _NO_BIN, bin_ids).astype(np.int16)
    order = np.argsort(bin_ids, kind="stable")
    bounds = np.searchsorted(bin_ids[order], np.arange(n_bins + 1))
    bin_data = pd.DataFrame(
        {
            "id": range(n_bins),
            "count": np.diff(bounds),
            "indices": [
                order[start:stop].tolist() for start, stop in zip(bounds, bounds[1:])
            ],
        }
    )
    return bin_data, pd.Series(bin_ids, name="bin_id")


def _add_edges(bin_data, bin_edges):
    bin_data["min_value"] = bin_edges[:-1]
    bin_data["max_value"] = bin_edges[1:]
    # lower bin plus difference over two to allow to dates/times to work with averages as well
    bin_data["mean_value"] = bin_edges[:-1] + (bin_edges[1:] - bin_edges[:-1]) / 2
    return bin_data


def generate_bins_from_numeric_data(
    data: pd.Series,
    n_bins: int = 20,
    histogram_range: Optional[Tuple[float, float]] = None,
):
    """
    Generate bins for numeric data.

    Parameters
    ----------
    data : pd.Series or np.ndarray
        The data to bin.
    n_bins : int
        The number of bins to generate.
    histogram_range : tuple or None
        The (start, end) of the bins; values outside it are counted in the
        first or last bin. By default, the range of the data.

    Returns
    -------
    pd.DataFrame
    A DataFrame with the following columns:
        - id: The bin id.
        - count: The number of data points in the bin.
        - indices: The indices of the data points in the bin.
        - min_value: The minimum value of the bin.
        - max_value: The maximum value of the bin.
        - mean_value: The mean value of the bin.

    pd.Series
    A Series with the bin ids, one per entry in the data; -1 for missing values.
    """
    data = _as_series(data)
    is_temporal = is_datetime64_any_dtype(data.dtype)
    if not is_temporal:
        data = data.astype(float)

    if histogram_range is None:
        if not is_temporal:
            data = data.replace([np.inf, -np.inf], np.nan)
        bin_ids, bin_edges = pd.cut(
            _as_series(data), bins=n_bins, labels=False, retbins=True
        )
        # pandas puts the first edge a little below the data, to include the lowest
        # value; readers would see a range from -7 for values from 9. If all values
        # are the same, the bins are around that one.
        if data.min() < data.max():
            edges = [data.min(), *bin_edges[1:]]
            bin_edges = pd.DatetimeIndex(edges) if is_temporal else np.array(edges)
    else:
        from_value, to_value = histogram_range
        if is_temporal:
            from_value, to_value = _as_timestamp(from_value), _as_timestamp(to_value)
            bin_edges = pd.date_range(from_value, to_value, periods=n_bins + 1)
        else:
            bin_edges = np.linspace(from_value, to_value, n_bins + 1)
        if not from_value < to_value:
            raise ValueError(
                f"histogram_range must be (start, end) with start < end, "
                f"got {histogram_range!r}"
            )
        # Values outside the range count towards the end bins.
        bin_ids = pd.cut(
            data.clip(from_value, to_value),
            bin_edges,
            labels=False,
            include_lowest=True,
        )

    bin_data, bin_ids = _collect_bins(bin_ids.to_numpy(dtype=float), n_bins)
    return _add_edges(bin_data, bin_edges), bin_ids


def generate_bins_from_categorical_data(
    data: pd.Series,
    max_bins: int = 20,
    histogram_range: Optional[Tuple[float, float]] = None,
):
    """
    Generate bins for categorical data.

    Parameters
    ----------
    data : pd.Series or np.ndarray
        The data to bin.
    max_bins : int
        The maximum number of bins to generate.

    Returns
    -------
    pd.DataFrame
    A DataFrame with the following columns:
        - id: The bin id.
        - count: The number of data points in the bin.
        - indices: The indices of the data points in the bin.
        - min_value: The minimum value of the bin.
        - max_value: The maximum value of the bin.
        - mean_value: The mean value of the bin.

    pd.Series
    A Series with the bin ids, one per entry in the data; -1 for missing values.
    """
    data = _as_series(data)
    dtype = data.dtype
    data = data.astype(object)
    top_values = data.value_counts().head(max_bins - 1).index
    labels = data.where(data.isin(top_values) | data.isna(), "Other")
    if isinstance(dtype, pd.CategoricalDtype):
        # Keep the order of the categories.
        present = set(labels.dropna())
        categories = [c for c in dtype.categories if c in present]
        if "Other" in present and "Other" not in categories:
            categories.append("Other")
        codes = pd.Categorical(labels, categories=categories).codes
    else:
        codes, categories = pd.factorize(labels, sort=True)

    # Missing values have the code -1.
    bin_data, bin_ids = _collect_bins(
        np.where(codes < 0, np.nan, codes), len(categories)
    )
    bin_data["label"] = np.asarray(categories, dtype=object)
    bin_data["min_value"] = bin_data["id"]
    bin_data["max_value"] = bin_data["id"]
    bin_data["mean_value"] = bin_data["label"]
    return bin_data, bin_ids


def generate_bins_from_temporal_data(
    data: pd.Series,
    group_by: str = "year",
    histogram_range: Optional[Tuple[float, float]] = None,
):
    """
    Generate bins for temporal data.

    Parameters
    ----------
    data : pd.Series or np.ndarray
        The data to bin.
    group_by : str
        The temporal unit to group by. Can be one of "year", "quarter", "month", "week", "day", "hour",
        "minute", or "second".

    Returns
    -------
    pd.DataFrame
    A DataFrame with the following columns:
        - id: The bin id.
        - count: The number of data points in the bin.
        - indices: The indices of the data points in the bin.
        - min_value: The minimum value of the bin.
        - max_value: The maximum value of the bin.
        - mean_value: The mean value of the bin.

    pd.Series
    A Series with the bin ids, one per entry in the data; -1 for missing values.
    """
    if group_by not in _CALENDAR_CODES:
        raise ValueError(
            f"Cannot group dates by {group_by!r}. Must be one of: "
            + ", ".join(names[0] for names, _, _ in _CALENDAR_UNITS)
        )
    period_code, frequency_code = _CALENDAR_CODES[group_by]
    data = _as_series(data)

    if histogram_range is None:
        from_value, to_value = data.min(), data.max()
        last_period = to_value.to_period(period_code)
    else:
        from_value, to_value = (_as_timestamp(value) for value in histogram_range)
        if not from_value < to_value:
            raise ValueError(
                f"histogram_range must be (start, end) with start < end, "
                f"got {histogram_range!r}"
            )
        # The end of the range is exclusive if a new period starts there.
        last_period = to_value.to_period(period_code)
        if last_period.start_time == to_value:
            last_period -= 1

    bin_edges = pd.date_range(
        from_value.to_period(period_code).start_time,
        (last_period + 1).start_time,
        freq=frequency_code,
    )
    n_bins = len(bin_edges) - 1
    # A date belongs to the period it starts; those outside the range count
    # towards the end bins.
    bin_ids = np.clip(
        np.searchsorted(bin_edges.values, data.values, side="right") - 1, 0, n_bins - 1
    )
    bin_data, bin_ids = _collect_bins(np.where(data.isna(), np.nan, bin_ids), n_bins)
    return _add_edges(bin_data, bin_edges), bin_ids
