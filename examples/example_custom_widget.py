"""
Example of a widget of your own: a list of the points with the highest values.

It checks its options in Python, follows the selection on the page, marks a point
on the map when it is clicked, and has a state that stories and links can restore.
The guide "Writing Your Own Widget" in the documentation goes through it.
"""

import json

import numpy as np
import pandas as pd

import datamapplot


class TopPointsWidget(datamapplot.WidgetBase):
    """The points of the selection with the highest or lowest values of a field.

    Parameters
    ----------
    field : str or Field
        A metadata column with numbers.

    n_points : int, optional
        How many points to list. Default is 5.

    **kwargs
        Additional keyword arguments passed to WidgetBase
    """

    def __init__(self, field, n_points=5, **kwargs):
        # The defaults of this widget; those who use it can give others.
        kwargs.setdefault("widget_id", "top-points")
        kwargs.setdefault("location", "top-right")
        super().__init__(**kwargs)
        self.field = datamapplot.Field.of(field)
        self.n_points = n_points

    def prepare(self, context):
        # Raises an error that lists the columns if there is no such column.
        field = self.field.resolve(context.metadata)
        if field.kind != "number":
            raise ValueError(f"{field.name!r} has no numbers")
        return {"field": field.to_dict(), "nPoints": self.n_points}

    @property
    def needs_d3(self):
        return self.field.format is not None

    # The panel
    @property
    def html(self):
        return f"""
<div id="{self.get_container_id()}" class="container-box more-opaque stack-box top-points">
  <div class="dmp-heading">
    <span class="top-points-title"></span>
    <button type="button" class="dmp-button"></button>
  </div>
  <div class="dmp-list"></div>
  <div class="dmp-empty">No points</div>
</div>
"""

    @property
    def css(self):
        return """
.top-points { width: 16em; }
.top-points .dmp-row { cursor: pointer; }
"""

    @property
    def javascript(self):
        return """
(() => {
  const id = WIDGET_ID;
  const container = document.getElementById(`${id}-container`);
  const { field, nPoints } = window.widgetData.widgets[id];
  const button = container.querySelector('button');
  const list = container.querySelector('.dmp-list');
  let lowest = false;

  function update() {
    const values = datamap.metaData[field.name];
    // A search without results is a selection too, of no points
    const hasSelection = datamap.dataSelectionManager.hasSelection();
    const points = (hasSelection ? [...datamap.getSelectedIndices()] : [...values.keys()])
      .filter((i) => values[i] !== null)
      .sort((a, b) => (lowest ? values[a] - values[b] : values[b] - values[a]))
      .slice(0, nPoints);

    button.textContent = lowest ? 'Lowest' : 'Highest';
    container.querySelector('.dmp-empty').hidden = points.length > 0;
    list.replaceChildren(...points.map((point) => {
      const row = document.createElement('div');
      row.className = 'dmp-row';
      const [name, value] = ['span', 'span'].map((tag) => document.createElement(tag));
      name.className = 'dmp-grow';
      // As text, so that nothing in the metadata is taken for HTML
      name.textContent = datamap.metaData.hover_text?.[point] ?? `Point ${point}`;
      value.textContent = handlerTools.formatValue(values[point], field);
      row.append(name, value);
      row.addEventListener('click', () => {
        datamap.markPoints(id, [point]);
        datamap.zoomToPoints([point]);
      });
      return row;
    }));
  }

  // What readers can set, for stories, links and other scripts
  const widget = {
    getState: () => ({ lowest }),
    setState(state) {
      lowest = Boolean(state.lowest);
      datamap.loaded.then(update);
    },
  };
  datamap.widgets = datamap.widgets || {};
  datamap.widgets[id] = widget;

  container.querySelector('.top-points-title').textContent = field.label;
  button.addEventListener('click', () => widget.setState({ lowest: !lowest }));
  datamap.onSelectionChange(id, update);
  datamap.loaded.then(update);
})();
""".replace(
            "WIDGET_ID", json.dumps(self.widget_id)
        )


def example_data(n_points=1000):
    """Five clusters of made-up papers, with metadata."""
    rng = np.random.default_rng(42)
    cluster = rng.integers(0, 5, n_points)
    data_map = rng.normal(size=(5, 2))[cluster] * 10 + rng.normal(size=(n_points, 2))
    labels = np.array([f"Topic {i + 1}" for i in cluster])
    metadata = pd.DataFrame(
        {
            "citations": rng.poisson(20, n_points),
            "year": rng.integers(2000, 2025, n_points),
        }
    )
    return data_map, labels, metadata


if __name__ == "__main__":
    data_map, labels, metadata = example_data()
    plot = datamapplot.create_interactive_plot(
        data_map,
        labels,
        hover_text=[f"Paper {i}" for i in range(len(labels))],
        extra_point_data=metadata,
        widgets=[
            datamapplot.TitleWidget(title="A widget of my own"),
            datamapplot.FilterWidget("year", location="top-left", order=1),
            TopPointsWidget(datamapplot.Field("citations", label="Citations")),
        ],
    )
    plot.save("custom_widget.html")
