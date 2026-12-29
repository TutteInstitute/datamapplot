Widgets
=======

.. currentmodule:: datamapplot

Widgets are given to :func:`create_interactive_plot` as ``widgets=[...]``. The guide
:doc:`widgets_and_layout` introduces them with examples, :doc:`widget_theming`
explains how to change their look, and :doc:`custom_widgets` how to write your own.

All widgets take the options of :class:`WidgetBase` as well as their own, such as
``location``, ``order``, ``collapsible``, ``visible`` and ``resizable``. In the list
below, ``**kwargs`` stands for these.

Titles and Logos
----------------

.. autoclass:: TitleWidget

.. autoclass:: LogoWidget

Finding and Selecting Points
----------------------------

.. autoclass:: SearchWidget

.. autoclass:: RESTSearchWidget

.. autoclass:: FilterWidget

.. autoclass:: HistogramWidget

.. autoclass:: SelectionControlWidget

Exploring the Map
-----------------

.. autoclass:: TopicTreeWidget

.. autoclass:: MiniMapWidget

.. autoclass:: PointDetailWidget

Colours and Layers
------------------

.. autoclass:: ColormapSelectorWidget

.. autoclass:: LegendWidget

.. autoclass:: LayerToggleWidget

Stories and Annotations
-----------------------

.. autoclass:: StoryWidget

.. autoclass:: StoryView

.. autoclass:: AnnotationWidget

.. autoclass:: TextNote

.. autoclass:: Arrow

.. autoclass:: Circle

.. autoclass:: Rectangle

Metadata Columns
----------------

.. autoclass:: Field
   :members: of, resolve

Layouts
-------

.. autoclass:: WidgetConfig

.. autofunction:: create_widget_from_config

.. autofunction:: load_widget_config_from_json

.. autofunction:: validate_widget_layout

.. autofunction:: merge_widget_configs

The Base of All Widgets
-----------------------

.. autoclass:: WidgetBase
   :members: prepare, html, css, javascript, needs_d3, get_container_id, resize_options

.. autoclass:: WidgetContext
   :members: n_points, scale, to_page
