"""
Helper functions for interactive data map rendering.

This module contains utilities for:
- Font embedding (Google Fonts)
- JavaScript/CSS dependency management
- Colormap processing and data conversion
- Label and polygon data preparation
- Data encoding for HTML templates
"""

import base64
import gzip
import io
import json
import re
import warnings
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import urlopen

import numpy as np
import pandas as pd
import requests
from colorspacious import cspace_convert
from matplotlib.colors import rgb2hex, to_rgba
from pandas.api.types import (
    is_bool_dtype,
    is_datetime64_any_dtype,
    is_string_dtype,
)
from rcssmin import cssmin
from rjsmin import jsmin
from scipy.spatial import Delaunay
from scipy.spatial import QhullError
from sklearn.cluster import KMeans, MiniBatchKMeans
from scipy.spatial import KDTree
import datetime as dt
from warnings import warn

from datamapplot.alpha_shapes import create_boundary_polygons, smooth_polygon
from datamapplot.fields import metadata_to_json
from datamapplot.fonts import can_reach_google_fonts, query_google_fonts
from datamapplot.medoids import medoid
from datamapplot.selection_handlers import SelectionHandlerBase
from datamapplot import offline_mode_caching

try:
    import matplotlib

    get_cmap = matplotlib.colormaps.get_cmap
except ImportError:
    from matplotlib.cm import get_cmap

# Default colormaps for different data types
DEFAULT_DISCRETE_COLORMAPS = [
    "tab10",
    "Dark2",
    "Accent",
    "Set3",
    "Paired",
    "tab20",
    "tab20b",
    "tab20c",
    "Set1",
    "Set2",
    "Pastel1",
    "Pastel2",
]

DEFAULT_CONTINUOUS_COLORMAPS = [
    "viridis",
    "plasma",
    "cividis",
    "YlGnBu",
    "cet_fire",
    "PuRd",
    "BuPu",
    "cet_bgy",
    "cet_CET_L7",
    "cet_CET_L17",
    "cet_gouldian",
]

CLUSTER_LAYER_DESCRIPTORS = {
    9: [
        "Top",
        "Upper",
        "Upper-mid",
        "Upper-central",
        "Mid",
        "Lower-central",
        "Lower-mid",
        "Lower",
        "Bottom",
    ],
    8: [
        "Top",
        "Upper",
        "Upper-mid",
        "Upper-central",
        "Lower-central",
        "Lower-mid",
        "Lower",
        "Bottom",
    ],
    7: ["Top", "Upper", "Upper-mid", "Mid", "Lower-mid", "Lower", "Bottom"],
    6: ["Top", "Upper", "Upper-mid", "Lower-mid", "Lower", "Bottom"],
    5: ["Top", "Upper", "Mid", "Lower", "Bottom"],
    4: ["Top", "Upper-mid", "Lower-mid", "Bottom"],
    3: ["Upper", "Mid", "Lower"],
    2: ["Upper", "Lower"],
    1: ["Primary"],
}


# =============================================================================
# Font Embedding Functions
# =============================================================================


def get_google_font_for_embedding(fontname, offline_mode=False, offline_font_file=None):
    """
    Get Google Font CSS for embedding in HTML.

    Parameters
    ----------
    fontname : str
        Name of the Google Font to embed.
    offline_mode : bool, optional
        Whether to use offline cached fonts. Default is False.
    offline_font_file : str or Path, optional
        Path to the offline font cache file.

    Returns
    -------
    str
        HTML/CSS string for embedding the font.
    """
    if offline_mode:
        all_encoded_fonts = offline_mode_caching.load_fonts(file_path=offline_font_file)
        encoded_fonts = all_encoded_fonts.get(fontname, None)
        if encoded_fonts is not None:
            font_descriptions = [
                _build_font_face_css(fontname, font_data) for font_data in encoded_fonts
            ]
            return "<style>\n" + "\n".join(font_descriptions) + "\n    </style>\n"
        warn(
            f"Offline mode is enabled but the font {fontname!r} is not in the "
            f"DataMapPlot font cache, so the plot will fall back to a default "
            f"font. Include it when building the cache:\n\n"
            f'    dmp_offline_cache --refresh --font_names "{fontname}" ...\n\n'
            f"--font_names replaces the cached font set rather than adding to "
            f"it, so name every font you need in the one command."
        )
        return ""

    with requests.Session() as session:
        if not can_reach_google_fonts(timeout=10.0, session=session):
            return ""
        collection = query_google_fonts(fontname, session)
    font_links = []
    for font in collection:
        if font.url.endswith(".ttf"):
            font_links.append(
                f'<link rel="preload" href="{font.url}" as="font" '
                f'crossorigin="anonymous" type="font/ttf" />'
            )
        elif font.url.endswith(".woff2"):
            font_links.append(
                f'<link rel="preload" href="{font.url}" as="font" '
                f'crossorigin="anonymous" type="font/woff2" />'
            )
    return (
        "\n".join(font_links)
        + "\n<style>\n"
        + str(collection.content)
        + "\n</style>\n"
    )


def _build_font_face_css(fontname, font_data):
    """Build a @font-face CSS declaration from font data."""
    base_css = f"""
    @font-face {{ 
        font-family: '{fontname}'; 
        font-style: {font_data["style"]};
        font-weight: {font_data["weight"]};
        src: url(data:font/{font_data["type"]};base64,{font_data["content"]}) format('{font_data["type"]}');"""

    if len(font_data["unicode_range"]) > 0:
        return (
            base_css
            + f"""
        unicode-range: {font_data["unicode_range"]};
    }}"""
        )
    return base_css + "\n    }"


# =============================================================================
# JavaScript/CSS Dependency Management
# =============================================================================


# Mapping of widget dependency names to actual file names
WIDGET_JS_FILES = {
    "selection_control": "selection_control.js",
    "layer_toggle": "layer_toggle.js",
    "minimap": "minimap.js",
    "rest_search": "rest_search.js",
    "annotation": "annotation.js",
    "filter": "filter.js",
    "point_detail": "point_detail.js",
    "story": "story.js",
    "compare_selection": "compare_selection.js",
    "histogram": "d3_histogram.js",
    "lasso_selection": "lasso_selection.js",
    "quad_tree": "quad_tree.js",
    "colormap_selector": "colormap_selector.js",
    "topic_tree": "topic_tree.js",
    "dynamic_tooltip": "dynamic_tooltip.js",
    "drawer": "drawer.js",
    "collapsible": "collapsible.js",
    "resizable": "resizable.js",
}


def get_js_dependency_sources(
    minify,
    enable_search,
    enable_histogram,
    enable_lasso_selection,
    colormap_selector,
    enable_topic_tree,
    enable_dynamic_tooltip,
    enable_tap_to_inspect=False,
    enable_drawers=False,
    widget_js_dependencies=None,
    multi_weight_labels=False,
):
    """
    Gather the necessary JavaScript dependency files for embedding in the HTML template.

    Parameters
    ----------
    minify : bool
        Whether to minify the JS files.
    enable_search : bool
        Whether to include JS dependencies for the search functionality.
    enable_histogram : bool
        Whether to include JS dependencies for the histogram functionality.
    enable_lasso_selection : bool
        Whether to include JS dependencies for the lasso selection functionality.
    colormap_selector : bool
        Whether to include JS dependencies for the colormap selector functionality.
    enable_topic_tree : bool
        Whether to include JS dependencies for the topic tree functionality.
    enable_dynamic_tooltip : bool
        Whether to include JS dependencies for the API tooltip functionality.
    enable_tap_to_inspect : bool, optional
        Whether to include JS dependencies for the touch tap-to-inspect card.
    enable_drawers : bool, optional
        Whether to include JS dependencies for drawer panels.
    widget_js_dependencies : set, optional
        Set of widget dependency names to include (e.g., {"selection_control", "minimap"}).
    multi_weight_labels : bool, optional
        Include the shared font atlas for labels with different weights.

    Returns
    -------
    dict
        A dictionary where keys are the names of JS files and values are their
        source content.
    """
    static_dir = Path(__file__).resolve().parent / "static" / "js"
    js_dependencies = ["datamap.js", "data_selection_manager.js", "handler_tools.js", "widget_icons.js"]
    js_dependencies_src = {}

    if multi_weight_labels:
        js_dependencies.append("multi_weight_text_layer.js")

    if enable_histogram:
        js_dependencies.append("d3_histogram.js")

    if enable_lasso_selection:
        js_dependencies.append("lasso_selection.js")
        js_dependencies.append("quad_tree.js")

    if colormap_selector:
        js_dependencies.append("colormap_selector.js")

    if enable_topic_tree:
        js_dependencies.append("resizable.js")
        js_dependencies.append("topic_tree.js")

    if enable_dynamic_tooltip:
        js_dependencies.append("dynamic_tooltip.js")

    if enable_tap_to_inspect:
        js_dependencies.append("tap_inspect.js")

    if enable_drawers:
        js_dependencies.append("drawer.js")

    # Add widget-specific dependencies
    if widget_js_dependencies:
        for dep_name in widget_js_dependencies:
            if dep_name in WIDGET_JS_FILES:
                js_file = WIDGET_JS_FILES[dep_name]
                if js_file not in js_dependencies:
                    js_dependencies.append(js_file)

    for js_file in js_dependencies:
        with open(static_dir / js_file, "r", encoding="utf-8") as file:
            js_src = file.read()
            js_dependencies_src[js_file] = jsmin(js_src) if minify else js_src

    return js_dependencies_src


# Mapping of widget dependency names to actual CSS file names
WIDGET_CSS_FILES = {
    "selection_control": "selection_control.css",
    "layer_toggle": "layer_toggle.css",
    "minimap": "minimap.css",
    "rest_search": "rest_search.css",
    "annotation": "annotation.css",
    "filter": "filter.css",
    "point_detail": "point_detail.css",
    "story": "story.css",
    "compare_selection": "compare_selection.css",
    "histogram": "d3_histogram_style.css",
    "colormap_selector": "colormap_selector_style.css",
    "topic_tree": "topic_tree_style.css",
    "drawer": "drawer_style.css",
    "collapsible": "collapsible.css",
    "resizable": "resizable.css",
}


def get_css_dependency_sources(
    minify,
    enable_histogram,
    show_loading_progress,
    enable_colormap_selector,
    enable_topic_tree,
    enable_drawers=False,
    widget_css_dependencies=None,
):
    """
    Gather the necessary CSS dependency files for embedding in the HTML template.

    Parameters
    ----------
    minify : bool
        Whether to minify the CSS files.
    enable_histogram : bool
        Whether to include CSS dependencies for the histogram functionality.
    show_loading_progress : bool
        Whether to have progress bars for data loading.
    enable_colormap_selector : bool
        Whether to include CSS dependencies for the colormap selector.
    enable_topic_tree : bool
        Whether to include CSS dependencies for the table of contents functionality.
    enable_drawers : bool, optional
        Whether to include CSS dependencies for drawer panels.
    widget_css_dependencies : set, optional
        Set of widget dependency names to include (e.g., {"selection_control", "minimap"}).

    Returns
    -------
    dict
        A dictionary where keys are the names of CSS files and values are their
        source content.
    """
    static_dir = Path(__file__).resolve().parent / "static" / "css"
    css_dependencies = ["containers_and_stacks.css", "widget_parts.css"]
    css_dependencies_src = {}

    if enable_histogram:
        css_dependencies.append("d3_histogram_style.css")

    if show_loading_progress:
        css_dependencies.append("progress_bar_style.css")

    if enable_colormap_selector:
        css_dependencies.append("colormap_selector_style.css")

    if enable_topic_tree:
        css_dependencies.append("resizable.css")
        css_dependencies.append("topic_tree_style.css")

    if enable_drawers:
        css_dependencies.append("drawer_style.css")

    # Add widget-specific dependencies
    if widget_css_dependencies:
        for dep_name in widget_css_dependencies:
            if dep_name in WIDGET_CSS_FILES:
                css_file = WIDGET_CSS_FILES[dep_name]
                if css_file not in css_dependencies:
                    css_dependencies.append(css_file)

    for css_file in css_dependencies:
        with open(static_dir / css_file, "r", encoding="utf-8") as file:
            css_src = file.read()
            css_dependencies_src[css_file] = cssmin(css_src) if minify else css_src

    return css_dependencies_src


def get_js_dependency_urls(
    enable_histogram,
    enable_topic_tree,
    enable_colormaps,
    selection_handler=None,
    cdn_url="unpkg.com",
    extra_js_dependencies=None,
):
    """
    Gather the necessary JavaScript dependency URLs for embedding in the HTML template.

    Parameters
    ----------
    enable_histogram : bool
        Whether to include JS URLs for the histogram functionality.
    enable_topic_tree : bool
        Whether to include JS URLs for the topic tree functionality.
    enable_colormaps : bool
        Whether to include JS URLs for the colormap functionality.
    selection_handler : SelectionHandlerBase or Iterable[SelectionHandlerBase], optional
        The selection handler(s) to use for managing data selection.
    cdn_url : str, optional
        The CDN URL to use for loading external JavaScript libraries.
    extra_js_dependencies : iterable of str or None, optional
        Additional JavaScript URLs, in dependency order, for custom plot content.

    Returns
    -------
    list
        A list of URLs that point to the required JavaScript dependencies.
    """
    js_dependency_urls = [
        # deck.gl is pinned to 9.1: 9.2 regressed CollisionFilterExtension so
        # that region labels are culled on the first render and only appear
        # after a viewport change. Bisected 9.1 (good) -> 9.2 (bad); 9.3.x is
        # still affected. Unpin once the upstream regression is fixed.
        f"https://{cdn_url}/deck.gl@9.1/dist.min.js",
        f"https://{cdn_url}/apache-arrow@latest/Arrow.es2015.min.js",
    ]

    if enable_histogram or enable_colormaps:
        js_dependency_urls.append(f"https://{cdn_url}/d3@latest/dist/d3.min.js")

    if enable_topic_tree:
        js_dependency_urls.append(f"https://{cdn_url}/jquery@3.7.1/dist/jquery.min.js")

    if selection_handler is not None:
        if isinstance(selection_handler, Iterable):
            for handler in selection_handler:
                # Only include JS files, filter out CSS
                for dep in handler.dependencies:
                    if not dep.endswith(".css"):
                        js_dependency_urls.append(dep)
        elif isinstance(selection_handler, SelectionHandlerBase):
            # Only include JS files, filter out CSS
            for dep in selection_handler.dependencies:
                if not dep.endswith(".css"):
                    js_dependency_urls.append(dep)
        else:
            raise ValueError(
                "The selection_handler must be an instance of SelectionHandlerBase "
                "or an iterable of SelectionHandlerBase instances."
            )

    if extra_js_dependencies is not None:
        if isinstance(extra_js_dependencies, str):
            extra_js_dependencies = [extra_js_dependencies]
        js_dependency_urls.extend(extra_js_dependencies)

    # Without duplicates, and in order: some depend on earlier ones
    return list(dict.fromkeys(js_dependency_urls))


def get_css_dependency_urls(selection_handler=None):
    """
    Gather the necessary CSS dependency URLs from selection handlers.

    Parameters
    ----------
    selection_handler : SelectionHandlerBase or Iterable[SelectionHandlerBase], optional
        The selection handler(s) to use for managing data selection.

    Returns
    -------
    list
        A list of URLs that point to the required CSS dependencies.
    """
    from datamapplot.selection_handlers import SelectionHandlerBase

    css_dependency_urls = []

    if selection_handler is not None:
        if isinstance(selection_handler, Iterable):
            for handler in selection_handler:
                # Only include CSS files
                for dep in handler.dependencies:
                    if dep.endswith(".css"):
                        css_dependency_urls.append(dep)
        elif isinstance(selection_handler, SelectionHandlerBase):
            # Only include CSS files
            for dep in selection_handler.dependencies:
                if dep.endswith(".css"):
                    css_dependency_urls.append(dep)
        else:
            raise ValueError(
                "The selection_handler must be an instance of SelectionHandlerBase "
                "or an iterable of SelectionHandlerBase instances."
            )

    return list(set(css_dependency_urls))


# =============================================================================
# Colormap Processing Functions
# =============================================================================


def default_colormap_options(values_dict):
    """
    Generate default colormap metadata for a dictionary of value arrays.

    Parameters
    ----------
    values_dict : dict
        Dictionary mapping names to numpy arrays of values.

    Returns
    -------
    list
        List of colormap metadata dictionaries.
    """
    colormap_metadata_list = []
    continuous_cmap_counter = 0
    existing_fields = set()
    used_colormaps = set()

    for name, values in values_dict.items():
        colormap_metadata = {}
        candidate_field = name.split()[0]
        n = 0
        while candidate_field in existing_fields:
            n += 1
            candidate_field = f"{name.split()[0]}_{n}"
        colormap_metadata["field"] = candidate_field
        existing_fields.add(candidate_field)
        colormap_metadata["description"] = name

        if values.dtype.kind in ["U", "S", "O", "b"]:
            colormap_metadata["kind"] = "categorical"
            n_categories = len(np.unique(values))
            n = 0
            cmap = DEFAULT_DISCRETE_COLORMAPS[n]
            while cmap in used_colormaps or n_categories > len(get_cmap(cmap).colors):
                n += 1
                if n >= len(DEFAULT_DISCRETE_COLORMAPS):
                    n = 0
                    cmap = DEFAULT_DISCRETE_COLORMAPS[n]
                    while cmap in used_colormaps:
                        n += 1
                        cmap = DEFAULT_DISCRETE_COLORMAPS[n]
                    break
                else:
                    cmap = DEFAULT_DISCRETE_COLORMAPS[n]
            colormap_metadata["cmap"] = cmap
            used_colormaps.add(cmap)
        elif is_datetime64_any_dtype(values):
            colormap_metadata["kind"] = "datetime"
            colormap_metadata["cmap"] = DEFAULT_CONTINUOUS_COLORMAPS[
                continuous_cmap_counter % len(DEFAULT_CONTINUOUS_COLORMAPS)
            ]
            continuous_cmap_counter += 1
        else:
            colormap_metadata["kind"] = "continuous"
            colormap_metadata["cmap"] = DEFAULT_CONTINUOUS_COLORMAPS[
                continuous_cmap_counter % len(DEFAULT_CONTINUOUS_COLORMAPS)
            ]
            continuous_cmap_counter += 1

        colormap_metadata_list.append(colormap_metadata)

    return colormap_metadata_list


def cmap_name_to_color_list(cmap_name):
    """Convert a matplotlib or colorcet colormap name to a list of hex colors."""
    try:
        cmap = get_cmap(cmap_name)
    except (ValueError, KeyError):
        # Fall back to colorcet for names like "cet_fire" that may not be
        # registered with matplotlib (e.g. colorcet wasn't imported).
        import colorcet

        key = cmap_name[4:] if cmap_name.startswith("cet_") else cmap_name
        palette = getattr(colorcet, "palette", {})
        if key in palette:
            return list(palette[key])
        if cmap_name in palette:
            return list(palette[cmap_name])
        raise
    if hasattr(cmap, "colors"):
        return [rgb2hex(c) for c in cmap.colors]
    return [rgb2hex(cmap(i)) for i in np.linspace(0, 1, 128)]


def prepare_hex_density_color_range(cmap, n_colors=12):
    """Convert a colormap specification to a list of [R, G, B] arrays for deck.gl.

    Parameters
    ----------
    cmap : str or list
        Either a matplotlib colormap name (e.g. ``"viridis"``) or a list of
        ``[R, G, B]`` or ``[R, G, B, A]`` color arrays with values 0-255.

    n_colors : int, optional
        Number of color stops to sample when ``cmap`` is a string name.
        Default is 12.

    Returns
    -------
    list of list
        A list of ``[R, G, B]`` arrays (values 0-255) suitable for the
        deck.gl ``colorRange`` property.
    """
    if isinstance(cmap, str):
        mpl_cmap = get_cmap(cmap)
        colors = []
        for t in np.linspace(0, 1, n_colors):
            r, g, b, _a = mpl_cmap(t)
            colors.append([int(r * 255), int(g * 255), int(b * 255)])
        return colors
    elif isinstance(cmap, (list, np.ndarray)):
        # Validate and normalise user-provided RGBA/RGB arrays
        result = []
        for c in cmap:
            c = list(c)
            if len(c) < 3:
                raise ValueError(
                    f"Each color must have at least 3 components (R, G, B), got {c}"
                )
            result.append([int(c[0]), int(c[1]), int(c[2])])
        return result
    else:
        raise TypeError(
            f"hex_density_cmap must be a colormap name string or list of RGB(A) "
            f"arrays, got {type(cmap)}"
        )


def _quantize_palette(colors_rgba, max_colors=256, pinned_colors=None):
    """Quantize an RGBA color array to at most *max_colors* unique RGB values.

    Uses MiniBatchKMeans on the unique RGB triples to find cluster centroids,
    then remaps every point to its nearest centroid.  Alpha values are
    preserved unchanged.

    Parameters
    ----------
    colors_rgba : ndarray of shape (N, 4), dtype uint8
    max_colors : int
    pinned_colors : ndarray of shape (K, 3), dtype uint8, or None
        RGB colours that must appear verbatim in the quantised palette
        (e.g. the noise colour).  These are reserved before clustering;
        KMeans only assigns ``max_colors - K`` additional centroids.

    Returns
    -------
    ndarray of shape (N, 4), dtype uint8
        Quantized colours (fewer unique RGB triples).
    """
    unique_rgb, inverse = np.unique(colors_rgba[:, :3], axis=0, return_inverse=True)
    if len(unique_rgb) <= max_colors:
        return colors_rgba

    # Identify which unique colours are pinned (must be preserved exactly)
    if pinned_colors is not None and len(pinned_colors) > 0:
        pinned_colors = np.asarray(pinned_colors, dtype=np.uint8).reshape(-1, 3)
        # Build a set of pinned tuples for fast lookup
        pinned_set = set(map(tuple, pinned_colors))
        is_pinned = np.array([tuple(c) in pinned_set for c in unique_rgb])
        unpinned_rgb = unique_rgb[~is_pinned]
        n_pinned = int(is_pinned.sum())  # actual number of pinned found
    else:
        unpinned_rgb = unique_rgb
        is_pinned = np.zeros(len(unique_rgb), dtype=bool)
        n_pinned = 0

    n_clusters = max(1, max_colors - n_pinned)

    if len(unpinned_rgb) <= n_clusters:
        # Already within budget after accounting for pinned colours
        return colors_rgba

    kmeans = MiniBatchKMeans(
        n_clusters=n_clusters,
        random_state=0,
        n_init=1,
        batch_size=min(1024, len(unpinned_rgb)),
    )
    kmeans.fit(unpinned_rgb.astype(np.float64))
    kmeans_centroids = np.clip(kmeans.cluster_centers_, 0, 255).astype(np.uint8)

    # Build combined palette: pinned colours first, then KMeans centroids
    pinned_found = (
        unique_rgb[is_pinned] if n_pinned > 0 else np.empty((0, 3), dtype=np.uint8)
    )
    all_centroids = np.concatenate([pinned_found, kmeans_centroids], axis=0)

    tree = KDTree(all_centroids.astype(np.float64))
    _, nearest_idx = tree.query(unique_rgb.astype(np.float64))

    result = np.empty_like(colors_rgba)
    result[:, :3] = all_centroids[nearest_idx[inverse]]
    result[:, 3] = colors_rgba[:, 3]
    return result


def _density_canvas(bounds, resolution):
    """Create a datashader canvas covering *bounds* at *resolution* pixels on
    the longer axis."""
    import datashader as ds

    xmin, xmax, ymin, ymax = bounds
    x_extent = xmax - xmin
    y_extent = ymax - ymin

    if x_extent >= y_extent:
        plot_width = resolution
        plot_height = max(1, int(resolution * y_extent / x_extent))
    else:
        plot_height = resolution
        plot_width = max(1, int(resolution * x_extent / y_extent))

    return ds.Canvas(
        plot_width=plot_width,
        plot_height=plot_height,
        x_range=(xmin, xmax),
        y_range=(ymin, ymax),
    )


def _density_tile_bounds(full_bounds, level, row, col):
    """Bounds ``[xmin, xmax, ymin, ymax]`` of tile (*row*, *col*) at quadtree
    *level* of *full_bounds*."""
    xmin, xmax, ymin, ymax = full_bounds
    n_grid = 2**level
    x_step = (xmax - xmin) / n_grid
    y_step = (ymax - ymin) / n_grid
    return [
        xmin + col * x_step,
        xmin + (col + 1) * x_step,
        ymin + row * y_step,
        ymin + (row + 1) * y_step,
    ]


def _points_in_bounds(coords, bounds):
    xmin, xmax, ymin, ymax = bounds
    return (
        (coords[:, 0] >= xmin)
        & (coords[:, 0] <= xmax)
        & (coords[:, 1] >= ymin)
        & (coords[:, 1] <= ymax)
    )


def _rescaled_lower_span(discrete_levels, lower):
    """Datashader's ``rescale_discrete_levels`` adjustment of the lower end of
    an equalised span ``(lower, 1)`` when there are few distinct levels."""
    m = -0.5 / 98.0
    c = 1.5 - 2 * m
    multiple = m * discrete_levels + c
    if multiple > 1:
        lower = max(1.0 - multiple * (1.0 - lower), 0.0)
    return lower


class _DensityCountNormalizer:
    """Histogram-equalised alpha for per-pixel point counts, shared by every
    tile of a quadtree level.

    Shading each tile with ``how="eq_hist"`` equalises it against its own
    histogram of pixel counts, so the same density gets a different alpha in
    a sparse tile than in a dense neighbour, which shows as seams between
    tiles. This builds the equalisation from the combined histogram of all
    tiles in a level instead: the result is what datashader would produce for
    a single canvas covering the whole level, cut into tiles.

    Parameters
    ----------
    count_histogram : ndarray of int
        ``count_histogram[c]`` is the number of pixels holding exactly ``c``
        points; entry 0 is ignored.
    min_alpha, alpha : int
        Alpha range, as in :func:`datashader.transfer_functions.shade`.
    rescale_discrete_levels : bool
        Apply datashader's adjustment for a small number of distinct counts.
    """

    def __init__(
        self, count_histogram, min_alpha=40, alpha=255, rescale_discrete_levels=True
    ):
        hist = np.asarray(count_histogram, dtype=np.float64).copy()
        if hist.size == 0:
            hist = np.zeros(1)
        hist[0] = 0.0
        lut = np.zeros(hist.size, dtype=np.uint8)
        occupied = np.flatnonzero(hist)
        if occupied.size > 0:
            cdf = np.cumsum(hist) / hist.sum()
            lower = cdf[occupied[0]]
            if rescale_discrete_levels:
                lower = _rescaled_lower_span(occupied.size, lower)
            if lower < 1.0:
                scaled = np.interp(cdf[occupied], [lower, 1.0], [min_alpha, alpha])
            else:
                # Only one distinct count: datashader maps it to full alpha.
                scaled = np.full(occupied.size, alpha, dtype=np.float64)
            lut[occupied] = scaled.astype(np.uint8)
        self.lut = lut

    def __call__(self, counts):
        """Alpha (uint8) for an array of per-pixel point counts."""
        counts = np.asarray(counts)
        return self.lut[np.clip(counts, 0, self.lut.size - 1).astype(np.intp)]


class _DensityValueNormalizer:
    """Histogram equalisation of per-pixel mean values, shared by every tile
    of a quadtree level (see :class:`_DensityCountNormalizer`).

    An instance is passed to ``tf.shade`` as ``how`` together with
    :attr:`span`; datashader subtracts ``span[0]`` before calling it.
    """

    def __init__(self, histogram, value_range):
        lo, hi = value_range
        n_bins = len(histogram)
        edges = np.linspace(lo, hi, n_bins + 1)
        centers = (edges[:-1] + edges[1:]) / 2 - lo
        hist = np.asarray(histogram, dtype=np.float64)
        keep = hist > 0
        if not keep.any():
            keep[:] = True
            hist = np.ones(n_bins)
        self.centers = centers[keep]
        self.cdf = np.cumsum(hist[keep]) / hist[keep].sum()
        self.span = (float(lo), float(hi))

    def __call__(self, data, mask):
        out = np.interp(data, self.centers, self.cdf)
        return np.where(mask, np.nan, out)


def _density_value_range(values):
    """Finite (min, max) of *values*, widened if degenerate."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return (0.0, 1.0)
    lo, hi = float(finite.min()), float(finite.max())
    if hi <= lo:
        hi = lo + 1.0
    return (lo, hi)


def _density_tile_statistics(
    coords, bounds, resolution, values=None, value_range=None, n_bins=256 * 256
):
    """Per-pixel statistics of one tile, used to build a normaliser shared by
    all the tiles of a level.

    Without *values*, returns the histogram of non-zero per-pixel point
    counts (``np.bincount``). With *values*, returns the histogram of the
    per-pixel mean of *values* over *value_range* in *n_bins* bins.
    """
    import datashader as ds

    canvas = _density_canvas(bounds, resolution)
    if values is None:
        df = pd.DataFrame({"x": coords[:, 0], "y": coords[:, 1]})
        counts = canvas.points(df, "x", "y", agg=ds.count()).data.ravel()
        return np.bincount(counts[counts > 0])

    df = pd.DataFrame({"x": coords[:, 0], "y": coords[:, 1], "value": values})
    means = canvas.points(df, "x", "y", agg=ds.mean("value")).data.ravel()
    means = means[np.isfinite(means)]
    hist, _ = np.histogram(means, bins=n_bins, range=value_range)
    return hist


def _add_histograms(a, b):
    """Elementwise sum of two 1-D histograms of possibly different length."""
    if a is None:
        return np.asarray(b).copy()
    if len(b) > len(a):
        a, b = b, a
    a = np.asarray(a).copy()
    a[: len(b)] += b
    return a


def _block_sums(values, block):
    """Sum an (H, W, ...) array over ``block`` x ``block`` cells, padding the
    bottom and right edges with zeros."""
    pad_h, pad_w = -values.shape[0] % block, -values.shape[1] % block
    if pad_h or pad_w:
        pad = ((0, pad_h), (0, pad_w)) + ((0, 0),) * (values.ndim - 2)
        values = np.pad(values, pad)
    shape = (values.shape[0] // block, block, values.shape[1] // block, block)
    return values.reshape(shape + values.shape[2:]).sum(axis=(1, 3), dtype=np.uint64)


def _fill_transparent_rgb(rgba, block=8):
    """Give fully transparent pixels the colour of nearby drawn pixels.

    Browsers filter textures (mipmaps, bilinear sampling) on unpremultiplied
    RGBA, so the RGB stored in transparent pixels bleeds into the drawn ones
    when a tile is shown smaller or larger than its native size.  A colour
    that is constant per tile (such as the tile's mean colour) then tints
    each tile differently and shows up as seams between tiles.

    Each *block* x *block* cell of transparent pixels instead takes the mean
    colour of the drawn pixels in the smallest enclosing cell (block, 2 *
    block, 4 * block, ...) that has any.  Constant cells keep the PNGs
    compressible.

    Parameters
    ----------
    rgba : ndarray of shape (H, W, 4), dtype uint8
        Modified in place.
    block : int
        Size of the smallest cell, in pixels.
    """
    drawn = rgba[..., 3] > 0
    if not drawn.any() or drawn.all():
        return rgba
    colour = np.where(drawn[..., None], rgba[..., :3], 0)
    weight = _block_sums(drawn, block)
    colour_sum = _block_sums(colour, block)
    levels = [(colour_sum, weight)]
    while max(weight.shape) > 1:
        colour_sum, weight = _block_sums(colour_sum, 2), _block_sums(weight, 2)
        levels.append((colour_sum, weight))
    # Coarse to fine: keep a cell's own mean wherever it has drawn pixels.
    fill = levels[-1][0] / np.maximum(levels[-1][1], 1)[..., None]
    for colour_sum, weight in levels[-2::-1]:
        fill = np.repeat(np.repeat(fill, 2, axis=0), 2, axis=1)
        fill = fill[: weight.shape[0], : weight.shape[1]]
        has = weight > 0
        fill[has] = colour_sum[has] / weight[has][:, None]
    fill = fill.astype(np.uint8)
    full = np.repeat(np.repeat(fill, block, axis=0), block, axis=1)
    full = full[: drawn.shape[0], : drawn.shape[1]]
    np.copyto(rgba[..., :3], full, where=~drawn[..., None])
    return rgba


def render_density_overview_image(
    coords,
    colors_rgba,
    bounds,
    resolution=2048,
    cmap_name=None,
    values=None,
    max_colors=None,
    pinned_colors=None,
    count_normalizer=None,
    value_normalizer=None,
):
    """Render a datashader overview image from point coordinates and RGBA colors.

    Parameters
    ----------
    coords : ndarray of shape (N, 2)
        The x, y coordinates for each point.

    colors_rgba : ndarray of shape (N, 4), dtype uint8
        RGBA color values (0-255) for each point.  Ignored when *cmap_name*
        and *values* are provided.

    bounds : list
        ``[xmin, xmax, ymin, ymax]`` defining the data extent.

    resolution : int, optional
        Pixel resolution for the longer axis of the output image. Default 2048.

    cmap_name : str or None, optional
        Matplotlib colormap name.  When given together with *values*, uses a
        ``ds.mean()`` aggregation of *values* instead of averaging point colours.

    values : ndarray of shape (N,) or None, optional
        Pre-normalised 0-1 float values for the continuous colormap path.

    max_colors : int or None, optional
        If given, quantise the point colours to at most this many distinct
        colours (MiniBatchKMeans) before rendering.  Default ``None``: the
        categorical path averages point colours per pixel and needs no
        quantisation.

    pinned_colors : ndarray of shape (K, 3), dtype uint8, or None
        RGB colours that must survive quantisation unchanged (e.g. noise
        colour).  Only used with *max_colors*.

    count_normalizer : callable or None, optional
        Maps per-pixel point counts to alpha (see ``_DensityCountNormalizer``)
        in the categorical path.  Use one shared by all tiles of a level so
        neighbouring tiles match.  ``None`` equalises this image on its own.

    value_normalizer : _DensityValueNormalizer or None, optional
        Shared equalisation for the continuous colormap path.  ``None``
        equalises this image on its own.

    Returns
    -------
    PIL.Image.Image
        An RGBA image of the rendered density overview.
    """
    try:
        import datashader as ds
        import datashader.transfer_functions as tf
    except ImportError:
        raise ImportError(
            "datashader is required for density overview rendering. "
            "Install it with: pip install datashader"
        )

    canvas = _density_canvas(bounds, resolution)

    # --- Strategy A: continuous cmap via ds.mean() --------------------------
    if cmap_name is not None and values is not None:
        df = pd.DataFrame({"x": coords[:, 0], "y": coords[:, 1], "value": values})
        agg = canvas.points(df, "x", "y", agg=ds.mean("value"))
        # datashader's ``cmap`` expects a list of colors or a matplotlib
        # Colormap object, not a colormap *name* string (a bare string is
        # interpreted as a single colour), so resolve the name to a colour list.
        cmap_colors = cmap_name_to_color_list(cmap_name)
        if value_normalizer is not None:
            img = tf.shade(
                agg,
                cmap=cmap_colors,
                how=value_normalizer,
                span=value_normalizer.span,
            )
        else:
            img = tf.shade(agg, cmap=cmap_colors, how="eq_hist")
        # img = tf.spread(img, px=1, how="over")
        from PIL import Image as _PILImage

        rgba = np.array(img.to_pil().convert("RGBA"))
        return _PILImage.fromarray(_fill_transparent_rgb(rgba), mode="RGBA")

    # --- Strategy B: per-point colours, averaged per pixel ------------------
    # Each pixel takes the mean colour of its points: the same result as
    # ``count_cat`` shaded with a colour key, but from four aggregates rather
    # than one per distinct colour, so palettes need no quantisation.
    if max_colors is not None:
        colors_rgba = _quantize_palette(
            colors_rgba, max_colors, pinned_colors=pinned_colors
        )

    rgb = colors_rgba[:, :3].astype(np.float32)
    df = pd.DataFrame(
        {
            "x": coords[:, 0],
            "y": coords[:, 1],
            "r": rgb[:, 0],
            "g": rgb[:, 1],
            "b": rgb[:, 2],
        }
    )
    agg = canvas.points(
        df,
        "x",
        "y",
        agg=ds.summary(n=ds.count(), r=ds.sum("r"), g=ds.sum("g"), b=ds.sum("b")),
    )
    counts = agg["n"].data
    drawn = counts > 0
    rgba = np.zeros(counts.shape + (4,), dtype=np.uint8)
    if drawn.any():
        sums = np.stack([agg[c].data for c in ("r", "g", "b")], axis=-1)
        mean_rgb = sums[drawn] / counts[drawn, None]
        rgba[drawn, :3] = mean_rgb.astype(np.uint8)
        if count_normalizer is None:
            count_normalizer = _DensityCountNormalizer(np.bincount(counts[drawn]))
        rgba[..., 3] = count_normalizer(counts)
        _fill_transparent_rgb(rgba)
    # img = tf.spread(img, px=1, how="over")

    from PIL import Image as _PILImage

    return _PILImage.fromarray(np.flipud(rgba), mode="RGBA")


def _density_tile_statistics_task(
    coords, full_bounds, level, row, col, resolution, values=None, value_range=None
):
    """Worker for :func:`_density_tile_statistics` on one quadtree tile.

    Returns ``None`` when the tile contains no data points.
    """
    tile_bounds = _density_tile_bounds(full_bounds, level, row, col)
    mask = _points_in_bounds(coords, tile_bounds)
    if not mask.any():
        return None
    return _density_tile_statistics(
        coords[mask],
        tile_bounds,
        resolution,
        values=values[mask] if values is not None else None,
        value_range=value_range,
    )


def _render_and_encode_tile(
    coords,
    colors_rgba,
    full_bounds,
    level,
    row,
    col,
    tile_resolution,
    inline_data,
    file_prefix=None,
    html_file_prefix=None,
    field="none",
    cmap_name=None,
    values=None,
    pinned_colors=None,
    count_normalizer=None,
    value_normalizer=None,
    max_colors=None,
):
    """Render and encode a single density tile.  Designed to run in a worker
    thread — all arguments are picklable and the return value is a plain dict
    (no PIL Image objects).

    Returns ``None`` when the tile contains no data points.
    """
    import io as _io
    import base64 as _b64

    tile_bounds = _density_tile_bounds(full_bounds, level, row, col)
    tile_xmin, tile_xmax, tile_ymin, tile_ymax = tile_bounds

    mask = _points_in_bounds(coords, tile_bounds)
    if mask.sum() == 0:
        return None

    tile_values = values[mask] if values is not None else None
    img = render_density_overview_image(
        coords[mask],
        colors_rgba[mask],
        tile_bounds,
        tile_resolution,
        cmap_name=cmap_name,
        values=tile_values,
        max_colors=max_colors,
        pinned_colors=pinned_colors,
        count_normalizer=count_normalizer,
        value_normalizer=value_normalizer,
    )

    # Encode immediately so we never need to pickle a PIL Image
    if inline_data:
        buf = _io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        b64 = _b64.b64encode(buf.getvalue()).decode("ascii")
        image_uri = f"data:image/png;base64,{b64}"
    else:
        safe_field = field.replace("/", "_").replace(" ", "_")
        fname = f"{file_prefix}_density_L{level}" f"_R{row}_C{col}_{safe_field}.png"
        img.save(fname, format="PNG", optimize=True)
        html_fname = (
            f"{html_file_prefix}_density_L{level}" f"_R{row}_C{col}_{safe_field}.png"
        )
        image_uri = html_fname

    return {
        "field": field,
        "level": level,
        "row": row,
        "col": col,
        "bounds": [tile_xmin, tile_ymin, tile_xmax, tile_ymax],
        "image": image_uri,
    }


def density_overview_fade_levels(
    coords, bounds, tile_resolution, start_share=0.9, end_share=0.25, max_levels=10
):
    """When the density overview should fade into the points, from how
    crowded the points are.

    At pyramid level ``L`` a pixel spans ``extent / (tile_resolution * 2**L)``
    data units.  The share of points that share their pixel with another
    point falls as ``L`` grows; once most points sit alone in their pixel the
    overview shows little that the points themselves do not.  The fade starts
    where that share falls to *start_share* and ends where it falls to
    *end_share*, interpolating linearly between levels.

    Parameters
    ----------
    coords : ndarray of shape (N, 2)
    bounds : sequence of float
        ``[xmin, xmax, ymin, ymax]`` of the pyramid.
    tile_resolution : int
        Pixels across the longer axis of each tile.
    start_share, end_share : float
        Shares of points in crowded pixels at which the fade starts and ends.
    max_levels : int
        Finest level examined.

    Returns
    -------
    (float, float, list of float)
        Fade start and end in (fractional) pyramid levels -- level ``L`` is
        shown at native resolution at ``L`` -- and the share per level
        examined.
    """
    xmin, xmax, ymin, ymax = bounds
    extent = max(xmax - xmin, ymax - ymin)
    inside = (
        (coords[:, 0] >= xmin)
        & (coords[:, 0] <= xmax)
        & (coords[:, 1] >= ymin)
        & (coords[:, 1] <= ymax)
    )
    points = coords[inside]
    if len(points) == 0:
        return 0.0, 1.0, []
    shares = []
    for level in range(max_levels):
        pixel = extent / (tile_resolution * 2**level)
        ix = ((points[:, 0] - xmin) / pixel).astype(np.int64)
        iy = ((points[:, 1] - ymin) / pixel).astype(np.int64)
        _, counts = np.unique((ix << 32) + iy, return_counts=True)
        shares.append(1.0 - np.count_nonzero(counts == 1) / len(points))
        if shares[-1] <= end_share:
            break

    def crossing(target):
        for level, share in enumerate(shares):
            if share <= target:
                if level == 0:
                    return 0.0
                previous = shares[level - 1]
                return level - 1 + (previous - target) / max(previous - share, 1e-12)
        return float(len(shares) - 1)

    return crossing(start_share), crossing(end_share), shares


def render_and_encode_all_density_tiles(
    point_dataframe,
    color_data,
    colormaps_metadata,
    bounds,
    n_levels=2,
    tile_resolution=2048,
    inline_data=True,
    file_prefix=None,
    html_file_prefix=None,
    n_jobs=None,
    colormap_rawdata=None,
    noise_color="#999999",
    max_colors=None,
):
    """Render and encode all density overview tiles in parallel.

    Combines the work of ``render_all_density_overview_images`` and
    ``encode_density_overview_images`` into a single function that executes
    tile rendering + PNG encoding concurrently using a thread pool.

    Parameters
    ----------
    point_dataframe : pandas.DataFrame
        Must contain columns ``x``, ``y``, ``r``, ``g``, ``b``, ``a``.
    color_data : pandas.DataFrame or None
    colormaps_metadata : list of dict or None
    bounds : list of ``[xmin, xmax, ymin, ymax]``
    n_levels : int
    tile_resolution : int
    inline_data : bool
    file_prefix : str or None
    html_file_prefix : str or None
    n_jobs : int or None
        Number of worker threads.  ``None`` uses ``os.cpu_count()``.
        ``1`` disables parallelism (useful for debugging).
    colormap_rawdata : list of ndarray or None
        Raw data arrays corresponding to ``colormaps_metadata`` (excluding the
        "none" base entry).  Used to obtain normalised values for continuous
        colormaps so that ``ds.mean()`` can be used instead of averaging colours.
    noise_color : str
        Hex colour string for noise / unlabelled points (e.g. ``"#999999"``).
        This colour is pinned so that palette quantisation (see
        *max_colors*) never merges it with a nearby cluster centroid.
    max_colors : int or None
        If given, quantise each categorical colormap to at most this many
        distinct colours, once over all points so every tile uses the same
        colours.  Default ``None``: no quantisation is needed.

    Notes
    -----
    Tiles are rendered in two passes.  The first gathers per-pixel
    statistics of every tile; the second shades each tile with a histogram
    equalisation built from all the tiles of its level, so that neighbouring
    tiles match at their shared edges.

    Returns
    -------
    dict
        ``{field: [[tile_dicts], …]}`` ready for template consumption.
    """
    import os
    from concurrent.futures import ThreadPoolExecutor

    coords = point_dataframe[["x", "y"]].values

    # Convert noise_color to an RGB uint8 triple for pinning
    noise_rgb = (np.array(to_rgba(noise_color)[:3]) * 255).astype(np.uint8)
    pinned = noise_rgb.reshape(1, 3)

    # Collect (field_name, rgba_array, cmap_name_or_None, values_or_None, pinned_or_None) quads
    colormap_inputs = []
    base_rgba = point_dataframe[["r", "g", "b", "a"]].values.astype(np.uint8)
    colormap_inputs.append(("none", base_rgba, None, None, pinned))

    if color_data is not None and colormaps_metadata:
        raw_idx = 0
        for cm in colormaps_metadata:
            field = cm.get("field", "")
            if not field or field == "none":
                continue
            cols = [f"{field}_r", f"{field}_g", f"{field}_b", f"{field}_a"]
            if all(c in color_data.columns for c in cols):
                cm_rgba = color_data[cols].values.astype(np.uint8)

                cmap_name = None
                norm_values = None

                # Detect continuous numeric colormaps eligible for ds.mean()
                if (
                    cm.get("kind") == "continuous"
                    and cm.get("cmapName")
                    and colormap_rawdata is not None
                    and raw_idx < len(colormap_rawdata)
                ):
                    rawdata = np.asarray(colormap_rawdata[raw_idx])
                    if rawdata.dtype.kind in ("f", "i", "u"):
                        value_range = cm.get("valueRange", [None, None])
                        vmin, vmax = value_range
                        if vmin is None:
                            valid = np.isfinite(rawdata.astype(float))
                            vmin = float(rawdata[valid].min()) if valid.any() else 0.0
                        if vmax is None:
                            valid = np.isfinite(rawdata.astype(float))
                            vmax = float(rawdata[valid].max()) if valid.any() else 1.0
                        norm_values = np.full(len(rawdata), np.nan)
                        valid = np.isfinite(rawdata.astype(float))
                        if vmax != vmin:
                            norm_values[valid] = (
                                rawdata[valid].astype(float) - vmin
                            ) / (vmax - vmin)
                        else:
                            norm_values[valid] = 0.5
                        cmap_name = cm["cmapName"]

                colormap_inputs.append((field, cm_rgba, cmap_name, norm_values, None))
            raw_idx += 1

    if n_jobs is None:
        n_jobs = os.cpu_count() or 1

    def _run(worker, tasks):
        if min(n_jobs, len(tasks)) <= 1:
            return [worker(*t) for t in tasks]
        # Use threads rather than processes: the worker calls into
        # datashader/numba and sklearn (MiniBatchKMeans), whose native
        # multi-threaded runtimes are not fork-safe. A ``ProcessPoolExecutor``
        # defaults to the ``fork`` start method on Linux, and forking a
        # process that has already initialised those threaded runtimes can
        # deadlock the workers (inherited locks that are never released).
        # Datashader releases the GIL during aggregation and PNG encoding is
        # largely I/O bound, so threads provide effective parallelism without
        # the fork hazard.
        with ThreadPoolExecutor(max_workers=min(n_jobs, len(tasks))) as pool:
            return list(pool.map(lambda t: worker(*t), tasks))

    def _tiles(level):
        n_grid = 2**level
        return [(row, col) for row in range(n_grid) for col in range(n_grid)]

    # Optional palette quantisation, done once over all points: quantising
    # tile by tile picks different colours in neighbouring tiles.
    colormap_inputs = [
        (
            field,
            (
                _quantize_palette(rgba, max_colors, pinned_colors=pinned_cols)
                if cmap_name is None and max_colors is not None
                else rgba
            ),
            cmap_name,
            vals,
            pinned_cols,
        )
        for field, rgba, cmap_name, vals, pinned_cols in colormap_inputs
    ]

    # Pass 1: per-pixel statistics of every tile, combined per level, so all
    # tiles of a level share one histogram equalisation (per-tile eq_hist
    # gives visible seams between tiles). Point counts are the same for every
    # categorical colormap, so their statistics are computed once.
    value_fields = {
        field: (vals, _density_value_range(vals))
        for field, _, cmap_name, vals, _ in colormap_inputs
        if cmap_name is not None and vals is not None
    }
    stat_keys = []
    stat_tasks = []
    for level in range(n_levels):
        for row, col in _tiles(level):
            stat_keys.append((None, level))
            stat_tasks.append((coords, bounds, level, row, col, tile_resolution))
            for field, (vals, value_range) in value_fields.items():
                stat_keys.append((field, level))
                stat_tasks.append(
                    (
                        coords,
                        bounds,
                        level,
                        row,
                        col,
                        tile_resolution,
                        vals,
                        value_range,
                    )
                )
    stat_results = _run(_density_tile_statistics_task, stat_tasks)

    histograms = {}
    for key, hist in zip(stat_keys, stat_results):
        if hist is not None:
            histograms[key] = _add_histograms(histograms.get(key), hist)

    count_normalizers = {
        level: _DensityCountNormalizer(hist)
        for (field, level), hist in histograms.items()
        if field is None
    }
    value_normalizers = {
        (field, level): _DensityValueNormalizer(hist, value_fields[field][1])
        for (field, level), hist in histograms.items()
        if field is not None
    }

    # Pass 2: render and encode every tile with its level's normaliser.
    tasks = []
    for field, rgba, cmap_name, vals, pinned_cols in colormap_inputs:
        for level in range(n_levels):
            for row, col in _tiles(level):
                tasks.append(
                    (
                        coords,
                        rgba,
                        bounds,
                        level,
                        row,
                        col,
                        tile_resolution,
                        inline_data,
                        file_prefix,
                        html_file_prefix,
                        field,
                        cmap_name,
                        vals,
                        pinned_cols,
                        count_normalizers.get(level),
                        value_normalizers.get((field, level)),
                        None,  # any quantisation was done above
                    )
                )
    results = _run(_render_and_encode_tile, tasks)

    # Reassemble into {field: [[tile_dicts], …]} pyramid structure
    output = {}
    for field, _, _, _, _ in colormap_inputs:
        output[field] = [[] for _ in range(n_levels)]

    for tile in results:
        if tile is None:
            continue
        field = tile.pop("field")
        level = tile.pop("level")
        output[field][level].append(tile)

    return output


def _render_tile_level(
    coords,
    colors_rgba,
    full_bounds,
    level,
    tile_resolution,
    count_normalizer=None,
    max_colors=None,
):
    """Render all tiles for a single level of a quadtree tile pyramid.

    Parameters
    ----------
    coords : ndarray of shape (N, 2)
    colors_rgba : ndarray of shape (N, 4), dtype uint8
    full_bounds : list of ``[xmin, xmax, ymin, ymax]``
    level : int
        Quadtree level (0 = 1 tile, 1 = 2x2, 2 = 4x4, ...).
    tile_resolution : int
        Pixel resolution per tile (longer axis).
    count_normalizer : callable or None
        Alpha equalisation shared by the tiles of this level.  ``None``
        builds one from this level's tiles.
    max_colors : int or None
        Passed to :func:`render_density_overview_image`.

    Returns
    -------
    list of dict
        Each dict has ``"row"``, ``"col"``, ``"bounds"`` (deck.gl format
        ``[left, bottom, right, top]``), and ``"image"`` (``PIL.Image``).
        Tiles with no data points are omitted.
    """
    n_grid = 2**level
    tile_specs = []
    for row in range(n_grid):
        for col in range(n_grid):
            tile_bounds = _density_tile_bounds(full_bounds, level, row, col)
            mask = _points_in_bounds(coords, tile_bounds)
            if mask.any():
                tile_specs.append((row, col, tile_bounds, mask))

    if count_normalizer is None:
        histogram = None
        for _, _, tile_bounds, mask in tile_specs:
            histogram = _add_histograms(
                histogram,
                _density_tile_statistics(coords[mask], tile_bounds, tile_resolution),
            )
        count_normalizer = _DensityCountNormalizer(
            histogram if histogram is not None else []
        )

    tiles = []
    for row, col, tile_bounds, mask in tile_specs:
        tile_xmin, tile_xmax, tile_ymin, tile_ymax = tile_bounds
        img = render_density_overview_image(
            coords[mask],
            colors_rgba[mask],
            tile_bounds,
            tile_resolution,
            max_colors=max_colors,
            count_normalizer=count_normalizer,
        )
        tiles.append(
            {
                "row": row,
                "col": col,
                "bounds": [tile_xmin, tile_ymin, tile_xmax, tile_ymax],
                "image": img,
            }
        )

    return tiles


def render_density_overview_tile_pyramid(
    coords, colors_rgba, bounds, n_levels, tile_resolution=2048, max_colors=None
):
    """Render a multi-level quadtree tile pyramid of datashader images.

    Every level is histogram-equalised as a whole, and any palette
    quantisation is done once over all points, so neighbouring tiles match.

    Parameters
    ----------
    coords : ndarray of shape (N, 2)
    colors_rgba : ndarray of shape (N, 4), dtype uint8
    bounds : list of ``[xmin, xmax, ymin, ymax]``
    n_levels : int
        Number of quadtree levels (1 = single tile, 2 = single + 2x2, etc.).
    tile_resolution : int
        Pixel resolution per tile.
    max_colors : int or None
        If given, quantise to at most this many distinct colours.

    Returns
    -------
    list of list of dict
        ``pyramid[level]`` is a list of tile dicts with ``row``, ``col``,
        ``bounds``, and ``image`` keys.
    """
    if max_colors is not None:
        colors_rgba = _quantize_palette(colors_rgba, max_colors)
    pyramid = []
    for level in range(n_levels):
        tiles = _render_tile_level(
            coords, colors_rgba, bounds, level, tile_resolution, max_colors=None
        )
        pyramid.append(tiles)
    return pyramid


def render_all_density_overview_images(
    point_dataframe,
    color_data,
    colormaps_metadata,
    bounds,
    n_levels=2,
    tile_resolution=2048,
):
    """Render density overview tile pyramids for the base colormap and each
    additional colormap.

    Parameters
    ----------
    point_dataframe : pandas.DataFrame
        Must contain columns ``x``, ``y``, ``r``, ``g``, ``b``, ``a``.

    color_data : pandas.DataFrame or None
        DataFrame with ``{field}_r``, ``{field}_g``, ``{field}_b``, ``{field}_a``
        columns for each colormap field. May be ``None`` if no extra colormaps.

    colormaps_metadata : list of dict
        Each dict must have a ``"field"`` key identifying the colormap.

    bounds : list
        ``[xmin, xmax, ymin, ymax]``.

    n_levels : int
        Number of quadtree levels.

    tile_resolution : int
        Pixel resolution per tile.

    Returns
    -------
    dict
        Mapping of field name to tile pyramid (list of list of tile dicts).
        The base cluster colormap is keyed as ``"none"``.
    """
    coords = point_dataframe[["x", "y"]].values
    result = {}

    # Base cluster colors
    base_rgba = point_dataframe[["r", "g", "b", "a"]].values.astype(np.uint8)
    result["none"] = render_density_overview_tile_pyramid(
        coords, base_rgba, bounds, n_levels, tile_resolution
    )

    # Per-colormap images
    if color_data is not None and colormaps_metadata:
        for cm in colormaps_metadata:
            field = cm.get("field", "")
            if not field or field == "none":
                continue
            cols = [f"{field}_r", f"{field}_g", f"{field}_b", f"{field}_a"]
            if all(c in color_data.columns for c in cols):
                cm_rgba = color_data[cols].values.astype(np.uint8)
                result[field] = render_density_overview_tile_pyramid(
                    coords, cm_rgba, bounds, n_levels, tile_resolution
                )

    return result


def encode_density_overview_images(
    tile_pyramids, inline_data, file_prefix=None, html_file_prefix=None
):
    """Encode density overview tile pyramids for template consumption.

    Parameters
    ----------
    tile_pyramids : dict
        Mapping of field name to pyramid (list of list of tile dicts, each
        with ``"row"``, ``"col"``, ``"bounds"``, ``"image"`` keys).

    inline_data : bool
        If ``True``, encode as base64 data URIs. If ``False``, write PNG
        files to disk and return relative filenames.

    file_prefix : str or None
        Full file path prefix for writing files (offline mode).

    html_file_prefix : str or None
        Basename prefix for HTML references (offline mode).

    Returns
    -------
    dict
        Mapping of field name to list of lists of tile dicts with ``"row"``,
        ``"col"``, ``"bounds"``, and ``"image"`` (URI string) keys.
    """
    import io
    import base64

    result = {}
    for field, pyramid in tile_pyramids.items():
        encoded_pyramid = []
        for level_idx, tiles in enumerate(pyramid):
            encoded_tiles = []
            for tile in tiles:
                if inline_data:
                    buf = io.BytesIO()
                    tile["image"].save(buf, format="PNG", optimize=True)
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    image_uri = f"data:image/png;base64,{b64}"
                else:
                    safe_field = field.replace("/", "_").replace(" ", "_")
                    fname = (
                        f"{file_prefix}_density_L{level_idx}"
                        f"_R{tile['row']}_C{tile['col']}_{safe_field}.png"
                    )
                    tile["image"].save(fname, format="PNG", optimize=True)
                    html_fname = (
                        f"{html_file_prefix}_density_L{level_idx}"
                        f"_R{tile['row']}_C{tile['col']}_{safe_field}.png"
                    )
                    image_uri = html_fname
                encoded_tiles.append(
                    {
                        "row": tile["row"],
                        "col": tile["col"],
                        "bounds": tile["bounds"],
                        "image": image_uri,
                    }
                )
            encoded_pyramid.append(encoded_tiles)
        result[field] = encoded_pyramid
    return result


def array_to_colors(values, cmap_name, metadata, color_list=None):
    """
    Convert an array of values to RGBA color values.

    Parameters
    ----------
    values : array-like
        The values to convert to colors.
    cmap_name : str or None
        Name of the matplotlib colormap to use.
    metadata : dict
        Dictionary to store colormap metadata (modified in place).
    color_list : list, optional
        List of colors to use instead of a colormap.

    Returns
    -------
    np.ndarray
        Array of RGBA color values (0-255).
    """
    values = np.asarray(values)

    # Handle colormap setup
    if cmap_name is None:
        cmap = None
        assert color_list is not None
        color_list = [to_rgba(color) for color in color_list]
    else:
        cmap = get_cmap(cmap_name)

    vmin = metadata.pop("vmin", None)
    vmax = metadata.pop("vmax", None)

    def get_valid_mask(arr):
        if is_datetime64_any_dtype(arr):
            return ~pd.isna(arr)
        elif arr.dtype.kind in ["f", "i"]:
            return np.isfinite(arr)
        return ~pd.isna(arr)

    # Handle datetime values
    if is_datetime64_any_dtype(values):
        return _datetime_to_colors(values, cmap, vmin, vmax, metadata, get_valid_mask)
    elif values.dtype.kind in ["U", "S", "O", "b"]:
        return _categorical_to_colors(
            values, cmap, metadata, color_list, get_valid_mask
        )
    else:
        return _numeric_to_colors(values, cmap, vmin, vmax, metadata, get_valid_mask)


def _datetime_to_colors(values, cmap, vmin, vmax, metadata, get_valid_mask):
    """Convert datetime values to colors."""
    if cmap is None:
        raise ValueError("cmap must be provided for datetime data")

    valid_mask = get_valid_mask(values)
    if not np.any(valid_mask):
        raise ValueError("No valid datetime values found")

    valid_values = values[valid_mask]

    if not isinstance(vmin, (pd.Timestamp, np.datetime64, dt.datetime)):
        vmin = valid_values.min()
    if not isinstance(vmax, (pd.Timestamp, np.datetime64, dt.datetime)):
        vmax = valid_values.max()

    normalized_values = np.zeros_like(values, dtype=float)
    normalized_values[valid_mask] = (
        (valid_values - vmin) / (vmax - vmin) if vmin != vmax else 0.5
    )

    colors_array = np.zeros((len(values), 4))
    colors_array[valid_mask] = cmap(normalized_values[valid_mask])
    colors_array[~valid_mask] = [0, 0, 0, 0]

    metadata["valueRange"] = [
        pd.Timestamp(vmin).isoformat(),
        pd.Timestamp(vmax).isoformat(),
    ]
    metadata["kind"] = "datetime"

    return (colors_array * 255).astype(np.uint8)


def _categorical_to_colors(values, cmap, metadata, color_list, get_valid_mask):
    """Convert categorical values to colors."""
    valid_mask = get_valid_mask(values)
    if not np.any(valid_mask):
        raise ValueError("No valid string, object, or boolean values found")

    unique_values = np.unique(values[valid_mask])

    if cmap:
        n_colors = len(cmap.colors) if hasattr(cmap, "colors") else 256
    else:
        n_colors = len(color_list)

    if n_colors <= 20 or metadata.get("kind") == "categorical":
        # Handle categorical data
        if cmap is None and color_list:
            value_to_color = {
                val: color_list[i % n_colors] for i, val in enumerate(unique_values)
            }
        else:
            value_to_color = {
                val: cmap(
                    i / (len(unique_values) - 1) if len(unique_values) > 1 else 0.5
                )
                for i, val in enumerate(unique_values)
            }

        colors_array = np.zeros((len(values), 4))
        colors_array[valid_mask] = [value_to_color[val] for val in values[valid_mask]]
        colors_array[~valid_mask] = [0, 0, 0, 0]

        metadata["colorMapping"] = {
            str(key): rgb2hex(color) for key, color in value_to_color.items()
        }
        metadata["kind"] = "categorical"
    else:
        # Handle non-categorical string data
        if cmap:
            value_to_num = {val: i for i, val in enumerate(unique_values)}
            normalized_values = np.zeros(len(values))
            normalized_values[valid_mask] = [
                value_to_num[val] for val in values[valid_mask]
            ]
            if len(unique_values) > 1:
                normalized_values = normalized_values / (len(unique_values) - 1)

            colors_array = np.zeros((len(values), 4))
            colors_array[valid_mask] = cmap(normalized_values[valid_mask])
            colors_array[~valid_mask] = [0, 0, 0, 0]
        else:
            value_to_num = {
                val: i % len(color_list) for i, val in enumerate(unique_values)
            }
            colors_array = np.zeros((len(values), 4))
            colors_array[valid_mask] = [
                color_list[value_to_num[val]] for val in values[valid_mask]
            ]
            colors_array[~valid_mask] = [0, 0, 0, 0]

        metadata["colorMapping"] = {}

    return (colors_array * 255).astype(np.uint8)


def _numeric_to_colors(values, cmap, vmin, vmax, metadata, get_valid_mask):
    """Convert numeric values to colors."""
    if cmap is None:
        raise ValueError("cmap must be provided for continuous data")

    valid_mask = get_valid_mask(values)
    if not np.any(valid_mask):
        raise ValueError("No valid numeric values found")

    valid_values = values[valid_mask]

    if not np.issubdtype(type(vmin), np.number):
        vmin = valid_values.min()
    if not np.issubdtype(type(vmax), np.number):
        vmax = valid_values.max()

    normalized_values = np.zeros_like(values, dtype=float)
    normalized_values[valid_mask] = (
        (valid_values - vmin) / (vmax - vmin) if vmin != vmax else 0.5
    )

    colors_array = np.zeros((len(values), 4))
    colors_array[valid_mask] = cmap(normalized_values[valid_mask])
    colors_array[~valid_mask] = [0, 0, 0, 0]

    metadata["valueRange"] = [float(vmin), float(vmax)]
    # JavaScript cannot tell 1.0 from 1, so record here whether the data
    # really is integer valued; the colorbar uses it to format its ticks
    metadata["integerData"] = bool(np.all(np.mod(valid_values, 1) == 0))
    metadata["kind"] = "continuous"

    return (colors_array * 255).astype(np.uint8)


def color_sample_from_colors(color_array, n_swatches=5):
    """Extract representative color swatches from a color array using KMeans clustering."""
    jch_colors = cspace_convert(color_array[:, :3], "sRGB1", "JCh")
    cielab_colors = cspace_convert(jch_colors[jch_colors.T[1] > 20], "JCh", "CAM02-UCS")
    quantizer = KMeans(n_clusters=n_swatches, random_state=0, n_init=1).fit(
        cielab_colors
    )
    result = [
        rgb2hex(c)
        for c in np.clip(
            cspace_convert(quantizer.cluster_centers_, "CAM02-UCS", "sRGB1"), 0, 1
        )
    ]
    return result


def per_layer_cluster_colormaps(label_layers, label_color_map, n_swatches=5):
    """
    Generate colormap metadata and color data for hierarchical cluster layers.

    Parameters
    ----------
    label_layers : list
        List of label arrays, one per layer.
    label_color_map : dict
        Dictionary mapping labels to colors.
    n_swatches : int, optional
        Number of color swatches to extract.

    Returns
    -------
    tuple
        (metadata, colordata) where metadata is a list of dictionaries and
        colordata is a list of label arrays.
    """
    metadata = []
    colordata = []

    for i, layer in enumerate(label_layers[::-1]):
        color_list = pd.Series(layer).map(label_color_map).to_list()
        color_array = np.asarray(
            [
                (
                    to_rgba(color)
                    if type(color) == str
                    else (color[0] / 255, color[1] / 255, color[2] / 255, 1.0)
                )
                for color in color_list
            ]
        )
        color_sample = color_sample_from_colors(color_array, n_swatches)
        unique_labels = np.unique(layer)
        colormap_subset = {
            label: (
                rgb2hex((color[0] / 255, color[1] / 255, color[2] / 255, 1.0))
                if type(color) != str
                else color
            )
            for label, color in label_color_map.items()
            if label in unique_labels
        }

        descriptors = CLUSTER_LAYER_DESCRIPTORS.get(
            len(label_layers), [f"Layer-{n}" for n in range(len(label_layers))]
        )
        colormap_metadata = {
            "field": f"layer_{i}",
            "description": f"{descriptors[i]} Clusters",
            "colors": color_sample
            + [
                color for color in colormap_subset.values() if color not in color_sample
            ],
            "kind": "categorical",
            "color_mapping": colormap_subset,
        }
        if len(unique_labels) <= 25:
            colormap_metadata["show_legend"] = True
        else:
            colormap_metadata["show_legend"] = False

        colordata.append(layer)
        metadata.append(colormap_metadata)

    return metadata, colordata


def build_colormap_data(colormap_rawdata, colormap_metadata, base_colors):
    """
    Build colormap configuration and color data for the interactive viewer.

    Parameters
    ----------
    colormap_rawdata : list
        List of raw data arrays for each colormap.
    colormap_metadata : list
        List of metadata dictionaries for each colormap.
    base_colors : list
        Base cluster colors.

    Returns
    -------
    tuple
        (colormaps, color_df) where colormaps is a list of colormap configurations
        and color_df is a DataFrame of color values.
    """
    colormaps = [
        {
            "field": "none",
            "description": "Clusters",
            "colors": base_colors,
            "kind": "categorical",
        }
    ]
    color_data = []

    for rawdata, metadata in zip(colormap_rawdata, colormap_metadata):
        cmap_colors, cmap_name = _extract_colormap_colors(metadata)

        colormap = {
            "field": metadata["field"],
            "description": metadata["description"],
            "colors": cmap_colors,
            "kind": metadata.get("kind", "continuous"),
            "nColors": metadata.get("n_colors", 5),
            "vmin": metadata.get("vmin", None),
            "vmax": metadata.get("vmax", None),
        }

        if cmap_name is not None:
            colormap["cmapName"] = cmap_name

        if "show_legend" in metadata:
            colormap["showLegend"] = metadata["show_legend"]
        # Set for the fields of a ColormapSelectorWidget
        for name, key in [("metadata_field", "metadataField"), ("format", "format")]:
            if metadata.get(name) is not None:
                colormap[key] = metadata[name]

        colormaps.append(colormap)

        if "color_mapping" in metadata:
            colormap["colorMapping"] = metadata["color_mapping"]
            colormap["kind"] = "categorical"
            colors_array = (
                np.array(
                    [
                        (
                            to_rgba(metadata["color_mapping"][val])
                            if val is not None
                            else (0, 0, 0, 0)
                        )
                        for val in rawdata
                    ]
                )
                * 255
            ).astype(np.uint8)
        else:
            colors_array = array_to_colors(rawdata, cmap_name, colormap, cmap_colors)

        color_frame = pd.DataFrame(
            colors_array,
            columns=[f"{metadata['field']}_{channel}" for channel in "rgba"],
        )
        mapping = colormap.get("colorMapping") or {}
        if mapping:
            # The selector shows the colors of the legend
            colormap["swatchColors"] = list(mapping.values())
            counts = pd.Series(rawdata).dropna().astype(str).value_counts()
            colormap["counts"] = {name: int(n) for name, n in counts.items()}
        legend_colors = {to_rgba(color) for color in mapping.values()}
        if len(legend_colors) < len(mapping) < 2**16:
            # Several categories share a color, so clicking on one of them in the
            # legend needs more than the colors to find its points.
            colormap["categories"] = [str(category) for category in mapping]
            codes = {name: i for i, name in enumerate(colormap["categories"])}
            color_frame[f"{metadata['field']}_category"] = np.array(
                [codes.get(str(value), 2**16 - 1) for value in rawdata],
                dtype=np.uint16,
            )
        color_data.append(color_frame)

    return colormaps, pd.concat(color_data, axis=1)


def _extract_colormap_colors(metadata):
    """Extract color list and colormap name from metadata."""
    if "colors" in metadata:
        return metadata["colors"], None
    elif "cmap" in metadata:
        cmap_name = metadata["cmap"]
        return cmap_name_to_color_list(cmap_name), cmap_name
    elif "palette" in metadata:
        return metadata["palette"], None
    elif "color_mapping" in metadata:
        return list(metadata["color_mapping"].values()), None
    return [], None


# =============================================================================
# Data Bounds and Label Processing
# =============================================================================


def compute_percentile_bounds(points, percentage=99.9):
    """
    Compute bounding box that contains the specified percentage of points.

    Parameters
    ----------
    points : np.ndarray
        Array of (x, y) coordinates.
    percentage : float, optional
        Percentage of points to include in bounds.

    Returns
    -------
    list
        [xmin, xmax, ymin, ymax] bounds with padding.
    """
    n_points = points.shape[0]
    n_to_select = np.int32(n_points * (percentage / 100))
    centroid = np.mean(points, axis=0)

    vectors = points - centroid
    distances = np.linalg.norm(vectors**2, axis=1)
    sorted_indices = np.argsort(distances)
    selected_points = points[sorted_indices[:n_to_select]]

    xmin, ymin = np.min(selected_points, axis=0)
    xmax, ymax = np.max(selected_points, axis=0)

    x_padding = 0.01 * (xmax - xmin)
    y_padding = 0.01 * (ymax - ymin)

    return [
        float(xmin - x_padding),
        float(xmax + x_padding),
        float(ymin - y_padding),
        float(ymax + y_padding),
    ]


def label_text_and_polygon_dataframes(
    labels,
    data_map_coords,
    noise_label="Unlabelled",
    use_medoids=False,
    cluster_polygons=False,
    include_zoom_bounds=False,
    include_related_points=False,
    alpha=0.05,
    parents=None,
):
    """
    Build the necessary label data, including cluster polygon bounds.

    Parameters
    ----------
    labels : np.ndarray
        Label text for each point.
    data_map_coords : np.ndarray
        Data map xy coordinates for each point.
    noise_label : str, optional
        The label to represent noise. Default is "Unlabelled".
    use_medoids : bool, optional
        Whether to use cluster medoids to position labels.
    cluster_polygons : bool, optional
        Whether to build polygon cluster boundaries.
    include_zoom_bounds : bool, optional
        Whether to include the zoom boundary of a cluster.
    include_related_points : bool, optional
        Whether to include indexes of related points to each label.
    alpha : float, optional
        Display transparency for cluster polygons.
    parents : list or None, optional
        A record of the cluster hierarchy.

    Returns
    -------
    pd.DataFrame
        A dataframe containing relevant information for each label.
    """
    cluster_label_vector = np.asarray(labels)
    # Hashing the labels and sorting only the distinct ones is much cheaper than
    # np.unique, which sorts every point's label.
    label_codes, sorted_labels = pd.factorize(
        cluster_label_vector, sort=True, use_na_sentinel=False
    )
    unique_non_noise_labels = [label for label in sorted_labels if label != noise_label]
    label_map = {n: i for i, n in enumerate(unique_non_noise_labels)}
    label_map[noise_label] = -1
    cluster_idx_by_code = np.asarray(
        [label_map[label] for label in sorted_labels], dtype=np.int64
    )
    cluster_idx_vector = cluster_idx_by_code[label_codes]

    label_locations = []
    cluster_sizes = []
    polygons = []
    related_points = []
    points_bounds = []
    label_ids = []
    parent_ids = []
    skipped_polygons = defaultdict(list)

    # A stable sort keeps each cluster's point indices ascending, like a mask
    points_by_cluster = np.argsort(cluster_idx_vector, kind="stable")
    cluster_starts = np.searchsorted(
        cluster_idx_vector[points_by_cluster],
        np.arange(len(unique_non_noise_labels) + 1),
    )

    for i, label in enumerate(unique_non_noise_labels):
        cluster_point_indices = points_by_cluster[
            cluster_starts[i] : cluster_starts[i + 1]
        ]
        cluster_points = data_map_coords[cluster_point_indices]

        if use_medoids:
            label_locations.append(medoid(cluster_points))
        else:
            label_locations.append(cluster_points.mean(axis=0))

        cluster_sizes.append(len(cluster_point_indices) ** 0.25)

        if cluster_polygons:
            polygon, skip_reason = _compute_cluster_polygon(cluster_points, alpha)
            polygons.append(polygon)
            if skip_reason is not None:
                skipped_polygons[skip_reason].append(label)
        else:
            polygons.append(None)

        if include_zoom_bounds:
            points_bounds.append(_compute_label_bounds(cluster_points))
        else:
            points_bounds.append(None)

        if include_related_points:
            related_points.append(cluster_point_indices.tolist())
        else:
            related_points.append(None)

        # Handle label IDs and parent tracking
        if parents is not None:
            label_id, parent_id = _find_parent_id(cluster_point_indices, parents, i)
            label_ids.append(label_id)
            parent_ids.append(parent_id)
        else:
            label_ids.append(None)
            parent_ids.append(None)

    _warn_about_skipped_polygons(skipped_polygons)

    if parents is not None:
        unlabelled_mask = cluster_idx_vector == -1
        parent_masks = (
            (parents[0][-1] == parent for parent in np.unique(parents[0][-1]))
            if len(parents[0])
            else [unlabelled_mask]
        )

        for parent_mask in parent_masks:
            cluster_mask = unlabelled_mask & parent_mask

            if np.sum(cluster_mask) > 2:
                cluster_points = data_map_coords[cluster_mask]
                if use_medoids:
                    label_locations.append(medoid(cluster_points))
                else:
                    label_locations.append(cluster_points.mean(axis=0))

                cluster_sizes.append(None)
                polygons.append(None)
                unique_non_noise_labels.append("Minor subtopics")

                if include_zoom_bounds:
                    points_bounds.append(_compute_label_bounds(cluster_points))
                else:
                    points_bounds.append(None)

                if include_related_points:
                    related_points.append(np.where(cluster_mask)[0].tolist())
                else:
                    related_points.append(None)

                label_id, parent_id = _find_parent_id(cluster_mask, parents, -1)
                label_ids.append(label_id)
                parent_ids.append(parent_id)

        # parents is mutable, add on the currend cluster idx_vector.
        if len(parents[0]):
            parents[0] = np.vstack((parents[0], cluster_idx_vector))
        else:
            parents[0] = np.vstack((cluster_idx_vector,))

    label_locations = np.asarray(label_locations)

    df = pd.DataFrame(
        {
            "label": unique_non_noise_labels,
            "x": label_locations[:, 0],
            "y": label_locations[:, 1],
            "size": cluster_sizes,
            "polygon": polygons,
            "bounds": points_bounds,
            "relatedPoints": related_points,
            "id": label_ids,
            "parent": parent_ids,
        }
    )

    # Remove None columns
    df = df.dropna(axis=1, how="all")

    return df


_TOO_FEW_POINTS = "have fewer than three points"
_DEGENERATE = "are degenerate (all points collinear or coincident)"
_NO_BOUNDARY = "produced no usable boundary at this polygon_alpha"


def _compute_cluster_polygon(cluster_points, alpha):
    """Compute a smoothed boundary polygon for a cluster.

    Clusters of fewer than three points (or degenerate ones, such as collinear
    or coincident points) have no boundary to draw, so they get no polygon.

    Returns
    -------
    tuple
        The polygon (or None if none could be built) and, when no polygon could
        be built, a description of why, for the caller to report.
    """
    if len(cluster_points) < 3:
        return None, _TOO_FEW_POINTS

    try:
        simplices = Delaunay(cluster_points, qhull_options="Qbb Qc Qz Q12 Q7").simplices
    except (QhullError, ValueError):
        # Degenerate point sets that Qhull cannot triangulate.
        return None, _DEGENERATE

    boundary_polys = create_boundary_polygons(cluster_points, simplices, alpha=alpha)
    if len(boundary_polys) == 0:
        return None, _NO_BOUNDARY

    smoothed = smooth_polygon(boundary_polys[0])
    if len(smoothed) < 3:
        return None, _DEGENERATE

    return [smoothed.tolist()], None


def _warn_about_skipped_polygons(skipped_polygons, max_labels_listed=5):
    """Report, once per layer, any clusters that got no boundary polygon."""
    for reason, labels in skipped_polygons.items():
        listed = ", ".join(str(label) for label in labels[:max_labels_listed])
        if len(labels) > max_labels_listed:
            listed += f", ... ({len(labels) - max_labels_listed} more)"
        warnings.warn(
            f"No cluster boundary polygon could be generated for "
            f"{len(labels)} cluster(s) that {reason}; these clusters will be "
            f"drawn without a boundary. Affected clusters: {listed}.",
            UserWarning,
            stacklevel=3,
        )


def _compute_label_bounds(cluster_points):
    """Compute bounding box for a cluster's points."""
    xmin, ymin = np.min(cluster_points, axis=0)
    xmax, ymax = np.max(cluster_points, axis=0)
    return [float(xmin), float(xmax), float(ymin), float(ymax)]


def _find_parent_id(cluster_points_selector, parents, label_num):
    if len(parents[0]) == 0:
        return f"base_{label_num}", "base"
    else:
        provenance = (
            ["base"]
            + list(
                np.median(parents[0][:, cluster_points_selector], axis=1)
                .astype(int)
                .astype(str)
            )
            + [str(label_num)]
        )
        label_id = "_".join(provenance)
        parent_id = "_".join(provenance[:-1])

        return label_id, parent_id


def remove_duplicate_chains(df):
    grouped = df.groupby(["x", "y"])
    id_to_chain_root = {}

    for (x, y), group in grouped:
        if len(group) == 1:
            continue

        duplicate_ids = set(group["id"].values)
        id_to_parent = dict(zip(group["id"], group["parent"]))

        # Find the root of the chain (the one whose parent is not in the duplicate set)
        chain_root = None
        for node_id in duplicate_ids:
            parent_id = id_to_parent[node_id]
            if pd.isna(parent_id) or parent_id not in duplicate_ids:
                chain_root = node_id
                break

        if chain_root is None:
            chain_root = group["id"].iloc[0]

        for node_id in duplicate_ids:
            id_to_chain_root[node_id] = chain_root

    # Rewrite parent references
    def get_new_parent(row):
        old_parent = row["parent"]
        current_id = row["id"]
        if (
            current_id in id_to_chain_root
            and id_to_chain_root[current_id] != current_id
        ):
            return None
        if pd.notna(old_parent) and old_parent in id_to_chain_root:
            return id_to_chain_root[old_parent]
        return old_parent

    df["parent"] = df.apply(get_new_parent, axis=1)

    return df


# =============================================================================
# Data Encoding Functions
# =============================================================================


def encode_data_for_html(data, compress=True):
    """
    Encode data as base64 for embedding in HTML.

    Parameters
    ----------
    data : bytes or str
        Data to encode.
    compress : bool, optional
        Whether to gzip compress the data.

    Returns
    -------
    str
        Base64-encoded string.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")

    if compress:
        data = gzip.compress(data)

    return base64.b64encode(data).decode("ascii")


def arrow_to_base64(df):
    """
    Convert a DataFrame to base64-encoded Arrow format.

    Parameters
    ----------
    df : pd.DataFrame
        DataFrame to encode.

    Returns
    -------
    str
        Base64-encoded gzipped Arrow data.
    """
    import pyarrow as pa

    buffer = io.BytesIO()
    table = pa.Table.from_pandas(df)

    with pa.ipc.new_stream(buffer, table.schema) as writer:
        writer.write_table(table)

    return encode_data_for_html(buffer.getvalue())


def json_to_base64(data):
    """
    Convert data to base64-encoded JSON format.

    Parameters
    ----------
    data : any
        JSON-serializable data.

    Returns
    -------
    str
        Base64-encoded gzipped JSON data.
    """
    json_str = json.dumps(data)
    return encode_data_for_html(json_str)


# =============================================================================
# Utility Classes
# =============================================================================


class FormattingDict(dict):
    """A dict subclass that returns the key wrapped in braces for missing keys."""

    def __missing__(self, key):
        return f"{{{key}}}"


def _js_member(obj, name):
    """JavaScript for a property of an object, whatever its name."""
    name = str(name)
    if name.isidentifier():
        return f"{obj}.{name}"
    return f"{obj}[{json.dumps(name)}]"


def topic_tree_column_js(name):
    """JavaScript for a metadata column's values at a topic's points."""
    return f"label.points[0].map(x=>{_js_member('datamap.metaData', name)}[x])"


# =============================================================================
# Render HTML Helper Functions
# =============================================================================


def compute_point_scaling(point_dataframe, bounds, point_size_scale=None):
    """
    Compute point size scaling for the visualization.

    Parameters
    ----------
    point_dataframe : pd.DataFrame
        DataFrame containing point data with x, y coordinates.
    bounds : tuple
        Data bounds as (x_min, x_max, y_min, y_max).
    point_size_scale : float or None
        User-specified point size scale, or None for automatic.

    Returns
    -------
    tuple
        (magic_number, point_size, updated_point_dataframe)
    """
    n_points = point_dataframe.shape[0]
    if point_size_scale is not None:
        magic_number = point_size_scale / 100.0
    else:
        width = bounds[1] - bounds[0]
        height = bounds[3] - bounds[2]
        size_scale = np.sqrt(width * height)
        scaling = size_scale / 25.0
        magic_number = scaling * np.clip(32 * 4 ** (-np.log10(n_points)), 0.005, 0.1)

    if "size" not in point_dataframe.columns:
        point_size = magic_number
    else:
        point_dataframe = point_dataframe.copy()
        point_dataframe["size"] = magic_number * (
            point_dataframe["size"] / point_dataframe["size"].mean()
        )
        point_size = -1

    return magic_number, point_size, point_dataframe


def validate_label_font_weights(
    weights, label_layers, label_dataframe, weight_range=None
):
    """Resolve explicit weights or a range in input order, including empty levels."""
    if weights is None and weight_range is None:
        return None

    use_range = weights is None
    option = "label_font_weight_range" if use_range else "label_font_weights"
    if use_range:
        weights = weight_range

    if (
        isinstance(weights, (str, bytes))
        or not isinstance(weights, (Sequence, np.ndarray))
        or (isinstance(weights, np.ndarray) and weights.ndim != 1)
    ):
        raise ValueError(f"{option} must be a sequence of integer weights")

    if label_layers is not None:
        n_layers = len(label_layers)
    elif "layerIdx" in label_dataframe and not label_dataframe.empty:
        indices = label_dataframe["layerIdx"]
        if (
            not pd.api.types.is_integer_dtype(indices)
            or indices.isna().any()
            or indices.min() < 0
        ):
            raise ValueError(f"{option} requires non-negative integer layerIdx values")
        n_layers = int(indices.max()) + 1
    else:
        n_layers = 1

    if use_range and len(weights) != 2:
        raise ValueError("label_font_weight_range must be a (min, max) pair")
    if not use_range and len(weights) != n_layers:
        raise ValueError(
            f"label_font_weights must have one weight per label layer "
            f"(expected {n_layers}, got {len(weights)})"
        )
    if any(
        isinstance(w, bool) or not isinstance(w, (int, np.integer)) or not 1 <= w <= 1000
        for w in weights
    ):
        raise ValueError(f"{option} must contain integers between 1 and 1000")
    if use_range:
        minimum, maximum = weights
        if minimum > maximum:
            raise ValueError("label_font_weight_range minimum must not exceed maximum")
        return np.linspace(minimum, maximum, n_layers, dtype=int).tolist()
    return [int(w) for w in weights]


def compute_collision_priority(label_dataframe, priority_range=900.0):
    """Spread label collision priorities across hierarchy layers.

    deck.gl's ``CollisionFilterExtension`` uses a 16-bit depth FBO, which gives
    only ~32 buckets per unit of collision-priority gap; gaps below ~3 produce
    noisy, non-monotonic label visibility (TutteInstitute/datamapplot#192,
    visgl/deck.gl#10346). When labels come from multiple hierarchy layers we
    spread the priorities so the layer index dominates and ``size`` is only a
    within-layer tiebreaker, keeping adjacent-layer gaps well above the
    precision threshold.

    By DataMapPlot's label-layer convention the first layer passed
    (``layerIdx`` 0) is the finest and the last is the coarsest, matching how
    point colours and the topic tree are already derived. The coarsest layer is
    given the highest priority so it wins collisions against finer overlapping
    layers (the same coarse-beats-fine behaviour you get when zoomed out). All
    values stay within ``[-priority_range, priority_range]`` to remain inside
    deck.gl's clip-space-safe range.

    This is a no-op (the frame is returned unchanged) when there is no
    ``layerIdx`` column or only a single layer is present, so single-layer maps
    and direct ``render_html`` callers are unaffected.

    Parameters
    ----------
    label_dataframe : pandas.DataFrame
        Label data with a ``size`` column (assumed already scaled by
        ``compute_label_scaling``) and, for multi-layer maps, a ``layerIdx``
        column tagging each label with its source layer.

    priority_range : float (optional, default=900.0)
        Half-width of the clip-safe priority band. Values are placed within
        ``[-priority_range, priority_range]``.

    Returns
    -------
    label_dataframe : pandas.DataFrame
        The input frame, with an added ``collision_priority`` column when the
        spread was applied.
    """
    if "layerIdx" not in label_dataframe.columns:
        return label_dataframe

    present_layers = sorted(label_dataframe["layerIdx"].dropna().unique())
    n_layers = len(present_layers)
    if n_layers <= 1:
        return label_dataframe

    label_dataframe = label_dataframe.copy()
    step = (2.0 * priority_range) / n_layers
    dense_rank = {layer: rank for rank, layer in enumerate(present_layers)}
    layer_rank = label_dataframe["layerIdx"].map(dense_rank)

    # Center each layer's band. layerIdx 0 is the finest layer, so invert the
    # rank to give the coarsest layer (highest layerIdx) the highest priority.
    inverted_rank = (n_layers - 1) - layer_rank
    base = priority_range - (inverted_rank + 0.5) * step

    # Keep the size tiebreaker within (-step/4, step/4) so layers never overlap.
    size = label_dataframe["size"]
    size_min = size.min()
    size_max = size.max()
    if size_max > size_min:
        tiebreaker = ((size - size_min) / (size_max - size_min) - 0.5) * (step / 2.0)
    else:
        tiebreaker = 0.0

    label_dataframe["collision_priority"] = base + tiebreaker
    return label_dataframe


def compute_label_scaling(label_dataframe, min_fontsize, max_fontsize):
    """
    Compute label text size scaling.

    Parameters
    ----------
    label_dataframe : pd.DataFrame
        DataFrame containing label data with size column.
    min_fontsize : float
        Minimum font size.
    max_fontsize : float
        Maximum font size.

    Returns
    -------
    pd.DataFrame
        Updated label dataframe with scaled sizes.
    """
    label_dataframe = label_dataframe.copy()
    size_range = label_dataframe["size"].max() - label_dataframe["size"].min()
    if size_range > 0:
        label_dataframe["size"] = (
            label_dataframe["size"] - label_dataframe["size"].min()
        ) * ((max_fontsize - min_fontsize) / size_range) + min_fontsize
    else:
        label_dataframe["size"] = (max_fontsize + min_fontsize) / 2.0
    return label_dataframe


def get_style_config(darkmode, text_outline_color="#eeeeeedd"):
    """
    Get style configuration based on darkmode setting.

    Parameters
    ----------
    darkmode : bool
        Whether darkmode is enabled.
    text_outline_color : str
        Text outline color (will be adjusted for darkmode).

    Returns
    -------
    dict
        Style configuration dictionary.
    """
    if darkmode and text_outline_color == "#eeeeeedd":
        text_outline_color = "#111111dd"

    return {
        "point_outline_color": [250, 250, 250, 128] if not darkmode else [5, 5, 5, 128],
        "text_background_color": [255, 255, 255, 64] if not darkmode else [0, 0, 0, 64],
        "title_font_color": "#000000" if not darkmode else "#ffffff",
        "sub_title_font_color": "#777777",
        "title_background": "#ffffffaa" if not darkmode else "#1c1c1ccc",
        "shadow_color": "#aaaaaa44" if not darkmode else "#00000044",
        "input_background": "#ffffffdd" if not darkmode else "#000000dd",
        "input_border": "#ddddddff" if not darkmode else "#222222ff",
        "page_background_color": "#ffffff" if not darkmode else "#000000",
        "text_outline_color": text_outline_color,
    }


# Generic families and CSS-wide keywords, which must not be quoted.
_CSS_GENERIC_FONT_FAMILIES = {
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui",
    "ui-serif", "ui-sans-serif", "ui-monospace", "ui-rounded", "emoji", "math",
    "fangsong", "inherit", "initial", "unset", "revert", "revert-layer",
}


def get_widget_theme(style_config, font_family, widget_theme=None):
    """Theme settings shared by all widgets, as CSS custom properties.

    Every widget style refers to these properties (``--dmp-text-color`` and so
    on), so widgets match each other and the plot, in light or dark mode.

    Parameters
    ----------
    style_config : dict
        The plot's style configuration, from :func:`get_style_config`.
    font_family : str
        The plot's font family.
    widget_theme : dict or None
        Overrides of the default settings, keyed by setting name (see
        ``render_html``); values are CSS values.

    Returns
    -------
    dict
        CSS custom property names (``"--dmp-..."``) mapped to their values.
    """
    if (
        "," not in font_family
        and not font_family.strip().startswith(("'", '"'))
        and font_family.strip().lower() not in _CSS_GENERIC_FONT_FAMILIES
    ):
        # Quoted, so names such as "Source Sans 3" are valid CSS.
        font_family = f'"{font_family}"'
    theme = {
        "font_family": font_family,
        "text_color": style_config["title_font_color"],
        "text_muted_color": style_config["sub_title_font_color"],
        "panel_background": style_config["title_background"],
        "panel_background_opaque": _more_opaque(style_config["title_background"]),
        "panel_blur": "3px",
        "panel_shadow": f"2px 3px 10px {style_config['shadow_color']}",
        "panel_radius": "16px",
        "panel_padding": "12px",
        "panel_margin": "8px 16px",
        "input_background": style_config["input_background"],
        "input_border": "2px inset #77777744",
        "input_focus_border": "2px inset #555555",
        "control_border": "1px solid #aaaaaa77",
        "control_radius": "8px",
        "hover_background": "#77777744",
        "divider": "1px solid #aaaaaa44",
        "accent_color": "#3ba5e7",
        "accent_text_color": "#ffffff",
        "danger_color": "#e15759",
        "heading_weight": "600",
        "heading_font_size": "1.1em",
        "small_font_size": "0.8em",
        "chart_font_size": "0.625em",
        "space": "8px",
    }
    if widget_theme:
        unknown = sorted(set(widget_theme) - set(theme))
        if unknown:
            raise ValueError(
                f"Unknown widget_theme setting(s): {', '.join(unknown)}. "
                f"Valid settings are: {', '.join(theme)}."
            )
        overrides = {
            key: str(value) for key, value in widget_theme.items() if value is not None
        }
        if "panel_background" in overrides and "panel_background_opaque" not in overrides:
            overrides["panel_background_opaque"] = _more_opaque(
                overrides["panel_background"]
            )
        theme.update(overrides)
    return {f"--dmp-{key.replace('_', '-')}": value for key, value in theme.items()}


def _more_opaque(color):
    """A #rrggbbaa (or #rrggbb) colour with alpha ee; other colours unchanged."""
    if re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", color):
        return color[:7] + "ee"
    return color


def get_label_text_color(color_label_text, darkmode):
    """
    Get label text color configuration.

    Parameters
    ----------
    color_label_text : bool
        Whether to color label text based on cluster color.
    darkmode : bool
        Whether darkmode is enabled.

    Returns
    -------
    str or list
        Label text color (JS expression or RGBA list).
    """
    if color_label_text:
        return "d => [d.r, d.g, d.b]"
    else:
        return [0, 0, 0, 255] if not darkmode else [255, 255, 255, 255]


def prepare_hover_data(
    point_dataframe,
    extra_point_data,
    hover_text_html_template,
    on_click,
    topic_tree_kwds,
):
    """
    Prepare hover data and tooltip/click handlers.

    Parameters
    ----------
    point_dataframe : pd.DataFrame
        Point data with optional hover_text column.
    extra_point_data : pd.DataFrame or None
        Additional point metadata.
    hover_text_html_template : str or None
        HTML template for hover tooltip.
    on_click : str or None
        JavaScript click handler.
    topic_tree_kwds : dict
        Topic tree keywords.

    Returns
    -------
    dict
        Dictionary with hover_data, get_tooltip, on_click, and topic_tree_kwds.
    """
    topic_tree_kwds = topic_tree_kwds.copy()

    if "hover_text" in point_dataframe.columns:
        hover_data = point_dataframe[["hover_text"]].copy()
        if extra_point_data is not None:
            assert extra_point_data.shape[0] == point_dataframe.shape[0], (
                "If `extra_point_data` is provided, it must have the same number of rows as "
                "`point_dataframe`."
            )
            # Rows correspond by position, whatever the indices are.
            hover_data = pd.concat(
                [hover_data, extra_point_data.set_axis(hover_data.index, axis=0)],
                axis=1,
            )
    elif extra_point_data is not None:
        hover_data = extra_point_data.copy()
    else:
        return {
            "hover_data": pd.DataFrame(columns=("hover_text",)),
            "get_tooltip": "null",
            "on_click": on_click,
            "topic_tree_kwds": topic_tree_kwds,
        }

    if hover_text_html_template is not None and extra_point_data is not None:
        # Missing values are shown as nothing, rather than as "null".
        tooltip_replacements = FormattingDict(
            **{
                str(name): f"${{{_js_member('hoverData', name)}[index] ?? ''}}"
                for name in hover_data.columns
            }
        )
        get_tooltip = (
            '({index, picked, layer}) => picked ? {"html": `'
            + hover_text_html_template.format_map(tooltip_replacements)
            + "`} : null"
        )
    elif "hover_text" in point_dataframe.columns:
        get_tooltip = "({index}) => hoverData.hover_text[index]"
    else:
        get_tooltip = "null"

    if on_click is not None:
        replacements = FormattingDict(
            **{
                str(name): f"${{{_js_member('hoverData', name)}[index]}}"
                for name in hover_data.columns
            }
        )
        on_click = (
            "({index, picked, layer}, event) => { if (picked) {"
            + on_click.format_map(replacements)
            + " } }"
        )

    if topic_tree_kwds.get("button_on_click") is not None:
        topic_tree_kwds["button_on_click"] = topic_tree_kwds[
            "button_on_click"
        ].format_map(
            FormattingDict(
                **{
                    str(name): topic_tree_column_js(name) for name in hover_data.columns
                }
            )
        )

    return {
        "hover_data": hover_data,
        "get_tooltip": get_tooltip,
        "on_click": on_click,
        "topic_tree_kwds": topic_tree_kwds,
    }


def prepare_edge_bundle_data(point_dataframe, edge_bundle_keywords):
    """
    Prepare edge bundle data for visualization.

    Parameters
    ----------
    point_dataframe : pd.DataFrame
        Point data with x, y, r, g, b columns.
    edge_bundle_keywords : dict
        Keywords for edge bundling algorithm.

    Returns
    -------
    pd.DataFrame
        Edge data with x1, y1, x2, y2, r, g, b columns.
    """
    from datamapplot.edge_bundling import bundle_edges

    data_map_coords = point_dataframe[["x", "y"]].values
    color_list = point_dataframe[["r", "g", "b"]].values
    lines, colors = bundle_edges(
        data_map_coords, color_list, rgb_colors=True, **edge_bundle_keywords
    )
    return pd.DataFrame(
        {
            "x1": lines[:, 0],
            "y1": lines[:, 1],
            "x2": lines[:, 2],
            "y2": lines[:, 3],
            "r": colors[:, 0].astype(np.uint8),
            "g": colors[:, 1].astype(np.uint8),
            "b": colors[:, 2].astype(np.uint8),
        }
    )


def prepare_histogram_data(
    histogram_data,
    histogram_n_bins,
    histogram_group_datetime_by,
    histogram_range,
):
    """
    Prepare histogram bin and index data.

    Parameters
    ----------
    histogram_data : pd.Series
        Data to histogram.
    histogram_n_bins : int
        Number of bins.
    histogram_group_datetime_by : str or None
        Datetime grouping unit.
    histogram_range : tuple or None
        Histogram range.

    Returns
    -------
    tuple
        (bin_data, index_data) DataFrames.
    """
    from datamapplot.histograms import (
        generate_bins_from_categorical_data,
        generate_bins_from_numeric_data,
        generate_bins_from_temporal_data,
    )

    if is_bool_dtype(histogram_data.dtype):
        histogram_data = histogram_data.map(str, na_action="ignore")

    if isinstance(histogram_data.dtype, pd.CategoricalDtype):
        return generate_bins_from_categorical_data(
            histogram_data, histogram_n_bins, histogram_range
        )
    elif is_string_dtype(histogram_data.dtype):
        return generate_bins_from_categorical_data(
            histogram_data, histogram_n_bins, histogram_range
        )
    elif is_datetime64_any_dtype(histogram_data.dtype):
        if histogram_group_datetime_by is not None:
            return generate_bins_from_temporal_data(
                histogram_data, histogram_group_datetime_by, histogram_range
            )
        else:
            return generate_bins_from_numeric_data(
                histogram_data, histogram_n_bins, histogram_range
            )
    else:
        return generate_bins_from_numeric_data(
            histogram_data, histogram_n_bins, histogram_range
        )


def prepare_colormap_data(
    point_dataframe,
    colormap_rawdata,
    colormap_metadata,
    colormaps,
    cluster_layer_colormaps,
    label_layers,
    cluster_colormap,
    noise_color,
):
    """
    Prepare colormap data for the visualization.

    Parameters
    ----------
    point_dataframe : pd.DataFrame
        Point data with r, g, b columns.
    colormap_rawdata : list or None
        Raw colormap data arrays.
    colormap_metadata : list or None
        Colormap metadata dictionaries.
    colormaps : dict or None
        Simple colormaps dictionary.
    cluster_layer_colormaps : bool
        Whether to use per-layer cluster colormaps.
    label_layers : list or None
        Label layer data.
    cluster_colormap : list or None
        Cluster colormap colors.
    noise_color : str
        Color for noise/unlabelled points.

    Returns
    -------
    tuple
        (color_metadata, color_data, enable_colormap_selector, colormap_rawdata)
    """
    if colormap_rawdata is not None and colormap_metadata is not None:
        # The per-layer colormaps are added to copies, not to the caller's lists.
        colormap_rawdata = list(colormap_rawdata)
        colormap_metadata = list(colormap_metadata)
        jch_colors = cspace_convert(
            point_dataframe[["r", "g", "b"]].values / 255, "sRGB1", "JCh"
        )
        cielab_colors = cspace_convert(
            jch_colors[jch_colors.T[1] > 20], "JCh", "CAM02-UCS"
        )
        n_swatches = (
            np.max([colormap.get("n_colors", 5) for colormap in colormap_metadata])
            if len(colormap_metadata) > 0
            else 5
        )
        if len(cielab_colors) > 0:
            quantizer = KMeans(n_clusters=n_swatches, random_state=0, n_init=1).fit(
                cielab_colors
            )
            cluster_colors = [
                rgb2hex(c)
                for c in np.clip(
                    cspace_convert(quantizer.cluster_centers_, "CAM02-UCS", "sRGB1"),
                    0,
                    1,
                )
            ]
        else:
            cluster_colors = [noise_color] * n_swatches
        if cluster_layer_colormaps:
            if label_layers is None or cluster_colormap is None:
                raise ValueError(
                    "If using cluster_layer_colormaps label_layers and cluster_colormap must be provided"
                )
            layer_color_metadata, layer_color_data = per_layer_cluster_colormaps(
                label_layers, cluster_colormap, n_swatches
            )
            colormap_metadata[0:0] = layer_color_metadata
            colormap_rawdata[0:0] = layer_color_data
        color_metadata, color_data = build_colormap_data(
            colormap_rawdata, colormap_metadata, cluster_colors
        )
        return color_metadata, color_data, True, colormap_rawdata
    elif colormaps is not None or cluster_layer_colormaps:
        # cluster_layer_colormaps also works on its own, without other colormaps
        colormaps = colormaps if colormaps is not None else {}
        colormap_metadata = default_colormap_options(colormaps)
        colormap_rawdata = list(colormaps.values())
        cielab_colors = cspace_convert(
            point_dataframe[["r", "g", "b"]].values / 255, "sRGB1", "CAM02-UCS"
        )
        quantizer = KMeans(n_clusters=5, random_state=0, n_init=1).fit(cielab_colors)
        cluster_colors = [
            rgb2hex(c)
            for c in np.clip(
                cspace_convert(quantizer.cluster_centers_, "CAM02-UCS", "sRGB1"), 0, 1
            )
        ]
        if cluster_layer_colormaps:
            if label_layers is None or cluster_colormap is None:
                raise ValueError(
                    "If using cluster_layer_colormaps label_layers and cluster_colormap must be provided"
                )
            layer_color_metadata, layer_color_data = per_layer_cluster_colormaps(
                label_layers, cluster_colormap, 5
            )
            colormap_metadata[0:0] = layer_color_metadata
            colormap_rawdata[0:0] = layer_color_data
        color_metadata, color_data = build_colormap_data(
            colormap_rawdata, colormap_metadata, cluster_colors
        )
        return color_metadata, color_data, True, colormap_rawdata
    else:
        return None, None, False, None


def encode_inline_data(
    point_data,
    hover_data,
    label_dataframe,
    enable_histogram,
    bin_data,
    index_data,
    enable_colormap_selector,
    color_data,
    edge_bundle,
    edge_data,
):
    """
    Encode data for inline HTML embedding.

    Parameters
    ----------
    point_data : pd.DataFrame
        Point data to encode.
    hover_data : pd.DataFrame
        Hover/metadata to encode.
    label_dataframe : pd.DataFrame
        Label data to encode.
    enable_histogram : bool
        Whether histogram is enabled.
    bin_data : pd.DataFrame or None
        Histogram bin data.
    index_data : pd.Series or None
        Histogram index data.
    enable_colormap_selector : bool
        Whether colormap selector is enabled.
    color_data : pd.DataFrame or None
        Color data.
    edge_bundle : bool
        Whether edge bundling is enabled.
    edge_data : pd.DataFrame or None
        Edge data.

    Returns
    -------
    dict
        Dictionary of base64-encoded data strings.
    """
    buffer = io.BytesIO()
    point_data.to_feather(buffer, compression="uncompressed")
    buffer.seek(0)
    arrow_bytes = buffer.read()
    gzipped_bytes = gzip.compress(arrow_bytes)
    base64_point_data = base64.b64encode(gzipped_bytes).decode()

    (json_bytes,) = metadata_to_json(hover_data)
    gzipped_bytes = gzip.compress(json_bytes)
    base64_hover_data = base64.b64encode(gzipped_bytes).decode()

    label_data_json = label_dataframe.to_json(orient="records")
    gzipped_label_data = gzip.compress(bytes(label_data_json, "utf-8"))
    base64_label_data = base64.b64encode(gzipped_label_data).decode()

    if enable_histogram:
        json_bytes = bin_data.to_json(
            orient="records", date_format="iso", date_unit="s"
        ).encode()
        gzipped_bytes = gzip.compress(json_bytes)
        base64_histogram_bin_data = base64.b64encode(gzipped_bytes).decode()
        buffer = io.BytesIO()
        index_data.to_frame().to_feather(buffer, compression="uncompressed")
        buffer.seek(0)
        arrow_bytes = buffer.read()
        gzipped_bytes = gzip.compress(arrow_bytes)
        base64_histogram_index_data = base64.b64encode(gzipped_bytes).decode()
    else:
        base64_histogram_bin_data = None
        base64_histogram_index_data = None

    if enable_colormap_selector:
        buffer = io.BytesIO()
        color_data.to_feather(buffer, compression="uncompressed")
        buffer.seek(0)
        arrow_bytes = buffer.read()
        gzipped_bytes = gzip.compress(arrow_bytes)
        base64_color_data = base64.b64encode(gzipped_bytes).decode()
    else:
        base64_color_data = None

    if edge_bundle:
        buffer = io.BytesIO()
        edge_data.to_feather(buffer, compression="uncompressed")
        buffer.seek(0)
        arrow_bytes = buffer.read()
        gzipped_bytes = gzip.compress(arrow_bytes)
        base64_edge_data = base64.b64encode(gzipped_bytes).decode()
    else:
        base64_edge_data = None

    return {
        "base64_point_data": base64_point_data,
        "base64_hover_data": base64_hover_data,
        "base64_label_data": base64_label_data,
        "base64_histogram_bin_data": base64_histogram_bin_data,
        "base64_histogram_index_data": base64_histogram_index_data,
        "base64_color_data": base64_color_data,
        "base64_edge_data": base64_edge_data,
        "file_prefix": None,
        "html_file_prefix": None,
        "n_chunks": 0,
    }


def write_offline_data(
    point_data,
    hover_data,
    label_dataframe,
    enable_histogram,
    bin_data,
    index_data,
    enable_colormap_selector,
    color_data,
    edge_bundle,
    edge_data,
    offline_data_path,
    offline_data_prefix,
    offline_data_chunk_size,
):
    """
    Write data to offline files.

    Parameters
    ----------
    point_data : pd.DataFrame
        Point data to write.
    hover_data : pd.DataFrame
        Hover/metadata to write.
    label_dataframe : pd.DataFrame
        Label data to write.
    enable_histogram : bool
        Whether histogram is enabled.
    bin_data : pd.DataFrame or None
        Histogram bin data.
    index_data : pd.Series or None
        Histogram index data.
    enable_colormap_selector : bool
        Whether colormap selector is enabled.
    color_data : pd.DataFrame or None
        Color data.
    edge_bundle : bool
        Whether edge bundling is enabled.
    edge_data : pd.DataFrame or None
        Edge data.
    offline_data_path : str or Path or None
        Path for offline data files.
    offline_data_prefix : str or None
        Prefix for offline data files (deprecated).
    offline_data_chunk_size : int
        Chunk size for splitting data.

    Returns
    -------
    dict
        Dictionary with file_prefix, html_file_prefix, n_chunks, and empty base64 strings.
    """
    # Handle offline_data_path with backward compatibility
    if offline_data_path is not None:
        # Convert to Path object for easier handling
        data_path = Path(offline_data_path)

        # Create directory if it doesn't exist
        if data_path.suffix:  # If user provided a file with extension, use parent dir
            data_dir = data_path.parent
            base_name = data_path.stem
            file_prefix = str(data_path.with_suffix(""))
        else:  # User provided directory/basename
            data_dir = data_path.parent if data_path.parent != Path(".") else Path(".")
            base_name = data_path.name
            file_prefix = str(data_path)

        # Ensure directory exists
        data_dir.mkdir(parents=True, exist_ok=True)

        # For HTML references, we need just the basename
        html_file_prefix = base_name
    else:
        # Backward compatibility: use offline_data_prefix
        file_prefix = (
            offline_data_prefix if offline_data_prefix is not None else "datamapplot"
        )
        html_file_prefix = file_prefix

    n_chunks = (point_data.shape[0] // offline_data_chunk_size) + 1

    metadata_chunks = metadata_to_json(hover_data, offline_data_chunk_size, n_chunks)
    for i, metadata_chunk in enumerate(metadata_chunks):
        chunk_start = i * offline_data_chunk_size
        chunk_end = min((i + 1) * offline_data_chunk_size, point_data.shape[0])
        with gzip.open(f"{file_prefix}_point_data_{i}.zip", "wb") as f:
            point_data[chunk_start:chunk_end].to_feather(f, compression="uncompressed")
        with gzip.open(f"{file_prefix}_meta_data_{i}.zip", "wb") as f:
            f.write(metadata_chunk)
        if enable_colormap_selector:
            with gzip.open(f"{file_prefix}_color_data_{i}.zip", "wb") as f:
                color_data[chunk_start:chunk_end].to_feather(
                    f, compression="uncompressed"
                )

    label_data_json = label_dataframe.to_json(path_or_buf=None, orient="records")
    with gzip.open(f"{file_prefix}_label_data.zip", "wb") as f:
        f.write(bytes(label_data_json, "utf-8"))

    if enable_histogram:
        with gzip.open(f"{file_prefix}_histogram_bin_data.zip", "wb") as f:
            f.write(
                bin_data.to_json(
                    orient="records", date_format="iso", date_unit="s"
                ).encode()
            )
        with gzip.open(f"{file_prefix}_histogram_index_data.zip", "wb") as f:
            index_data.to_frame().to_feather(f, compression="uncompressed")

    if edge_bundle:
        edge_data_json = edge_data.to_json(path_or_buf=None, orient="records")
        with gzip.open(f"{file_prefix}_edge_data.zip", "wb") as f:
            f.write(bytes(edge_data_json, "utf-8"))

    return {
        "base64_point_data": "",
        "base64_hover_data": "",
        "base64_label_data": "",
        "base64_histogram_bin_data": "",
        "base64_histogram_index_data": "",
        "base64_color_data": "",
        "base64_edge_data": "",
        "file_prefix": file_prefix,
        "html_file_prefix": html_file_prefix,
        "n_chunks": n_chunks,
    }


def prepare_selection_handler(
    selection_handler, custom_html, custom_js, custom_css, context=None
):
    """
    Process selection handler and merge its HTML/JS/CSS with custom content.

    Parameters
    ----------
    selection_handler : SelectionHandlerBase or Iterable or None
        Selection handler(s) to process.
    custom_html : str or None
        Existing custom HTML.
    custom_js : str or None
        Existing custom JavaScript.
    custom_css : str or None
        Existing custom CSS.
    context : WidgetContext or None
        The contents of the plot, for the handlers to check their options against.

    Returns
    -------
    tuple
        (custom_html, custom_js, custom_css, handler_widgets) with handler
        content merged.  ``handler_widgets`` is a list of widget instances
        owned by the handlers (may be empty).
    """
    handler_widgets = []

    if selection_handler is None:
        return custom_html, custom_js, custom_css, handler_widgets

    def _process_one(handler):
        nonlocal custom_html, custom_js, custom_css
        if context is not None and hasattr(handler, "prepare"):
            handler.prepare(context)
        # With several handlers of one kind, ids get a suffix as in the panel.
        panel = next(iter(getattr(handler, "widgets", [])), None)
        scope = getattr(panel, "scope_ids", lambda text: text)

        if custom_html is None:
            custom_html = scope(handler.html)
        else:
            custom_html += scope(handler.html)

        # Each handler's script gets its own block, so handlers can share
        # top-level names, and one failing handler does not stop the others.
        script = (
            "\ntry {\n" + scope(handler.javascript) + "\n} catch (error) {\n"
            f"  console.error({json.dumps(type(handler).__name__ + ' failed to initialise:')}, error);\n"
            "}\n"
        )
        if custom_js is None:
            custom_js = script
        else:
            custom_js += script

        if custom_css is None:
            custom_css = scope(handler.css)
        else:
            custom_css += scope(handler.css)

        # Collect any widgets owned by this handler
        if hasattr(handler, "widgets"):
            handler_widgets.extend(handler.widgets)

    if isinstance(selection_handler, Iterable) and not isinstance(
        selection_handler, SelectionHandlerBase
    ):
        for handler in selection_handler:
            _process_one(handler)
    elif isinstance(selection_handler, SelectionHandlerBase):
        _process_one(selection_handler)
    else:
        raise ValueError(
            "selection_handler must be an instance of SelectionHandlerBase or an iterable of SelectionHandlerBase instances"
        )

    return custom_html, custom_js, custom_css, handler_widgets


def prepare_dynamic_tooltip(dynamic_tooltip):
    """
    Prepare dynamic tooltip configuration.

    Parameters
    ----------
    dynamic_tooltip : dict or None
        Dynamic tooltip configuration.

    Returns
    -------
    dict
        Tooltip configuration dictionary.
    """
    if dynamic_tooltip is not None:
        return {
            "enable_dynamic_tooltip": True,
            "tooltip_identifier_js": dynamic_tooltip.get("identifier_js", None),
            "tooltip_fetch_js": dynamic_tooltip["fetch_js"],
            "tooltip_format_js": dynamic_tooltip["format_js"],
            "tooltip_loading_js": dynamic_tooltip["loading_js"],
            "tooltip_error_js": dynamic_tooltip["error_js"],
        }
    else:
        return {
            "enable_dynamic_tooltip": False,
            "tooltip_identifier_js": None,
            "tooltip_fetch_js": None,
            "tooltip_format_js": None,
            "tooltip_loading_js": None,
            "tooltip_error_js": None,
        }


def url_to_base64_img(url):
    """
    Convert an image URL to a base64-encoded data URI.

    Parameters
    ----------
    url : str
        URL of the image to convert.

    Returns
    -------
    str or None
        Base64 data URI string, or None if conversion fails.
    """
    try:
        # Download the image.
        # The requests library doesn't support the file scheme so use urllib.
        with urlopen(url, timeout=10) as response:
            data = response.read()
            content_type = response.info().get_content_type()
    except HTTPError as e:
        print(f"Error downloading image {url}: HTTP error {e.code} {e.reason}")
        return None
    except URLError as e:
        print(f"Error downloading image {url}: Network error {e.reason}")
        return None

    # Determine the image type from the response content type.
    if not content_type.startswith("image/"):
        print(f"URL {url} has content type {content_type} not image")
        return None

    # Convert the image data to base64.
    image_data = base64.b64encode(data).decode("utf-8")

    # Create the complete data URI.
    return f"data:{content_type};base64,{image_data}"


# =============================================================================
# Offline Mode and Font Handling
# =============================================================================


def prepare_offline_mode_data(
    offline_mode,
    offline_mode_js_data_file,
    offline_mode_font_data_file,
    js_dependency_urls=None,
    css_dependency_urls=None,
):
    """
    Prepare offline mode data by loading cached JS, CSS, and font files.

    Parameters
    ----------
    offline_mode : bool
        Whether offline mode is enabled.
    offline_mode_js_data_file : str or Path or None
        Path to the cached JS data file.
    offline_mode_font_data_file : str or Path or None
        Path to the cached font data file.
    js_dependency_urls : list of str, optional
        The JavaScript dependency URLs this plot requires. When given, the
        cache is checked for them and an ``OfflineCacheError`` is raised if any
        are missing.
    css_dependency_urls : list of str, optional
        The CSS dependency URLs this plot requires. When given, the cache is
        checked for them and a warning is issued if any are missing.

    Returns
    -------
    dict
        Dictionary with 'offline_mode_data', 'offline_mode_css_data', and
        'offline_mode_font_data_file' keys.

    Raises
    ------
    OfflineCacheError
        If ``js_dependency_urls`` is given and the cache is missing any of them.
    """
    import platformdirs
    from datamapplot import offline_mode_caching

    if not offline_mode:
        return {
            "offline_mode_data": None,
            "offline_mode_css_data": None,
            "offline_mode_font_data_file": None,
        }

    # Load JS cache
    if offline_mode_js_data_file is None:
        data_directory = platformdirs.user_data_dir("datamapplot")
        offline_mode_js_data_file = Path(data_directory) / "datamapplot_js_encoded.json"
        if not offline_mode_js_data_file.is_file():
            offline_mode_caching.cache_js_files()
        with offline_mode_js_data_file.open("r") as f:
            offline_mode_data = json.load(f)
    else:
        with open(offline_mode_js_data_file, "r") as f:
            offline_mode_data = json.load(f)

    # Fail here rather than emitting a plot that hangs on its loading screen.
    # This runs before the CSS cache is touched, since a missing CSS cache
    # triggers a network fetch that has nothing useful to say about this.
    if js_dependency_urls is not None:
        offline_mode_caching.check_js_cache_coverage(
            offline_mode_data,
            js_dependency_urls,
            cache_file=offline_mode_js_data_file,
        )

    # Load CSS cache
    data_directory = platformdirs.user_data_dir("datamapplot")
    offline_mode_css_data_file = Path(data_directory) / "datamapplot_css_encoded.json"
    if not offline_mode_css_data_file.is_file():
        offline_mode_caching.cache_css_files()
    with offline_mode_css_data_file.open("r") as f:
        offline_mode_css_data_encoded = json.load(f)

    if css_dependency_urls is not None:
        offline_mode_caching.check_css_cache_coverage(
            offline_mode_css_data_encoded,
            css_dependency_urls,
            cache_file=offline_mode_css_data_file,
        )

    # Decode the base64 CSS content for direct embedding in <style> tags
    offline_mode_css_data = {}
    for url, css_info in offline_mode_css_data_encoded.items():
        offline_mode_css_data[url] = {
            "name": css_info["name"],
            "decoded_content": base64.b64decode(css_info["encoded_content"]).decode(
                "utf-8"
            ),
        }

    # Check for fonts
    if offline_mode_font_data_file is None:
        data_directory = platformdirs.user_data_dir("datamapplot")
        offline_mode_font_data_file = (
            Path(data_directory) / "datamapplot_fonts_encoded.json"
        )
        if not offline_mode_font_data_file.is_file():
            offline_mode_caching.cache_fonts()

    return {
        "offline_mode_data": offline_mode_data,
        "offline_mode_css_data": offline_mode_css_data,
        "offline_mode_font_data_file": offline_mode_font_data_file,
    }


def prepare_fonts(
    font_family,
    tooltip_font_family,
    other_font_families,
    offline_mode,
    offline_mode_font_data_file,
    label_font_weights=None,
):
    """
    Prepare font data for embedding in HTML.

    Parameters
    ----------
    font_family : str
        The main font family name.
    tooltip_font_family : str or None
        The tooltip font family name.
    offline_mode : bool
        Whether offline mode is enabled.
    offline_mode_font_data_file : str or Path or None
        Path to the cached font data file.
    label_font_weights : list of int or None
        Additional weights to request from the Google Fonts CSS2 stylesheet.

    Returns
    -------
    dict
        Dictionary with 'api_fontname', 'font_data', and 'api_tooltip_fontname' keys.
    """
    import requests

    api_fontname = font_family.replace(" ", "+")
    font_data = get_google_font_for_embedding(
        font_family,
        offline_mode=offline_mode,
        offline_font_file=offline_mode_font_data_file if offline_mode else None,
    )
    if font_data == "":
        api_fontname = None
    elif label_font_weights and not offline_mode:
        # Avoid loading a second copy of a face already in the embedded CSS.
        embedded = {int(w) for w in re.findall(r"font-weight:\s*(\d+)\s*;", font_data)}
        additional = sorted(set(label_font_weights) - embedded)
        if additional:
            api_fontname += ":wght@" + ";".join(map(str, additional))

    if tooltip_font_family is not None:
        api_tooltip_fontname = tooltip_font_family.replace(" ", "+")
        if offline_mode:
            # Resolve from the cache alone; probing Google Fonts here would
            # defeat the point of offline mode. Mirrors the main font above:
            # an unavailable font drops the Google Fonts <link> from the output.
            tooltip_font_data = get_google_font_for_embedding(
                tooltip_font_family,
                offline_mode=True,
                offline_font_file=offline_mode_font_data_file,
            )
            if tooltip_font_data == "":
                api_tooltip_fontname = None
            else:
                font_data += tooltip_font_data
        else:
            resp = requests.get(
                f"https://fonts.googleapis.com/css?family={api_tooltip_fontname}",
                timeout=30,
            )
            if not resp.ok:
                api_tooltip_fontname = None
            else:
                font_data += get_google_font_for_embedding(
                    tooltip_font_family,
                    offline_mode=False,
                    offline_font_file=None,
                )
    else:
        api_tooltip_fontname = None

    for other_font_family in other_font_families:
        font_data += get_google_font_for_embedding(
            other_font_family,
            offline_mode=offline_mode,
            offline_font_file=offline_mode_font_data_file if offline_mode else None,
        )

    return {
        "api_fontname": api_fontname,
        "font_data": font_data,
        "api_tooltip_fontname": api_tooltip_fontname,
    }


def prepare_logo(logo, offline_mode):
    """
    Prepare logo for embedding in HTML.

    Parameters
    ----------
    logo : str or None
        URL of the logo image.
    offline_mode : bool
        Whether offline mode is enabled.

    Returns
    -------
    str or None
        Processed logo URL or base64 data URI.

    Raises
    ------
    ValueError
        If logo URL has no scheme.
    """
    if logo is None:
        return None

    scheme = urlparse(logo).scheme
    if not scheme:
        raise ValueError(
            f"No scheme supplied for logo URL. Perhaps you meant https://{logo}?"
        )
    elif offline_mode or scheme == "file":
        # Store the image inline as a base64 URI.
        return url_to_base64_img(logo)

    return logo
