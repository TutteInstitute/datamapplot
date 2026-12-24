"""A page for testing filters, the details of points, stories and comparisons.

It has the data of ``widget_behaviour.py``. The Playwright spec
``tests/widget_behaviour.spec.ts`` runs the checks of ``explore_checks.js`` in it.

    python datamapplot/interactive_tests/widget_explore.py [OUTPUT_DIR]
"""

import sys
from pathlib import Path

import numpy as np

import datamapplot
from datamapplot import Field, StoryView

sys.path.insert(0, str(Path(__file__).parent))
from widget_behaviour import INJECTION, behaviour_data  # noqa: E402

LONG_NAME = "Topic 4, which has a name so long that it does not fit on one line"
IMAGE = (
    "data:image/gif;base64,R0lGODlhAQABAIABAP8AAP///yH5BAEKAAEALAAAAAABAAEAAAICRAEAOw=="
)


def build_page(output_dir=".", **kwargs):
    """Write ``widget_explore.html`` to ``output_dir``; returns its path."""
    data_map, labels, hover_text, metadata = behaviour_data()
    n = len(data_map)
    cluster = np.arange(n) % 6
    labels[0][cluster == 4] = LONG_NAME
    metadata["level"] = cluster % 3
    # Dates as text, two hours apart
    metadata["time"] = [f"2020-03-0{1 + c // 3} {10 + 2 * (c % 3)}:30" for c in cluster]
    metadata["empty"] = np.nan
    metadata["year"] = 2000 + cluster
    metadata["tiny"] = cluster * 1e-6
    script = "javascript:window.injected=true"
    metadata["picture"] = np.where(cluster == 1, script, IMAGE)
    metadata["page"] = [
        script if c == 1 else f"https://example.com/?item={i}"
        for i, c in enumerate(cluster)
    ]
    plot = datamapplot.create_interactive_plot(
        data_map,
        *labels,
        hover_text=hover_text,
        extra_point_data=metadata,
        on_click="window.clicked = `{code}`",
        widgets=[
            datamapplot.TitleWidget(title="Exploring", sub_title="A test page"),
            datamapplot.SearchWidget(),
            datamapplot.FilterWidget(
                [
                    Field("score", label="Score"),
                    Field("added", label="Added", format="%d %b"),
                    Field("kind", label="Kind"),
                    Field("hover_text", label="Text", kind="text"),
                ],
                initial={"score": (10, 45.5)},
            ),
            datamapplot.FilterWidget(
                [
                    Field("level", kind="category"),
                    Field("time", kind="date"),
                    "constant",
                    "empty",
                    "year",
                    "tiny",
                ],
                title="More filters",
                show_counts=False,
                location="drawer-left",
            ),
            datamapplot.PointDetailWidget(
                image_field="picture", link_field=Field("page", label="Read more")
            ),
            datamapplot.PointDetailWidget(
                fields=[Field("added", format="%B")],
                template="<b>{code}</b> <i>{kind}</i> {added}",
                title="Template",
                location="drawer-right",
            ),
            datamapplot.SelectionControlWidget(location="drawer-right"),
            datamapplot.ColormapSelectorWidget(fields=["score", "level"]),
            datamapplot.LegendWidget(),
            datamapplot.StoryWidget(
                [
                    StoryView("Everything", f"All points. {INJECTION}"),
                    StoryView(
                        "One topic",
                        "With a <em>long</em> name.",
                        cluster=LONG_NAME,
                        colormap="score",
                        html=True,
                    ),
                    StoryView(
                        "Some points",
                        bounds=(4, 6, -1, 1),
                        search="item 1",
                        filters={"added": ("2020-02-01", None), "level": [1]},
                    ),
                    StoryView(text="Close to a point", center=(5, 5), zoom=8),
                ],
                autoplay=60,
                share_link=True,
            ),
            datamapplot.StoryWidget(share_link=True, location="drawer-left"),
        ],
        selection_handler=[
            datamapplot.CompareSelection(
                {
                    "Nearby": "nearby",
                    "All": "all",
                    INJECTION: cluster == 1,
                    "": "groups",
                },
                text="kind",
                fields=[
                    Field("score", label="Score"),
                    Field("time", label="Time", kind="date"),
                    Field("level", label="Level", kind="category"),
                    "empty",
                ],
                example_field="hover_text",
                location="drawer-right",
            ),
            datamapplot.CompareSelection(text=None, n_nearby=5, max_points=50),
        ],
        **kwargs,
    )
    path = Path(output_dir) / "widget_explore.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    plot.save(str(path))
    return path


if __name__ == "__main__":
    print(build_page(sys.argv[1] if len(sys.argv) > 1 else "."))
