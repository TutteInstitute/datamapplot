Selection Handlers
==================

.. currentmodule:: datamapplot

Selection handlers do something with the points that readers select. They are given
to :func:`create_interactive_plot` as ``selection_handler``, one or a list of them.

Showing the Selection
---------------------

.. autoclass:: DisplaySample

.. autoclass:: DataTable

.. autoclass:: Statistics

.. autoclass:: CompareSelection

.. autoclass:: Histogram

.. autoclass:: WordCloud

Summaries
---------

.. autoclass:: LLMSummary

.. autoclass:: CohereSummary

Keeping the Selection
---------------------

.. autoclass:: TagSelection

.. autoclass:: ExportSelection

The Base of All Selection Handlers
----------------------------------

.. autoclass:: SelectionHandlerBase
