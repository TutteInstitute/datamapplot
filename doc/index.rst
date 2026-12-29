.. DataMapPlot documentation master file, created by
   sphinx-quickstart on Mon Dec 18 21:48:14 2023.
   You can adapt this file completely to your liking, but it should at least
   contain the root `toctree` directive.

.. image:: datamapplot_text_horizontal.png
  :width: 600
  :alt: DataMapPlot logo
  :align: center

DataMapPlot: Creating beautiful plot of data maps
=================================================

Creating beautiful plots of data maps. DataMapPlot is a small library designed to help you make beautiful data map
plots for inclusion in presentations, posters and papers. The focus is on producing static plots,
or simple interactive plots, that are great looking with as little work for you as possible. All you need to do is
label clusters of points in the data map and DataMapPlot will take care of the rest. While this involves automating
most of the aesthetic choices, the library provides a wide variety of ways to customize the resulting
plot to your needs.

User Guide
----------

DataMapPlot can be very simple to use, but also supports a lot of options for customization.
This guide will step you through, starting with a demo of what DataMapPlot can do
and followed by guides on basic usage, through to the more complicated options available.

.. toctree::
   :maxdepth: 1
   :caption: Getting started:

   intro_splash
   installation

.. toctree::
   :maxdepth: 1
   :caption: Static plotting:

   demo
   basic_usage
   customization
   label_over_points
   size_controls
   colour_controls
   placement_controls
   offline_fonts

.. toctree::
   :maxdepth: 1
   :caption: Interactive plotting:

   interactive_intro
   interactive_customization_options
   interactive_sizing_options
   interactive_colour_options
   selection_and_filtering
   interactive_colormaps
   widgets_and_layout
   widget_theming
   custom_widgets
   offline_mode

.. toctree::
   :maxdepth: 1
   :caption: Configuration, gallery, API and FAQ:

   configuration
   auto_examples/index
   community_projects
   api
   faq

.. toctree::
   :maxdepth: 1
   :caption: Odd corners and advanced usage:

   example_offline_fonts

.. toctree::
   :maxdepth: 1
   :caption: Contributing and development:

   dev_docs
   widget_catalogue
   ci_test_reports
   update_baselines

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
