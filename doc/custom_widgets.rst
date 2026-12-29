Writing Your Own Widget
=======================

The widgets that come with DataMapPlot cover the common cases, but sooner or later you
will want something that fits your own data. A widget is a small Python class: it checks
its options against the data, and provides the HTML, CSS and JavaScript for the page. In
return it can be placed, themed and combined just like the others.

This guide goes through a complete widget, which lists the points with the highest values
of a metadata column. When readers select part of the map, it lists the highest ones
among those. Clicking on one of them zooms to it. You can find the whole file in
`examples/example_custom_widget.py
<https://github.com/TutteInstitute/datamapplot/blob/main/examples/example_custom_widget.py>`_.

Options and Data
----------------

Let's start with the Python side.

.. literalinclude:: ../examples/example_custom_widget.py
   :language: python
   :pyobject: TopPointsWidget
   :end-before: # The panel

There are three things to note.

**The constructor passes on what it does not know.** The options that all widgets share,
such as ``location``, ``order`` and ``collapsible``, are handled by
:class:`~datamapplot.WidgetBase`. Using ``setdefault`` gives your widget defaults that can
still be changed. Every widget needs a ``widget_id``; if a plot has two of your widgets,
the second one gets another id, so do not write the id into your HTML or JavaScript by hand.

**A column is a** :class:`~datamapplot.Field`. That way it can be given either as the name
of a column, or with a label and a format.

**The** ``prepare`` **method sees the plot.** It is called once for each plot, before
anything is written. Its ``context`` is a :class:`~datamapplot.WidgetContext`, with the
``metadata``, the ``labels`` and the ``points``. This is the place to complain about
options that do not fit the data, since an error in Python is much easier to understand
than a panel that stays empty. Whatever it returns is written to the page as JSON, where
your script can find it as ``window.widgetData.widgets[widget_id]``. Missing values
become ``null``, and numbers and dates from NumPy and pandas are taken care of.

The metadata is on the page already, so there is no need to return that. If your widget has
positions in the coordinates of the data map, convert them with ``context.to_page(x, y)``.

The Panel
---------

The HTML is a single element with the id from ``get_container_id()``:

.. literalinclude:: ../examples/example_custom_widget.py
   :language: python
   :pyobject: TopPointsWidget.html

The classes are what makes it look like the other widgets. ``container-box`` is the panel
itself, with the colours and corners of the theme. The parts inside have classes that start
with ``dmp-``:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Class
     - Used for
   * - ``dmp-heading``
     - The title of the panel, with a line below; it may have a button on the right
   * - ``dmp-section``, ``dmp-label``
     - A group of controls, and its heading
   * - ``dmp-field``
     - A label and a control on one line, aligned over several lines
   * - ``dmp-list``, ``dmp-row``, ``dmp-grow``
     - A list, its rows, and the part of a row that takes up the space that is left. A row
       with the class ``active`` stands out
   * - ``dmp-table``
     - A table with names on the left and numbers on the right
   * - ``dmp-button``
     - A button; add ``primary``, ``danger`` or ``icon`` for other kinds
   * - ``dmp-segments``
     - Buttons joined into one, of which the chosen one has the class ``active``
   * - ``dmp-search``
     - Around a text input, to show a magnifier
   * - ``dmp-text``, ``dmp-muted``, ``dmp-empty``
     - Running text, less important text, and a message that there is nothing to show
   * - ``dmp-swatch``
     - A small square of colour
   * - ``dmp-scroll``
     - Something that scrolls if it is too long

If you need CSS of your own, use the theme's variables rather than fixed colours and
sizes, for instance ``var(--dmp-accent-color)`` and ``var(--dmp-space)``. Your widget then
works in light and dark mode, and with any ``widget_theme``. All of them are listed in
:doc:`widget_theming`. The icons of the other widgets are available in JavaScript, as SVG
text: ``widgetIcons.close``, ``widgetIcons.download`` and so on.

If you use values from Python in your HTML, pass them through ``html.escape``.

The Script
----------

Your JavaScript runs when the page opens. At that point the panel is there, but the
points and the metadata may still be loading. ``WIDGET_ID`` stands for the id of the
widget, which the Python method fills in with ``json.dumps(self.widget_id)``.

.. literalinclude:: ../examples/example_custom_widget.py
   :language: javascript
   :start-after: def javascript(self):
   :end-before: """.replace(
   :lines: 2-

Again, a few things are worth pointing out.

**Wait for the data.** ``datamap.loaded`` is a promise that resolves once everything is
there. Before that, ``datamap.metaData`` is ``null``.

**Finding nothing is not the same as selecting nothing.** Without a selection, a widget
usually shows all points. After a search without results there is a selection, but it is
empty. ``datamap.dataSelectionManager.hasSelection()`` tells you which of the two it is.

**Listen under your own id.** All listeners have a key, here the id of the widget, so that
widgets do not replace each other's.

**Metadata is text.** Titles and descriptions often have a ``<`` in them, and data from
elsewhere may have worse. Use ``textContent``, or ``escapeHtml(text)`` if you do build HTML.

**Have a state.** If readers can set something in your widget, register an object with
``getState`` and ``setState`` in ``datamap.widgets``. Then the links that a
:class:`~datamapplot.StoryWidget` creates will include it. The state has to be something
that can be written as JSON.

If the script fails, there is an error in the browser's console that names the widget. The
other widgets still work.

Selecting Points
----------------

The example only reads the selection. To *make* one, give it a key, which again should be
the id of your widget:

.. code:: javascript

    datamap.addSelection(points, id, { mode: 'replace' });
    datamap.removeSelection(id);

Selections with different keys are combined: only the points in all of them are shown.
So a reader can search, filter, and use your widget together. The ``mode`` says what
happens with the previous selection of *your* widget. Controls that show what is selected,
such as sliders and lists, should use ``'replace'``. If you leave it out, it is whatever the
reader has chosen in the :class:`~datamapplot.SelectionControlWidget`, as for the lasso.

What the Page Offers
--------------------

These are the parts of ``datamap`` that widgets can use.

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Data
     -
   * - ``loaded``
     - A promise that resolves once all data is there
   * - ``metaData``
     - The columns of the metadata, by name: ``metaData.hover_text[i]``. Dates are text
   * - ``pointData``
     - The positions of the points, as ``pointData.x[i]`` and ``pointData.y[i]``
   * - ``labelData``
     - The labels, as a list of objects
   * - ``findPoints(text, {fields, match, caseSensitive})``
     - The points that match a search

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Selection
     -
   * - ``getSelectedIndices()``
     - The selected points, as a ``Set``; also empty if there is no selection
   * - ``dataSelectionManager.hasSelection()``
     - Whether there is a selection, even one without points
   * - ``addSelection(points, key, {mode})``
     - Select points. The modes are ``'replace'``, ``'add'``, ``'subtract'`` and
       ``'intersect'``
   * - ``removeSelection(key)``, ``clearSelections()``
     - Remove one selection, or all of them
   * - ``markPoints(id, points)``
     - Mark points with a ring, instead of those marked before with this id

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - The map
     -
   * - ``getViewState()``, ``setViewState(viewState)``
     - What part of the map is shown: ``{longitude, latitude, zoom}``
   * - ``zoomToPoints(points)``, ``zoomToBounds([xmin, xmax, ymin, ymax])``
     - Move the map
   * - ``recolorPoints(colorData, name)``, ``resetPointColors()``
     - Change the colours of the points
   * - ``setLayerVisibility(id, visible)``, ``setLayerOpacity(id, opacity)``
     - Show, hide or fade a layer

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Events
     - Each has a counterpart that starts with ``off``, to stop listening
   * - ``onSelectionChange(id, handler)``
     - After the selection has changed
   * - ``onPointColorsChange(id, handler)``
     - After the colours have changed, for instance with another colormap
   * - ``onViewStateChange(id, handler)``
     - While the map moves; the handler gets ``{viewState}``
   * - ``onClick(id, handler)``, ``onHover(id, handler)``
     - A click, or the pointer, on the map; the handler gets what deck.gl passes on, where
       ``info.index`` is the point, or -1
   * - ``addPointAction(id, {label, run})``
     - Adds a button to the card that touch screens show for a point

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Widgets
     -
   * - ``widgets[id]``
     - The other widgets, by their id
   * - ``getWidgetStates()``, ``setWidgetStates(states)``
     - What readers have set in all widgets

Libraries
---------

If you need a JavaScript library, list it as a dependency. It is loaded before your script
runs:

.. code:: python

    class NetworkWidget(datamapplot.WidgetBase):
        dependencies = ["https://unpkg.com/cytoscape@3.30.2/dist/cytoscape.min.js"]

Addresses that end in ``.css`` are loaded as style sheets. d3 does not have to be listed;
have ``needs_d3`` return ``True`` instead, as the example does if its field has a format.
For plots with ``offline_mode=True`` the library has to be in the offline cache; you can add
it with ``dmp_offline_cache --js_urls`` and its address.

Trying It Out
-------------

Your widget goes into the list with all the others:

.. code:: python

    plot = datamapplot.create_interactive_plot(
        data_map,
        labels,
        hover_text=titles,
        extra_point_data=metadata,
        widgets=[
            datamapplot.TitleWidget(title="My Data Map"),
            datamapplot.FilterWidget("year", location="top-left", order=1),
            TopPointsWidget(datamapplot.Field("citations", label="Citations")),
        ],
    )

Before you share it, it is worth trying a few things that are easily forgotten:

* ``darkmode=True``;
* each kind of ``location``, since a drawer has another width than a corner;
* two of your widgets in one plot;
* metadata with missing values;
* filters or a search that find nothing.

If your widget would be useful to others, we would love to hear about it. The
:doc:`widget_catalogue` has a list of ideas, and the :doc:`dev_docs` explain how to
contribute.
