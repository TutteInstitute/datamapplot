"""Regression tests for widget data, layout, argument and id handling."""

import base64
import gzip
import inspect
import json
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import datamapplot
from datamapplot import (
    ColormapSelectorWidget,
    HistogramWidget,
    LegendWidget,
    MiniMapWidget,
    SearchWidget,
    TitleWidget,
    TopicTreeWidget,
    create_interactive_plot,
    render_html,
)
from datamapplot.histograms import (
    generate_bins_from_categorical_data,
    generate_bins_from_numeric_data,
    generate_bins_from_temporal_data,
)
from datamapplot.interactive_helpers import prepare_histogram_data
from datamapplot.widget_helpers import (
    WidgetConfig,
    group_widgets_by_location,
    merge_widget_configs,
    validate_widget_layout,
)

N = 12


@pytest.fixture
def points():
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "x": rng.normal(size=N),
            "y": rng.normal(size=N),
            "r": 100,
            "g": 120,
            "b": 140,
            "a": 180,
            "hover_text": [f"point {i}" for i in range(N)],
        }
    )


@pytest.fixture
def labels():
    return pd.DataFrame({"x": [0.0], "y": [0.0], "label": ["A"], "size": [10.0]})


@pytest.fixture
def render(points, labels):
    def _render(**kwargs):
        return str(render_html(points.copy(), labels.copy(), **kwargs))

    return _render


def decode_metadata(html):
    encoded = re.search(r'const hoverDataEncoded = "([^"]*)"', html).group(1)
    text = gzip.decompress(base64.b64decode(encoded)).decode()

    def reject(constant):
        raise ValueError(f"{constant} is not valid JSON")

    return json.loads(text, parse_constant=reject)


# --------------------------------------------------------------------------
# Histogram binning
# --------------------------------------------------------------------------


def check_bins(bin_data, index, n_values):
    """Bin membership must agree between the two outputs."""
    assert len(index) == n_values
    assert index.name == "bin_id"
    for row in bin_data.itertuples():
        assert row.indices == np.flatnonzero(index == row.id).tolist()
        assert row.count == len(row.indices)


class TestHistogramBins:
    def test_numeric_range_clips_to_end_bins(self):
        data = pd.Series([-5.0, 0.0, 1.0, 5.0, 9.9, 10.0, 50.0])
        bins, index = generate_bins_from_numeric_data(data, 10, (0, 10))
        assert len(bins) == 10
        check_bins(bins, index, len(data))
        assert index.iloc[0] == 0 and index.iloc[1] == 0
        assert index.iloc[-1] == 9 and index.iloc[-2] == 9
        assert bins.min_value.iloc[0] == 0 and bins.max_value.iloc[-1] == 10

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_date_range(self):
        data = pd.Series(pd.date_range("2020-01-01", periods=10))
        bins, index = generate_bins_from_numeric_data(
            data, 4, (pd.Timestamp("2020-01-03"), pd.Timestamp("2020-01-07"))
        )
        assert len(bins) == 4
        check_bins(bins, index, 10)
        assert index.iloc[0] == 0 and index.iloc[-1] == 3

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_date_range_from_strings(self):
        data = pd.Series(pd.date_range("2020-01-01", periods=10))
        bins, _ = generate_bins_from_numeric_data(data, 4, ("2020-01-03", "2020-01-07"))
        assert len(bins) == 4

    @pytest.mark.parametrize("histogram_range", [None, (0, 4)])
    def test_missing_values_are_in_no_bin(self, histogram_range):
        data = pd.Series([1.0, np.nan, 3.0, 2.0])
        bins, index = generate_bins_from_numeric_data(data, 4, histogram_range)
        assert index.iloc[1] == -1
        assert bins["count"].sum() == 3
        check_bins(bins, index, 4)

    def test_all_missing_is_a_clear_error(self):
        with pytest.raises(ValueError, match="no values"):
            generate_bins_from_numeric_data(pd.Series([np.nan, np.nan]))

    def test_indices_are_positions_not_labels(self):
        data = pd.Series([1.0, 2.0, 3.0], index=[10, 20, 30])
        bins, index = generate_bins_from_numeric_data(data, 3)
        check_bins(bins, index, 3)

    @pytest.mark.parametrize(
        "unit",
        ["year", "quarter", "month", "M", "week", "day", "hour", "minute", "second"],
    )
    @pytest.mark.usefixtures("pandas_datetimes")
    def test_calendar_units(self, unit):
        step = {"hour": "h", "minute": "min", "second": "s"}.get(unit, "D")
        data = pd.Series(pd.date_range("2020-01-01", periods=60, freq=step))
        bins, index = generate_bins_from_temporal_data(data, unit)
        check_bins(bins, index, 60)
        assert bins["count"].sum() == 60

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_boundary_dates_fall_in_the_period_they_start(self):
        data = pd.Series(pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01"]))
        _, index = generate_bins_from_temporal_data(data, "month")
        assert index.tolist() == [0, 1, 2]

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_calendar_range_and_missing(self):
        data = pd.Series(
            pd.to_datetime(["2019-01-05", "2020-02-10", None, "2022-01-01"])
        )
        bins, index = generate_bins_from_temporal_data(
            data, "month", ("2020-01-01", "2020-06-01")
        )
        assert index.tolist() == [0, 1, -1, len(bins) - 1]
        check_bins(bins, index, 4)

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_timezones(self):
        data = pd.Series(pd.date_range("2020-01-01", periods=40, tz="UTC"))
        _, index = generate_bins_from_temporal_data(data, "month")
        assert index.tolist() == [0] * 31 + [1] * 9

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_unknown_unit(self):
        with pytest.raises(ValueError, match="fortnight"):
            generate_bins_from_temporal_data(
                pd.Series(pd.date_range("2020-01-01", periods=3)), "fortnight"
            )

    @pytest.mark.parametrize("categorical", [False, True])
    def test_categories_with_missing_values(self, categorical):
        data = pd.Series(["a", "b", None, "a"])
        if categorical:
            data = data.astype("category")
        bins, index = generate_bins_from_categorical_data(data)
        assert index.iloc[2] == -1
        assert "Other" not in bins["mean_value"].tolist()
        check_bins(bins, index, 4)

    def test_booleans_are_categories(self):
        bins, _ = prepare_histogram_data(pd.Series([True, False, True]), 20, None, None)
        assert dict(zip(bins["mean_value"], bins["count"])) == {"True": 2, "False": 1}


# --------------------------------------------------------------------------
# Metadata
# --------------------------------------------------------------------------


class TestMetadata:
    @pytest.fixture
    def extra(self, pandas_datetimes):
        return pd.DataFrame(
            {
                "when": pd.date_range("2020-01-01", periods=N),
                "at": pd.date_range("2020-01-01 10:00", periods=N, freq="h"),
                "score": [np.nan, np.inf] + [1.5] * (N - 2),
                "group": pd.Categorical(["a", None] + ["b"] * (N - 2)),
                "tags": [["x", np.nan]] * N,
                "array": [np.arange(2)] * N,
                "count": np.arange(N),
            }
        )

    def check(self, metadata):
        assert metadata["when"][0] == "2020-01-01"
        assert metadata["at"][0] == "2020-01-01T10:00:00"
        assert metadata["score"][:3] == [None, None, 1.5]
        assert metadata["group"][:3] == ["a", None, "b"]
        assert metadata["tags"][0] == ["x", None]
        assert metadata["array"][0] == [0, 1]
        assert metadata["count"][3] == 3

    def test_inline(self, render, extra):
        self.check(decode_metadata(render(extra_point_data=extra)))

    def test_offline_chunks(self, render, extra, tmp_path):
        render(
            extra_point_data=extra,
            inline_data=False,
            offline_data_path=tmp_path / "plot",
            offline_data_chunk_size=5,
        )
        merged = {}
        for i in range(3):
            with gzip.open(tmp_path / f"plot_meta_data_{i}.zip") as f:
                text = f.read().decode()
            assert "NaN" not in text
            for name, values in json.loads(text).items():
                merged.setdefault(name, []).extend(values)
        self.check(merged)

    def test_column_names_that_are_not_identifiers(self, render, extra):
        html = render(
            extra_point_data=extra.rename(columns={"count": "my count"}),
            hover_text_html_template="<b>{my count}</b> {score}",
        )
        assert '${hoverData["my count"][index]' in html
        assert "${hoverData.score[index]" in html


# --------------------------------------------------------------------------
# Arguments
# --------------------------------------------------------------------------


class TestArguments:
    @pytest.mark.parametrize("wrap", [lambda w: w, lambda w: (w,), lambda w: iter([w])])
    def test_widgets_accepts_one_or_any_iterable(self, wrap):
        coords = np.random.default_rng(0).normal(size=(30, 2))
        plot = create_interactive_plot(
            coords, np.array(["A", "B", "C"] * 10), widgets=wrap(MiniMapWidget())
        )
        assert 'id="minimap-container"' in str(plot)

    def test_colormap_widget_in_tuple(self, render):
        html = render(widgets=(ColormapSelectorWidget(colormaps={"v": np.arange(N)}),))
        assert "const colorDataEncoded" in html

    def test_not_a_widget(self, render):
        with pytest.raises(TypeError, match="widgets"):
            render(widgets=["search"])

    def test_dropped_legacy_parameters_are_named(self, render):
        with pytest.warns(UserWarning) as record:
            render(widgets=[MiniMapWidget()], title="T", enable_search=True)
        message = "\n".join(str(w.message) for w in record)
        assert "title" in message and "enable_search" in message
        assert "logo" not in message

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"widget_layout": {"minimap": {"order": 1}}},
            {"default_widget_config": "minimal"},
        ],
    )
    def test_warning_also_for_layouts(self, render, kwargs):
        with pytest.warns(UserWarning, match="logo"):
            render(logo="data:image/png;base64,AAAA", **kwargs)

    def test_no_warning_when_nothing_is_dropped(self, render):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            render(
                widgets=[TitleWidget("T"), SearchWidget()],
                title="Page title",
                enable_search=True,
            )
            render(title="T", enable_search=True)

    def test_topic_tree_widget_does_not_warn(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            create_interactive_plot(
                np.random.default_rng(0).normal(size=(30, 2)),
                np.array(["A", "B", "C"] * 10),
                widgets=TopicTreeWidget(),
            )

    def test_colormap_lists_are_not_modified(self, render):
        metadata = [{"field": "v", "description": "V", "cmap": "viridis"}]
        rawdata = [np.arange(N)]
        render(
            colormap_metadata=metadata,
            colormap_rawdata=rawdata,
            cluster_layer_colormaps=True,
            label_layers=[np.array(["A", "B"] * (N // 2))],
            cluster_colormap={"A": "#ff0000", "B": "#00ff00"},
        )
        assert len(metadata) == 1 and len(rawdata) == 1


# --------------------------------------------------------------------------
# Layout and presets
# --------------------------------------------------------------------------


class TestLayout:
    def test_partial_override_keeps_the_rest(self):
        minimap = MiniMapWidget(order=7)
        layout = validate_widget_layout({"minimap": {"collapsible": True}})
        grouped = group_widgets_by_location([minimap], layout)
        assert grouped["bottom-right"] == [minimap]
        assert minimap.order == 7
        assert minimap.collapsible is True

    def test_unset_collapsible_is_kept(self):
        minimap = MiniMapWidget(collapsible=True)
        group_widgets_by_location(
            [minimap], {"minimap": WidgetConfig("minimap", order=2)}
        )
        assert minimap.collapsible is True

    def test_partial_override_of_a_preset(self):
        preset = validate_widget_layout(
            {"minimap": {"location": "top-right", "order": 4}}
        )
        user = validate_widget_layout({"minimap": {"collapsible": True}})
        merged = merge_widget_configs(preset, user)["minimap"]
        assert (merged.location, merged.order) == ("top-right", 4)
        assert merged.collapsible is True

    def test_layout_dict_is_not_modified(self):
        layout = {"minimap": {"order": 1}}
        validate_widget_layout(layout)
        assert layout == {"minimap": {"order": 1}}

    @pytest.mark.parametrize("key", ["histogram", "d3histogram"])
    def test_type_or_id(self, key):
        histogram = HistogramWidget(np.arange(3))
        layout = validate_widget_layout({key: {"location": "top-right"}})
        group_widgets_by_location([histogram], layout)
        assert histogram.location == "top-right"

    def test_exact_id_beats_type(self):
        first = HistogramWidget(np.arange(3), widget_id="first")
        second = HistogramWidget(np.arange(3), widget_id="second")
        layout = validate_widget_layout(
            {"histogram": {"location": "top-right"}, "second": {"location": "top-left"}}
        )
        group_widgets_by_location([first, second], layout)
        assert (first.location, second.location) == ("top-right", "top-left")

    @pytest.mark.parametrize("key", ["topic_tree", "topic-tree"])
    def test_preset_does_not_duplicate_a_widget(self, render, key):
        html = render(widgets=[TopicTreeWidget()], widget_layout={key: {"order": 3}})
        assert html.count('id="topic-tree-container"') == 1

    def test_analyst_preset_with_topic_tree(self, render):
        html = render(widgets=[TopicTreeWidget()], default_widget_config="analyst")
        assert html.count('id="topic-tree-container"') == 1

    @pytest.mark.parametrize(
        "preset", ["default", "minimal", "analyst", "presentation"]
    )
    def test_every_preset_renders(self, render, preset):
        assert "deck-container" in render(default_widget_config=preset)

    def test_hidden_widgets(self, render):
        html = render(widgets=[MiniMapWidget(visible=False), SearchWidget()])
        assert 'setWidgetVisible("minimap", false)' in html
        assert 'setWidgetVisible("search", false)' not in html

    def test_hidden_through_the_layout(self, render):
        html = render(
            widgets=[MiniMapWidget()], widget_layout={"minimap": {"visible": False}}
        )
        assert 'setWidgetVisible("minimap", false)' in html


# --------------------------------------------------------------------------
# Fields, ids and widget set-up
# --------------------------------------------------------------------------


class TestWidgetSetup:
    @pytest.fixture
    def extra(self):
        return pd.DataFrame({"author": ["Ann"] * N, "year": np.arange(N)})

    @pytest.mark.parametrize("search_first", [True, False])
    def test_search_field_does_not_depend_on_order(self, render, extra, search_first):
        widgets = [SearchWidget(search_field="author"), TopicTreeWidget()]
        html = render(
            widgets=widgets if search_first else widgets[::-1], extra_point_data=extra
        )
        assert 'searchField: "author"' in html

    def test_unknown_search_field(self, render, extra):
        with pytest.raises(ValueError, match="autor.*author"):
            render(widgets=SearchWidget(search_field="autor"), extra_point_data=extra)

    def test_unknown_legacy_search_field(self, render, extra):
        with pytest.raises(ValueError, match="autor.*author"):
            render(enable_search=True, search_field="autor", extra_point_data=extra)

    def test_topic_tree_button_columns(self, render, extra):
        code = "if (label) { show({author}); }"
        html = render(
            widgets=TopicTreeWidget(button_on_click=code), extra_point_data=extra
        )
        assert "{ show(label.points[0].map(x=>datamap.metaData.author[x])); }" in html

    def test_two_of_each_widget_have_distinct_ids(self, render):
        html = render(
            widgets=[
                SearchWidget(),
                SearchWidget(),
                HistogramWidget(np.arange(N)),
                HistogramWidget(np.arange(N) * 2),
                TitleWidget("One"),
                TitleWidget("Two", widget_id="other"),
            ]
        )
        body = re.sub(r"<script.*?</script>", "", html, flags=re.S)
        ids = re.findall(r'\sid="([^"]+)"', body)
        assert sorted(ids) == sorted(set(ids))
        for expected in ("text-search", "search-container", "d3histogram-container"):
            assert expected in ids
        data = html.split("const widgetData = ")[1].split(";\n")[0]
        assert set(json.loads(data)["histograms"]) == {"d3histogram", "d3histogram-2"}

    @pytest.mark.usefixtures("pandas_datetimes")
    def test_field(self, extra):
        from datamapplot import Field

        assert Field.of("year").resolve(extra).kind == "number"
        assert Field.of(Field("author", label="By")).resolve(extra).label == "By"
        dates = pd.DataFrame(
            {"d": pd.date_range("2020", periods=2), "b": [True, False]}
        )
        assert Field("d").resolve(dates).kind == "date"
        assert Field("b").resolve(dates).kind == "category"
        assert Field("year", kind="category").resolve(extra).kind == "category"
        with pytest.raises(ValueError, match="kind"):
            Field("year", kind="colour")
        with pytest.raises(ValueError, match="nope.*author, year"):
            Field("nope").resolve(extra)

    def test_prepare_supplies_page_data(self, render, extra):
        from datamapplot import WidgetBase

        class Custom(WidgetBase):
            def prepare(self, context):
                assert context.n_points == N
                assert list(context.labels["label"]) == ["A"]
                return {"columns": list(context.metadata.columns), "bad": "</script>"}

        html = render(widgets=[Custom("custom")], extra_point_data=extra)
        data = html.split("const widgetData = ")[1].split(";\n")[0]
        assert "</script>" not in data
        assert json.loads(data)["widgets"]["custom"]["columns"] == [
            "hover_text",
            "author",
            "year",
        ]

    def test_layer_toggle_offers_the_density_overview(self, render):
        from datamapplot import LayerToggleWidget

        ids = [layer["id"] for layer in LayerToggleWidget().layers]
        assert "densityOverviewLayer" in ids

    def test_legend_after_selector(self, render):
        html = render(
            widgets=[
                ColormapSelectorWidget(colormaps={"v": np.arange(N)}),
                LegendWidget(),
            ]
        )
        assert html.index("legendContainer = container") < html.index(
            "new ColormapSelectorTool("
        )


def widget_styles():
    """The CSS of every widget and selection handler, by name."""
    css_dir = Path(datamapplot.__file__).parent / "static" / "css"
    for path in css_dir.glob("*.css"):
        yield path.name, path.read_text(encoding="utf-8")
    for module in (datamapplot.widgets, datamapplot.selection_handlers):
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == module.__name__ and "css" in vars(cls):
                yield name, inspect.getsource(vars(cls)["css"].fget)


@pytest.mark.parametrize(
    "name, css", [pytest.param(*style, id=style[0]) for style in widget_styles()]
)
def test_widget_styles_follow_the_theme(name, css):
    """Colors and font sizes come from the theme, so that all widgets match."""
    css = re.sub(r"/\*.*?\*/|url\(.*?\)", "", css, flags=re.DOTALL)
    colors = re.findall(r":[^;{]*?(#[0-9a-fA-F]{3,8}\b(?!\s*[{.])|rgba?\([^)]*\))", css)
    assert not colors, f"{name} has fixed colors: use a --dmp-* setting"
    sizes = re.findall(r"font-size:\s*\d+(?:px|pt)", css)
    assert not sizes, f"{name} has fixed font sizes: use a --dmp-* setting"


def test_colormap_swatches_match_the_legend():
    from datamapplot.interactive_helpers import build_colormap_data

    fields = np.array(["a", "b", "c", "b"])
    explicit = {"a": "#ff0000", "b": "#00ff00", "c": "#0000ff"}
    colormaps, _ = build_colormap_data(
        [fields, fields, np.arange(4.0)],
        [
            {"field": "x", "description": "x", "cmap": "tab10", "kind": "categorical"},
            {"field": "y", "description": "y", "color_mapping": explicit},
            {"field": "z", "description": "z", "cmap": "viridis"},
        ],
        ["#123456"],
    )
    _, automatic, given, continuous = colormaps
    assert automatic["swatchColors"] == list(automatic["colorMapping"].values())
    assert given["swatchColors"] == list(explicit.values())
    assert "swatchColors" not in continuous


def check_bins_span(data):
    bins, bin_ids = generate_bins_from_numeric_data(data, 10)
    assert bins["min_value"].iloc[0] == data[0]
    assert bins["max_value"].iloc[-1] == data[len(data) - 1]
    assert (bin_ids >= 0).all()


def test_bins_begin_with_the_lowest_value():
    check_bins_span(np.arange(0, 1001))


def test_bins_begin_with_the_lowest_date(pandas_datetimes):
    check_bins_span(pd.Series(pd.date_range("2020-01-01", "2024-01-01")))


def test_bins_of_a_single_value():
    bins, bin_ids = generate_bins_from_numeric_data(np.full(5, 3.0), 4)
    assert (bins["min_value"] < bins["max_value"]).all()
    assert bin_ids.nunique() == 1
