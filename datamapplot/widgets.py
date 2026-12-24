"""
Widget system for DataMapPlot interactive visualizations.

This module provides a base class and pre-defined widget implementations for
adding modular UI components to interactive data map plots. Widgets can be
placed in corner quadrants or slide-out drawers.
"""

import html
import json
import re
import warnings
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from pandas.api.types import (
    is_bool_dtype,
    is_datetime64_any_dtype,
    is_numeric_dtype,
)

from datamapplot.annotations import annotations_for_page, read_annotations
from datamapplot.config import ConfigManager
from datamapplot.fields import (
    Field,
    filter_field,
    filter_for_page,
    read_values,
    split_by_category,
)
from datamapplot.story import StoryView

cfg = ConfigManager()

# Valid widget locations
VALID_LOCATIONS = [
    "top-left",
    "top-right",
    "bottom-left",
    "bottom-right",
    "drawer-left",
    "drawer-right",
    "drawer-bottom",
]

# Map legacy selection-handler location names to widget-convention names
_LOCATION_ALIASES = {
    "left-drawer": "drawer-left",
    "right-drawer": "drawer-right",
    "bottom-drawer": "drawer-bottom",
}


def normalize_location(location):
    """Normalize a location string to the canonical widget convention.

    Accepts both widget-convention names (``"drawer-left"``) and legacy
    selection-handler names (``"left-drawer"``) and returns the canonical form.

    Parameters
    ----------
    location : str or None
        The location string to normalize.

    Returns
    -------
    str or None
        The normalized location, or *None* if the input was *None*.

    Raises
    ------
    ValueError
        If the location is not a recognized value.
    """
    if location is None:
        return None
    canonical = _LOCATION_ALIASES.get(location, location)
    if canonical not in VALID_LOCATIONS:
        raise ValueError(
            f"Invalid location '{location}'. "
            f"Must be one of: {', '.join(VALID_LOCATIONS)} "
            f"(or legacy aliases: {', '.join(_LOCATION_ALIASES.keys())})"
        )
    return canonical


def _warn_widget_darkmode(widget_name, stacklevel):
    warnings.warn(
        f"The darkmode parameter of {widget_name} is deprecated and ignored: "
        "widgets now follow the plot's darkmode (pass darkmode=True to "
        "create_interactive_plot), and widget_theme can adjust their colours.",
        FutureWarning,
        stacklevel=stacklevel,
    )


@dataclass(frozen=True)
class WidgetContext:
    """What a plot contains, as passed to :meth:`WidgetBase.prepare`.

    Attributes
    ----------
    metadata : pd.DataFrame
        The metadata of each point, i.e. ``datamap.metaData`` in JavaScript:
        ``hover_text`` (if any), and the columns of ``extra_point_data``.

    labels : pd.DataFrame
        The labels, i.e. ``datamap.labelData`` in JavaScript.

    points : pd.DataFrame
        The position (``x``, ``y``) and colour of each point.

    widgets : tuple of WidgetBase
        All widgets of the plot, for widgets that work with others.
    """

    metadata: pd.DataFrame
    labels: pd.DataFrame
    points: pd.DataFrame
    widgets: tuple = ()

    @property
    def n_points(self):
        return len(self.points)

    @property
    def scale(self):
        """The size on the page of one unit of the data map that was plotted."""
        return self.points.attrs.get("coordinates", {}).get("scale", 1.0)

    def to_page(self, x, y):
        """Convert coordinates of the data map to those of ``points``.

        :func:`~datamapplot.create_interactive_plot` centers and rescales the data
        map; :func:`~datamapplot.render_html` uses the coordinates as they are.
        """
        center = self.points.attrs.get("coordinates", {}).get("center", (0.0, 0.0))
        return (x - center[0]) * self.scale, (y - center[1]) * self.scale


def _to_js(value):
    """Write a value as JavaScript that is safe inside a script element."""
    return json.dumps(value).replace("</", "<\\/")


def _check_choice(name, value, choices):
    if value not in choices:
        raise ValueError(
            f"Invalid {name} {value!r}. Must be one of: "
            + ", ".join(repr(choice) for choice in choices)
        )
    return value


def _point_indices(members, n_points, what):
    """The indices of points given as indices, or as a boolean mask."""
    members = np.asarray(members)
    if members.dtype == bool:
        if members.shape != (n_points,):
            raise ValueError(
                f"The mask of {what} has the shape {members.shape}, "
                f"but there are {n_points} points"
            )
        return np.flatnonzero(members).tolist()
    if members.size == 0:
        return []
    if members.ndim != 1 or not np.issubdtype(members.dtype, np.integer):
        raise TypeError(f"{what} must be a list of indices, or a boolean mask")
    if members.min() < 0 or members.max() >= n_points:
        raise ValueError(
            f"{what} has indices that are not among the {n_points} points"
        )
    return np.unique(members).tolist()


def _js_options(options):
    """Write options as the properties of an object in JavaScript."""
    return "".join(f"{name}: {_to_js(value)},\n        " for name, value in options.items())


def _create_widget_js(class_name, widget, options):
    """JavaScript that creates a widget in its container, and registers it.

    The options are those given, and what ``prepare`` has returned.
    """
    widget_id = _to_js(widget.widget_id)
    return f"""
(function() {{
    const container = document.getElementById({_to_js(widget.get_container_id())});
    const options = {{ ...{_to_js(options)}, ...window.widgetData?.widgets?.[{widget_id}] }};
    window.datamap.widgets = window.datamap.widgets || {{}};
    window.datamap.widgets[{widget_id}] = new {class_name}(container, options, window.datamap);
}})();
"""


def _suffix_ids(text, ids, suffix):
    """Add a suffix to each of the given element ids in HTML, CSS or JS."""
    if not suffix or not ids:
        return text
    alternatives = "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True))
    return re.sub(rf"(?<![\w-])({alternatives})(?![\w-])", rf"\1{suffix}", text)


class WidgetBase:
    """Base class for widgets. Widgets are modular UI components that can be added
    to the interactive plot in various locations (corners or drawers).

    Widgets encapsulate HTML structure, CSS styling, and JavaScript behavior, similar
    to SelectionHandlers but focused on UI components rather than interaction handling.

    Parameters
    ----------
    widget_id : str
        Unique identifier for this widget instance

    title : str or None, optional
        Display title for the widget. Default is None.

    location : str, optional
        Default location for the widget. One of: "top-left", "top-right",
        "bottom-left", "bottom-right", "drawer-left", "drawer-right".
        Default is "top-left".

    order : int, optional
        Stacking order within the location (lower numbers appear first).
        Default is 0.

    collapsible : bool, optional
        Whether the widget can be collapsed/expanded by the user.
        Default is False.

    visible : bool, optional
        Whether the widget is visible by default. Default is True.

    resizable : bool, optional
        Whether the user can resize the widget by dragging a handle in its
        bottom right corner. Default is False.

    dependencies : list, optional
        The addresses of scripts and style sheets (ending in ".css") that the
        widget needs. They are loaded in this order, before the widget's own
        JavaScript runs. Default is an empty list.

    **kwargs
        Additional keyword arguments for subclass customization.
    """

    def __init__(
        self,
        widget_id,
        title=None,
        location="top-left",
        order=0,
        collapsible=False,
        visible=True,
        resizable=False,
        dependencies=None,
        **kwargs,
    ):
        self.widget_id = widget_id
        self.title = title
        self.location = normalize_location(location)
        self.order = order
        self.collapsible = collapsible
        self.visible = visible
        self.resizable = resizable
        # Use instance dependencies if provided, otherwise fall back to class-level dependencies
        if dependencies is not None:
            self.dependencies = dependencies
        elif not hasattr(self, "dependencies"):
            # Only set to empty list if no class-level dependencies exist
            self.dependencies = []
        # If class has dependencies attribute, it will be used via attribute lookup
        if kwargs.pop("darkmode", None) is not None:
            # Caller, config wrapper, subclass __init__, this __init__, helper.
            _warn_widget_darkmode(type(self).__name__, stacklevel=5)
        self.kwargs = kwargs
        # Tells apart the elements inside several widgets of one kind; set by
        # assign_widget_ids when rendering. Empty for the first one.
        self.instance_suffix = ""

    @property
    def needs_d3(self):
        """Whether the page has to have d3 for this widget, e.g. to format values."""
        return False

    def prepare(self, context):
        """Prepare the widget for a plot, before it is rendered.

        Called once each time a plot with this widget is rendered. Subclasses
        can override this to check their options against the data, and to send
        data to the page.

        Parameters
        ----------
        context : WidgetContext
            The metadata, labels and points of the plot.

        Returns
        -------
        dict or None
            Data that can be written as JSON, available to the widget's
            JavaScript as ``window.widgetData.widgets[widget_id]``.
        """
        return None

    @property
    def html(self):
        """Return the HTML content for the widget.

        Returns
        -------
        str
            HTML string to be rendered in the widget container
        """
        return ""

    @property
    def css(self):
        """Return the CSS styling for the widget.

        Returns
        -------
        str
            CSS string for widget-specific styles
        """
        return ""

    @property
    def javascript(self):
        """Return the JavaScript code for the widget.

        Returns
        -------
        str
            JavaScript string for widget behavior and interactions
        """
        return ""

    def resize_options(self):
        """Get the options used to make this widget resizable.

        Subclasses can override this to resize an inner element rather than
        the whole container, e.g. a scrolling content area.

        Returns
        -------
        dict
            Dictionary that may contain the keys ``"width_target"`` and
            ``"height_target"`` (CSS selectors, relative to the container,
            for the elements that receive the width and height), and
            ``"min_width"`` and ``"min_height"`` (in pixels).
        """
        return {}

    @property
    def resize_javascript(self):
        """Return the JavaScript that attaches a resize handle to the widget.

        Widgets that build their own DOM in JavaScript (and so need to
        attach the handle themselves) should override this to return ``""``.

        Returns
        -------
        str
            JavaScript string, empty if the widget is not resizable
        """
        if not self.resizable:
            return ""

        opts = self.resize_options()
        container_id = self.get_container_id()
        width_target = json.dumps(opts.get("width_target"))
        height_target = json.dumps(opts.get("height_target"))
        resize_kwds = {}
        if "min_width" in opts:
            resize_kwds["minWidth"] = opts["min_width"]
        if "min_height" in opts:
            resize_kwds["minHeight"] = opts["min_height"]
        return f"""
(function() {{
    const container = document.getElementById({json.dumps(container_id)});
    if (!container || typeof makeResizable !== 'function') return;
    const find = (selector) => selector ? container.querySelector(selector) : null;
    makeResizable(find({height_target}) || container, {{
        ...{json.dumps(resize_kwds)},
        handleParent: container,
        widthTarget: find({width_target}) || container,
    }});
}})();
"""

    def get_container_id(self):
        """Get the HTML container ID for this widget.

        Returns
        -------
        str
            The container element ID
        """
        return f"{self.widget_id}-container"

    def get_config(self):
        """Get the configuration dictionary for this widget.

        Returns
        -------
        dict
            Configuration dictionary containing widget metadata
        """
        return {
            "widget_id": self.widget_id,
            "title": self.title,
            "location": self.location,
            "order": self.order,
            "collapsible": self.collapsible,
            "visible": self.visible,
            "resizable": self.resizable,
        }

    def render(self, **context):
        """Render the widget with the given context.

        This method can be overridden to provide dynamic rendering based on
        context values passed from the rendering pipeline.

        Parameters
        ----------
        **context
            Context variables for rendering

        Returns
        -------
        dict
            Dictionary with keys 'html', 'css', 'javascript'
        """
        return {
            "html": self.html,
            "css": self.css,
            "javascript": self.javascript + self.resize_javascript,
        }


class SelectionWidget(WidgetBase):
    """A lightweight widget for selection-handler display components.

    Provides a standard container with show/hide support and drawer integration.
    Selection handlers that display UI on selection can embed a ``SelectionWidget``
    to manage their container instead of hand-rolling DOM creation in JavaScript.

    The container starts hidden (``visible=False``) and exposes ``show()`` /
    ``hide()`` JavaScript helpers that selection handler callbacks can call.

    Parameters
    ----------
    widget_id : str
        Unique identifier for the widget container.

    title : str or None, optional
        Optional title displayed at the top of the container.

    location : str, optional
        Placement location. Default is ``"top-right"``.

    order : int, optional
        Stacking order within the location. Default is 50.

    width : int or str or None, optional
        CSS width for the container. If an int, treated as pixels.
        ``None`` means ``fit-content``. Default is ``None``.

    max_height : str, optional
        CSS max-height for the scrollable content area. Default is ``"80vh"``.

    container_css_class : str, optional
        CSS class(es) for the outer container element.
        Default is ``"container-box more-opaque stack-box"``.

    inner_html : str, optional
        Additional HTML to render inside the container (after the title).
        Default is ``""``.

    heading_html : str, optional
        HTML to the right of the title, such as buttons. Default is ``""``.

    **kwargs
        Forwarded to :class:`WidgetBase`.
    """

    def __init__(
        self,
        widget_id,
        title=None,
        location="top-right",
        order=50,
        width=None,
        max_height="80vh",
        container_css_class="container-box more-opaque stack-box",
        inner_html="",
        heading_html="",
        **kwargs,
    ):
        super().__init__(
            widget_id=widget_id,
            title=title,
            location=location,
            order=order,
            visible=False,
            **kwargs,
        )
        self.width = width
        self.max_height = max_height
        self.container_css_class = container_css_class
        self.inner_html = inner_html
        self.heading_html = heading_html

    @property
    def html(self):
        container_id = self.get_container_id()
        width_style = ""
        # In a drawer, panels are as wide as the drawer
        if self.width is not None and not str(self.location).startswith("drawer-"):
            w = (
                f"{self.width}px"
                if isinstance(self.width, (int, float))
                else self.width
            )
            width_style = f"width: {w};"

        title_html = ""
        if self.title:
            title_html = (
                f'<div class="dmp-heading selection-widget-title"><span>{self.title}</span>'
                f"{self.scope_ids(self.heading_html)}</div>"
            )

        return (
            f'<div id="{container_id}" '
            f'class="{self.container_css_class}" '
            f'data-order="{self.order}" '
            f'style="display:none;{width_style}">'
            f"{title_html}"
            f'<div id="{container_id}-content" '
            f'class="dmp-scroll selection-widget-content">'
            f"{self.scope_ids(self.inner_html)}"
            f"</div></div>"
        )

    def scope_ids(self, text):
        """Make the ids of the inner elements unique to this widget.

        With several handlers of one kind, the ids found in ``inner_html`` get
        a suffix (except in the first). Apply this to any HTML, CSS or
        JavaScript that refers to those ids.
        """
        ids = set(
            re.findall(r'\bid="([^"]+)"', self.heading_html + self.inner_html)
        )
        return _suffix_ids(text, ids, self.instance_suffix)

    @property
    def css(self):
        container_id = self.get_container_id()
        return f"""
#{container_id} .selection-widget-content {{
    max-height: {self.max_height};
}}
"""

    def resize_options(self):
        # Resize the scrolling content area so the title stays in view.
        return {"height_target": f"#{self.get_container_id()}-content"}

    @property
    def javascript(self):
        container_id = self.get_container_id()
        location = self.location or "top-right"
        return f"""
// SelectionWidget helpers for {container_id}
(function() {{
    const _swContainer = document.getElementById("{container_id}");

    // Append to the correct stack/drawer if not already placed by the template
    if (_swContainer && (!_swContainer.parentElement
        || (!_swContainer.parentElement.classList.contains("stack")
            && !_swContainer.parentElement.classList.contains("drawer-container")))) {{
        const stack = findStackContainer("{location}");
        if (stack) {{
            stack.appendChild(_swContainer);
        }}
    }}

    // Expose show/hide helpers on the DOM element
    if (_swContainer) {{
        _swContainer.showWidget = function() {{
            _swContainer.style.display = "block";
            if ("{location}".startsWith("drawer-") && window.drawerManager) {{
                const dir = "{location}".replace("drawer-", "");
                window.drawerManager.openDrawer(dir);
            }}
        }};
        _swContainer.hideWidget = function() {{
            _swContainer.style.display = "none";
            if ("{location}".startsWith("drawer-") && window.drawerManager) {{
                const dir = "{location}".replace("drawer-", "");
                window.drawerManager.closeDrawer(dir);
            }}
        }};
    }}
}})();
"""


class TitleWidget(WidgetBase):
    """Widget for displaying plot title and subtitle.

    By default the title uses the plot's font and the theme's colours (see
    ``widget_theme`` in :func:`~datamapplot.render_html`), at normal weight.

    Parameters
    ----------
    title : str
        Main title text

    sub_title : str, optional
        Subtitle text. Default is "".

    title_font_family : str or None, optional
        Font family for the title and subtitle. Default is None (the plot's
        font).

    title_font_size : int, optional
        Font size for title in points. Default is 36.

    sub_title_font_size : int, optional
        Font size for subtitle in points. Default is 18.

    title_font_weight : int or None, optional
        Font weight for title. Default is None (normal weight).

    title_font_color : str or None, optional
        Color for title text. Default is None (the theme's text colour).

    sub_title_font_color : str or None, optional
        Color for subtitle text. Default is None (the theme's muted text
        colour).

    darkmode : bool or None, optional
        Deprecated, and ignored: widgets follow the plot's ``darkmode``.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = []  # Pure HTML widget

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        title,
        sub_title="",
        title_font_family=None,
        title_font_size=36,
        sub_title_font_size=18,
        title_font_weight=None,
        title_font_color=None,
        sub_title_font_color=None,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "title")
        kwargs.setdefault("location", "top-left")
        kwargs.setdefault("order", 0)
        # A deprecated darkmode= is caught (and warned about) by WidgetBase; as
        # it isn't a named parameter, a configured plot darkmode isn't injected.
        super().__init__(**kwargs)

        self.title_text = title
        self.sub_title = sub_title
        self.title_font_family = title_font_family
        self.title_font_size = title_font_size
        self.sub_title_font_size = sub_title_font_size
        self.title_font_weight = title_font_weight
        self.title_font_color = title_font_color
        self.sub_title_font_color = sub_title_font_color

    @property
    def html(self):
        def style(**properties):
            css = ";".join(
                f"{name.replace('_', '-')}:{value}"
                for name, value in properties.items()
                if value is not None
            )
            return f' style="{css}"' if css else ""

        title_style = style(
            font_family=self.title_font_family,
            font_size=f"{self.title_font_size}pt",
            font_weight=self.title_font_weight,
            color=self.title_font_color,
        )
        html = f"""
<div id="{self.get_container_id()}" class="container-box">
  <span id="main-title{self.instance_suffix}" class="title-text"{title_style}>
    {self.title_text}
  </span>
"""
        if self.sub_title:
            sub_title_style = style(
                font_family=self.title_font_family,
                font_size=f"{self.sub_title_font_size}pt",
                color=self.sub_title_font_color,
            )
            html += f"""
  <br />
  <span class="sub-title-text"{sub_title_style}>
    {self.sub_title}
  </span>
"""
        html += "</div>"
        return html

    @property
    def css(self):
        return f"""
#{self.get_container_id()} .sub-title-text {{
  color: var(--dmp-text-muted-color);
}}
"""


class SearchWidget(WidgetBase):
    """Widget for text search functionality.

    Parameters
    ----------
    placeholder : str, optional
        Placeholder text for search input. Default is "Search".

    search_field : str, Field or list, optional
        The metadata column to search: "hover_text", or a column of
        ``extra_point_data``. A list searches several columns: a point is found
        if any of them matches. Default is "hover_text".

    show_filter_labels : bool, optional
        Show a "Filter labels" checkbox that, when checked, hides the labels
        of clusters with no search results. Default is True.

    match : str, optional
        How to search: "substring" finds the text as it is typed, "words" finds
        points with all of the words, in any order, and "regex" takes the text
        as a regular expression. Default is "substring".

    case_sensitive : bool, optional
        Whether upper and lower case letters differ. Default is False.

    min_length : int, optional
        Start to search when the text is this long. Default is 1.

    show_count : bool, optional
        Whether to show the number of results. Default is False.

    initial_query : str, optional
        A search made when the plot opens. Default is "" (none).

    zoom_to_results : bool, optional
        Whether to move the map to the results of a search. Default is False.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = []  # Uses core datamap.js

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        placeholder="Search",
        search_field="hover_text",
        show_filter_labels=True,
        match="substring",
        case_sensitive=False,
        min_length=1,
        show_count=False,
        initial_query="",
        zoom_to_results=False,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "search")
        kwargs.setdefault("location", "top-left")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)

        self.placeholder = placeholder
        fields = [search_field] if isinstance(search_field, (str, Field)) else search_field
        self.search_fields = [Field.of(field).name for field in fields]
        if not self.search_fields:
            raise ValueError("search_field must name at least one column")
        # The first one, for scripts that use datamap.searchField
        self.search_field = self.search_fields[0]
        self.show_filter_labels = show_filter_labels
        self.match = _check_choice("match", match, ["substring", "words", "regex"])
        self.case_sensitive = case_sensitive
        self.min_length = min_length
        self.show_count = show_count
        self.initial_query = initial_query
        self.zoom_to_results = zoom_to_results

    def prepare(self, context):
        missing = [f for f in self.search_fields if f not in context.metadata.columns]
        if not missing:
            return None
        if self.search_fields != ["hover_text"]:
            Field(missing[0]).resolve(context.metadata)  # raises
        columns = ", ".join(str(name) for name in context.metadata.columns)
        warnings.warn(
            "The search widget has nothing to search, as there is no hover text. "
            f"Set its search_field to one of: {columns}"
        )

    @property
    def search_item_id(self):
        """The id of the text input, which also identifies its selection."""
        return f"text-search{self.instance_suffix}"

    @property
    def html(self):
        suffix = self.instance_suffix
        filter_labels = ""
        if self.show_filter_labels:
            filter_labels = f"""
  <label id="filter-labels-label{suffix}" class="search-filter-labels">
    <input type="checkbox" id="filter-labels-checkbox{suffix}" />
    Filter labels
  </label>"""
        value = f' value="{html.escape(self.initial_query)}"' if self.initial_query else ""
        count = ""
        if self.show_count:
            count = f"""
  <div id="search-count{suffix}" class="dmp-empty search-count" role="status" hidden></div>"""
        return f"""
<div id="{self.get_container_id()}" class="container-box">
  <div class="dmp-search"><input autocomplete="off" type="search" id="{self.search_item_id}" placeholder="{html.escape(self.placeholder)}"{value} /></div>{count}{filter_labels}
</div>
"""

    @property
    def css(self):
        return f"""
#{self.get_container_id()} {{
  width: fit-content;
}}
#{self.get_container_id()} .search-filter-labels {{
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
  font-size: 0.8em;
  cursor: pointer;
}}
#{self.get_container_id()} .search-count {{
  margin-top: 4px;
}}
"""

    @property
    def javascript(self):
        """Connect the search box to the DataMap."""
        suffix = self.instance_suffix
        options = {
            "inputId": self.search_item_id,
            "checkboxId": f"filter-labels-checkbox{suffix}",
            "countId": f"search-count{suffix}" if self.show_count else None,
            "fields": self.search_fields,
            "match": self.match,
            "caseSensitive": self.case_sensitive,
            "minLength": self.min_length,
            "zoomToResults": self.zoom_to_results,
        }
        return f"""
window.datamap.widgets = window.datamap.widgets || {{}};
window.datamap.widgets[{json.dumps(self.widget_id)}] = window.datamap.connectSearch({_to_js(options)});
"""


class TopicTreeWidget(WidgetBase):
    """Widget for displaying hierarchical topic tree.

    Parameters
    ----------
    title : str, optional
        Title for the topic tree. Default is "Topic Tree".

    font_size : str, optional
        Font size for tree text. Default is "12pt".

    max_width : str, optional
        Maximum width of the tree. Default is "30vw".

    max_height : str, optional
        Maximum height of the tree. Default is "42vh".

    color_bullets : bool, optional
        Whether to color bullets by cluster color. Default is False.

    button_on_click : str or None, optional
        JavaScript code for button click handling. Default is None.

    button_icon : str, optional
        Icon/text for tree buttons. Default is "&#128194;".

    resizable : bool, optional
        Whether the tree can be resized by dragging the handle in its bottom
        right corner. Default is True.

    initial_depth : int, optional
        The number of levels that are open at first. Default is 1.

    max_depth : int or None, optional
        The number of levels in the tree, from the coarsest one. Default is
        None (all).

    sort_by : str or None, optional
        The order of the topics below each other: "size" for the largest first,
        or "name". Default is None (the order of the clusters).

    show_counts : bool, optional
        Whether to show the number of points of each topic. Default is False.

    hide_unlabelled : bool, optional
        Whether to leave out unlabelled points, listed as "Minor subtopics".
        Default is False.

    on_label_click : str, optional
        What clicking on a topic does: "zoom" to it, "select" its points, or
        "both". Default is "zoom".

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:topic_tree", "css:topic_tree"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        title="Topic Tree",
        font_size="12pt",
        max_width="30vw",
        max_height="42vh",
        color_bullets=False,
        button_on_click=None,
        button_icon="&#128194;",
        resizable=True,
        initial_depth=1,
        max_depth=None,
        sort_by=None,
        show_counts=False,
        hide_unlabelled=False,
        on_label_click="zoom",
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "topic-tree")
        kwargs.setdefault("location", "top-left")
        kwargs.setdefault("order", 2)
        super().__init__(resizable=resizable, **kwargs)

        self.tree_title = title
        self.font_size = font_size
        self.max_width = max_width
        self.max_height = max_height
        self.color_bullets = color_bullets
        self.button_on_click = button_on_click
        self.button_icon = button_icon
        self.initial_depth = initial_depth
        self.max_depth = max_depth
        for name, depth in [("initial_depth", initial_depth), ("max_depth", max_depth)]:
            if depth is not None and depth < 1:
                raise ValueError(f"{name} must be at least 1, got {depth!r}")
        self.sort_by = _check_choice("sort_by", sort_by, [None, "size", "name"])
        self.show_counts = show_counts
        self.hide_unlabelled = hide_unlabelled
        self.on_label_click = _check_choice(
            "on_label_click", on_label_click, ["zoom", "select", "both"]
        )
        self._button_code = None

    def prepare(self, context):
        self._button_code = None
        if self.button_on_click is None:
            return
        from datamapplot.interactive_helpers import topic_tree_column_js

        # Only the names of columns are replaced, so that other braces in the
        # code need no escaping. "${...}" is JavaScript's own syntax.
        columns = {str(name) for name in context.metadata.columns}
        if columns:
            names = "|".join(re.escape(name) for name in columns)
            self._button_code = re.sub(
                rf"(?<![${{]){{({names})}}(?!}})",
                lambda match: topic_tree_column_js(match.group(1)),
                self.button_on_click,
            )

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box"></div>'

    @property
    def resize_javascript(self):
        # TopicTree builds its own DOM and attaches the resize handle itself.
        return ""

    @property
    def javascript(self):
        """Generate JS to instantiate TopicTree component."""
        container_id = self.get_container_id()
        widget_id = self.widget_id

        # Handle button click code
        button_handlers = ""
        if self.button_on_click:
            # Extract the code between quotes if it's a string literal
            click_code = self._button_code or self.button_on_click
            if click_code.startswith(('"', "'")) and click_code.endswith(('"', "'")):
                click_code = click_code[1:-1]
            button_handlers = f"""
    topicTree.container.querySelectorAll('.topic-tree-btn').forEach(button => {{
        button.addEventListener('click', function() {{
            var label = window.datamap.labelData.find(l => l.id === this.dataset.labelId);
            {click_code}
        }});
    }});
"""

        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
    
    function setup() {{
        if (!window.datamap || !window.datamap.labelData) {{
            console.warn('DataMap or label data not available for topic tree');
            return;
        }}
        
        const topicTree = new TopicTree(
            container,
            window.datamap,
            {str(self.button_on_click is not None).lower()},
            {json.dumps(self.button_icon) if self.button_on_click else 'null'},
            {{
                title: {json.dumps(self.tree_title)},
                maxWidth: {json.dumps(self.max_width)},
                maxHeight: {json.dumps(self.max_height)},
                fontSize: {json.dumps(self.font_size)},
                colorBullets: {str(self.color_bullets).lower()},
                resizable: {str(self.resizable).lower()},
                initialDepth: {json.dumps(self.initial_depth)},
                maxDepth: {json.dumps(self.max_depth)},
                sortBy: {json.dumps(self.sort_by)},
                showCounts: {json.dumps(self.show_counts)},
                hideUnlabelled: {json.dumps(self.hide_unlabelled)},
                onLabelClick: {json.dumps(self.on_label_click)},
                idSuffix: {json.dumps(self.instance_suffix)},
            }}
        );
        {button_handlers}
        // Set up viewport highlighting
        const debounced = debounce(({{viewState, interactionState}}) => {{
            const userIsInteracting = interactionState && Object.values(interactionState).every(Boolean);
            if (!userIsInteracting) {{
                const visible = getVisibleTextData(viewState, window.datamap.labelData);
                if (visible) {{
                    topicTree.highlightElements(visible);
                }}
            }}
        }}, 150);
        
        window.datamap.onViewStateChange({json.dumps(f"topicTree{self.instance_suffix}")}, debounced);
        
        // Store reference
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = topicTree;
    }}
    
    if (window.datamap && window.datamap.labelData) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class HistogramWidget(WidgetBase):
    """Widget for displaying interactive histogram.

    Parameters
    ----------
    histogram_data : array-like
        Data for histogram bins

    field : str or Field, optional
        A metadata column to show, instead of ``histogram_data``: a column of
        ``extra_point_data``. Its label is the title, unless one is given, and
        its format is used for the axis.

    color_by : str, Field or array-like, optional
        Split each bin by category, as stacked bars with a colour for each: a
        metadata column, or a value for each point. The smaller ones of many
        categories are combined into "Other". Default is None.

    color_mapping : dict, optional
        The colour of each category of ``color_by``. By default, colours are
        chosen.

    histogram_width : int, optional
        Width of histogram in pixels. Default is 300.

    histogram_height : int, optional
        Height of histogram in pixels. Default is 70.

    histogram_title : str, optional
        Title for the histogram. Default is "".

    histogram_bin_count : int, optional
        Number of bins. Default is 20.

    histogram_bin_fill_color : str, optional
        Fill color for bins. By default from the widget theme.

    histogram_bin_selected_fill_color : str, optional
        Fill color for selected bins. By default from the widget theme.

    histogram_bin_unselected_fill_color : str, optional
        Fill color for unselected bins. By default from the widget theme.

    histogram_bin_context_fill_color : str, optional
        Fill color for context bins. By default from the widget theme.

    histogram_log_scale : bool, optional
        Use log scale for y-axis. Default is False.

    histogram_group_datetime_by : str or None, optional
        For datetime data, bin by a calendar unit ("year", "quarter",
        "month", "week", "day", "hour", "minute" or "second") instead of
        into ``histogram_bin_count`` equal bins. Default is None.

    histogram_range : tuple or None, optional
        The (start, end) range of the histogram; values outside it are
        counted in the first or last bin. Default is None (the data's range).

    histogram_enable_click_persistence : bool, optional
        Whether clicking a bin keeps it selected (clicking it again
        deselects it). Default is False.

    histogram_percent : bool, optional
        Show percentages instead of numbers of points. A selection is then
        shown as percentages of the selected points, so that its distribution
        can be compared with that of all points. Default is False.

    histogram_tick_format : str or None, optional
        A `d3 format <https://d3js.org/d3-format>`__ string for numbers, or a
        `d3 time format <https://d3js.org/d3-time-format>`__ string for dates.
        Default is None (the format of ``field``, if any).

    histogram_initial_selection : sequence or None, optional
        What is selected when the plot opens: the (start, end) of a range,
        rounded to whole bins, or a list of categories. Default is None.

    resizable : bool, optional
        Whether the histogram can be resized by dragging the handle in its
        corner. Default is False.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:d3", "js:histogram", "css:histogram"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        histogram_data=None,
        histogram_width=300,
        histogram_height=70,
        histogram_title="",
        histogram_bin_count=20,
        histogram_bin_fill_color=None,
        histogram_bin_selected_fill_color=None,
        histogram_bin_unselected_fill_color=None,
        histogram_bin_context_fill_color=None,
        histogram_log_scale=False,
        histogram_group_datetime_by=None,
        histogram_range=None,
        histogram_enable_click_persistence=False,
        field=None,
        color_by=None,
        color_mapping=None,
        histogram_percent=False,
        histogram_tick_format=None,
        histogram_initial_selection=None,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "d3histogram")
        kwargs.setdefault("location", "bottom-left")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)
        if field is not None and histogram_data is not None:
            raise ValueError("Give either field or histogram_data, not both")
        if isinstance(histogram_initial_selection, str):
            raise TypeError("histogram_initial_selection must be a list of values")

        self.histogram_data = histogram_data
        self.histogram_width = histogram_width
        self.histogram_height = histogram_height
        self.histogram_title = histogram_title
        self.histogram_bin_count = histogram_bin_count
        self.histogram_bin_fill_color = histogram_bin_fill_color
        self.histogram_bin_selected_fill_color = histogram_bin_selected_fill_color
        self.histogram_bin_unselected_fill_color = histogram_bin_unselected_fill_color
        self.histogram_bin_context_fill_color = histogram_bin_context_fill_color
        self.histogram_log_scale = histogram_log_scale
        self.histogram_group_datetime_by = histogram_group_datetime_by
        self.histogram_range = histogram_range
        self.histogram_enable_click_persistence = histogram_enable_click_persistence
        self.field = None if field is None else Field.of(field)
        self.color_by = color_by
        self.color_mapping = color_mapping
        self.histogram_percent = histogram_percent
        self.histogram_tick_format = histogram_tick_format
        self.histogram_initial_selection = histogram_initial_selection
        # For the plot being rendered; see prepare
        self.page_data = histogram_data
        self._page_field = None
        self._series = None

    def prepare(self, context):
        """Read the fields, and check the initial selection."""
        self.page_data = self.histogram_data
        self._page_field = None
        self._series = None
        if self.field is not None:
            self.page_data, self._page_field = read_values(
                self.field, context.metadata, "field"
            )
        if self.color_by is not None:
            values, _ = read_values(self.color_by, context.metadata, "color_by")
            self._series = split_by_category(values, self.color_mapping)
        if self.histogram_initial_selection is not None:
            if self.page_data is None:
                raise ValueError("histogram_initial_selection needs a field or data")
            self._check_selection()

    def _check_selection(self):
        selection = list(self.histogram_initial_selection)
        data = pd.Series(self.page_data)
        if is_bool_dtype(data.dtype) or not (
            is_numeric_dtype(data.dtype) or is_datetime64_any_dtype(data.dtype)
        ):
            unknown = set(map(str, selection)) - {"Other", *map(str, data.unique())}
            if unknown:
                raise ValueError(
                    "histogram_initial_selection has unknown categories: "
                    + ", ".join(sorted(unknown))
                )
        elif len(selection) != 2 or not selection[0] <= selection[1]:
            raise ValueError(
                "histogram_initial_selection must be (start, end) with "
                f"start <= end, got {self.histogram_initial_selection!r}"
            )

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box stack-box"></div>'

    @property
    def resize_javascript(self):
        # The histogram attaches the resize handle itself, to redraw its chart.
        return ""

    @property
    def javascript(self):
        """Generate JS to instantiate D3Histogram with data."""
        container_id = self.get_container_id()
        field = self._page_field
        options = {
            "chartContainerId": container_id,
            "chartWidth": self.histogram_width,
            "chartHeight": self.histogram_height,
            "title": self.histogram_title
            or (html.escape(field.label) if field is not None else ""),
            "binDefaultFillColor": self.histogram_bin_fill_color,
            "binSelectedFillColor": self.histogram_bin_selected_fill_color,
            "binUnselectedFillColor": self.histogram_bin_unselected_fill_color,
            "binContextFillColor": self.histogram_bin_context_fill_color,
            "logScale": self.histogram_log_scale,
            "percent": self.histogram_percent,
            "tickFormat": self.histogram_tick_format
            or (field.format if field is not None else None),
            "resizable": self.resizable,
            "enableClickPersistence": self.histogram_enable_click_persistence,
        }
        # What is not given comes from the widget theme
        options = {name: value for name, value in options.items() if value is not None}
        selection = self.histogram_initial_selection
        if selection is not None:
            selection = [
                value.isoformat() if hasattr(value, "isoformat") else value
                for value in (
                    [pd.Timestamp(value) for value in selection]
                    if is_datetime64_any_dtype(pd.Series(self.page_data).dtype)
                    else pd.Series(selection).tolist()
                )
            ]
        return f"""
(function() {{
    const container = document.getElementById({json.dumps(container_id)});
    if (!container) return;

    const widgetId = {json.dumps(self.widget_id)};
    const data = window.widgetHistogramData?.[widgetId];
    if (!data) {{
        console.warn(`No histogram data for widget ${{widgetId}}`);
        return;
    }}
    const histogram = D3Histogram.create({{
        {_js_options(options)}data,
        chartSelectionCallback: indices => {{
            if (indices === null) {{
                window.datamap.removeSelection(container.id);
            }} else {{
                window.datamap.addSelection(indices, container.id, {{ mode: 'replace' }});
            }}
        }},
    }});
    if (!histogram) return;
    window.datamap.connectHistogram(histogram);
    window.datamap.widgets = window.datamap.widgets || {{}};
    window.datamap.widgets[widgetId] = histogram;
    const selection = {_to_js(selection)};
    if (selection) window.datamap.loaded.then(() => histogram.setSelection(selection));
}})();
"""


class ColormapSelectorWidget(WidgetBase):
    """Widget for colormap selection and legend display.

    Parameters
    ----------
    colormaps : dict, optional
        The values to colour the points by, by the name to show for them.
        Default colormaps are chosen from the type of the values.

    colormap_metadata : list of dict, optional
        Metadata for available colormaps, as for
        :func:`~datamapplot.create_interactive_plot`. Default is None.

    colormap_rawdata : list of array-like, optional
        The values for each item of ``colormap_metadata``. Default is None.

    cluster_layer_colormaps : bool, optional
        Whether to add a colormap for each layer of labels. Default is None.

    fields : list or dict, optional
        Metadata columns to colour the points by, in addition to any of the
        above: names of columns of ``extra_point_data``, or
        :class:`~datamapplot.Field` objects. In a dictionary, the values are the
        name of a colormap, or for categories a dictionary with the colour of
        each: ``{"year": "viridis", "kind": {"book": "red", "paper": "blue"}}``.
        Default is None.

    initial_colormap : str or None, optional
        The field, or the name shown, of the colormap to use when the plot
        opens. Default is None (the colours of the clusters).

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:colormap_selector", "css:colormap_selector"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        colormaps=None,
        colormap_metadata=None,
        colormap_rawdata=None,
        cluster_layer_colormaps=None,
        fields=None,
        initial_colormap=None,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "colormap-selector")
        kwargs.setdefault("location", "bottom-left")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

        self.colormaps = colormaps
        self.colormap_metadata = colormap_metadata
        self.colormap_rawdata = colormap_rawdata
        self.cluster_layer_colormaps = cluster_layer_colormaps
        if fields is not None and not isinstance(fields, dict):
            fields = [fields] if isinstance(fields, (str, Field)) else fields
            fields = {field: None for field in fields}
        self.fields = fields or {}
        self.initial_colormap = initial_colormap
        # The colormaps of the plot being rendered, with their colours
        self.page_colormaps = None
        self._initial_field = None

    def colormap_arguments(self, metadata):
        """The colormaps to prepare, with those of ``fields`` added.

        Parameters
        ----------
        metadata : pd.DataFrame
            The point metadata.

        Returns
        -------
        tuple
            Raw data, metadata and colormaps; see
            :func:`~datamapplot.create_interactive_plot`.
        """
        from datamapplot.interactive_helpers import default_colormap_options

        given = (self.colormap_rawdata, self.colormap_metadata, self.colormaps)
        if not self.fields:
            return given

        columns, options = {}, {}
        for item, colors in self.fields.items():
            values, field = read_values(item, metadata, "fields")
            if field.kind == "text":
                raise ValueError(
                    f"Cannot colour by the text in {field.name!r}. If its values are "
                    f'categories, use Field({field.name!r}, kind="category").'
                )
            if field.label in columns or field.label in (self.colormaps or {}):
                raise ValueError(f"There are two colormaps with the name {field.label!r}")
            if field.kind == "category":
                values = values.astype(object).map(str, na_action="ignore")
                values = values.where(values.notna(), None).to_numpy(dtype=object)
            elif field.kind == "date":
                if isinstance(values.dtype, pd.DatetimeTZDtype):
                    values = values.dt.tz_localize(None)
                values = values.to_numpy()
            else:
                values = values.to_numpy(dtype=float, na_value=float("nan"))
            columns[field.label] = values
            options[field.label] = {"metadata_field": field.name, "format": field.format}
            if isinstance(colors, dict):
                colors = {str(name): color for name, color in colors.items()}
                missing = {value for value in values if value is not None} - set(colors)
                if missing:
                    raise ValueError(
                        f"No colour is given for these values of {field.name!r}: "
                        + ", ".join(sorted(missing)[:10])
                    )
                options[field.label]["color_mapping"] = colors
            elif colors is not None:
                options[field.label]["cmap"] = colors

        def without_missing(values):
            values = pd.Series(values)
            return values[values.notna()].to_numpy()

        rawdata = list(self.colormap_rawdata or [])
        page_metadata = list(self.colormap_metadata or [])
        named = {}
        if self.colormap_rawdata is None and self.colormaps:
            named = dict(self.colormaps)
        defaults = default_colormap_options(
            {name: without_missing(values) for name, values in {**named, **columns}.items()}
        )
        used = {item["field"] for item in page_metadata}
        for default in defaults:
            description = default["description"]
            default.update(options.get(description, {}))
            if "color_mapping" in default:
                default.pop("cmap")
            while default["field"] in used:
                default["field"] += "_"
            used.add(default["field"])
            rawdata.append(named.get(description, columns.get(description)))
            page_metadata.append(default)
        return rawdata, page_metadata, None

    def prepare(self, context):
        """Check that there is such an initial colormap."""
        self._initial_field = None
        if self.initial_colormap is not None:
            self._initial_field = self.find_colormap(self.initial_colormap)

    def find_colormap(self, name):
        """The key on the page of a colormap, by its field or the name shown."""
        colormaps = self.page_colormaps or []
        for colormap in colormaps:
            if name in [colormap.get(k) for k in ("metadataField", "description", "field")]:
                return colormap["field"]
        raise ValueError(
            f"There is no colormap {name!r}. Available colormaps: "
            + (", ".join(str(c["description"]) for c in colormaps) or "none")
        )

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box stack-box"></div>'

    @property
    def javascript(self):
        """Generate JS to instantiate ColormapSelector."""
        container_id = self.get_container_id()
        widget_id = self.widget_id

        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
    
    function setup() {{
        const colorMaps = window.widgetColormapData?.['{widget_id}'];
        if (!colorMaps || colorMaps.length === 0) {{
            console.warn('No colormaps provided for widget {widget_id}');
            return;
        }}
        
        if (!window.datamap) {{
            console.warn('DataMap not available for colormap selector');
            return;
        }}
        
        // Get legendContainer from datamap (set by LegendWidget)
        const legendContainer = window.datamap.legendContainer;
        
        // Get color data from datamap (loaded by data loading pipeline)
        const colorData = window.datamap.colorData;
        if (!colorData) {{
            console.warn('Color data not available yet for colormap selector');
            return;
        }}
        
        // Use correct class name and parameter order
        const selector = new ColormapSelectorTool(
            colorMaps,
            container,
            colorData,
            legendContainer,
            window.datamap,
            undefined,
            {json.dumps(self.instance_suffix)},
            window.datamap.legendOptions
        );
        const initialField = {_to_js(self._initial_field)};
        if (initialField !== null) {{
            selector.handleColorMapSelection(colorMaps.find(c => c.field === initialField));
        }}
        
        // Store reference
        window.datamap.colorSelector = selector;
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = selector;
    }}
    
    if (window.datamap && window.datamap.colorData) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class LegendWidget(WidgetBase):
    """Widget for displaying color legend.

    Shows the legend of the colormap chosen in a :class:`ColormapSelectorWidget`.
    Clicking on the colour of a category selects its points.

    Parameters
    ----------
    legend_title : str or bool or None, optional
        A heading for the legend; ``True`` for the name of the colormap. Default
        is None (no heading).

    max_items : int or None, optional
        The number of categories to list. This also shows a legend for
        colormaps with more than 20 categories, which have none otherwise.
        Default is None.

    sort_by : str or None, optional
        The order of the categories: "count" for the largest first, or "name".
        Default is None (the order of the colormap).

    show_counts : bool, optional
        Whether to show the number of points in each category. Default is False.

    range_selection : bool, optional
        Whether dragging along the colorbar of numbers or dates selects the
        points with these values. Default is False.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:colormap_selector"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        legend_title=None,
        max_items=None,
        sort_by=None,
        show_counts=False,
        range_selection=False,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "legend")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

        self.legend_title = legend_title
        self.max_items = max_items
        self.sort_by = _check_choice("sort_by", sort_by, [None, "count", "name"])
        self.show_counts = show_counts
        self.range_selection = range_selection

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box stack-box" style="display:none;"></div>'

    @property
    def javascript(self):
        """Register legend container with DataMap."""
        options = {
            "title": self.legend_title,
            "maxItems": self.max_items,
            "sortBy": self.sort_by,
            "showCounts": self.show_counts,
            "rangeSelection": self.range_selection,
        }
        container_id = self.get_container_id()
        widget_id = self.widget_id

        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
    
    function setup() {{
        if (!window.datamap) return;
        
        // Register container with datamap for dynamic updates
        window.datamap.legendContainer = container;
        window.datamap.legendOptions = {_to_js(options)};
        
        // Initial setup if colormap already set
        if (window.datamap.currentColormap && window.datamap.updateLegend) {{
            window.datamap.updateLegend();
        }}
        
        // Store reference
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = {{
            container: container,
            show: () => container.style.display = 'block',
            hide: () => container.style.display = 'none',
        }};
    }}
    
    if (window.datamap) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class LogoWidget(WidgetBase):
    """Widget for displaying a logo image.

    Parameters
    ----------
    logo : str
        Path or base64 encoded image data for the logo

    logo_width : int, optional
        Width of the logo in pixels. Default is 256.

    link : str or None, optional
        A web address to open, in a new tab, by clicking on the logo. Default is
        None.

    alt : str, optional
        A description of the logo, for people who cannot see it. Default is "".

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = []  # Pure HTML widget

    @cfg.complete(unconfigurable={"self"})
    def __init__(self, logo, logo_width=256, link=None, alt="", **kwargs):
        kwargs.setdefault("widget_id", "logo")
        kwargs.setdefault("location", "bottom-right")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

        self.logo = logo
        self.logo_width = logo_width
        self.link = link
        self.alt = alt

    @property
    def html(self):
        image = f'<img src="{self.logo}" alt="{html.escape(self.alt)}" style="width:{self.logo_width}px" />'
        if self.link:
            image = f'<a href="{html.escape(self.link)}" target="_blank" rel="noopener">{image}</a>'
        return f"""
<div id="{self.get_container_id()}" class="container-box stack-box">
  {image}
</div>
"""

    @property
    def css(self):
        return f"""
#{self.get_container_id()} img {{
  display: block;
  margin-left: auto;
  margin-right: auto;
}}
"""


class SelectionControlWidget(WidgetBase):
    """Widget for controlling selection modes and managing selection groups.

    Provides UI controls for:
    - Selection modes: Replace, Add (union), Remove (subtract), Intersect
    - Named selection groups: Save, load, and delete selection sets
    - Clear all selections

    This widget integrates with the DataSelectionManager to provide advanced
    selection control workflows.

    Parameters
    ----------
    show_modes : bool, optional
        Whether to show selection mode buttons. Default is True.

    show_groups : bool, optional
        Whether to show selection groups UI. Default is True.

    show_clear : bool, optional
        Whether to show clear selection button. Default is True.

    max_groups : int, optional
        Maximum number of selection groups allowed. Default is 10.

    groups : dict, optional
        Groups to start with, by name. Each is an array of the indices of its
        points, or a boolean mask with a value for each point. Default is None.

    group_colors : dict, optional
        The colour shown for each group, by name. By default, colours are chosen.

    modes : list of str, optional
        The modes to offer, of "replace", "add", "subtract" and "intersect".
        Default is None (all).

    default_mode : str, optional
        The mode at first. Default is "replace", or the first one of ``modes``
        if that is not among them.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:selection_control", "css:selection_control"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        show_modes=True,
        show_groups=True,
        show_clear=True,
        max_groups=10,
        groups=None,
        group_colors=None,
        modes=None,
        default_mode=None,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "selection-control")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

        self.show_modes = show_modes
        self.show_groups = show_groups
        self.show_clear = show_clear
        self.max_groups = max_groups
        self.groups = groups or {}
        self.group_colors = group_colors or {}
        unknown = [name for name in self.group_colors if name not in self.groups]
        if unknown:
            raise ValueError(f"group_colors has no such groups: {unknown}")
        all_modes = ["replace", "add", "subtract", "intersect"]
        self.modes = all_modes if modes is None else list(modes)
        for mode in self.modes:
            _check_choice("mode", mode, all_modes)
        if default_mode is None and self.modes and "replace" not in self.modes:
            default_mode = self.modes[0]
        if default_mode is not None:
            _check_choice("default_mode", default_mode, self.modes)
        self.default_mode = default_mode

    def prepare(self, context):
        """Send the points of the groups to the page."""
        if not self.groups:
            return None
        return {
            "groups": [
                {
                    "name": str(name),
                    "indices": _point_indices(
                        members, context.n_points, f"group {name!r}"
                    ),
                    "color": self.group_colors.get(name),
                }
                for name, members in self.groups.items()
            ]
        }

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box"></div>'

    @property
    def javascript(self):
        """Generate JS to instantiate SelectionControl."""
        options = {
            "showModes": self.show_modes,
            "showGroups": self.show_groups,
            "showClear": self.show_clear,
            "maxGroups": self.max_groups,
            "modes": self.modes,
            "defaultMode": self.default_mode,
            "idSuffix": self.instance_suffix,
        }
        return f"""
(function() {{
    const container = document.getElementById({json.dumps(self.get_container_id())});
    if (!container) return;
    const widgetId = {json.dumps(self.widget_id)};
    window.datamap.widgets = window.datamap.widgets || {{}};
    window.datamap.widgets[widgetId] = new SelectionControl(container, window.datamap, {{
        {_js_options(options)}...window.widgetData?.widgets?.[widgetId],
    }});
}})();
"""


class LayerToggleWidget(WidgetBase):
    """Widget for controlling visibility and opacity of map layers.

    Provides checkboxes to show/hide layers and sliders to adjust opacity.
    Can control points, labels, cluster boundaries, and other visualization layers.

    Parameters
    ----------
    layers : list or dict, optional
        The layers to list, in this order: 'background', 'density_overview',
        'edges', 'points', 'density_heatmap', 'labels' or 'boundaries'. A
        dictionary gives the name to show for each: ``{"points": "Papers"}``.
        Items of a list may also be dictionaries, with:

        - 'id': str - One of the names above, or the id of the layer in
          JavaScript, e.g. 'dataPointLayer'
        - 'label': str, optional - Display name for the layer
        - 'visible': bool, optional - Initial visibility
        - 'opacity': float, optional - Initial opacity (0.0-1.0)
        - 'show_opacity': bool, optional - Whether it has an opacity slider

        Visibility and opacity stay as they are in the plot if not given.
        Default: all layers that the plot has.

    show_opacity : bool, optional
        Whether to show opacity sliders. Default is True.

    heading : str, optional
        The heading of the panel; "" for none. Default is "Map Layers".

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:layer_toggle", "css:layer_toggle"]

    # The names of the layers: (id in JavaScript, name to show)
    LAYERS = {
        "background": ("imageLayer", "Background"),
        "density_overview": ("densityOverviewLayer", "Density Overview"),
        "edges": ("edgeLayer", "Edges"),
        "points": ("dataPointLayer", "Points"),
        "density_heatmap": ("hexagonLayer", "Density Heatmap"),
        "labels": ("labelLayer", "Labels"),
        "boundaries": ("boundaryLayer", "Cluster Boundaries"),
    }

    @classmethod
    def _read_layer(cls, layer):
        layer = {"id": layer} if isinstance(layer, str) else dict(layer)
        names = dict(cls.LAYERS.values())
        layer_id, label = cls.LAYERS.get(
            layer["id"], (layer["id"], names.get(layer["id"]))
        )
        if layer_id not in names:
            raise ValueError(
                f"There is no layer {layer['id']!r}. Must be one of: "
                + ", ".join(cls.LAYERS)
            )
        return {**layer, "id": layer_id, "label": layer.get("label", label)}

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        layers=None,
        show_opacity=True,
        heading="Map Layers",
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "layer-toggle")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)

        # The default list names every layer a plot may have; only layers the
        # user asked for are worth a warning when missing.
        self.warn_missing_layers = layers is not None
        if isinstance(layers, dict):
            layers = [{"id": name, "label": label} for name, label in layers.items()]
        self._page_layers = [
            self._read_layer(layer) for layer in layers or self.LAYERS
        ]
        self.layers = layers or self._page_layers
        self.show_opacity = show_opacity
        self.heading = heading

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box"></div>'

    @property
    def javascript(self):
        """Generate JS to instantiate LayerToggle."""
        container_id = self.get_container_id()
        widget_id = self.widget_id

        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
    
    function setup() {{
        if (!window.datamap) {{
            console.warn('DataMap not available for layer toggle');
            return;
        }}
        
        const layerToggle = new LayerToggle(
            container,
            window.datamap,
            {{
                layers: {_to_js(self._page_layers)},
                showOpacity: {str(self.show_opacity).lower()},
                heading: {_to_js(self.heading)},
                warnMissing: {str(self.warn_missing_layers).lower()},
                idSuffix: {json.dumps(self.instance_suffix)}
            }}
        );
        
        // Store reference
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = layerToggle;
    }}
    
    if (window.datamap && window.datamap.deckgl && window.datamap.layers && window.datamap.layers.length > 0) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class MiniMapWidget(WidgetBase):
    """Widget displaying a minimap overview of the entire dataset.

    Shows all data points with a viewport indicator showing the current view.
    Click on the minimap to navigate to different regions.

    Parameters
    ----------
    width : int, optional
        Width of the minimap in pixels. Default is 200.

    height : int, optional
        Height of the minimap in pixels. Default is 150.

    update_throttle : int, optional
        Throttle time for viewport updates in milliseconds. Default is 200.

    border_color : str or None, optional
        Color of the viewport indicator border. Default is None (the theme's
        accent colour).

    border_width : int, optional
        Width of the viewport indicator border in pixels. Default is 2.

    background_color : str or None, optional
        Background color of the minimap. Default is None (the panel
        background, as for other widgets).

    point_color : str or None, optional
        Color of the data points. Default is None (the theme's muted text
        colour).

    point_size : int, optional
        Size of data points in pixels. Default is 2.

    use_map_colors : bool, optional
        Draw the points in their colours on the map, also after choosing another
        colormap, instead of in ``point_color``. Default is False.

    highlight_selection : bool, optional
        Whether to make the selected points stand out. Default is False.

    max_points : int or None, optional
        Draw at most this many points, spread evenly over the data, which is
        faster for large plots. Default is None (all).

    **kwargs
        Additional keyword arguments passed to WidgetBase, e.g.
        ``resizable=True`` to let the user resize the minimap.
    """

    dependencies = ["js:minimap", "css:minimap"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        width=200,
        height=150,
        update_throttle=200,
        border_color=None,
        border_width=2,
        background_color=None,
        point_color=None,
        point_size=2,
        use_map_colors=False,
        highlight_selection=False,
        max_points=None,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "minimap")
        kwargs.setdefault("location", "bottom-right")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

        self.width = width
        self.height = height
        self.update_throttle = update_throttle
        self.border_color = border_color
        self.border_width = border_width
        self.background_color = background_color
        self.point_color = point_color
        self.point_size = point_size
        self.use_map_colors = use_map_colors
        self.highlight_selection = highlight_selection
        if max_points is not None and max_points < 1:
            raise ValueError(f"max_points must be at least 1, got {max_points!r}")
        self.max_points = max_points

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box"></div>'

    @property
    def resize_javascript(self):
        # MiniMap rebuilds its container and attaches the resize handle itself.
        return ""

    @property
    def javascript(self):
        """Generate JS to instantiate MiniMap."""
        container_id = self.get_container_id()
        widget_id = self.widget_id

        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
    
    function setup() {{
        if (!window.datamap) {{
            console.warn('DataMap not available for minimap');
            return;
        }}
        
        const minimap = new MiniMap(
            container,
            window.datamap,
            {{
                width: {self.width},
                height: {self.height},
                updateThrottle: {self.update_throttle},
                borderColor: {json.dumps(self.border_color)},
                borderWidth: {self.border_width},
                backgroundColor: {json.dumps(self.background_color)},
                pointColor: {json.dumps(self.point_color)},
                pointSize: {self.point_size},
                mapColors: {json.dumps(self.use_map_colors)},
                highlightSelection: {json.dumps(self.highlight_selection)},
                maxPoints: {json.dumps(self.max_points)},
                resizable: {str(self.resizable).lower()},
            }}
        );
        
        // Store reference
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = minimap;
    }}
    
    if (window.datamap && window.datamap.pointData) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class RESTSearchWidget(WidgetBase):
    """Server-side search widget that queries a REST endpoint.

    Parameters
    ----------
    endpoint_url : str
        Full URL to the search endpoint (e.g., "https://api.example.com/search")

    http_method : str, optional (default: "POST")
        HTTP method to use: "POST" or "GET"

    request_body_template : dict, optional
        Template for request body. Use "{query}" placeholder for search term.
        Example: {"q": "{query}", "limit": 50}
        If None, defaults to {"query": "{query}"}

    auth_headers : dict, optional
        HTTP headers for authentication.
        Example: {"Authorization": "Bearer YOUR_TOKEN"}

    response_path : str, optional (default: "results")
        JSON path to array of results. Use dot notation for nested paths.
        Example: "data.items" for response like {"data": {"items": [...]}}

    id_field : str, optional (default: "id")
        Field name in response objects that contains point IDs to select

    debounce_ms : int, optional (default: 300)
        Milliseconds to wait after typing before sending request

    min_query_length : int, optional (default: 2)
        Minimum characters required before search is triggered

    placeholder : str, optional
        Placeholder text for search input

    show_result_count : bool, optional (default: True)
        Whether to display "X results found" message

    timeout_ms : int, optional (default: 10000)
        Request timeout in milliseconds

    result_template : str, optional
        List the results below the search box, as this text with the fields of
        each result filled in: ``"{title} ({year})"``. Dots reach values inside
        of others: ``"{author.name}"``. Clicking on one zooms to its point.
        Default is None (no list).

    max_listed : int, optional (default: 20)
        The number of results to list

    no_results_text : str, optional
        What to say if there are no results. Default is "No results found".

    error_text : str, optional
        What to say if a request fails, where ``{error}`` stands for the reason.
        Default is "Search failed: {error}".

    zoom_to_results : bool, optional (default: False)
        Whether to move the map to the results

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:rest_search", "css:rest_search"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        endpoint_url,
        http_method="POST",
        request_body_template=None,
        auth_headers=None,
        response_path="results",
        id_field="id",
        debounce_ms=300,
        min_query_length=2,
        placeholder="Search...",
        show_result_count=True,
        timeout_ms=10000,
        result_template=None,
        max_listed=20,
        no_results_text="No results found",
        error_text="Search failed: {error}",
        zoom_to_results=False,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "rest-search")
        kwargs.setdefault("location", "drawer-left")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)

        self.endpoint_url = endpoint_url
        self.http_method = http_method.upper()
        self.request_body_template = request_body_template or {"query": "{query}"}
        self.auth_headers = auth_headers or {}
        self.response_path = response_path
        self.id_field = id_field
        self.debounce_ms = debounce_ms
        self.min_query_length = min_query_length
        self.placeholder = placeholder
        self.show_result_count = show_result_count
        self.timeout_ms = timeout_ms
        self.result_template = result_template
        self.max_listed = max_listed
        self.no_results_text = no_results_text
        self.error_text = error_text
        self.zoom_to_results = zoom_to_results

        # Validate HTTP method
        if self.http_method not in ["GET", "POST"]:
            raise ValueError("http_method must be 'GET' or 'POST'")

    @property
    def html(self):
        """Return HTML container for the widget."""
        return (
            f'<div id="{self.get_container_id()}" class="container-box rest-search-container"></div>'
        )

    @property
    def javascript(self):
        """Generate JS to instantiate RESTSearchWidget."""
        container_id = self.get_container_id()
        widget_id = self.widget_id
        config = self.collect_widget_data()

        return f"""
(function() {{
    const containerId = '{container_id}';
    const config = {_to_js(config)};
    
    function setup() {{
        if (!window.datamap) {{
            console.warn('DataMap not available for REST search widget');
            return;
        }}
        
        const widget = new RESTSearchWidget(containerId, config, window.datamap);
        
        // Store reference
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = widget;
    }}
    
    if (window.datamap) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""

    def collect_widget_data(self):
        """Collect widget configuration for template."""
        return {
            "endpoint_url": self.endpoint_url,
            "http_method": self.http_method,
            "request_body_template": self.request_body_template,
            "auth_headers": self.auth_headers,
            "response_path": self.response_path,
            "id_field": self.id_field,
            "debounce_ms": self.debounce_ms,
            "min_query_length": self.min_query_length,
            "placeholder": self.placeholder,
            "show_result_count": self.show_result_count,
            "timeout_ms": self.timeout_ms,
            "result_template": self.result_template,
            "max_listed": self.max_listed,
            "no_results_text": self.no_results_text,
            "error_text": self.error_text,
            "zoom_to_results": self.zoom_to_results,
        }


class AnnotationWidget(WidgetBase):
    """Text, arrows, circles and rectangles that are drawn on the map.

    Annotations keep their place on the map when it is panned and zoomed. Readers
    can add them, and select them with a click to move, resize, restyle, edit or
    delete them, with undo and redo. They can be saved to a file, which can be
    loaded in the page or given as ``initial_annotations``.

    Parameters
    ----------
    initial_annotations : list, dict, str or Path, optional
        The annotations to start with: a list of
        :class:`~datamapplot.annotations.TextNote`,
        :class:`~datamapplot.annotations.Arrow`,
        :class:`~datamapplot.annotations.Circle` and
        :class:`~datamapplot.annotations.Rectangle`, or the path or the contents of
        a file exported from the page. Positions can be the names of clusters.
        Dicts in the format of exported files work as well; their coordinates are
        those of the page, not those of the data map.

    allow_text, allow_arrows, allow_circles, allow_rectangles : bool, optional
        Which tools there are. Default is True.

    default_text_color : str or None, optional (default: None)
        Default color for text annotations (None: the theme's text colour).
        Text annotations use the plot's font.

    default_text_size : int, optional (default: 14)
        Default font size for text annotations, in pixels

    default_stroke_color : str or None, optional (default: None)
        Default color for arrows and shapes (None: the theme's red)

    default_stroke_width : int, optional (default: 2)
        Default line width for arrows and shapes, in pixels

    default_fill_opacity : float, optional (default: 0.2)
        Default fill opacity for circles and rectangles (0-1)

    palette : list of str or None, optional (default: None)
        The colors to choose from. By default the text, danger and accent colors of
        the theme and a few more. An empty list leaves out the choice.

    enable_export : bool, optional (default: True)
        Show a button to download the annotations as JSON

    enable_import : bool, optional (default: True)
        Show a button to load annotations from a JSON file

    export_filename : str or None, optional (default: None)
        Name of the exported file. By default "annotations-" and the time.

    snap_to_points : bool, optional (default: False)
        If True, what is drawn or moved snaps to the nearest data point

    snap_distance : float, optional (default: 20)
        How near that point has to be, in pixels

    read_only : bool, optional (default: False)
        Only show ``initial_annotations``, without a panel or a way to change them.

    persist : bool or str, optional (default: False)
        Keep the annotations in the reader's browser, so that they are still there
        when the page is opened again. They then replace ``initial_annotations``.
        They belong to the address of the page; give a name instead of True to
        choose what they belong to, for instance in notebooks, where pages have no
        address of their own.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:annotation", "css:annotation"]

    @cfg.complete(unconfigurable={"self", "initial_annotations"})
    def __init__(
        self,
        initial_annotations=None,
        allow_text=True,
        allow_arrows=True,
        allow_circles=True,
        allow_rectangles=True,
        default_text_color=None,
        default_text_size=14,
        default_stroke_color=None,
        default_stroke_width=2,
        default_fill_opacity=0.2,
        palette=None,
        enable_export=True,
        enable_import=True,
        export_filename=None,
        snap_to_points=False,
        snap_distance=20,
        read_only=False,
        persist=False,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "annotation")
        # Without a panel, there is no need for a drawer
        kwargs.setdefault("location", "bottom-left" if read_only else "drawer-left")
        kwargs.setdefault("order", 2)
        super().__init__(**kwargs)

        if isinstance(palette, str):
            raise ValueError(f"palette must be a list of colors, not {palette!r}.")
        if not 0 <= default_fill_opacity <= 1:
            raise ValueError(
                f"default_fill_opacity must be between 0 and 1, not {default_fill_opacity}."
            )
        if read_only and persist:
            raise ValueError("Annotations that are read_only cannot change, so not persist.")

        self.initial_annotations = read_annotations(initial_annotations)
        self.allow_text = allow_text
        self.allow_arrows = allow_arrows
        self.allow_circles = allow_circles
        self.allow_rectangles = allow_rectangles
        self.default_text_color = default_text_color
        self.default_text_size = default_text_size
        self.default_stroke_color = default_stroke_color
        self.default_stroke_width = default_stroke_width
        self.default_fill_opacity = default_fill_opacity
        self.palette = None if palette is None else list(palette)
        self.enable_export = enable_export
        self.enable_import = enable_import
        self.export_filename = export_filename
        self.snap_to_points = snap_to_points
        self.snap_distance = snap_distance
        self.read_only = read_only
        self.persist = persist
        self._context = None

    def prepare(self, context):
        self._context = context
        self.collect_widget_data()  # raises if there is no cluster of some name

    @property
    def html(self):
        """Return HTML container for the widget."""
        hidden = ' style="display:none"' if self.read_only else ""
        return (
            f'<div id="{self.get_container_id()}" '
            f'class="container-box annotation-container"{hidden}></div>'
        )

    @property
    def javascript(self):
        """Generate JS to instantiate AnnotationWidget."""
        config = json.dumps(self.collect_widget_data()).replace("</", "<\\/")
        return f"""
(function() {{
    function setup() {{
        const widget = new AnnotationWidget('{self.get_container_id()}', {config}, window.datamap);
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{self.widget_id}'] = widget;
    }}

    if (window.datamap) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""

    def collect_widget_data(self):
        """Collect widget configuration for template."""
        return {
            "initial_annotations": annotations_for_page(self.initial_annotations, self._context),
            "tools": {
                "text": self.allow_text,
                "arrow": self.allow_arrows,
                "circle": self.allow_circles,
                "rectangle": self.allow_rectangles,
            },
            "defaults": {
                "text_color": self.default_text_color,
                "text_size": self.default_text_size,
                "stroke_color": self.default_stroke_color,
                "stroke_width": self.default_stroke_width,
                "fill_opacity": self.default_fill_opacity,
            },
            "palette": self.palette,
            "features": {
                "export": self.enable_export,
                "import": self.enable_import,
                "export_filename": self.export_filename,
                "snap_to_points": self.snap_to_points,
                "snap_distance": self.snap_distance,
                "read_only": self.read_only,
                "persist": self.persist,
            },
        }


class FilterWidget(WidgetBase):
    """Controls to select points by their metadata.

    There is a control for each field: a slider with two handles for numbers and
    dates, a list to tick for categories, and a search box for text. Points have to
    pass the filters of all fields, and are selected together with what is selected
    elsewhere, e.g. with the lasso. Whatever the selection mode is, a filter
    replaces its own previous result. Points without a value do not pass a filter,
    unless "(missing)" is ticked.

    Parameters
    ----------
    fields : str, Field or list
        The metadata columns to filter by: names of columns of
        ``extra_point_data``, or :class:`~datamapplot.Field` objects, which can set
        the name to show, the format, and with ``kind`` the type of control.

    initial : dict, optional
        The filters to start with, by the name of the field. For numbers and dates
        ``(from, to)``, where None leaves an end open; for categories a value or a
        list of values, where None stands for missing ones; for text the text to
        find. For example ``{"year": (2015, None), "kind": ["book", "paper"]}``.

    show_counts : bool, optional
        Whether to show how many points there are in each category, given the
        filters of the other fields. Default is True.

    title : str, optional
        The heading. Default is "Filters".

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:filter", "css:filter"]

    @cfg.complete(unconfigurable={"self", "fields", "initial"})
    def __init__(
        self, fields, initial=None, show_counts=True, title="Filters", **kwargs
    ):
        kwargs.setdefault("widget_id", "filter")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 1)
        super().__init__(title=title, **kwargs)

        fields = [fields] if isinstance(fields, (str, Field)) else fields
        self.fields = [Field.of(field) for field in fields]
        names = [field.name for field in self.fields]
        if not names:
            raise ValueError("fields must name at least one column")
        if len(set(names)) < len(names):
            raise ValueError("fields must not name a column twice")
        self.initial = dict(initial or {})
        self._check_names(self.initial)
        self.show_counts = show_counts
        self._initial_filters = {}

    @property
    def needs_d3(self):
        return any(field.format for field in self.fields)

    def _check_names(self, filters):
        names = [field.name for field in self.fields]
        for name in filters:
            if name not in names:
                raise ValueError(
                    f"There is no filter for {name!r}. The fields to filter by are: "
                    + ", ".join(str(field) for field in names)
                )

    def prepare(self, context):
        self._initial_filters = self.page_filters(self.initial, context.metadata)
        fields = [filter_field(field, context.metadata) for field in self.fields]
        return {"fields": fields}

    def page_filters(self, filters, metadata):
        """Check filters given as for ``initial``, and convert them for the page.

        Parameters
        ----------
        filters : dict
            Filters by the name of the field.
        metadata : pd.DataFrame
            The point metadata.

        Returns
        -------
        dict
            The ``filters`` of the state of this widget in JavaScript.
        """
        self._check_names(filters)
        fields = {field.name: field for field in self.fields}
        return {
            str(name): filter_for_page(fields[name], value, metadata)
            for name, value in filters.items()
        }

    @property
    def html(self):
        return (
            f'<div id="{self.get_container_id()}" '
            'class="container-box filter-container"></div>'
        )

    @property
    def javascript(self):
        options = {
            "key": self.get_container_id(),
            "title": self.title or "",
            "initial": self._initial_filters,
            "showCounts": self.show_counts,
        }
        return _create_widget_js("FilterWidget", self, options)


class PointDetailWidget(WidgetBase):
    """A panel with the metadata of the point that was clicked.

    It stays open until it is closed or another point is clicked, and the point is
    marked on the map. In a corner of the page, the panel is only there while it
    shows a point. An ``on_click`` action of the plot still takes place. On touch
    screens, the card shown for a tap gets a button that opens the panel.

    Parameters
    ----------
    fields : str, Field or list, optional
        The metadata columns to show, as names or :class:`~datamapplot.Field`
        objects. The first one is the main text, and the others are listed below it
        with their labels. With a ``template``, how to format the columns in it.
        Default is None: the hover text and all other columns.

    template : str, optional
        HTML to show instead, in which ``{column}`` stands for the value of that
        column, as in ``hover_text_html_template``. Values are plain text, unless
        they are a ``Field`` with ``html=True`` among the ``fields``.

    image_field : str or Field, optional
        The column with the address of an image of each point, or the image itself
        as a ``data:`` address.

    link_field : str or Field, optional
        The column with the address of a page about each point. The label of a
        ``Field`` is the text of the link; by default, "Open link".

    title : str, optional
        The heading. Default is "Details".

    placeholder : str, optional
        What to show in a drawer while no point is chosen.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:point_detail", "css:point_detail"]

    @cfg.complete(unconfigurable={"self", "fields", "template"})
    def __init__(
        self,
        fields=None,
        template=None,
        image_field=None,
        link_field=None,
        title="Details",
        placeholder="Click on a point to see its details",
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "point-detail")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 2)
        super().__init__(title=title, **kwargs)

        if isinstance(fields, (str, Field)):
            fields = [fields]
        self.fields = None if fields is None else [Field.of(field) for field in fields]
        self.template = template
        self.image_field = None if image_field is None else Field.of(image_field)
        self.link_field = None if link_field is None else Field.of(link_field)
        self.placeholder = placeholder
        self._page_options = {}

    @property
    def needs_d3(self):
        return any(field.format for field in self.fields or [])

    def prepare(self, context):
        metadata = context.metadata
        for name in re.findall(r"\{([^{}]+)\}", self.template or ""):
            if name not in metadata.columns:
                Field(name).resolve(metadata)  # raises
        special = [f for f in (self.image_field, self.link_field) if f is not None]
        fields = self.fields
        if fields is None:
            names = [name for name in metadata.columns if name != "hover_text"]
            if "hover_text" in metadata.columns:
                names.insert(0, "hover_text")
            shown_otherwise = {field.name for field in special}
            fields = [Field(name) for name in names if name not in shown_otherwise]
            # Without any metadata, there is an empty column of hover text
            if metadata.empty or not (fields or special):
                raise ValueError(
                    "There are no details of points to show. Give the plot a "
                    "hover_text or extra_point_data."
                )
        link = self.link_field
        if link is not None:
            link = replace(link, label=link.label or "Open link")

        def for_page(field):
            return None if field is None else field.resolve(metadata).to_dict()

        self._page_options = {
            "fields": [for_page(field) for field in fields],
            "image": for_page(self.image_field),
            "link": for_page(link),
        }

    @property
    def html(self):
        return (
            f'<div id="{self.get_container_id()}" '
            'class="container-box point-detail-container"></div>'
        )

    @property
    def javascript(self):
        options = {
            "title": self.title or "",
            "template": self.template,
            "placeholder": self.placeholder,
            **self._page_options,
        }
        return _create_widget_js("PointDetailWidget", self, options)


class StoryWidget(WidgetBase):
    """Leads readers through views of the map, each with a text.

    Readers go forward and back with buttons. In between they can explore the map
    on their own; the next view then applies as a whole.

    Parameters
    ----------
    views : list of StoryView or dict, optional
        The views, in order: :class:`~datamapplot.StoryView` objects, or
        dictionaries with the same options. The first one applies when the plot
        opens. Default is None, for a panel that only has ``share_link``.

    autoplay : float, optional
        Go to the next view after this many seconds, until the last one or until
        the reader moves the map or uses the buttons. Readers whose system is set to
        reduce motion have to start it. Default is None: only with the buttons.

    share_link : bool, optional
        Whether to have a button that copies a link to the page as it is at that
        moment: the part of the map that is shown, and what has been set in the
        widgets, such as the search, filters, colormap and groups. Lasso selections
        and annotations are not part of it. Plots in notebooks do not have an
        address, so they do not show the button. Default is False.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:story", "css:story"]

    @cfg.complete(unconfigurable={"self", "views"})
    def __init__(self, views=None, autoplay=None, share_link=False, **kwargs):
        kwargs.setdefault("widget_id", "story")
        kwargs.setdefault("location", "bottom-left")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)

        if isinstance(views, (StoryView, dict)):
            views = [views]
        self.views = [StoryView.of(view) for view in views or []]
        if not self.views and not share_link:
            raise ValueError("A story needs views, or share_link=True.")
        if autoplay is not None and not autoplay > 0:
            raise ValueError(f"autoplay must be more than 0 seconds, not {autoplay!r}.")
        self.autoplay = autoplay
        self.share_link = share_link
        self._page_views = []

    def prepare(self, context):
        self._page_views = [
            {
                "name": view.name,
                "text": view.text,
                "html": view.html,
                "bounds": view.page_bounds(context),
                "states": self._widget_states(view, context),
            }
            for view in self.views
        ]

    @staticmethod
    def _widget_states(view, context):
        """The states of the widgets that a view sets, by widget id."""

        def find(widget_class, option):
            found = [w for w in context.widgets if isinstance(w, widget_class)]
            if not found:
                raise ValueError(
                    f"The view {view.name!r} has {option}, which needs a "
                    f"{widget_class.__name__} among the widgets of the plot. To keep "
                    "it from being shown, give it visible=False."
                )
            return found

        states = {}
        if view.colormap is not None:
            widget = find(ColormapSelectorWidget, "a colormap")[0]
            states[widget.widget_id] = {"colormap": widget.find_colormap(view.colormap)}
        if view.search is not None:
            widget = find(SearchWidget, "a search")[0]
            states[widget.widget_id] = {"query": view.search}
        if view.filters is not None:
            widgets = find(FilterWidget, "filters")
            for name, value in view.filters.items():
                widget = next(
                    (w for w in widgets if name in [field.name for field in w.fields]),
                    widgets[0],  # which raises an error with its fields
                )
                state = states.setdefault(widget.widget_id, {"filters": {}})
                state["filters"].update(
                    widget.page_filters({name: value}, context.metadata)
                )
        return states

    @property
    def html(self):
        return (
            f'<div id="{self.get_container_id()}" '
            'class="container-box story-container"></div>'
        )

    @property
    def javascript(self):
        options = {
            "id": self.widget_id,
            "views": self._page_views,
            "autoplay": self.autoplay,
            "shareLink": self.share_link,
        }
        return _create_widget_js("StoryWidget", self, options)
