"""A page for testing the options of widgets, other than their defaults.

It has the data of ``widget_behaviour.py``. The Playwright spec
``tests/widget_behaviour.spec.ts`` runs the checks of ``option_checks.js`` in it.

    python datamapplot/interactive_tests/widget_options.py [OUTPUT_DIR]
"""

import sys
from pathlib import Path

import numpy as np

import datamapplot
from datamapplot import Field

sys.path.insert(0, str(Path(__file__).parent))
from widget_behaviour import INJECTION, behaviour_data  # noqa: E402


def build_page(output_dir=".", **kwargs):
    """Write ``widget_options.html`` to ``output_dir``; returns its path."""
    data_map, labels, hover_text, metadata = behaviour_data()
    n = len(data_map)
    metadata["group"] = np.where(np.arange(n) % 6 < 3, "A", "B")
    metadata["link"] = [f'<a href="#{i}">{i}</a>' for i in range(n)]
    # Some points in no topic, below topics that have a name
    labels[0][:60] = "Unlabelled"
    plot = datamapplot.create_interactive_plot(
        data_map,
        *labels,
        hover_text=hover_text,
        extra_point_data=metadata,
        widgets=[
            datamapplot.SearchWidget(
                search_field=["hover_text", "code"],
                match="words",
                show_count=True,
                initial_query="topic 3",
            ),
            datamapplot.SearchWidget(
                match="regex",
                case_sensitive=True,
                min_length=3,
                show_count=True,
                show_filter_labels=False,
                zoom_to_results=True,
            ),
            datamapplot.TopicTreeWidget(
                initial_depth=2,
                sort_by="size",
                show_counts=True,
                hide_unlabelled=True,
                on_label_click="select",
                max_height="25vh",
            ),
            datamapplot.TopicTreeWidget(
                max_depth=1, sort_by="name", location="drawer-left"
            ),
            datamapplot.HistogramWidget(
                field=Field("score", label="Score", format=".0f"),
                color_by="kind",
                resizable=True,
            ),
            datamapplot.HistogramWidget(
                field="added",
                histogram_group_datetime_by="month",
                histogram_percent=True,
                histogram_tick_format="%d %b",
                histogram_initial_selection=("2020-04-01", "2020-05-31"),
            ),
            datamapplot.ColormapSelectorWidget(
                fields={
                    "kind": None,
                    Field("score", label="Points"): "plasma",
                    Field("added", label="Added on", format="%Y-%m-%d"): None,
                    "group": {"A": "#ff0000", "B": "#0000ff"},
                },
                colormaps={"Row": np.arange(n, dtype=float)},
                initial_colormap="kind",
            ),
            datamapplot.LegendWidget(
                legend_title=True,
                max_items=2,
                sort_by="count",
                show_counts=True,
                range_selection=True,
            ),
            datamapplot.SelectionControlWidget(
                groups={
                    "Few": [1, 2, 3],
                    INJECTION: np.arange(n) % 6 == 1,
                },
                group_colors={"Few": "#123456"},
                modes=["add", "subtract"],
                location="drawer-right",
            ),
            datamapplot.LayerToggleWidget(
                layers={"labels": "Names", "points": "Items"},
                heading="Show",
                location="drawer-right",
            ),
            datamapplot.MiniMapWidget(
                use_map_colors=True, highlight_selection=True, max_points=300
            ),
            datamapplot.LogoWidget(
                logo="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==",
                logo_width=20,
                link="https://example.com/?a=1&b=2",
                alt='A "logo"',
            ),
            datamapplot.RESTSearchWidget(
                "https://search.invalid/query",
                result_template="{title} by {author.name}",
                max_listed=2,
                no_results_text="Nothing there",
                error_text="Sorry: {error}",
                location="drawer-right",
            ),
        ],
        selection_handler=[
            datamapplot.selection_handlers.DisplaySample(
                n_samples=3,
                fields=[Field("added", format="%B"), Field("link", html=True)],
                template="<b>{code}</b> {kind} {added} {link}",
                location="drawer-left",
            ),
            datamapplot.selection_handlers.DisplaySample(
                n_samples=3,
                fields=["code", Field("score", label="Points", format=".1f")],
                zoom_on_click=True,
                location="drawer-left",
            ),
            datamapplot.selection_handlers.DataTable(
                columns=[
                    Field("code", label="Code"),
                    Field("added", label="Added on", format="%d.%m.%Y"),
                    Field("link", html=True),
                    "kind",
                ],
                sort_by=("code", "desc"),
                location="drawer-bottom",
            ),
            datamapplot.selection_handlers.Statistics(
                numeric_columns=[Field("score", label="Points", format=".3f")],
                categorical_columns=[Field("added", label="Year", format="%Y")],
                statistics=["median", "sum", "missing"],
                n_categories=2,
                show_text_stats=False,
                location="drawer-right",
            ),
            datamapplot.selection_handlers.ExportSelection(
                columns=[Field("code", label="Code"), "kind"],
                export_format="csv",
                location="drawer-right",
            ),
            datamapplot.selection_handlers.TagSelection(
                initial_tags={"Start": [0, 1], INJECTION: np.arange(n) % 6 == 2},
                allow_import=True,
                location="drawer-right",
            ),
            datamapplot.selection_handlers.Histogram(
                field=Field("added", label="Month added", format="%b"),
                available_fields=[Field("score", label="Points", format=".1f")],
                location="drawer-left",
            ),
            datamapplot.selection_handlers.WordCloud(
                field="group", width=200, height=100, location="drawer-left"
            ),
        ],
        **kwargs,
    )
    path = Path(output_dir) / "widget_options.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    plot.save(str(path))
    return path


if __name__ == "__main__":
    print(build_page(sys.argv[1] if len(sys.argv) > 1 else "."))
