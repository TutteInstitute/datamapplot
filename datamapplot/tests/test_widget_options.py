"""Options of widgets and selection handlers, as far as Python handles them.

How they behave on the page is tested by ``interactive_tests/option_checks.js``.
"""

import json
import re

import numpy as np
import pandas as pd
import pytest

from datamapplot import (
    ColormapSelectorWidget,
    Field,
    HistogramWidget,
    LayerToggleWidget,
    LegendWidget,
    LogoWidget,
    MiniMapWidget,
    SearchWidget,
    SelectionControlWidget,
    TopicTreeWidget,
    create_interactive_plot,
)
from datamapplot.fields import split_by_category
from datamapplot.selection_handlers import (
    DataTable,
    DisplaySample,
    ExportSelection,
    Histogram,
    Statistics,
    TagSelection,
    WordCloud,
)

N = 12


@pytest.fixture
def plot(pandas_datetimes):
    """Render a small plot with the given widgets; returns the HTML."""
    rng = np.random.default_rng(0)
    metadata = pd.DataFrame(
        {
            "year": np.arange(N) + 2000,
            "added": pd.date_range("2020-01-01", periods=N),
            "kind": ["a", "b", None] * 4,
            "text": [f"text {i}" for i in range(N)],
        }
    )

    def render(*widgets, **kwargs):
        return create_interactive_plot(
            rng.normal(size=(N, 2)),
            np.array(["A", "B"] * (N // 2)),
            hover_text=[f"point {i}" for i in range(N)],
            extra_point_data=metadata,
            widgets=list(widgets),
            **kwargs,
        )._html_str

    return render


def widget_data(page):
    return json.loads(re.search(r"const widgetData = (\{.*?\});\n", page).group(1))


def colormaps(page):
    (found,) = widget_data(page)["colormaps"].values()
    return {colormap["description"]: colormap for colormap in found}


@pytest.mark.parametrize(
    "create, message",
    [
        (lambda: SearchWidget(match="fuzzy"), "match"),
        (lambda: TopicTreeWidget(sort_by="colour"), "sort_by"),
        (lambda: TopicTreeWidget(on_label_click="open"), "on_label_click"),
        (lambda: TopicTreeWidget(initial_depth=0), "initial_depth"),
        (lambda: LegendWidget(sort_by="size"), "sort_by"),
        (lambda: SelectionControlWidget(modes=["toggle"]), "mode"),
        (lambda: SelectionControlWidget(modes=["add"], default_mode="replace"), "mode"),
        (lambda: SelectionControlWidget(group_colors={"x": "red"}), "group_colors"),
        (lambda: MiniMapWidget(max_points=0), "max_points"),
        (lambda: LayerToggleWidget(layers=["clouds"]), "clouds"),
        (lambda: Statistics(statistics=["mode"]), "mode"),
        (lambda: DataTable(sort_by=("year", "down")), "sort_by"),
        (lambda: DataTable(sort_by="year", sortable=False), "sortable"),
    ],
)
def test_invalid_options(create, message):
    with pytest.raises(ValueError, match=message):
        create()


@pytest.mark.parametrize(
    "widget",
    [
        SearchWidget(search_field=["hover_text", "nope"]),
        HistogramWidget(field="nope"),
        HistogramWidget(field="year", color_by="nope"),
        ColormapSelectorWidget(fields=["nope"]),
    ],
)
def test_widgets_check_columns(plot, widget):
    with pytest.raises(ValueError, match="no metadata column 'nope'"):
        plot(widget)


@pytest.mark.parametrize(
    "handler",
    [
        DisplaySample(fields=["nope"]),
        DisplaySample(template="<b>{nope}</b>"),
        WordCloud(field="nope"),
        DataTable(columns=[Field("nope", label="x")]),
        DataTable(sort_by="nope"),
        ExportSelection(columns=["nope"]),
        Statistics(numeric_columns=["nope"]),
        Histogram(field=Field("nope")),
        Histogram(available_fields=["nope"]),
    ],
)
def test_handlers_check_columns(plot, handler):
    with pytest.raises(ValueError, match="no metadata column 'nope'"):
        plot(selection_handler=handler)


def test_data_table_sorts_by_a_column_it_has(plot):
    with pytest.raises(ValueError, match="not among the columns"):
        plot(selection_handler=DataTable(columns=["kind"], sort_by="year"))
    plot(selection_handler=DataTable(columns=["kind"], sort_by=("index", "desc")))


def test_formats_need_d3(plot):
    url = "/d3@latest/dist/d3.min.js"
    field = Field("year", format="d")
    assert any(url in d for d in DisplaySample(fields=field).dependencies)
    assert any(url in d for d in Statistics(numeric_columns=[field]).dependencies)
    assert not any(url in d for d in Statistics().dependencies)


def test_defaults_ask_for_nothing_new(plot):
    """Without options, handlers show what they did before."""
    assert Statistics().statistics == ["mean", "median", "std", "min", "max"]
    assert "load-tags" not in TagSelection().widgets[0].html
    assert 'const [mainField, ...otherFields] = ["hover_text"]' in (
        DisplaySample().javascript
    )


# ---- Groups and tags


def test_groups_from_masks_and_indices(plot):
    page = plot(
        SelectionControlWidget(
            groups={"mask": np.arange(N) < 2, "indices": [5, 3, 3], "none": []},
            group_colors={"mask": "red"},
        )
    )
    groups = widget_data(page)["widgets"]["selection-control"]["groups"]
    assert [group["indices"] for group in groups] == [[0, 1], [3, 5], []]
    assert [group["color"] for group in groups] == ["red", None, None]


@pytest.mark.parametrize(
    "members, error",
    [
        ([True, False], ValueError),
        ([N], ValueError),
        ([-1], ValueError),
        (["a"], TypeError),
        ([0.5], TypeError),
    ],
)
def test_invalid_groups_and_tags(plot, members, error):
    with pytest.raises(error, match="'bad'"):
        plot(SelectionControlWidget(groups={"bad": members}))
    with pytest.raises(error, match="'bad'"):
        plot(selection_handler=TagSelection(initial_tags={"bad": members}))


def test_default_mode_is_one_of_the_modes():
    assert SelectionControlWidget().default_mode is None
    assert SelectionControlWidget(modes=["add", "subtract"]).default_mode == "add"


# ---- Colormaps


def test_colormaps_of_fields(plot):
    page = plot(
        ColormapSelectorWidget(
            fields={
                "year": "plasma",
                Field("added", label="Added on", format="%Y"): None,
                "kind": {"a": "#ff0000", "b": "#0000ff"},
            },
            colormaps={"Own": np.arange(N) * 1.0},
            initial_colormap="Added on",
        ),
        LegendWidget(range_selection=True),
    )
    found = colormaps(page)
    assert {"year", "Added on", "kind", "Own"} <= set(found)
    assert found["year"]["metadataField"] == "year"
    assert found["Added on"]["format"] == "%Y"
    assert found["kind"]["counts"] == {"a": 4, "b": 4}
    # Values are only sent if they are not among the metadata
    assert found["Own"]["values"] == list(range(N))
    assert "values" not in found["year"]


def test_a_colormap_widget_can_be_used_twice(plot):
    widget = ColormapSelectorWidget(fields=["year"])
    assert set(colormaps(plot(widget))) == set(colormaps(plot(widget)))
    assert widget.colormap_metadata is None


def test_colormap_errors(plot):
    with pytest.raises(ValueError, match="no colormap 'nope'"):
        plot(ColormapSelectorWidget(fields=["year"], initial_colormap="nope"))
    with pytest.raises(ValueError, match="No colour is given.*b"):
        plot(ColormapSelectorWidget(fields={"kind": {"a": "red"}}))
    with pytest.raises(ValueError, match="Cannot colour by the text"):
        plot(ColormapSelectorWidget(fields=[Field("text", kind="text")]))


# ---- Histograms


def test_histogram_of_a_field(plot):
    page = plot(HistogramWidget(field=Field("year", label="Year"), color_by="kind"))
    data = widget_data(page)["histograms"]["d3histogram"]
    assert data["series"]["names"] == ["a", "b", "Missing"]
    assert data["series"]["codes"] == [0, 1, 2] * 4


def test_split_by_category():
    split = split_by_category(pd.Series(list("aaabbc")), {"b": "red"}, max_categories=2)
    assert split["names"] == ["a", "Other"]
    assert split["codes"] == [0, 0, 0, 1, 1, 1]
    split = split_by_category(pd.Series(["b", None, "a"]), {"b": "red"})
    assert split["names"] == ["a", "b", "Missing"]
    assert split["colors"][1] == "red"
    with pytest.raises(ValueError, match="different numbers"):
        split_by_category(pd.Series(np.arange(100)))


# ---- Layers and logo


def test_layers_by_name():
    widget = LayerToggleWidget(layers={"labels": "Names", "points": "Items"})
    layers = json.loads(re.search(r"layers: (\[.*\]),", widget.javascript).group(1))
    assert [(layer["id"], layer["label"]) for layer in layers] == [
        ("labelLayer", "Names"),
        ("dataPointLayer", "Items"),
    ]
    default = LayerToggleWidget(layers=["edges", {"id": "imageLayer"}])
    assert '"label": "Edges"' in default.javascript
    assert '"label": "Background"' in default.javascript


def test_logo_link_is_escaped():
    html = LogoWidget("logo.png", link='https://x.org/?a=1&b="', alt="<b>").html
    assert 'href="https://x.org/?a=1&amp;b=&quot;"' in html
    assert 'alt="&lt;b&gt;"' in html
    assert "<a " not in LogoWidget("logo.png").html
