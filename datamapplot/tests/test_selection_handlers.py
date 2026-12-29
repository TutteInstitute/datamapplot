"""Tests of the options of selection handlers. Their behaviour in the page is
tested by interactive_tests/tests/widget_behaviour.spec.ts."""

import numpy as np
import pandas as pd
import pytest

import datamapplot
from datamapplot.selection_handlers import (
    CohereSummary,
    DataTable,
    DisplaySample,
    ExportSelection,
    Histogram,
    LLMSummary,
    SelectionHandlerBase,
    Statistics,
    TagSelection,
    WordCloud,
)


def plot(handler, **kwargs):
    rng = np.random.default_rng(0)
    return datamapplot.create_interactive_plot(
        rng.normal(size=(30, 2)),
        np.repeat(["A", "B", "C"], 10),
        hover_text=[f"Item {i}" for i in range(30)],
        extra_point_data=pd.DataFrame({"year": range(30), "kind": ["x", "y"] * 15}),
        selection_handler=handler,
        **kwargs,
    )._html_str


@pytest.mark.parametrize("handler", [WordCloud, CohereSummary, LLMSummary])
def test_stop_words(handler):
    assert "the" in handler().stop_words
    assert handler(stop_words=[]).stop_words == []
    assert "new Set([])" in handler(stop_words=[]).javascript
    # Written as JavaScript, not as Python
    assert 'new Set(["it\'s"])' in handler(stop_words=["it's"]).javascript


@pytest.mark.parametrize(
    "handler, column",
    [
        (lambda c: DataTable(columns=[c]), "yaer"),
        (lambda c: Statistics(numeric_columns=[c]), "yaer"),
        (lambda c: Statistics(categorical_columns=[c]), "yaer"),
        (lambda c: Histogram(field=c), "yaer"),
    ],
)
def test_unknown_columns(handler, column):
    with pytest.raises(ValueError, match="no metadata column 'yaer'.*year"):
        plot(handler(column))
    assert plot(handler("year"))


def test_table_index_column():
    assert plot(DataTable(columns=["index", "year"]))
    with pytest.raises(ValueError, match="'index'"):
        plot(DataTable(columns=["index", "year"], show_index=False))


@pytest.mark.parametrize(
    "make, message",
    [
        (lambda: ExportSelection(export_format="xlsx"), "export_format"),
        (lambda: DataTable(download_formats=["xlsx"]), "download format"),
        (lambda: Histogram(default_mode="stacked"), "default_mode"),
        (lambda: Histogram(field=list("abc"), max_fields=2), "max_fields"),
        (lambda: LLMSummary(models={"opneai": "x"}), "opneai"),
        (lambda: LLMSummary(n_samples={"opneai": 1}), "opneai"),
    ],
)
def test_invalid_options(make, message):
    with pytest.raises(ValueError, match=message):
        make()


def test_no_download_buttons():
    assert "data-format" not in DataTable(download_formats=[]).widgets[0].html


def test_text_options_are_escaped():
    assert 'value="a&quot;b"' in LLMSummary(api_key='a"b').widgets[0].html
    assert (
        '"it\'s \\"new\\""' in ExportSelection(filename_prefix='it\'s "new"').javascript
    )
    # Must not end the script element
    prompt = LLMSummary(prompt_template="</script> `${x}` {samples}").javascript
    assert "</script>" not in prompt and "`${x}` {samples}" in prompt


def test_other_triggers():
    js = DisplaySample(other_triggers=["text-search"]).javascript
    assert 'addSelectionHandler(samplerCallback, "text-search")' in js


def test_handlers_of_one_kind_have_separate_selections():
    html = plot([TagSelection(), TagSelection()])
    assert '"tag-selection"' in html and '"tag-selection-2"' in html


def test_custom_handler_is_prepared():
    class Custom(SelectionHandlerBase):
        def prepare(self, context):
            self.columns = list(context.metadata.columns)

        @property
        def javascript(self):
            return f"// columns: {self.columns}"

    assert "// columns: ['hover_text', 'year', 'kind']" in plot(Custom())


def test_table_library_is_loaded_after_jquery():
    html = plot(DataTable())
    jquery = html.index("/jquery.min.js")
    assert jquery < html.index("/jquery.dataTables.min.js")
