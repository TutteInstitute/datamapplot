Ideas for New Widgets
=====================

This page is for those who would like to work on DataMapPlot, or who wonder whether
something is planned. It lists widgets that would be useful and **do not exist yet**, with
what each would need. The Python code shows how using them could look; none of it works
today. For the widgets that do exist, see :doc:`api_widgets`.

The ideas are in order of priority within each group. If you would like to work on one, or
have another idea, please `open an issue
<https://github.com/TutteInstitute/datamapplot/issues>`_ so that we can talk about the
details. The guide :doc:`custom_widgets` has all you need to get started.

What They Have in Common
------------------------

Several rules have served the existing widgets well, and new ones should follow them:

* What a widget does is chosen in Python. The panel on the page only has what readers need.
* Metadata columns are given as names or :class:`~datamapplot.Field` objects, and checked
  before the plot is made.
* A widget looks like the others in light and dark mode, using the shared style parts.
* Widgets work together through the selection, and can be restored by a story or a link.
* The page works as a single file, without a server, wherever that is possible.

The sizes are rough, and compare with existing widgets. *Small* is up to about 150 lines of
JavaScript, like :class:`~datamapplot.PointDetailWidget`. *Medium* is up to about 400, like
:class:`~datamapplot.FilterWidget` or :class:`~datamapplot.MiniMapWidget`. *Large* is more
than that, like :class:`~datamapplot.AnnotationWidget`. None of them include tests and
documentation.

Overview
--------

.. list-table::
   :header-rows: 1
   :widths: 34 33 13 20

   * - Widget
     - Extra data
     - Size
     - Needs a server
   * - Cluster summary
     - None
     - Medium
     - No
   * - Related points
     - Nearest neighbours
     - Small
     - No
   * - Saved views
     - None
     - Small
     - No
   * - Labels near the selection
     - None
     - Small
     - No
   * - Active filters
     - None
     - Small
     - No
   * - Help panel
     - None
     - Small
     - No
   * - Light and dark switch
     - None
     - Medium
     - No
   * - Image export
     - None
     - Medium
     - No
   * - Comparing groups
     - None
     - Medium
     - No
   * - Time animation
     - A date column
     - Small
     - No
   * - Chart of two fields
     - Two columns
     - Medium
     - No
   * - Image gallery
     - A column of images
     - Small
     - No
   * - Data quality
     - None
     - Medium
     - No
   * - Linked map
     - A second data map
     - Large
     - No
   * - Semantic search
     - Embeddings
     - Large
     - A model, or a server
   * - Chat with a selection
     - None
     - Medium
     - A language model
   * - Relabelling a selection
     - None
     - Medium
     - A language model
   * - Re-embedding a selection
     - Embeddings
     - Large
     - For the neighbours

Next
----

Cluster Summary
~~~~~~~~~~~~~~~

Click on a cluster's label to see what is in it: its size, the words that set it apart, and
how its metadata compares with all points. This is what
:class:`~datamapplot.PointDetailWidget` does for points.

.. code:: python

    ClusterSummaryWidget(fields=["year", "kind"], n_terms=10, text_field="abstract")

* **Data:** none. The labels already list the points of each cluster.
* **Builds on:** :class:`~datamapplot.CompareSelection`, which finds what sets points apart
  that readers have selected. Labels would have to respond to clicks, which they do not at
  present.
* **Open question:** with several layers of labels, whether the panel should offer the
  clusters above and below.

Related Points
~~~~~~~~~~~~~~

Choose a point to see the ones most similar to it, and where they are on the map. Neighbours
in the original space are often far apart in two dimensions, so this shows something that the
map cannot.

.. code:: python

    RelatedPointsWidget(neighbors=knn_indices, distances=knn_distances, fields="title")

* **Data:** an array with a row of neighbours for each point, as from pynndescent or UMAP.
  With 10 neighbours for each of a million points this gets large, so it should be written in
  a compact form rather than as JSON.
* **Builds on:** ``markPoints`` for the rings, and the list of the example in
  :doc:`custom_widgets`.

Saved Views
~~~~~~~~~~~

Readers keep views they would like to return to, give them names, and share them. This is
:class:`~datamapplot.StoryWidget` the other way around: written by the reader.

.. code:: python

    SavedViewsWidget(persist=True, allow_export=True)

* **Data:** none.
* **Builds on:** the state of widgets, which share links already use, and the storage in the
  browser that :class:`~datamapplot.AnnotationWidget` has. If exported views had the format
  of :class:`~datamapplot.StoryView`, a story could be put together on the page.

Labels Near the Selection
~~~~~~~~~~~~~~~~~~~~~~~~~

Fade the labels that are far from all selected points, since they distract from a small
selection (`issue 106 <https://github.com/TutteInstitute/datamapplot/issues/106>`_). This may
be better as an option of the plot than as a widget.

.. code:: python

    create_interactive_plot(..., fade_labels_on_selection=True)

* **Data:** none; the labels list their points.
* **Builds on:** the "Filter labels" checkbox of :class:`~datamapplot.SearchWidget`, which
  hides the labels of clusters without results.

Active Filters
~~~~~~~~~~~~~~

A bar that lists everything that limits the selection, such as a search, a range of a
histogram and a lasso, each with a button to remove it. With several widgets in drawers, it
is hard to tell why so few points are left.

.. code:: python

    ActiveFiltersWidget(location="top-left", show_count=True)

* **Data:** none.
* **Builds on:** the selections by key. Each widget would need a way to describe its
  selection, for instance "year: 2015 to 2020", and to clear its own controls.

Help Panel
~~~~~~~~~~

A button that explains the map: what the points are, what the widgets do, and which keys can
be used. It could open by itself on the first visit.

.. code:: python

    HelpWidget(text="Each point is a paper.", show_shortcuts=True, open_first=True)

* **Data:** none.
* **Builds on:** each widget could contribute a line about itself, so that the help fits the
  plot.

Light and Dark Switch
~~~~~~~~~~~~~~~~~~~~~

Let readers choose, or follow the setting of their system.

.. code:: python

    ThemeSwitchWidget(default="system")

* **Data:** none, but the colours of the labels depend on ``darkmode`` and are chosen in
  Python. Both sets would have to be on the page.
* **Builds on:** the theme is made of CSS variables, so the widgets themselves only need the
  other set of values.

Image Export
~~~~~~~~~~~~

Save the map as it is shown, as a PNG file in a chosen size.

.. code:: python

    ImageExportWidget(scale=2, include_legend=True)

* **Data:** none.
* **Builds on:** points and labels are drawn on a canvas, which can be saved. The title and
  the legend are HTML, so they have to be drawn separately.

Later
-----

Comparing Groups
~~~~~~~~~~~~~~~~

Put two or more saved groups side by side: how large they are, how much they overlap, and
where their metadata differs.

.. code:: python

    CompareGroupsWidget(fields=["year", "kind"], max_groups=3)

* **Data:** none.
* **Builds on:** the groups of :class:`~datamapplot.SelectionControlWidget`, and the charts of
  :class:`~datamapplot.Histogram`. :class:`~datamapplot.CompareSelection` already compares a
  selection with one group at a time.

Time Animation
~~~~~~~~~~~~~~

Play through a date column, to see how the map fills up over the years.

.. code:: python

    TimeAnimationWidget("published", window="1Y", cumulative=False, seconds=20)

* **Data:** a column of dates or numbers.
* **Builds on:** the range slider of :class:`~datamapplot.FilterWidget`, and the play button
  of :class:`~datamapplot.StoryWidget`. This may be better as an option of the former.

Chart of Two Fields
~~~~~~~~~~~~~~~~~~~

A scatter plot, or bars for a category, in which part of the chart can be selected.

.. code:: python

    ChartWidget(x="year", y="citations", color_by="kind", aggregate=None)

* **Data:** the columns.
* **Builds on:** the brush of :class:`~datamapplot.HistogramWidget`. A scatter plot of very
  many points needs a canvas rather than SVG.

Image Gallery
~~~~~~~~~~~~~

Show the selected points as a grid of pictures, for maps of images or products.

.. code:: python

    ImageGallery("image_url", caption="name", n_samples=60)

* **Data:** a column with addresses of images. Images inside the page make the file large.
* **Builds on:** :class:`~datamapplot.DisplaySample`; this would be a selection handler.

Data Quality
~~~~~~~~~~~~

Lists how many values are missing in each column, and which points have unusual ones, and
selects them with a click. Useful while a data map is being made, less so for its readers.

.. code:: python

    DataQualityWidget(fields=None, outliers="iqr")

* **Data:** none; most of it can be computed in ``prepare``.

Linked Map
~~~~~~~~~~

Show the same points in a second layout, for instance with other parameters of UMAP. What is
selected in one is selected in both.

.. code:: python

    LinkedMapWidget(other_data_map, width=400, height=300)

* **Data:** a second position for each point.
* **Builds on:** the drawing of :class:`~datamapplot.MiniMapWidget`. It would need its own
  lasso, pan and zoom.

With a Model or a Server
------------------------

Semantic Search
~~~~~~~~~~~~~~~

Find points by meaning rather than by words. If you have a server for this,
:class:`~datamapplot.RESTSearchWidget` can already use it. The idea here is a search that
works inside the page.

.. code:: python

    SemanticSearchWidget(embeddings, model="all-MiniLM-L6-v2", n_results=50)

* **Data:** the embedding of each point, made with the same model. These are much larger than
  the map itself, so they would have to be compressed.
* **Needs:** a model that runs in the browser, which has to be downloaded by each reader.

Chat with a Selection
~~~~~~~~~~~~~~~~~~~~~

Ask questions about the selected points (`issue 169
<https://github.com/TutteInstitute/datamapplot/issues/169>`_).

.. code:: python

    ChatWithSelection(providers=["anthropic", "openai"], text_field="abstract")

* **Data:** the texts.
* **Builds on:** :class:`~datamapplot.LLMSummary`, and has the same limits. Readers need their
  own key, and only part of a large selection fits in a request. An address of your own
  server, instead of a provider, would avoid the keys.

Relabelling a Selection
~~~~~~~~~~~~~~~~~~~~~~~

Have a language model suggest a name for the selected points, and put it on the map.

.. code:: python

    LabelSelection(providers=["anthropic"], text_field="title")

* **Data:** the texts.
* **Builds on:** :class:`~datamapplot.LLMSummary` for the request, and
  :class:`~datamapplot.AnnotationWidget` for the label, which can then be moved and exported.

Re-embedding a Selection
~~~~~~~~~~~~~~~~~~~~~~~~

Run UMAP again on the selected points only, to see structure that the whole map hides. There
is a first version of this in `pull request 238
<https://github.com/TutteInstitute/datamapplot/pull/238>`_.

* **Data:** the original vectors. In the pull request they stay on a small server, which
  finds the nearest neighbours of the selected points; UMAP itself runs in the browser.
* **Open question:** whether small data maps could do without the server.
