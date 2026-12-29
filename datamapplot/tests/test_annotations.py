"""Annotations that are given in Python, and the options of the AnnotationWidget."""

import json
import re

import numpy as np
import pytest

from datamapplot import (
    AnnotationWidget,
    Arrow,
    Circle,
    Rectangle,
    TextNote,
    create_interactive_plot,
)

EXPORTED = {
    "version": "1.0",
    "created": "2025-01-01T00:00:00.000Z",
    "annotations": [
        {"id": "ann-1", "type": "text", "position": {"x": 1, "y": 2}, "text": "Hello"},
        {"id": "ann-2", "type": "circle", "center": {"x": 1, "y": 2}, "radius": 3},
    ],
}


@pytest.fixture
def plotted():
    """The configuration of an AnnotationWidget on the page, for some options."""
    rng = np.random.default_rng(0)
    points = np.concatenate(
        [rng.normal(c, 0.2, (50, 2)) for c in ((100, 50), (104, 50))]
    )
    labels = np.repeat(["Left", "Right"], 50)

    def plot(**kwargs):
        widget = AnnotationWidget(**kwargs)
        page = str(create_interactive_plot(points, labels, widgets=[widget]))
        return widget.collect_widget_data(), page

    plot.points = points
    return plot


def test_positions_are_those_of_the_data(plotted):
    x, y = plotted.points.mean(axis=0)
    config, _ = plotted(
        initial_annotations=[
            TextNote("center", (x, y)),
            Circle((x + 1, y), radius=1),
            Rectangle((x - 1, y - 1), (x + 1, y + 1)),
        ]
    )
    text, circle, rectangle = config["initial_annotations"]
    assert text["position"] == pytest.approx({"x": 0, "y": 0}, abs=1e-6)
    # One unit away from the center, whatever the scale
    assert circle["center"]["x"] == pytest.approx(circle["radius"])
    assert circle["radius"] > 1
    assert rectangle["bottomRight"]["y"] == pytest.approx(circle["radius"])


def test_annotations_can_be_put_at_clusters(plotted):
    config, _ = plotted(
        initial_annotations=[
            Arrow("Left", "Right"),
            {**EXPORTED["annotations"][1], "center": "Left"},
        ]
    )
    arrow, circle = config["initial_annotations"]
    assert arrow["start"]["x"] < 0 < arrow["end"]["x"]
    assert circle["center"] == arrow["start"]
    assert circle["radius"] == 3  # dicts are in the units of the page

    with pytest.raises(ValueError, match="no cluster 'Middle'.*Left, Right"):
        plotted(initial_annotations=[TextNote("?", "Middle")])


def test_exported_annotations_can_be_given_back(plotted, tmp_path):
    path = tmp_path / "annotations.json"
    path.write_text(json.dumps(EXPORTED), encoding="utf-8")
    for given in (path, str(path), EXPORTED, EXPORTED["annotations"]):
        config, _ = plotted(initial_annotations=given)
        assert config["initial_annotations"] == EXPORTED["annotations"]


def test_text_cannot_end_the_script(plotted):
    _, page = plotted(initial_annotations=[TextNote("</script><b>", (0, 0))])
    assert "</script><b>" not in page
    assert "<\\/script><b>" in page


def test_style_of_annotations():
    assert TextNote("a", (0, 0), color="red", bold=True, offset=(0, 5)).to_dict() == {
        "type": "text",
        "text": "a",
        "position": {"x": 0, "y": 0},
        "color": "#ff0000ff",
        "fontWeight": "bold",
        "align": "left",
        "offset": {"x": 0, "y": 5},
    }
    # Readable in light and dark mode
    assert TextNote("a", (0, 0), background="#ffffcc").to_dict()["color"] == "#000000"
    assert TextNote("a", (0, 0), background="navy").to_dict()["color"] == "#ffffff"
    circle = Circle((0, 0), 1, color="#123456", fill_opacity=0).to_dict()
    assert circle["fillColor"] == circle["strokeColor"] == "#123456ff"
    assert circle["fillOpacity"] == 0


@pytest.mark.parametrize(
    "make, message",
    [
        (lambda: TextNote("", (0, 0)), "text"),
        (lambda: TextNote("a", (0, float("nan"))), "position must be"),
        (lambda: TextNote("a", (0, 0), align="right"), "align"),
        (lambda: TextNote("a", (0, 0), offset="Left"), "offset"),
        (lambda: Arrow((0, 0), 3), "end must be"),
        (lambda: Arrow((0, 0), (1, 1), color="no color"), "color"),
        (lambda: Circle((0, 0), radius=0), "radius"),
        (lambda: Rectangle((0, 0), (1, 1), fill_opacity=2), "fill_opacity"),
        (
            lambda: AnnotationWidget(initial_annotations=[{"type": "star"}]),
            "Annotation 0.*type",
        ),
        (
            lambda: AnnotationWidget(
                initial_annotations=[{"type": "text", "text": "a", "x": 0}]
            ),
            "Annotation 0.*position",
        ),
        (lambda: AnnotationWidget(initial_annotations=["a.json"]), "Annotation 0"),
        (lambda: AnnotationWidget(palette="red"), "palette"),
        (lambda: AnnotationWidget(default_fill_opacity=20), "default_fill_opacity"),
        (lambda: AnnotationWidget(read_only=True, persist=True), "read_only"),
    ],
)
def test_mistakes_are_reported_early(make, message):
    with pytest.raises(ValueError, match=message):
        make()


def test_read_only_annotations_need_no_panel(plotted):
    _, page = plotted(initial_annotations=[TextNote("a", (100, 50))], read_only=True)
    assert re.search(r'id="annotation-container"[^>]*display:none', page)
    assert '<div class="drawer-handle' not in page
