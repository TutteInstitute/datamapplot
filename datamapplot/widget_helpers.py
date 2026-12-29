"""
Helper functions for widget configuration and management.

This module provides utilities for creating, configuring, and managing widgets
in the DataMapPlot interactive visualization system.
"""

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Optional, Union
from pathlib import Path

from datamapplot.fields import _json_default, _without_nan

from datamapplot.widgets import (
    WidgetBase,
    SelectionWidget,
    TitleWidget,
    SearchWidget,
    TopicTreeWidget,
    HistogramWidget,
    ColormapSelectorWidget,
    LegendWidget,
    LogoWidget,
    SelectionControlWidget,
    LayerToggleWidget,
    MiniMapWidget,
    RESTSearchWidget,
    AnnotationWidget,
    FilterWidget,
    PointDetailWidget,
    StoryWidget,
    normalize_location,
    VALID_LOCATIONS,
)


WIDGET_CLASSES = {
    "title": TitleWidget,
    "search": SearchWidget,
    "topic_tree": TopicTreeWidget,
    "histogram": HistogramWidget,
    "colormap_selector": ColormapSelectorWidget,
    "legend": LegendWidget,
    "logo": LogoWidget,
    "selection_control": SelectionControlWidget,
    "layer_toggle": LayerToggleWidget,
    "minimap": MiniMapWidget,
    "rest_search": RESTSearchWidget,
    "annotation": AnnotationWidget,
    "filter": FilterWidget,
    "point_detail": PointDetailWidget,
    "story": StoryWidget,
}

# The default id of each type of widget, where it is not the type with dashes.
_DEFAULT_IDS = {"histogram": "d3histogram"}
_TYPES_BY_ID = {
    _DEFAULT_IDS.get(widget_type, widget_type.replace("_", "-")): widget_type
    for widget_type in WIDGET_CLASSES
}


def widget_type_of(key):
    """The widget type a layout key refers to: a type, or its default id."""
    return key if key in WIDGET_CLASSES else _TYPES_BY_ID.get(key, key)


def _key_matches(key, widget):
    """Whether a layout key is the id, or else the type, of a widget."""
    if key in WIDGET_CLASSES:
        return isinstance(widget, WIDGET_CLASSES[key])
    return widget.widget_id == key


# Defaults of the placement options of WidgetConfig.
_PLACEMENT_DEFAULTS = {
    "location": "top-left",
    "order": 0,
    "visible": True,
    "collapsible": False,
    "resizable": None,
}


@dataclass
class WidgetConfig:
    """Configuration for widget placement and behavior.

    Options that are not given do not override anything: applied to a widget
    (or on top of a preset), it keeps its own.

    Attributes
    ----------
    widget_id : str
        Unique identifier for the widget

    location : str
        Location where widget should be placed. One of VALID_LOCATIONS.

    order : int
        Stacking order within location (lower = first)

    visible : bool
        Whether widget is visible by default

    collapsible : bool
        Whether widget can be collapsed by user

    resizable : bool or None
        Whether widget can be resized by user. None keeps the widget's own
        default.

    _positional_only : bool
        Flag to indicate if widget should only be override positional parameters
        (e.g. from legacy params) and not be added as a new widget
        from layout config

    custom_params : dict
        Additional custom parameters for the widget
    """

    widget_id: str
    location: Optional[str] = None
    order: Optional[int] = None
    visible: Optional[bool] = None
    collapsible: Optional[bool] = None
    resizable: Optional[bool] = None
    _positional_only: bool = field(
        default=False, repr=False
    )  # Internal flag for positional-only widgets
    custom_params: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """Validate configuration after initialization."""
        self._given = {
            name for name in _PLACEMENT_DEFAULTS if getattr(self, name) is not None
        }
        for name in _PLACEMENT_DEFAULTS.keys() - self._given:
            setattr(self, name, _PLACEMENT_DEFAULTS[name])
        self.location = normalize_location(self.location)

    def placement(self) -> Dict[str, Any]:
        """The placement options that were given, or changed since."""
        return {
            name: getattr(self, name)
            for name, default in _PLACEMENT_DEFAULTS.items()
            if name in self._given or getattr(self, name) != default
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        return asdict(self)


def load_widget_config_from_json(path: Union[str, Path]) -> Dict[str, WidgetConfig]:
    """Load widget configuration from a JSON file.

    The JSON file should have widget IDs as keys and configuration dicts as values:

    .. code-block:: json

        {
            "title": {
                "location": "top-left",
                "order": 0,
                "visible": true
            },
            "histogram": {
                "location": "drawer-left",
                "order": 0,
                "collapsible": true
            }
        }

    Parameters
    ----------
    path : str or Path
        Path to the JSON configuration file

    Returns
    -------
    dict
        Dictionary mapping widget_id to WidgetConfig objects

    Raises
    ------
    FileNotFoundError
        If the configuration file doesn't exist
    ValueError
        If the JSON is invalid or contains invalid configurations
    """
    widget_config_dir = Path(__file__).resolve().parent / "widget_configs"
    if f"{path}.json" in [f.name for f in widget_config_dir.iterdir()]:
        path = widget_config_dir / f"{path}.json"
    else:
        path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Widget configuration file not found: {path}")

    with open(path, "r") as f:
        config_dict = json.load(f)

    configs = {}
    for widget_id, config in config_dict.items():
        if widget_id.startswith("_"):
            continue  # Skip metadata entries
        if isinstance(config, dict):
            configs[widget_id] = WidgetConfig(**{**config, "widget_id": widget_id})
        else:
            raise ValueError(
                f"Invalid configuration for widget '{widget_id}': "
                f"expected dict, got {type(config)}"
            )

    return configs


def validate_widget_layout(
    layout: Dict[str, Union[WidgetConfig, Dict[str, Any]]],
) -> Dict[str, WidgetConfig]:
    """Validate and normalize a widget layout configuration.

    Parameters
    ----------
    layout : dict
        Dictionary mapping widget IDs to WidgetConfig objects or config dicts

    Returns
    -------
    dict
        Validated dictionary mapping widget_id to WidgetConfig objects

    Raises
    ------
    ValueError
        If the layout configuration is invalid
    """
    if not isinstance(layout, dict):
        raise ValueError(f"Widget layout must be a dict, got {type(layout)}")

    validated = {}
    for widget_id, config in layout.items():
        if isinstance(config, WidgetConfig):
            validated[widget_id] = config
        elif isinstance(config, dict):
            validated[widget_id] = WidgetConfig(**{**config, "widget_id": widget_id})
        else:
            raise ValueError(
                f"Invalid configuration for widget '{widget_id}': "
                f"expected WidgetConfig or dict, got {type(config)}"
            )

    return validated


def merge_widget_configs(
    default: Optional[Dict[str, WidgetConfig]], user: Optional[Dict[str, WidgetConfig]]
) -> Dict[str, WidgetConfig]:
    """Merge user widget configuration with default configuration.

    Each option the user gives takes precedence over the default one; others
    are kept. Keys may be widget types or ids, so "topic_tree" and "topic-tree"
    are the same entry.

    Parameters
    ----------
    default : dict or None
        Default widget configuration

    user : dict or None
        User-provided widget configuration

    Returns
    -------
    dict
        Merged configuration dictionary
    """
    if default is None:
        default = {}
    if user is None:
        user = {}

    merged = dict(default)
    for key, config in user.items():
        default_key = next(
            (k for k in merged if widget_type_of(k) == widget_type_of(key)), None
        )
        if default_key is None:
            merged[key] = config
            continue
        base = merged.pop(default_key)
        merged[key] = WidgetConfig(
            widget_id=config.widget_id,
            custom_params={**base.custom_params, **config.custom_params},
            _positional_only=base._positional_only or config._positional_only,
            **{**base.placement(), **config.placement()},
        )

    return merged


def resolve_widget_layout(default_widget_config=None, widget_layout=None):
    """Combine a preset (a name, path or dict) and a user's layout.

    Returns
    -------
    dict
        Dictionary mapping widget types or ids to WidgetConfig objects
    """
    default = user = None
    if isinstance(default_widget_config, (str, Path)):
        default = load_widget_config_from_json(default_widget_config)
    elif isinstance(default_widget_config, dict):
        default = validate_widget_layout(default_widget_config)
    if widget_layout is not None:
        user = validate_widget_layout(widget_layout)
    return merge_widget_configs(default, user)


def create_widget_from_config(
    widget_type: str,
    config: Optional[Union[WidgetConfig, Dict[str, Any]]] = None,
    **kwargs,
) -> WidgetBase:
    """Factory function to create a widget from configuration.

    Parameters
    ----------
    widget_type : str
        Type of widget to create. One of: "title", "search", "topic_tree",
        "histogram", "colormap_selector", "legend", "logo", "selection_control",
        "layer_toggle", "minimap", "rest_search", "annotation", "filter",
        "point_detail", "story"

    config : WidgetConfig or dict, optional
        Configuration for the widget

    **kwargs
        Additional parameters to pass to the widget constructor

    Returns
    -------
    WidgetBase
        Instantiated widget

    Raises
    ------
    ValueError
        If widget_type is not recognized
    """
    if widget_type_of(widget_type) not in WIDGET_CLASSES:
        raise ValueError(
            f"Unknown widget type '{widget_type}'. "
            f"Must be one of: {', '.join(WIDGET_CLASSES)}"
        )

    widget_class = WIDGET_CLASSES[widget_type_of(widget_type)]

    # Merge config with kwargs
    if config is not None:
        if isinstance(config, WidgetConfig):
            placement, custom_params = config.placement(), config.custom_params
        else:
            placement = {name: config.get(name) for name in _PLACEMENT_DEFAULTS}
            custom_params = config.get("custom_params") or {}

        # Options that are not given are left to the widget's own defaults.
        for name, value in placement.items():
            if value is not None:
                kwargs.setdefault(name, value)
        kwargs.update(custom_params)

    return widget_class(**kwargs)


def as_widget_list(widgets) -> List[WidgetBase]:
    """The ``widgets`` argument as a list; it may be one widget, or an iterable.

    Raises
    ------
    TypeError
        If anything in it is not a widget.
    """
    if widgets is None:
        return []
    if isinstance(widgets, WidgetBase):
        return [widgets]
    widget_list = list(widgets) if isinstance(widgets, Iterable) else [widgets]
    for widget in widget_list:
        if not isinstance(widget, WidgetBase):
            raise TypeError(
                "widgets must be a widget or an iterable of widgets, "
                f"but contains {widget!r}"
            )
    return widget_list


def widgets_from_layout(layout, widgets) -> List[WidgetBase]:
    """Create the widgets that a layout asks for and that do not exist yet."""
    return [
        create_widget_from_config(key, config)
        for key, config in layout.items()
        if not config._positional_only
        and not any(_key_matches(key, widget) for widget in widgets)
    ]


def assign_widget_ids(widgets: List[WidgetBase]) -> None:
    """Make the ids of the widgets, and of the elements inside them, unique.

    The first widget of each kind keeps its ids, for custom CSS and JavaScript;
    later ones get a suffix such as "-2".
    """
    counts = Counter()
    used = set()
    for widget in widgets:
        # Panels of selection handlers share a class; their ids tell the kind.
        kind = getattr(widget, "_base_widget_id", widget.widget_id)
        if not isinstance(widget, SelectionWidget):
            kind = type(widget)
        else:
            widget._base_widget_id = kind
        counts[kind] += 1
        widget.instance_suffix = f"-{counts[kind]}" if counts[kind] > 1 else ""

        base, n = widget.widget_id, 1
        while widget.widget_id in used:
            n += 1
            widget.widget_id = f"{base}-{n}"
        used.add(widget.widget_id)


def prepare_widgets(widgets, context) -> Dict[str, Any]:
    """Prepare each widget, and collect the data they send to the page.

    Parameters
    ----------
    widgets : list
        List of widget instances
    context : WidgetContext
        The contents of the plot

    Returns
    -------
    dict
        The data returned by :meth:`WidgetBase.prepare`, by widget id
    """
    data = {}
    for widget in widgets:
        widget_data = widget.prepare(context)
        if widget_data is not None:
            text = json.dumps(_without_nan(widget_data), default=_json_default)
            data[widget.widget_id] = json.loads(text)
    return data


def widgets_from_legacy_params(**kwargs) -> List[WidgetBase]:
    """Convert legacy render_html parameters to widget instances.

    This function maintains backward compatibility by converting the old-style
    boolean flags and data parameters into the new widget system.

    Parameters
    ----------
    **kwargs
        Legacy parameters from render_html function

    Returns
    -------
    list
        List of WidgetBase instances
    """
    widgets = []

    # Title widget
    if kwargs.get("title") is not None:
        widgets.append(
            # The font, weight and colours come from the plot's theme, as they
            # did for the legacy title.
            TitleWidget(
                title=kwargs["title"],
                sub_title=kwargs.get("sub_title") or "",
                title_font_size=kwargs.get("title_font_size", 36),
                sub_title_font_size=kwargs.get("sub_title_font_size", 18),
            )
        )

    # Search widget
    if kwargs.get("enable_search", False):
        widgets.append(
            SearchWidget(
                search_field=kwargs.get("search_field", "hover_text"),
            )
        )

    # Topic tree widget
    if kwargs.get("enable_topic_tree", False):
        topic_tree_kwds = kwargs.get("topic_tree_kwds", {})
        widgets.append(
            TopicTreeWidget(
                title=topic_tree_kwds.get("title", "Topic Tree"),
                font_size=topic_tree_kwds.get("font_size", "12pt"),
                max_width=topic_tree_kwds.get("max_width", "30vw"),
                max_height=topic_tree_kwds.get("max_height", "42vh"),
                color_bullets=topic_tree_kwds.get("color_bullets", False),
                button_on_click=topic_tree_kwds.get("button_on_click"),
                button_icon=topic_tree_kwds.get("button_icon", "&#128194;"),
                resizable=topic_tree_kwds.get("resizable", True),
            )
        )

    # Histogram widget
    if kwargs.get("histogram_data") is not None:
        histogram_settings = kwargs.get("histogram_settings", {})
        widgets.append(
            HistogramWidget(
                histogram_data=kwargs["histogram_data"],
                histogram_width=histogram_settings.get("histogram_width", 300),
                histogram_height=histogram_settings.get("histogram_height", 70),
                histogram_title=histogram_settings.get("histogram_title", ""),
                histogram_bin_count=kwargs.get("histogram_n_bins", 20),
                histogram_bin_fill_color=histogram_settings.get(
                    "histogram_bin_fill_color", "#6290C3"
                ),
                histogram_bin_selected_fill_color=histogram_settings.get(
                    "histogram_bin_selected_fill_color", "#2EBFA5"
                ),
                histogram_bin_unselected_fill_color=histogram_settings.get(
                    "histogram_bin_unselected_fill_color", "#9E9E9E"
                ),
                histogram_bin_context_fill_color=histogram_settings.get(
                    "histogram_bin_context_fill_color", "#E6E6E6"
                ),
                histogram_log_scale=histogram_settings.get(
                    "histogram_log_scale", False
                ),
                histogram_group_datetime_by=kwargs.get("histogram_group_datetime_by"),
                histogram_range=kwargs.get("histogram_range"),
                histogram_enable_click_persistence=kwargs.get(
                    "histogram_enable_click_persistence", False
                ),
            )
        )

    # Colormap selector widget (if colormaps are provided)
    if (
        kwargs.get("colormaps") is not None
        or kwargs.get("colormap_rawdata") is not None
    ):
        # Add legend widget first so it's available when colormap selector initializes
        widgets.append(LegendWidget())

        if kwargs.get("colormap_metadata") is not None:
            colormap_metadata = kwargs["colormap_metadata"]
            colormap_rawdata = kwargs.get("colormap_rawdata")
            cluster_layer_colormaps = kwargs.get("cluster_layer_colormaps", {})
            widgets.append(
                ColormapSelectorWidget(
                    colormap_metadata=colormap_metadata,
                    colormap_rawdata=colormap_rawdata,
                    cluster_layer_colormaps=cluster_layer_colormaps,
                )
            )
        else:
            widgets.append(ColormapSelectorWidget(colormaps=kwargs["colormaps"]))

    # Logo widget
    if kwargs.get("logo") is not None:
        widgets.append(
            LogoWidget(
                logo=kwargs["logo"],
                logo_width=kwargs.get("logo_width", 256),
            )
        )

    return widgets


def group_widgets_by_location(
    widgets: List[WidgetBase], widget_layout: Optional[Dict[str, WidgetConfig]] = None
) -> Dict[str, List[WidgetBase]]:
    """Group widgets by their target location.

    Parameters
    ----------
    widgets : list
        List of widget instances

    widget_layout : dict, optional
        Optional layout configuration to override widget default locations.
        Keys are widget ids or types ("histogram"); an id takes precedence.

    Returns
    -------
    dict
        Dictionary mapping location strings to lists of widgets,
        sorted by order within each location
    """
    if widget_layout is None:
        widget_layout = {}

    # Initialize location groups
    grouped = {loc: [] for loc in VALID_LOCATIONS}

    for widget in widgets:
        config = widget_layout.get(widget.widget_id)
        if config is None or not _key_matches(widget.widget_id, widget):
            config = next(
                (c for key, c in widget_layout.items() if _key_matches(key, widget)),
                None,
            )
        if config is not None:
            for name, value in config.placement().items():
                # Handlers show and hide their own panels.
                if name == "visible" and isinstance(widget, SelectionWidget):
                    continue
                setattr(widget, name, value)

        grouped[widget.location].append(widget)

    # Sort widgets within each location by order
    for location in grouped:
        grouped[location].sort(key=lambda w: w.order)

    return grouped


def get_drawer_enabled(grouped_widgets: Dict[str, List[WidgetBase]]) -> Dict[str, bool]:
    """Determine which drawers should be enabled based on widget placement.

    Parameters
    ----------
    grouped_widgets : dict
        Dictionary mapping locations to lists of widgets

    Returns
    -------
    dict
        Dictionary with keys "left", "right", and "bottom" indicating drawer enablement
    """
    return {
        "left": len(grouped_widgets.get("drawer-left", [])) > 0,
        "right": len(grouped_widgets.get("drawer-right", [])) > 0,
        "bottom": len(grouped_widgets.get("drawer-bottom", [])) > 0,
    }


def update_drawer_enabled_for_handlers(
    drawer_enabled: Dict[str, bool], selection_handlers
) -> Dict[str, bool]:
    """Update drawer enablement based on selection handler locations.

    Parameters
    ----------
    drawer_enabled : dict
        Current drawer enablement state from widgets
    selection_handlers : SelectionHandlerBase or list or None
        Selection handler(s) to check for drawer usage

    Returns
    -------
    dict
        Updated dictionary with keys "left", "right", and "bottom" indicating drawer enablement
    """
    from datamapplot.selection_handlers import SelectionHandlerBase
    from collections.abc import Iterable

    if selection_handlers is None:
        return drawer_enabled

    # Make a copy to avoid mutating the input
    result = dict(drawer_enabled)

    # Handle both single handler and list of handlers
    handlers = []
    if isinstance(selection_handlers, Iterable) and not isinstance(
        selection_handlers, SelectionHandlerBase
    ):
        handlers = list(selection_handlers)
    elif isinstance(selection_handlers, SelectionHandlerBase):
        handlers = [selection_handlers]

    # Check each handler's location (already normalized via normalize_location)
    for handler in handlers:
        if hasattr(handler, "location") and handler.location:
            loc = handler.location
            if loc == "drawer-left":
                result["left"] = True
            elif loc == "drawer-right":
                result["right"] = True
            elif loc == "drawer-bottom":
                result["bottom"] = True

    return result


def collect_widget_dependencies(widgets: List[WidgetBase]) -> Dict[str, set]:
    """Collect all dependencies from widgets.

    Parameters
    ----------
    widgets : list
        List of widget instances

    Returns
    -------
    dict
        Dictionary with keys "js_files" and "css_files" containing sets of dependency names
    """
    dependencies = {
        "js_files": set(),
        "css_files": set(),
        "external_js": set(),
    }

    has_collapsible = False
    has_resizable = False

    for widget in widgets:
        if getattr(widget, "collapsible", False):
            has_collapsible = True
        if getattr(widget, "resizable", False):
            has_resizable = True

        if widget.dependencies:
            for dep in widget.dependencies:
                # Parse dependency format: "js:name" or "css:name" or URL
                if ":" in dep and not dep.startswith(("http://", "https://")):
                    dep_type, dep_name = dep.split(":", 1)
                    if dep_type == "js":
                        dependencies["js_files"].add(dep_name)
                    elif dep_type == "css":
                        dependencies["css_files"].add(dep_name)
                elif dep.startswith(("http://", "https://")):
                    # External URL dependency
                    dependencies["external_js"].add(dep)
                elif dep.endswith(".css"):
                    # Legacy format - direct CSS file reference
                    dependencies["css_files"].add(dep.replace(".css", ""))
                else:
                    # Legacy format - assume JS
                    dependencies["js_files"].add(dep.replace(".js", ""))

    # Auto-include collapsible JS/CSS when any widget is collapsible
    if has_collapsible:
        dependencies["js_files"].add("collapsible")
        dependencies["css_files"].add("collapsible")

    # Auto-include resizable JS/CSS when any widget is resizable
    if has_resizable:
        dependencies["js_files"].add("resizable")
        dependencies["css_files"].add("resizable")

    return dependencies


def legacy_widget_flags_from_widgets(widgets):

    enable_search = any(isinstance(w, SearchWidget) for w in widgets)
    enable_histogram = any(isinstance(w, HistogramWidget) for w in widgets)
    enable_topic_tree = any(isinstance(w, TopicTreeWidget) for w in widgets)

    histogram_ctx = {}
    topic_tree_kwds = {}
    search_field = next(
        (w.search_field for w in widgets if isinstance(w, SearchWidget)), "hover_text"
    )
    for w in widgets:
        if isinstance(w, HistogramWidget):
            histogram_ctx = {
                "histogram_data": w.page_data,
                "histogram_settings": {
                    "histogram_width": w.histogram_width,
                    "histogram_height": w.histogram_height,
                    "histogram_title": w.histogram_title,
                    "histogram_bin_fill_color": w.histogram_bin_fill_color,
                    "histogram_bin_selected_fill_color": w.histogram_bin_selected_fill_color,
                    "histogram_bin_unselected_fill_color": w.histogram_bin_unselected_fill_color,
                    "histogram_bin_context_fill_color": w.histogram_bin_context_fill_color,
                    "histogram_log_scale": w.histogram_log_scale,
                },
            }
        if isinstance(w, TopicTreeWidget):
            topic_tree_kwds = {
                "title": w.title,
                "font_size": w.font_size,
                "max_width": w.max_width,
                "max_height": w.max_height,
                "color_bullets": w.color_bullets,
                "button_on_click": w.button_on_click,
                "button_icon": w.button_icon,
                "resizable": w.resizable,
            }

    return (
        enable_search,
        enable_histogram,
        enable_topic_tree,
        search_field,
        histogram_ctx,
        topic_tree_kwds,
    )


def collect_widget_data(widgets):
    """Extract data that needs to be encoded/embedded from widgets.

    Parameters
    ----------
    widgets : list
        List of widget instances

    Returns
    -------
    dict
        Dictionary with keys 'histograms', 'colormaps', 'search_fields'
        containing data from respective widget types
    """
    widget_data = {
        "histograms": [],
        "colormaps": [],
        "search_fields": [],
    }

    for widget in widgets:
        # HistogramWidget: needs external data array
        if isinstance(widget, HistogramWidget) and widget.page_data is not None:
            widget_data["histograms"].append(
                {
                    "widget_id": widget.widget_id,
                    "data": widget.page_data,
                    "series": widget._series,
                    "settings": {
                        "width": widget.histogram_width,
                        "height": widget.histogram_height,
                        "title": widget.histogram_title,
                        "bin_count": widget.histogram_bin_count,
                        "bin_fill_color": widget.histogram_bin_fill_color,
                        "bin_selected_fill_color": widget.histogram_bin_selected_fill_color,
                        "bin_unselected_fill_color": widget.histogram_bin_unselected_fill_color,
                        "bin_context_fill_color": widget.histogram_bin_context_fill_color,
                        "log_scale": widget.histogram_log_scale,
                        "group_datetime_by": widget.histogram_group_datetime_by,
                        "range": widget.histogram_range,
                    },
                }
            )

        # ColormapSelectorWidget: needs colormap list
        elif isinstance(widget, ColormapSelectorWidget):
            colormaps = widget.page_colormaps or widget.colormap_metadata
            if colormaps:
                widget_data["colormaps"].append(
                    {
                        "widget_id": widget.widget_id,
                        "available_colormaps": colormaps,
                    }
                )

        # SearchWidget: needs to configure search field
        elif isinstance(widget, SearchWidget):
            widget_data["search_fields"].append(
                {
                    "widget_id": widget.widget_id,
                    "search_field": widget.search_field,
                }
            )

    return widget_data


def encode_widget_data(widget_data, point_data_length):
    """Encode widget data for embedding in HTML.

    Parameters
    ----------
    widget_data : dict
        Raw widget data from collect_widget_data()
    point_data_length : int
        Number of points in the dataset (for validation)

    Returns
    -------
    dict
        Encoded widget data ready for template context
    """
    import pandas as pd
    from datamapplot.interactive_helpers import prepare_histogram_data

    encoded = {}

    # Encode histogram data - needs to be processed into bin/index format
    if widget_data["histograms"]:
        encoded["histograms"] = {}
        for hist in widget_data["histograms"]:
            # Validate data length matches point data
            if len(hist["data"]) != point_data_length:
                raise ValueError(
                    f"Histogram data for widget '{hist['widget_id']}' has "
                    f"{len(hist['data'])} elements but point data has "
                    f"{point_data_length} points"
                )

            # Convert to pandas Series if needed
            if not isinstance(hist["data"], pd.Series):
                histogram_series = pd.Series(hist["data"])
            else:
                histogram_series = hist["data"]

            # Process histogram data into bin and index data
            # Use settings from widget for n_bins, etc.
            bin_count = hist["settings"].get("bin_count", 20)
            bin_data, index_data = prepare_histogram_data(
                histogram_series,
                histogram_n_bins=bin_count,
                histogram_group_datetime_by=hist["settings"].get("group_datetime_by"),
                histogram_range=hist["settings"].get("range"),
            )

            # Format for D3Histogram - it expects {rawBinData, rawIndexData}.
            # Serialised as the legacy path does, so datetime bins become ISO strings.
            encoded["histograms"][hist["widget_id"]] = {
                "rawBinData": json.loads(
                    bin_data.to_json(orient="records", date_format="iso", date_unit="s")
                ),
                "rawIndexData": index_data.tolist(),  # Series.tolist() returns list of bin IDs
            }
            if hist["series"] is not None:
                encoded["histograms"][hist["widget_id"]]["series"] = hist["series"]
    if widget_data["colormaps"]:
        encoded["colormaps"] = {
            cm["widget_id"]: cm["available_colormaps"]
            for cm in widget_data["colormaps"]
        }

    # Search fields are simple strings
    if widget_data["search_fields"]:
        # Use the first search field found (typically only one)
        encoded["search_field"] = widget_data["search_fields"][0]["search_field"]

    return encoded


def font_families_from_widgets(widgets: List[WidgetBase]) -> List[str]:
    """Extract font families used by widgets for embedding.

    Parameters
    ----------
    widgets : list
        List of widget instances

    Returns
    -------
    list
        List of font family names used by widgets
    """
    font_families = set()

    for widget in widgets:
        if hasattr(widget, "title_font_family") and widget.title_font_family:
            font_families.add(widget.title_font_family)
        if hasattr(widget, "sub_title_font_family") and widget.sub_title_font_family:
            font_families.add(widget.sub_title_font_family)
        if hasattr(widget, "font_family") and widget.font_family:
            font_families.add(widget.font_family)

    return list(font_families)
