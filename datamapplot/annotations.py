"""
Annotations for the :class:`~datamapplot.AnnotationWidget`.

The classes here describe annotations in the coordinates of the data map that is
plotted, or relative to its cluster labels::

    AnnotationWidget(
        initial_annotations=[
            TextNote("Start here", (2.5, 7.1), bold=True),
            Arrow((2.5, 7.0), "Astronomy"),
            Circle("Biology", radius=1.5),
        ]
    )
"""

import json
import math
from dataclasses import dataclass
from numbers import Real
from pathlib import Path
from typing import Optional, Tuple, Union

from matplotlib.colors import is_color_like, to_hex, to_rgb

Position = Union[Tuple[float, float], str]

# The positions, and the other fields that must be there, in exported files.
_POSITIONS = {
    "text": ("position",),
    "arrow": ("start", "end"),
    "circle": ("center",),
    "rectangle": ("topLeft", "bottomRight"),
}


def _is_number(value):
    return (
        isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)
    )


def _number(value, name, minimum=0):
    if value is not None and not (_is_number(value) and value >= minimum):
        raise ValueError(
            f"{name} must be a number of at least {minimum}, not {value!r}."
        )
    return None if value is None else float(value)


def _color(value, name):
    if value is not None and not is_color_like(value):
        raise ValueError(f"{name} must be a color, not {value!r}.")
    return None if value is None else to_hex(value, keep_alpha=True)


def _text_color_on(background):
    """Black or white, whichever can be read on the background, if there is one."""
    if background is None:
        return None
    red, green, blue = to_rgb(background)
    return "#000000" if 0.299 * red + 0.587 * green + 0.114 * blue > 0.5 else "#ffffff"


def _position(value, name):
    if isinstance(value, str):
        return value
    try:
        x, y = value
    except (TypeError, ValueError):
        x = y = None
    if not (_is_number(x) and _is_number(y)):
        raise ValueError(
            f"{name} must be (x, y) or the name of a cluster, not {value!r}."
        )
    return {"x": float(x), "y": float(y)}


def _without_none(annotation):
    return {key: value for key, value in annotation.items() if value is not None}


class _Annotation:
    def __post_init__(self):
        self.to_dict()  # raises if something is wrong


@dataclass
class TextNote(_Annotation):
    """Text on the map.

    Parameters
    ----------
    text : str
        The text, which can have several lines.

    position : (float, float) or str
        Where the text is, in the coordinates of the data map, or the name of a
        cluster to put it at the cluster's label.

    color : color, optional
        By default the text color of the widget, or black or white if there is a
        ``background``.

    size : float, optional
        Font size in pixels. By default that of the widget.

    bold : bool, optional
        Default is False.

    background : color, optional
        The color behind the text. By default there is none.

    align : {"left", "center"}, optional
        Whether the position is the top left corner (the default), or the center,
        of the text.

    offset : (float, float), optional
        Moves the text by a number of pixels to the right and down, for instance
        to put it below the label of a cluster.

    zoom : float, optional
        The zoom level at which the text has its size; it then grows and shrinks
        with the map. By default the size is always the same.
    """

    text: str
    position: Position
    color: Optional[str] = None
    size: Optional[float] = None
    bold: bool = False
    background: Optional[str] = None
    align: str = "left"
    offset: Tuple[float, float] = (0, 0)
    zoom: Optional[float] = None

    def to_dict(self):
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError(
                f"The text of a TextNote must be a string, not {self.text!r}."
            )
        if self.align not in ("left", "center"):
            raise ValueError(f'align must be "left" or "center", not {self.align!r}.')
        offset = _position(self.offset, "offset")
        if isinstance(offset, str):
            raise ValueError(f"offset must be (x, y), not {self.offset!r}.")
        background = _color(self.background, "background")
        return _without_none(
            {
                "type": "text",
                "text": self.text,
                "position": _position(self.position, "position"),
                "color": _color(self.color, "color") or _text_color_on(background),
                "size": _number(self.size, "size", 1),
                "fontWeight": "bold" if self.bold else None,
                "backgroundColor": background,
                "align": self.align,
                "offset": offset,
                "createdAtZoom": _number(self.zoom, "zoom", -math.inf),
            }
        )


@dataclass
class Arrow(_Annotation):
    """An arrow on the map.

    Parameters
    ----------
    start, end : (float, float) or str
        Where the arrow starts and where it points to, in the coordinates of the
        data map, or the name of a cluster.

    color : color, optional
        By default the stroke color of the widget.

    width : float, optional
        Line width in pixels. By default that of the widget.
    """

    start: Position
    end: Position
    color: Optional[str] = None
    width: Optional[float] = None

    def to_dict(self):
        return _without_none(
            {
                "type": "arrow",
                "start": _position(self.start, "start"),
                "end": _position(self.end, "end"),
                "color": _color(self.color, "color"),
                "width": _number(self.width, "width"),
            }
        )


@dataclass
class Circle(_Annotation):
    """A circle on the map.

    Parameters
    ----------
    center : (float, float) or str
        The center, in the coordinates of the data map, or the name of a cluster.

    radius : float
        The radius, in the units of the data map.

    color : color, optional
        By default the stroke color of the widget.

    width : float, optional
        Line width in pixels. By default that of the widget.

    fill : color, optional
        The color inside. By default the same as ``color``.

    fill_opacity : float, optional
        Between 0 (nothing inside) and 1. By default that of the widget.
    """

    center: Position
    radius: float
    color: Optional[str] = None
    width: Optional[float] = None
    fill: Optional[str] = None
    fill_opacity: Optional[float] = None

    def to_dict(self):
        if not _is_number(self.radius) or self.radius <= 0:
            raise ValueError(f"radius must be a positive number, not {self.radius!r}.")
        return _without_none(
            {
                "type": "circle",
                "center": _position(self.center, "center"),
                "radius": float(self.radius),
                **_shape_style(self),
            }
        )


@dataclass
class Rectangle(_Annotation):
    """A rectangle on the map.

    Parameters
    ----------
    corner, opposite_corner : (float, float) or str
        Two opposite corners, in the coordinates of the data map, or the names of
        clusters.

    color, width, fill, fill_opacity
        As for :class:`Circle`.
    """

    corner: Position
    opposite_corner: Position
    color: Optional[str] = None
    width: Optional[float] = None
    fill: Optional[str] = None
    fill_opacity: Optional[float] = None

    def to_dict(self):
        return _without_none(
            {
                "type": "rectangle",
                "topLeft": _position(self.corner, "corner"),
                "bottomRight": _position(self.opposite_corner, "opposite_corner"),
                **_shape_style(self),
            }
        )


def _shape_style(shape):
    opacity = _number(shape.fill_opacity, "fill_opacity")
    if opacity is not None and opacity > 1:
        raise ValueError(f"fill_opacity must be between 0 and 1, not {opacity}.")
    color = _color(shape.color, "color")
    return {
        "strokeColor": color,
        "strokeWidth": _number(shape.width, "width"),
        "fillColor": _color(shape.fill, "fill") or color,
        "fillOpacity": opacity,
    }


def _check_exported(annotation):
    """Raise a ValueError if an annotation in the format of exported files is wrong."""
    kind = annotation.get("type")
    if kind not in _POSITIONS:
        raise ValueError(
            f"its type must be one of {', '.join(_POSITIONS)}, not {kind!r}"
        )
    for name in _POSITIONS[kind]:
        position = annotation.get(name)
        if isinstance(position, str):
            continue
        if not isinstance(position, dict) or not all(
            _is_number(position.get(axis)) for axis in "xy"
        ):
            raise ValueError(
                f'{name} must be {{"x": ..., "y": ...}} or the name of a cluster, not {position!r}'
            )
    if kind == "text" and not isinstance(annotation.get("text"), str):
        raise ValueError("it has no text")
    if kind == "circle" and not _is_number(annotation.get("radius")):
        raise ValueError("it has no radius")


def read_annotations(annotations):
    """A list of valid annotations, from any of the forms that users can give.

    Parameters
    ----------
    annotations : list, dict, str, Path or None
        Annotations as objects or dicts, or what the widget exports: the path of
        the file, or its contents.

    Returns
    -------
    list
        Annotation objects and dicts.
    """
    if annotations is None:
        return []
    if isinstance(annotations, (str, Path)):
        annotations = json.loads(Path(annotations).read_text(encoding="utf-8"))
    if isinstance(annotations, dict) and "annotations" in annotations:
        annotations = annotations["annotations"]
    if isinstance(annotations, (dict, _Annotation)):
        annotations = [annotations]
    annotations = list(annotations)
    for i, annotation in enumerate(annotations):
        if isinstance(annotation, _Annotation):
            continue
        if not isinstance(annotation, dict):
            raise ValueError(
                f"Annotation {i} must be a TextNote, Arrow, Circle, Rectangle or dict, "
                f"not {annotation!r}."
            )
        try:
            _check_exported(annotation)
        except ValueError as error:
            raise ValueError(f"Annotation {i} is not valid: {error}.") from None
    return annotations


def annotations_for_page(annotations, context=None):
    """The annotations as the page needs them.

    Objects have the coordinates of the data map, and dicts those of the page, as
    exported from there. Without a context, clusters keep their names and
    coordinates are taken to be those of the page.

    Parameters
    ----------
    annotations : list
        As returned by :func:`read_annotations`.
    context : WidgetContext, optional
        The plot.

    Returns
    -------
    list of dict
    """
    result = []
    for annotation in annotations:
        in_data_space = isinstance(annotation, _Annotation)
        annotation = annotation.to_dict() if in_data_space else dict(annotation)
        if context is not None:
            for name in _POSITIONS[annotation["type"]]:
                position = annotation[name]
                if isinstance(position, str):
                    annotation[name] = _label_position(position, context.labels)
                elif in_data_space:
                    x, y = context.to_page(position["x"], position["y"])
                    annotation[name] = {"x": x, "y": y}
            if in_data_space and "radius" in annotation:
                annotation["radius"] *= context.scale
        result.append(annotation)
    return result


def _label_position(name, labels):
    label = find_label(name, labels, "to put an annotation at")
    return {"x": float(label["x"]), "y": float(label["y"])}


def find_label(name, labels, purpose):
    """The first row of the labels with the name of a cluster.

    Raises a ValueError, which mentions the purpose, if there is none.
    """
    # Long names have been wrapped to several lines
    names = (
        [" ".join(str(label).split()) for label in labels["label"]]
        if "label" in labels
        else []
    )
    try:
        return labels.iloc[names.index(" ".join(str(name).split()))]
    except ValueError:
        more = ", ..." if len(names) > 10 else ""
        raise ValueError(
            f"There is no cluster {name!r} {purpose}. The clusters are: "
            f"{', '.join(names[:10]) or 'none'}{more}"
        ) from None
