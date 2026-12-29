"""A page for testing how widgets behave, rather than how they look.

It has two of every widget that makes sense twice, and metadata that is awkward
to handle: missing values, dates, numbers where text is expected, and HTML. The
Playwright spec ``tests/widget_behaviour.spec.ts`` runs the checks of
``widget_checks.js`` in the page.

    python datamapplot/interactive_tests/widget_behaviour.py [OUTPUT_DIR]
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

import datamapplot
from datamapplot.selection_handlers import (
    CohereSummary,
    DataTable,
    DisplaySample,
    ExportSelection,
    Histogram,
    LLMSummary,
    Statistics,
    TagSelection,
    WordCloud,
)

INJECTION = '<img src=x onerror="window.injected = true">'


def behaviour_data(n=600):
    """A small data map: 6 clusters in 2 groups, and metadata by point."""
    rng = np.random.default_rng(0)
    cluster = np.arange(n) % 6
    data_map = np.c_[cluster % 3, cluster // 3] * 5 + rng.normal(scale=0.4, size=(n, 2))
    fine = np.array([f"Topic {i}" for i in cluster], dtype=object)
    fine[cluster == 5] = f"Topic 5 {INJECTION}"
    coarse = np.where(cluster < 3, "Group A", "Group B").astype(object)

    text = np.array(
        [f"Item {i} about topic {c}" for i, c in enumerate(cluster)], dtype=object
    )
    text[0] = None
    text[1] = f"Item 1 {INJECTION}"
    score = cluster * 10.0
    score[:6] = np.nan
    added = pd.Series(pd.Timestamp("2020-01-15") + pd.to_timedelta(cluster * 31, "D"))
    added[:6] = pd.NaT
    metadata = pd.DataFrame(
        {
            "code": np.arange(n) + 1000,
            "score": score,
            "added": added,
            "kind": np.where(
                cluster == 5, INJECTION, "kind-" + (cluster % 2).astype(str)
            ),
            "constant": 7,
        }
    )
    return data_map, [fine, coarse], text, metadata


def build_page(output_dir=".", **kwargs):
    """Write ``widget_behaviour.html`` to ``output_dir``; returns its path."""
    data_map, labels, hover_text, metadata = behaviour_data()
    # Two categories have the same colour.
    kind = np.array(["one", "two", "three"], dtype=object)[np.arange(len(data_map)) % 3]
    colormap_args = {
        "colormap_rawdata": [kind],
        "colormap_metadata": [
            {
                "field": "kind_color",
                "description": f"Kind {INJECTION}",
                "color_mapping": {
                    "one": "#ff0000",
                    "two": "#ff0000",
                    "three": "#0000ff",
                },
            }
        ],
    }
    plot = datamapplot.create_interactive_plot(
        data_map,
        *labels,
        hover_text=hover_text,
        extra_point_data=metadata,
        widgets=[
            datamapplot.TitleWidget(title="Widget behaviour", sub_title="A test page"),
            datamapplot.SearchWidget(),
            datamapplot.SearchWidget(search_field="code", location="top-right"),
            datamapplot.TopicTreeWidget(max_height="20vh"),
            datamapplot.TopicTreeWidget(max_height="20vh", location="top-right"),
            datamapplot.HistogramWidget(histogram_data=metadata["score"]),
            datamapplot.HistogramWidget(
                histogram_data=metadata["added"], histogram_group_datetime_by="month"
            ),
            datamapplot.LayerToggleWidget(location="drawer-left"),
            datamapplot.LayerToggleWidget(location="drawer-left"),
            datamapplot.SelectionControlWidget(location="drawer-right"),
            datamapplot.SelectionControlWidget(location="drawer-right"),
            datamapplot.ColormapSelectorWidget(**colormap_args),
            datamapplot.AnnotationWidget(
                location="drawer-left",
                initial_annotations=[
                    datamapplot.TextNote(INJECTION, data_map[0]),
                    datamapplot.Circle(data_map.mean(axis=0), 0.5, fill_opacity=0),
                ],
            ),
            datamapplot.AnnotationWidget(location="drawer-right"),
        ],
        selection_handler=[
            DisplaySample(n_samples=5),
            DisplaySample(n_samples=5),
            WordCloud(location="drawer-left", stop_words=[]),
            CohereSummary(location="drawer-right"),
            LLMSummary(
                location="drawer-right",
                providers=["openai", "anthropic"],
                default_provider="anthropic",
            ),
            TagSelection(location="drawer-left", tag_colors=["#123456"]),
            DataTable(),
            ExportSelection(location="drawer-right", export_format="csv"),
            Statistics(location="drawer-right", categorical_columns=["kind"]),
            Histogram(
                location="drawer-left",
                field=["score", "constant"],
                show_comparison=True,
            ),
        ],
        **kwargs,
    )
    path = Path(output_dir) / "widget_behaviour.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    plot.save(str(path))
    return path


if __name__ == "__main__":
    print(build_page(sys.argv[1] if len(sys.argv) > 1 else "."))
