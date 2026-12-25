"""Filters, details of points and stories, as far as Python handles them.

How they behave on the page is tested by ``interactive_tests/explore_checks.js``.
"""

import json
import re

import numpy as np
import pandas as pd
import pytest

from datamapplot import (
    ColormapSelectorWidget,
    Field,
    FilterWidget,
    PointDetailWidget,
    SearchWidget,
    StoryView,
    StoryWidget,
    WidgetContext,
    create_interactive_plot,
    create_widget_from_config,
)
from datamapplot.annotations import TextNote, annotations_for_page, read_annotations
from datamapplot.fields import filter_field

N = 12
LONG_NAME = "A cluster with a name that is so long that it takes several lines"


@pytest.fixture
def metadata(pandas_datetimes):
    return pd.DataFrame(
        {
            "year": np.arange(N) + 2000,
            "ratio": np.linspace(0.013, 0.42, N),
            "added": pd.date_range("2020-01-01", periods=N),
            "kind": ["b", "b", "a", None] * 3,
            "size": pd.Categorical(
                ["small", "large"] * 6, categories=["small", "medium", "large"]
            ),
            "text": [f"text {i}" for i in range(N)],
        }
    )


@pytest.fixture
def plot(metadata):
    """Render a small plot with the given widgets; returns the HTML."""
    rng = np.random.default_rng(0)

    def render(*widgets, **kwargs):
        kwargs.setdefault("extra_point_data", metadata)
        kwargs.setdefault("hover_text", [f"point {i}" for i in range(N)])
        return str(
            create_interactive_plot(
                rng.normal(size=(N, 2)),
                np.array(["A", LONG_NAME] * (N // 2)),
                widgets=list(widgets),
                **kwargs,
            )
        )

    return render


def options_of(widget):
    """The options that a widget is created with on the page."""
    text = re.search(r"options = \{ \.\.\.(\{.*\}), \.\.\.window", widget.javascript)
    return json.loads(text.group(1))


@pytest.mark.parametrize(
    "name, cls, kwargs",
    [
        ("filter", FilterWidget, {"fields": ["year"]}),
        ("point_detail", PointDetailWidget, {}),
        ("story", StoryWidget, {"share_link": True}),
    ],
)
def test_widgets_can_be_created_by_type(plot, name, cls, kwargs):
    widget = create_widget_from_config(name, **kwargs)
    assert type(widget) is cls
    html = plot(widget, cls(**kwargs))
    assert f'id="{widget.get_container_id()}"' in html
    assert f'id="{widget.widget_id}-2-container"' in html
    assert re.search(rf"class {cls.__name__}\s*{{", html)


# --- Filters -------------------------------------------------------------------


def test_numbers_have_a_slider_with_round_steps(metadata):
    year = filter_field(Field("year"), metadata)
    assert (year["min"], year["step"], year["n_steps"]) == (2000, 1, 11)
    ratio = filter_field(Field("ratio"), metadata)
    assert (ratio["min"], ratio["step"], ratio["decimals"]) == (0.013, 0.001, 3)
    assert ratio["n_steps"] == 407
    assert "point_values" not in ratio


@pytest.mark.parametrize("scale", [1e-6, 0.3, 1, 7.77, 1e4, 1e9])
def test_sliders_reach_all_values(scale):
    values = np.random.default_rng(1).normal(size=50) * scale
    field = filter_field(Field("x"), pd.DataFrame({"x": values}))
    assert field["min"] <= values.min() + 1e-9 * scale
    assert field["min"] + field["step"] * field["n_steps"] >= values.max() * (1 - 1e-12)
    assert 200 <= field["n_steps"] <= 2002


def test_values_that_are_no_numbers_are_left_out():
    column = pd.DataFrame({"x": [np.nan, 1.0, np.inf, 3.0], "none": [np.nan] * 4})
    assert filter_field(Field("x"), column)["n_steps"] == 2
    assert filter_field(Field("none"), column)["min"] is None


def test_dates_are_in_days_or_shorter_steps(metadata):
    day = 86400000
    added = filter_field(Field("added"), metadata)
    assert (added["step"], added["n_steps"]) == (day, 11)
    assert added["min"] == pd.Timestamp("2020-01-01").value // 10**6
    times = pd.DataFrame({"t": pd.date_range("2020-01-01 10:00", periods=5, freq="h")})
    assert filter_field(Field("t"), times)["step"] == 60000
    # The time on the clock counts, as on the page
    zoned = pd.DataFrame({"t": times["t"].dt.tz_localize("America/Toronto")})
    assert (
        filter_field(Field("t"), zoned)["min"] == filter_field(Field("t"), times)["min"]
    )


@pytest.mark.usefixtures("pandas_datetimes")
def test_values_that_are_converted_are_sent_to_the_page():
    text = pd.DataFrame({"when": ["2020-01-02", None], "number": ["3", "4.5"]})
    when = filter_field(Field("when", kind="date"), text)
    assert when["point_values"] == [pd.Timestamp("2020-01-02").value // 10**6, None]
    assert filter_field(Field("number", kind="number"), text)["point_values"] == [
        3,
        4.5,
    ]


def test_categories_are_in_a_useful_order(metadata):
    kind = filter_field(Field("kind"), metadata)
    assert (kind["values"], kind["counts"]) == (["b", "a", None], [6, 3, 3])
    assert filter_field(Field("size"), metadata)["values"] == ["small", "large"]
    year = filter_field(Field("year", kind="category"), metadata)
    assert year["values"] == list(range(2000, 2012))


def test_initial_filters(plot):
    widget = FilterWidget(
        ["year", "added", "kind", Field("text", kind="text")],
        initial={
            "year": (2003, None),
            "added": ("2020-01-02", pd.Timestamp("2020-01-05 12:00")),
            "kind": ["a", None],
            "text": "1",
        },
    )
    plot(widget)
    assert options_of(widget)["initial"] == {
        "year": [2003, None],
        "added": ["2020-01-02", "2020-01-05T12:00:00"],
        "kind": ["a", None],
        "text": "1",
    }


@pytest.mark.parametrize(
    "initial, message",
    [
        ({"year": 2003}, "must be .from, to."),
        ({"year": ("a", None)}, "not a range of numbers"),
        ({"year": (2005, 2003)}, "ends before it begins"),
        ({"added": ("soon", None)}, "not a range of dates"),
        ({"kind": "c"}, "has no value 'c'. The values are: 'b', 'a', None"),
        ({"text": 3}, "must be a text"),
    ],
)
def test_initial_filters_are_checked(plot, initial, message):
    with pytest.raises(ValueError, match=message):
        plot(FilterWidget(["year", "added", "kind", "text"], initial=initial))


def test_fields_of_filters_are_checked(plot):
    with pytest.raises(ValueError, match="no filter for 'kind'"):
        FilterWidget("year", initial={"kind": "a"})
    with pytest.raises(ValueError, match="at least one"):
        FilterWidget([])
    with pytest.raises(ValueError, match="twice"):
        FilterWidget(["year", Field("year")])
    with pytest.raises(ValueError, match="no metadata column 'other'"):
        plot(FilterWidget("other"))


def test_d3_is_only_loaded_for_formats(plot):
    assert "/d3@" not in plot(FilterWidget("year"), PointDetailWidget("year"))
    assert "/d3@" in plot(FilterWidget(Field("year", format="d")))
    assert "/d3@" in plot(PointDetailWidget(Field("year", format="d")))


# --- Details of points ---------------------------------------------------------


def test_details_have_all_columns_by_default(plot):
    widget = PointDetailWidget(link_field="text", image_field=Field("kind", label="K"))
    plot(widget)
    options = options_of(widget)
    names = [field["name"] for field in options["fields"]]
    assert names == ["hover_text", "year", "ratio", "added", "size"]
    assert options["link"]["label"] == "Open link"
    assert options["image"]["label"] == "K"


def test_details_are_checked(plot):
    with pytest.raises(ValueError, match="no metadata column 'other'"):
        plot(PointDetailWidget(template="{year} {other}"))
    with pytest.raises(ValueError, match="no metadata column 'other'"):
        plot(PointDetailWidget(link_field="other"))
    with pytest.raises(ValueError, match="no details"):
        plot(PointDetailWidget(), hover_text=None, extra_point_data=None)


def test_templates_cannot_end_the_script(plot):
    widget = PointDetailWidget(template="</script><b>{year}</b>")
    assert "</script><b>" not in plot(widget)
    assert options_of(widget)["template"] == "</script><b>{year}</b>"


# --- Stories -------------------------------------------------------------------


@pytest.fixture
def context():
    """A map from 0 to 10, which the page shows in half the size around (5, 5)."""
    points = np.array([[0, 0], [10, 10], [2, 2], [4, 2], [2, 4], [3, 3]], dtype=float)
    frame = pd.DataFrame((points - 5) / 2, columns=["x", "y"])
    frame.attrs["coordinates"] = {"scale": 0.5, "center": [5.0, 5.0]}
    labels = pd.DataFrame(
        {
            "label": ["Long\nname", "Point", "Far"],
            "x": [-1.0, 2.5, 0.0],
            "y": [-1.0, 2.5, 0.0],
            "relatedPoints": [[2, 3, 4, 5], [1], None],
        }
    )
    return WidgetContext(metadata=pd.DataFrame(), labels=labels, points=frame)


def test_views_are_converted_to_the_page(context):
    def bounds(**kwargs):
        return StoryView(**kwargs).page_bounds(context)

    assert bounds() is None
    assert bounds(bounds=(1, 9, 3, 7)) == [-2, 2, -1, 1]
    assert bounds(center=(5, 5), zoom=2) == [-1.25, 1.25, -1.25, 1.25]
    assert bounds(center=(5, 5)) == [-0.625, 0.625, -0.625, 0.625]
    assert bounds(cluster="Long name") == pytest.approx(
        [-1.5, -0.5, -1.5, -0.5], abs=0.1
    )
    # Not closer than 5% of the map
    assert bounds(cluster="Point") == [2.375, 2.625, 2.375, 2.625]
    assert bounds(cluster="Far") == [-0.625, 0.625, -0.625, 0.625]
    with pytest.raises(ValueError, match="no cluster 'Other' to zoom to"):
        bounds(cluster="Other")


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"cluster": "A", "center": (0, 0)}, "both cluster and center"),
        ({"bounds": (0, 1)}, "bounds must be 4 numbers"),
        ({"bounds": (1, 0, 0, 1)}, "xmin, xmax"),
        ({"center": "A"}, "center must be 2 numbers"),
        ({"zoom": 2}, "zoom needs a center"),
        ({"center": (0, 0), "zoom": 0}, "more than 0"),
    ],
)
def test_views_are_checked(kwargs, message):
    with pytest.raises(ValueError, match=message):
        StoryView("Name", **kwargs)


def test_stories_are_checked():
    with pytest.raises(ValueError, match="needs views"):
        StoryWidget()
    with pytest.raises(ValueError, match="autoplay"):
        StoryWidget([StoryView("A")], autoplay=0)
    with pytest.raises(TypeError, match="StoryView or a dict"):
        StoryWidget(["A"])
    with pytest.raises(TypeError, match="clusters"):
        StoryWidget([{"name": "A", "clusters": "B"}])


def test_views_set_other_widgets(plot):
    story = StoryWidget(
        [
            {"name": "One", "cluster": LONG_NAME, "colormap": "Year"},
            StoryView("Two", search="x", filters={"year": (2001, None), "kind": "a"}),
        ]
    )
    # The story comes first, so it cannot rely on the others being prepared
    plot(
        story,
        ColormapSelectorWidget(fields=[Field("year", label="Year")]),
        SearchWidget(),
        SearchWidget(),
        FilterWidget("year"),
        FilterWidget(["kind", "size"]),
    )
    one, two = options_of(story)["views"]
    assert one["bounds"] is not None and two["bounds"] is None
    assert list(one["states"]) == ["colormap-selector"]
    (search,) = [state for state in two["states"].values() if "query" in state]
    assert search == {"query": "x"}
    assert two["states"]["filter"] == {"filters": {"year": [2001, None]}}
    assert two["states"]["filter-2"] == {"filters": {"kind": ["a"]}}


@pytest.mark.parametrize(
    "view, message",
    [
        ({"colormap": "year"}, "has a colormap, which needs a ColormapSelectorWidget"),
        ({"search": "a"}, "has a search, which needs a SearchWidget"),
        ({"filters": {"year": (1, 2)}}, "has filters, which needs a FilterWidget"),
    ],
)
def test_views_need_the_widgets_they_set(plot, view, message):
    with pytest.raises(ValueError, match=message):
        plot(StoryWidget([view]))


def test_views_with_a_filter_for_another_field(plot):
    with pytest.raises(ValueError, match="no filter for 'kind'"):
        plot(StoryWidget([{"filters": {"kind": "a"}}]), FilterWidget("year"))


def test_annotations_find_clusters_with_long_names(context):
    notes = read_annotations([TextNote("Here", "Long name")])
    (note,) = annotations_for_page(notes, context)
    assert (note["position"]["x"], note["position"]["y"]) == (-1, -1)


@pytest.mark.parametrize("location", ["bottom-left", "bottom-right"])
def test_whatever_is_in_a_bottom_corner_is_turned_upright_once(plot, location):
    html = plot(SearchWidget(location=location, collapsible=True))
    flips = re.findall(r"([^{}]+)\{[^{}]*scaleY\(-1\)", html)
    selectors = [s.strip() for flip in flips for s in flip.split("*/")[-1].split(",")]
    assert sorted(s for s in selectors if location in s) == [
        f".{location}",
        f".stack.{location} > *",
    ] or sorted(s for s in selectors if location in s) == [
        f".{location}",
        f".stack.{location}>*",
    ]
