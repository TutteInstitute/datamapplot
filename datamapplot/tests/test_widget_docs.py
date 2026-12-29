"""The documentation of widgets: it is complete, and its example works."""

import importlib.util
import inspect
import re
from pathlib import Path

import pytest

import datamapplot
from datamapplot import Field, TitleWidget, WidgetBase, create_interactive_plot

ROOT = Path(datamapplot.__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "example_custom_widget.py"

needs_repository = pytest.mark.skipif(
    not EXAMPLE.exists(), reason="the documentation is only in the repository"
)


@pytest.fixture(scope="module")
def example():
    spec = importlib.util.spec_from_file_location("example_custom_widget", EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@needs_repository
def test_all_classes_are_in_the_api_reference():
    pages = "".join(path.read_text() for path in (ROOT / "doc").glob("api_*.rst"))
    documented = set(re.findall(r"autoclass:: (\w+)", pages))
    classes = {
        n for n in datamapplot.__all__ if inspect.isclass(getattr(datamapplot, n))
    }
    assert classes - documented == {"OfflineCacheError"}
    assert documented <= classes


@needs_repository
def test_ideas_do_not_exist_yet():
    """An idea that has been built belongs in the API reference instead."""
    code = re.findall(
        r"\.\. code:: python\n\n((?:    .*\n|\n)+)",
        (ROOT / "doc" / "widget_catalogue.rst").read_text(),
    )
    names = {
        match for text in code for match in re.findall(r"^    ([A-Z]\w+)\(", text, re.M)
    }
    assert len(names) > 10
    assert not [name for name in names if hasattr(datamapplot, name)]


def test_signatures_are_shown():
    """The defaults from the configuration file do not hide the parameters."""
    parameters = inspect.signature(TitleWidget).parameters
    assert list(parameters)[:2] == ["title", "sub_title"]
    assert "widgets" in inspect.signature(datamapplot.render_html).parameters
    assert "hover_text" in inspect.signature(create_interactive_plot).parameters


@needs_repository
def test_example_of_a_widget(example):
    data_map, labels, metadata = example.example_data(100)

    def render(*widgets):
        return str(
            create_interactive_plot(
                data_map, labels, extra_point_data=metadata, widgets=widgets
            )
        )

    widget = example.TopPointsWidget(Field("citations", format=",d"), collapsible=True)
    html = render(widget, example.TopPointsWidget("year", location="drawer-left"))
    assert 'id="top-points-container"' in html
    assert 'id="top-points-2-container"' in html
    assert "/d3@" in html
    with pytest.raises(ValueError, match="no metadata column 'other'"):
        render(example.TopPointsWidget("other"))
    with pytest.raises(ValueError, match="'text' has no numbers"):
        metadata["text"] = [f"text {i}" for i in range(100)]
        render(example.TopPointsWidget("text"))


def test_libraries_of_widgets_are_loaded(example):
    class Library(WidgetBase):
        dependencies = [
            "https://example.com/b.js",
            "https://example.com/a.js",
            "https://example.com/style.css?v=2",
        ]

    data_map, labels, _ = example.example_data(100)
    html = str(
        create_interactive_plot(
            data_map, labels, widgets=[Library("one"), Library("two")]
        )
    )
    scripts = re.findall(r'<script src="(https://example.com/[^"]+)"', html)
    assert scripts == ["https://example.com/b.js", "https://example.com/a.js"]
    styles = re.findall(r'<link[^>]*href="(https://example.com/[^"]+)"', html)
    assert styles == ["https://example.com/style.css?v=2"]
