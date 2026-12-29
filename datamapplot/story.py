"""Views of a data map for :class:`~datamapplot.StoryWidget`.

For instance::

    StoryWidget(
        [
            StoryView("The whole map", "Each point is a paper."),
            StoryView("Physics", "It has many small topics.", cluster="Physics"),
            StoryView("Since 2020", filters={"year": (2020, None)}),
        ]
    )
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from datamapplot.annotations import find_label

# The least that a view shows, as a part of the map
_MIN_EXTENT = 0.05


@dataclass(frozen=True)
class StoryView:
    """A view of the map, with a text.

    A view takes effect as a whole: what is not given is as it was when the plot
    opened, whichever view was shown before. At most one of ``bounds``,
    ``cluster`` and ``center`` can be given.

    Parameters
    ----------
    name : str, optional
        The heading.

    text : str, optional
        What to tell readers about this view.

    bounds : tuple of float, optional
        The part of the map to show, as ``(xmin, xmax, ymin, ymax)`` in the
        coordinates of the data map.

    cluster : str, optional
        The name of a cluster to zoom to. If several have the same name, the first.

    center : tuple of float, optional
        The point ``(x, y)`` to zoom to, in the coordinates of the data map.

    zoom : float, optional
        With ``center``, how many times closer than the whole map. Default is 4.

    colormap : str, optional
        The colormap to use: its field, or the name shown. This needs a
        :class:`~datamapplot.ColormapSelectorWidget`.

    search : str, optional
        A text to search for. This needs a :class:`~datamapplot.SearchWidget`,
        and uses the first one.

    filters : dict, optional
        Filters by field, as for ``initial`` of :class:`~datamapplot.FilterWidget`.
        This needs such a widget with these fields.

    html : bool, optional
        Whether the text is HTML. Default is False: it is plain text.
    """

    name: str = ""
    text: str = ""
    bounds: Optional[Sequence[float]] = None
    cluster: Optional[str] = None
    center: Optional[Tuple[float, float]] = None
    zoom: Optional[float] = None
    colormap: Optional[str] = None
    search: Optional[str] = None
    filters: Optional[Dict[str, Any]] = None
    html: bool = False

    def __post_init__(self):
        given = [
            name
            for name in ("bounds", "cluster", "center")
            if getattr(self, name) is not None
        ]
        if len(given) > 1:
            raise ValueError(
                f"The view {self.name!r} has both {given[0]} and {given[1]}; "
                "give only one of them."
            )
        for name, length in [("bounds", 4), ("center", 2)]:
            value = getattr(self, name)
            if value is None:
                continue
            try:
                numbers = np.asarray(value, dtype=float)
            except (TypeError, ValueError):
                numbers = np.array([])
            if numbers.shape != (length,) or not np.isfinite(numbers).all():
                raise ValueError(f"{name} must be {length} numbers, not {value!r}.")
        if self.bounds is not None:
            xmin, xmax, ymin, ymax = self.bounds
            if xmin > xmax or ymin > ymax:
                raise ValueError(
                    f"bounds must be (xmin, xmax, ymin, ymax), not {self.bounds!r}."
                )
        if self.zoom is not None:
            if self.center is None:
                raise ValueError("zoom needs a center.")
            if not self.zoom > 0:
                raise ValueError(f"zoom must be more than 0, not {self.zoom!r}.")

    @classmethod
    def of(cls, view):
        """Return ``view`` itself, or a ``StoryView`` for a dict of its options."""
        if isinstance(view, cls):
            return view
        if isinstance(view, dict):
            return cls(**view)
        raise TypeError(f"A view must be a StoryView or a dict, not {view!r}.")

    def page_bounds(self, context):
        """The part of the map to show, in the coordinates of the page.

        Parameters
        ----------
        context : WidgetContext
            The contents of the plot.

        Returns
        -------
        list of float or None
            ``[xmin, xmax, ymin, ymax]``, or None to show what the plot opens with.
        """
        points = context.points[["x", "y"]].to_numpy(dtype=float)
        map_min, map_max = points.min(axis=0), points.max(axis=0)
        extent = map_max - map_min
        if self.bounds is not None:
            xmin, xmax, ymin, ymax = self.bounds
            low = np.array(context.to_page(xmin, ymin))
            high = np.array(context.to_page(xmax, ymax))
        elif self.center is not None:
            center = np.array(context.to_page(*self.center))
            half = extent / (4.0 if self.zoom is None else self.zoom) / 2
            # As close as was asked for
            return _as_bounds(center - half, center + half)
        elif self.cluster is not None:
            label = find_label(self.cluster, context.labels, "to zoom to")
            members = label.get("relatedPoints")
            if isinstance(members, (list, np.ndarray)) and len(members) > 0:
                # Without the few points that are far from the others
                low, high = np.percentile(points[np.asarray(members)], [2, 98], axis=0)
            else:
                center = np.array([label["x"], label["y"]], dtype=float)
                low, high = center - extent / 8, center + extent / 8
        else:
            return None
        padding = np.maximum(0, _MIN_EXTENT * extent - (high - low)) / 2
        return _as_bounds(low - padding, high + padding)


def _as_bounds(low, high):
    return [float(low[0]), float(high[0]), float(low[1]), float(high[1])]
