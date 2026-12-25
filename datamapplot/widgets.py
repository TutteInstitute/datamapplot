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
from dataclasses import dataclass

import pandas as pd

from datamapplot.annotations import annotations_for_page, read_annotations
from datamapplot.config import ConfigManager
from datamapplot.fields import Field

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
    """

    metadata: pd.DataFrame
    labels: pd.DataFrame
    points: pd.DataFrame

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
        A list of URLs for external dependencies required by the widget.
        Default is an empty list.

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

    search_field : str or Field, optional
        The metadata column to search: "hover_text", or a column of
        ``extra_point_data``. Default is "hover_text".

    show_filter_labels : bool, optional
        Show a "Filter labels" checkbox that, when checked, hides the labels
        of clusters with no search results. Default is True.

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
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "search")
        kwargs.setdefault("location", "top-left")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)

        self.placeholder = placeholder
        self.search_field = Field.of(search_field).name
        self.show_filter_labels = show_filter_labels

    def prepare(self, context):
        if self.search_field in context.metadata.columns:
            return None
        if self.search_field != "hover_text":
            Field(self.search_field).resolve(context.metadata)  # raises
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
        return f"""
<div id="{self.get_container_id()}" class="container-box">
  <div class="dmp-search"><input autocomplete="off" type="search" id="{self.search_item_id}" placeholder="{html.escape(self.placeholder)}" /></div>{filter_labels}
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
"""

    @property
    def javascript(self):
        """Connect the search box to the DataMap."""
        return f"""
window.datamap.connectSearch({{
    inputId: {json.dumps(self.search_item_id)},
    checkboxId: {json.dumps(f"filter-labels-checkbox{self.instance_suffix}")},
    field: {json.dumps(self.search_field)},
}});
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
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "d3histogram")
        kwargs.setdefault("location", "bottom-left")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)
        if self.resizable:
            # Unlike the minimap (canvas redraw) or HTML widgets (reflow), the
            # D3 chart bakes its size into scales, axes, clip path, brush and
            # zoom extents at construction and has no resize/teardown method.
            # Zoom/pan/brush state is also in pixels. Needs an in-place
            # D3Histogram.resize() before this can be supported.
            warnings.warn(
                "HistogramWidget does not support resizable=True yet; ignoring."
            )
            self.resizable = False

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

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box stack-box"></div>'

    @property
    def resize_javascript(self):
        # Not supported yet (see __init__), even if enabled later through a
        # layout config.
        return ""

    @property
    def javascript(self):
        """Generate JS to instantiate D3Histogram with data."""
        container_id = self.get_container_id()
        widget_id = self.widget_id
        # What is not given comes from the widget theme
        bin_colors = "".join(
            f"            {option}: {json.dumps(color)},\n"
            for option, color in [
                ("binDefaultFillColor", self.histogram_bin_fill_color),
                ("binSelectedFillColor", self.histogram_bin_selected_fill_color),
                ("binUnselectedFillColor", self.histogram_bin_unselected_fill_color),
                ("binContextFillColor", self.histogram_bin_context_fill_color),
            ]
            if color is not None
        )
        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
        
    function setup() {{
        // Get data for THIS widget instance
        const histData = window.widgetHistogramData?.['{widget_id}'];
        if (!histData) {{
            console.warn('No histogram data for widget {widget_id}');
            return;
        }}
        
        if (!window.datamap) {{
            console.warn('DataMap not available for histogram');
            return;
        }}
        
        // Selection callback for histogram interaction
        const chartSelectionCallback = chartSelectedIndices => {{
            if (chartSelectedIndices === null) {{
                window.datamap.removeSelection('{container_id}');
            }} else {{
                window.datamap.addSelection(chartSelectedIndices, '{container_id}', {{ mode: 'replace' }});
            }}
        }};
        
        // Use D3Histogram factory method with proper parameters
        const histogram = D3Histogram.create({{
            data: histData,
            chartContainerId: '{container_id}',
            chartWidth: {self.histogram_width},
            chartHeight: {self.histogram_height},
            title: {json.dumps(self.histogram_title)},
            binCount: {self.histogram_bin_count},
{bin_colors}            logScale: {str(self.histogram_log_scale).lower()},
            enableClickPersistence: {str(self.histogram_enable_click_persistence).lower()},
            chartSelectionCallback: chartSelectionCallback,
        }});
        
        if (histogram) {{
            window.datamap.connectHistogram(histogram);
            
            // Store reference
            window.datamap.widgets = window.datamap.widgets || {{}};
            window.datamap.widgets['{widget_id}'] = histogram;
        }}
    }}
        
    if (window.datamap) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class ColormapSelectorWidget(WidgetBase):
    """Widget for colormap selection and legend display.

    Parameters
    ----------
    colormap_metadata : list of dict, optional
        Metadata for available colormaps. Default is None.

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
            {json.dumps(self.instance_suffix)}
        );
        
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

    Parameters
    ----------
    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:colormap_selector"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(self, **kwargs):
        kwargs.setdefault("widget_id", "legend")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box stack-box" style="display:none;"></div>'

    @property
    def javascript(self):
        """Register legend container with DataMap."""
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

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = []  # Pure HTML widget

    @cfg.complete(unconfigurable={"self"})
    def __init__(self, logo, logo_width=256, **kwargs):
        kwargs.setdefault("widget_id", "logo")
        kwargs.setdefault("location", "bottom-right")
        kwargs.setdefault("order", 0)
        super().__init__(**kwargs)

        self.logo = logo
        self.logo_width = logo_width

    @property
    def html(self):
        return f"""
<div id="{self.get_container_id()}" class="container-box stack-box">
  <img src="{self.logo}" style="width:{self.logo_width}px" />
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

    @property
    def html(self):
        return f'<div id="{self.get_container_id()}" class="container-box"></div>'

    @property
    def javascript(self):
        """Generate JS to instantiate SelectionControl."""
        container_id = self.get_container_id()
        widget_id = self.widget_id

        return f"""
(function() {{
    const container = document.querySelector('#{container_id}');
    if (!container) return;
    
    function setup() {{
        if (!window.datamap) {{
            console.warn('DataMap not available for selection control');
            return;
        }}
        
        const selectionControl = new SelectionControl(
            container,
            window.datamap,
            {{
                showModes: {str(self.show_modes).lower()},
                showGroups: {str(self.show_groups).lower()},
                showClear: {str(self.show_clear).lower()},
                maxGroups: {self.max_groups},
                idSuffix: {json.dumps(self.instance_suffix)}
            }}
        );
        
        // Store reference
        window.datamap.widgets = window.datamap.widgets || {{}};
        window.datamap.widgets['{widget_id}'] = selectionControl;
    }}
    
    if (window.datamap) {{
        setup();
    }} else {{
        document.addEventListener('datamapDataLoaded', setup);
    }}
}})();
"""


class LayerToggleWidget(WidgetBase):
    """Widget for controlling visibility and opacity of map layers.

    Provides checkboxes to show/hide layers and sliders to adjust opacity.
    Can control points, labels, cluster boundaries, and other visualization layers.

    Parameters
    ----------
    layers : list of dict, optional
        List of layer configurations. Each dict should have:
        - 'id': str - Layer identifier: 'imageLayer', 'densityOverviewLayer',
          'edgeLayer', 'dataPointLayer', 'hexagonLayer', 'labelLayer' or
          'boundaryLayer'
        - 'label': str - Display name for the layer
        - 'visible': bool, optional - Initial visibility
        - 'opacity': float, optional - Initial opacity (0.0-1.0)
        Visibility and opacity stay as they are in the plot if not given.
        Default: all layers that the plot has.

    show_opacity : bool, optional
        Whether to show opacity sliders. Default is True.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    dependencies = ["js:layer_toggle", "css:layer_toggle"]

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        layers=None,
        show_opacity=True,
        **kwargs,
    ):
        kwargs.setdefault("widget_id", "layer-toggle")
        kwargs.setdefault("location", "top-right")
        kwargs.setdefault("order", 1)
        super().__init__(**kwargs)

        # The default list names every layer a plot may have; only layers the
        # user asked for are worth a warning when missing.
        self.warn_missing_layers = layers is not None
        self.layers = layers or [
            {"id": layer_id, "label": label}
            for layer_id, label in [
                ("imageLayer", "Background"),
                ("densityOverviewLayer", "Density Overview"),
                ("edgeLayer", "Edges"),
                ("dataPointLayer", "Points"),
                ("hexagonLayer", "Density Heatmap"),
                ("labelLayer", "Labels"),
                ("boundaryLayer", "Cluster Boundaries"),
            ]
        ]
        self.show_opacity = show_opacity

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
                layers: {json.dumps(self.layers)},
                showOpacity: {str(self.show_opacity).lower()},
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
                mirrorY: {str("bottom" in self.location and "drawer" not in self.location).lower()},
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
    const config = {json.dumps(config)};
    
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
