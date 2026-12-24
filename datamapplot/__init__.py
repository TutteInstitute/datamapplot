from datamapplot.create_plots import create_plot, create_interactive_plot
from datamapplot.plot_rendering import render_plot
from datamapplot.interactive_rendering import render_html
from datamapplot.fields import Field
from datamapplot.annotations import Arrow, Circle, Rectangle, TextNote
from datamapplot.story import StoryView
from datamapplot.widgets import (
    WidgetBase,
    WidgetContext,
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
)
from datamapplot.widget_helpers import (
    WidgetConfig,
    VALID_LOCATIONS,
    load_widget_config_from_json,
    validate_widget_layout,
    merge_widget_configs,
    create_widget_from_config,
)
from datamapplot.offline_mode_caching import OfflineCacheError
from datamapplot.selection_handlers import (
    SelectionHandlerBase,
    DisplaySample,
    WordCloud,
    CohereSummary,
    LLMSummary,
    TagSelection,
    DataTable,
    ExportSelection,
    Statistics,
    CompareSelection,
    Histogram,
)
from importlib.metadata import version, PackageNotFoundError

try:
    __version__ = version("datamapplot")
except PackageNotFoundError:
    __version__ = "0.3-dev"

__all__ = [
    "create_plot",
    "create_interactive_plot",
    "render_plot",
    "render_html",
    # Widget classes
    "Field",
    "WidgetBase",
    "WidgetContext",
    "TitleWidget",
    "SearchWidget",
    "TopicTreeWidget",
    "HistogramWidget",
    "ColormapSelectorWidget",
    "LegendWidget",
    "LogoWidget",
    "SelectionControlWidget",
    "LayerToggleWidget",
    "MiniMapWidget",
    "RESTSearchWidget",
    "AnnotationWidget",
    "FilterWidget",
    "PointDetailWidget",
    "StoryWidget",
    "StoryView",
    # Annotations
    "TextNote",
    "Arrow",
    "Circle",
    "Rectangle",
    # Widget helpers
    "WidgetConfig",
    "VALID_LOCATIONS",
    "load_widget_config_from_json",
    "validate_widget_layout",
    "merge_widget_configs",
    "create_widget_from_config",
    # Selection handlers
    "SelectionHandlerBase",
    "DisplaySample",
    "WordCloud",
    "CohereSummary",
    "LLMSummary",
    "TagSelection",
    "DataTable",
    "ExportSelection",
    "Statistics",
    "CompareSelection",
    "Histogram",
    # Offline mode
    "OfflineCacheError",
]
