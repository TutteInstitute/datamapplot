from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
import html
import json
import re
import string

from datamapplot.config import ConfigManager
from datamapplot.fields import Field, filter_field
from datamapplot.widgets import _point_indices, normalize_location, SelectionWidget


cfg = ConfigManager()

_DEFAULT_TAG_COLORS = [
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#d62728",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#7f7f7f",
    "#bcbd22",
    "#17becf",
    "#a6008a",
    "#656100",
    "#8aa6ff",
    "#007155",
    "#ce968a",
    "#6139f3",
    "#82b692",
    "#ae8210",
    "#ae9ebe",
    "#5d5d79",
    "#ce86ff",
    "#398e92",
    "#b65504",
    "#ce31d7",
    "#758a55",
    "#9204c6",
    "#187100",
    "#965982",
    "#ef6959",
    "#5d79ff",
    "#7986b2",
    "#b2a66d",
    "#5d614d",
    "#009e71",
    "#00a2e7",
    "#8ea6ae",
    "#8a9a0c",
    "#9e7d5d",
    "#00c66d",
    "#246979",
    "#65c210",
    "#865510",
    "#a23118",
    "#9e7dff",
    "#9239fb",
    "#00c2a6",
    "#ae7d9e",
    "#6165b2",
    "#aaa69e",
    "#005def",
    "#754d8e",
    "#ce7d49",
    "#ba5549",
    "#f35dff",
    "#df9600",
    "#be4dff",
    "#55716d",
    "#8ab65d",
    "#6d9686",
    "#e75500",
    "#75616d",
    "#4d713d",
    "#5d8200",
    "#9e45a6",
    "#7daed7",
    "#867596",
    "#5d798e",
    "#ba75c6",
    "#be55a2",
    "#827135",
    "#008641",
    "#5d96b2",
    "#ae9ae7",
    "#61a261",
    "#b6756d",
    "#5daaa6",
    "#eb41c6",
    "#8e9e7d",
    "#9e8e96",
    "#b69e10",
    "#6d49b6",
    "#867d00",
    "#a66d2d",
    "#ca92c6",
    "#6592df",
    "#4d8265",
    "#7d6d5d",
    "#7d65ef",
    "#45658a",
    "#8a8e9e",
    "#d29a55",
    "#b220df",
    "#9a8e4d",
    "#0086eb",
    "#00829e",
    "#969eca",
    "#c614aa",
    "#007975",
    "#9a86be",
    "#5d6165",
    "#c67100",
    "#755939",
    "#9a4d24",
    "#8e3d7d",
    "#c23900",
    "#6d7961",
    "#eb8a69",
    "#35baeb",
    "#b29679",
    "#718a8e",
    "#9e69a2",
    "#ae75e3",
    "#008a00",
    "#3561ae",
    "#8e9692",
    "#a66549",
    "#7d82db",
    "#00a2b6",
    "#24b682",
    "#9e00aa",
    "#08ba39",
    "#8a49ba",
    "#75659e",
    "#008e79",
    "#5579c6",
    "#927186",
    "#558a41",
    "#755171",
]


def _js(value):
    """Write a Python value as JavaScript, for use inside a script element."""
    return json.dumps(value).replace("</", "<\\/")


def _word_list(stop_words):
    """The stop words to use: the given ones, or by default English ones."""
    return sorted(ENGLISH_STOP_WORDS) if stop_words is None else list(stop_words)


def _as_fields(columns):
    """Fields for the given columns: names or fields, a single one or a list."""
    if columns is None:
        return None
    if isinstance(columns, (str, Field)):
        columns = [columns]
    return [Field.of(column) for column in columns]


def _resolve(fields, context):
    """Check that the metadata has the columns, and find out their kinds."""
    return fields and [field.resolve(context.metadata) for field in fields]


def _fields_js(fields):
    """The fields by the name of their column, for JavaScript."""
    return _js({str(field.name): field.to_dict() for field in fields or []})


def _names(fields):
    return None if fields is None else [str(field.name) for field in fields]


def _format_dependencies(fields):
    """The scripts needed for the formats of fields."""
    if any(field.format for field in fields or []):
        return ["https://unpkg.com/d3@latest/dist/d3.min.js"]
    return []


def _add_handler(callback, other_triggers):
    """JavaScript that calls a handler for lasso selections and other triggers."""
    lines = [f"datamap.addSelectionHandler({callback});"]
    for trigger in other_triggers or []:
        lines.append(f"datamap.addSelectionHandler({callback}, {_js(trigger)});")
    return "\n".join(lines) + "\n"


class SelectionHandlerBase:
    """Base class for selection handlers. Selection handlers are used to define custom behavior
    when text items are selected on the plot. This can include displaying additional information
    about the selected text items, generating visualizations based on the selected text items, or
    interacting with external APIs to process the selected text items.

    Parameters
    ----------
    location : str, optional
        The location for the handler's display element. Should be one of:
        "top-left", "top-right", "bottom-left", "bottom-right",
        "left-drawer", "right-drawer", "bottom-drawer".
        Default is None.

    order : int, optional
        The stacking order within the location (0-100, lower values appear first).
        Default is 50.

    dependencies : list, optional
        A list of URLs for external dependencies required by the selection handler. Default is an empty list.

    resizable : bool, optional
        Whether the user can resize the handler's display container by dragging
        a handle in its corner. Default is False.

    """

    def __init__(self, location=None, order=50, resizable=False, **kwargs):
        self.location = normalize_location(location)
        self.order = order if order is not None else 50
        self.resizable = resizable
        if "dependencies" in kwargs:
            self.dependencies = kwargs["dependencies"]
        else:
            self.dependencies = []
        self._widgets = []

    @property
    def widgets(self):
        """Return widget instances owned by this handler.

        Subclasses that embed widgets for their display should populate
        ``self._widgets`` during ``__init__``. The rendering pipeline
        collects these and feeds them into the widget system so that
        HTML/CSS/JS are placed via the template rather than via
        ``custom_html``/``custom_css``.
        """
        return list(self._widgets)

    def prepare(self, context):
        """Check the options against the contents of the plot.

        Called once per plot, before the properties below are used.

        Parameters
        ----------
        context : WidgetContext
            The contents of the plot.
        """

    @property
    def javascript(self):
        return ""

    @property
    def css(self):
        return ""

    @property
    def html(self):
        return ""


class DisplaySample(SelectionHandlerBase):
    """A selection handler that displays a sample of the selected text items in a container on the page.
    The sample will be randomly selected from the full selection of text items, and the number of samples
    can be controlled by the `n_samples` parameter.

    A resample button is also provided to generate a new sample of text items from the selection.

    Parameters
    ----------
    n_samples : int, optional
        The number of samples to display. Default is 256.

    font_family : str, optional
        The font family to use for the displayed text. Default is None.

    fields : str, Field or list, optional
        What to show for each point: columns of the metadata, or
        :class:`~datamapplot.Field` objects. The first one is the text, and the
        others are listed below it with their labels. With a ``template``, how to
        format the columns in it. Default is None (the hover text).

    template : str, optional
        HTML to show for each point, with ``{column}`` for its metadata:
        ``"<b>{title}</b> ({year})"``. The metadata itself is shown as plain
        text, unless it is a ``Field`` with ``html=True`` among the ``fields``.
        Default is None.

    zoom_on_click : bool, optional
        Whether clicking on an item moves the map to its point. Default is False.

    location : str, optional
        The location of the container on the page. Default is "drawer-right".

    order : int, optional
        The stacking order within the location. Default is 10.

    cdn_url : str, optional
        Where to load the libraries it needs from. Default is "unpkg.com".

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.

    """

    @cfg.complete(unconfigurable={"self", "n_samples"})
    def __init__(
        self,
        n_samples=256,
        font_family=None,
        location="drawer-right",
        order=10,
        cdn_url="unpkg.com",
        other_triggers=None,
        fields=None,
        template=None,
        zoom_on_click=False,
        **kwargs,
    ):
        self._fields = _as_fields(fields)
        super().__init__(
            location=location,
            order=order,
            dependencies=[
                f"https://{cdn_url}/jquery@3.7.1/dist/jquery.min.js",
                *_format_dependencies(self._fields),
            ],
            **kwargs,
        )
        self.fields = fields
        self.template = template
        self.zoom_on_click = zoom_on_click
        self.n_samples = n_samples
        self.font_family = font_family
        self.other_triggers = other_triggers

        # Build inner HTML for the widget container
        inner_html = '<div id="selection-display"></div>'
        heading_html = (
            '<span class="dmp-row">'
            '<button class="dmp-button" id="display-sample-resample">Resample</button>'
            '<button class="dmp-button icon" id="display-sample-clear"'
            ' title="Clear the selection"></button></span>'
        )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="selection",
                title="Selection Sample",
                location=self.location,
                order=self.order,
                inner_html=inner_html,
                heading_html=heading_html,
            )
        ]

    def prepare(self, context):
        self._fields = _resolve(self._fields, context)
        for name in re.findall(r"\{([^{}]+)\}", self.template or ""):
            Field(name).resolve(context.metadata)

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        names = _names(self._fields) or ["hover_text"]
        return f"""
// DisplaySample handler
const container = document.getElementById("{container_id}");
const display = document.getElementById("selection-display");

const sampleTemplate = {_js(self.template)};
const sampleFields = {_fields_js(self._fields)};
const [mainField, ...otherFields] = {_js(names)};
const zoomOnClick = {_js(bool(self.zoom_on_click))};

function describePoint(i) {{
    if (sampleTemplate !== null) return handlerTools.fillTemplate(sampleTemplate, i, sampleFields);
    const format = name => handlerTools.formatHtml(datamap.metaData[name]?.[i], sampleFields[name]);
    const others = otherFields
        .filter(name => (datamap.metaData[name][i] ?? null) !== null)
        .map(name => `<div class="dmp-muted">${{escapeHtml(sampleFields[name].label)}}: ${{format(name)}}</div>`);
    return format(mainField) + others.join("");
}}

function populateList(selectedPoints) {{
    const list = document.createElement("ul");
    list.className = "dmp-text";
    for (const i of handlerTools.sample(selectedPoints, {self.n_samples})) {{
        const item = list.appendChild(document.createElement("li"));
        item.innerHTML = describePoint(i);
        if (!zoomOnClick) continue;
        item.style.cursor = "pointer";
        item.addEventListener("click", event => {{
            if (!event.target.closest("a")) datamap.zoomToPoints([i]);
        }});
    }}
    display.replaceChildren(list);
}}

const samplerCallback = handlerTools.withMetaData(selectedPoints => {{
    if (selectedPoints.length === 0) {{
        container.hideWidget();
        return;
    }}
    populateList(selectedPoints);
    container.showWidget();
}});

document.getElementById("display-sample-resample").onclick = () => {{
    populateList(datamap.getSelectedIndices());
}};

document.getElementById("display-sample-clear").innerHTML = widgetIcons.close;
document.getElementById("display-sample-clear").onclick = () => {{
    container.hideWidget();
    datamap.removeSelection(datamap.lassoSelectionItemId);
}};

{_add_handler("samplerCallback", self.other_triggers)}"""

    @property
    def css(self):
        container_id = self._widgets[0].get_container_id()
        font = f"font-family: {self.font_family};" if self.font_family else ""
        return f"""
#{container_id} {{
    {font}
}}
#selection-display ul {{
    margin: 0;
    padding: 0;
    list-style: none;
}}
#selection-display li {{
    padding: calc(var(--dmp-space) / 2) 0;
}}
#selection-display li + li {{
    border-top: var(--dmp-divider);
}}
"""

    @property
    def html(self):
        return ""


class WordCloud(SelectionHandlerBase):
    """A selection handler that generates a word cloud from the selected text items. The word cloud
    is displayed in a container on the page, and the number of words in the cloud can be controlled
    by the `n_words` parameter.

    The word cloud is generated using the d3-cloud library, and the appearance of the word cloud can
    be customized using the `width`, `height`, `font_family`, `stop_words`, `n_rotations`, and `color_scale`
    parameters.

    Parameters
    ----------
    n_words : int, optional
        The number of words to display in the word cloud. Default is 256.

    width : int, optional
        The width of the word cloud container. Default is 500.

    height : int, optional
        The height of the word cloud container. Default is 500.

    font_family : str, optional
        The font family to use for the word cloud. Default is None (the plot's
        font).

    stop_words : list, optional
        A list of stop words to exclude from the word cloud. Default is the English stop words from scikit-learn;
        with an empty list, no words are excluded.

    n_rotations : int, optional
        The number of rotations to use for the words in the word cloud. Default is 0. More rotations can make the
        word cloud more visually interesting, at the cost of readability.

    color_scale : str, optional
        The color scale to use for the word cloud: any d3 color scale name, with an optional
        "_r" suffix to reverse the color scale. By default, "YlGnBu" in the direction that makes
        large words stand out, in light and dark mode.

    location : str, optional
        The location of the word cloud container on the page. Default is "bottom-right".
        Should be one of "top-left", "top-right", "bottom-left", or "bottom-right".

    field : str or Field, optional
        The metadata column with the text to take words from. Default is
        "hover_text".

    use_idf : bool, optional
        Whether words that occur in few of all texts count for more. Default is
        False.

    order : int, optional
        The stacking order within the location. Default is 50.

    cdn_url : str, optional
        Where to load the libraries it needs from. Default is "unpkg.com".

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.

    """

    @cfg.complete(unconfigurable={"self", "width", "height", "n_words"})
    def __init__(
        self,
        n_words=256,
        width=500,
        height=500,
        font_family=None,
        stop_words=None,
        n_rotations=0,
        use_idf=False,
        color_scale=None,
        location="bottom-right",
        order=50,
        cdn_url="unpkg.com",
        other_triggers=None,
        field="hover_text",
        **kwargs,
    ):
        super().__init__(
            location=location,
            order=order,
            dependencies=[
                f"https://{cdn_url}/d3@latest/dist/d3.min.js",
                f"https://{cdn_url}/d3-cloud@1.2.7/build/d3.layout.cloud.js",
                f"https://{cdn_url}/jquery@3.7.1/dist/jquery.min.js",
            ],
            **kwargs,
        )
        self.field = Field.of(field).name
        self.n_words = n_words
        self.width = width
        self.height = height
        self.font_family = font_family
        self.stop_words = _word_list(stop_words)
        self.n_rotations = min(22, n_rotations)
        self.use_idf = str(use_idf).lower()
        if color_scale is None:
            self.color_scale = None
            self.color_scale_reversed = False
        elif color_scale.endswith("_r"):
            self.color_scale = string.capwords(color_scale[:1]) + color_scale[1:-2]
            self.color_scale_reversed = True
        else:
            self.color_scale = string.capwords(color_scale[:1]) + color_scale[1:]
            self.color_scale_reversed = False
        self.other_triggers = other_triggers

        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="word-cloud",
                location=self.location,
                order=self.order,
                width=self.width,
                inner_html="",
            )
        ]

    def prepare(self, context):
        if self.field != "hover_text":
            Field(self.field).resolve(context.metadata)

    def _color_scale_js(self):
        """A function in JavaScript from the size of a word to its color."""
        if self.color_scale is not None:
            domain = "width / 10, 0" if self.color_scale_reversed else "0, width / 10"
            return (
                f"d3.scaleSequential(d3.interpolate{self.color_scale})"
                f".domain([{domain}])"
            )
        # The larger, the more contrast with the panel, on which text is dark or light
        return (
            "(d3.lab(getComputedStyle(wordCloudItem).color).l > 50"
            " ? size => d3.interpolateYlGnBu(0.6 - 0.5 * size / (width / 10))"
            " : size => d3.interpolateYlGnBu(0.5 + 0.5 * size / (width / 10)))"
        )

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        return f"""
// WordCloud handler
const stopWords = new Set({_js(self.stop_words)});
const useIdf = {self.use_idf};
const wordCloudColumn = {_js(str(self.field))};
const _ROTATIONS = [0, -90, 90, -45, 45, -30, 30, -60, 60, -15, 15, -75, 75, -7.5, 7.5, -22.5, 22.5, -52.5, 52.5, -37.5, 37.5, -67.5, 67.5];
const wordCloudItem = document.getElementById("{container_id}");

const wordCloudSvg = d3.select("#{container_id}").append("svg")
    .attr("width", {self.width})
    .attr("height", {self.height})
    .attr("viewBox", "0 0 {self.width} {self.height}")
    .append("g")
    .attr("transform", "translate(" + {self.width} / 2 + "," + {self.height} / 2 + ")");

// How much each word tells: words that many points have in common tell less
let inverseFrequency = null;
function computeInverseFrequency() {{
    const allTexts = handlerTools.texts(datamap.selected.keys(), wordCloudColumn);
    const pointCounts = new Map();
    for (const text of allTexts) {{
        for (const word of handlerTools.countWords([text], stopWords).keys()) {{
            pointCounts.set(word, (pointCounts.get(word) || 0) + 1);
        }}
    }}
    pointCounts.forEach((count, word) => {{
        pointCounts.set(word, Math.max(0, Math.log(allTexts.length / (0.5 + count))));
    }});
    return pointCounts;
}}

// The words to show, and their sizes from 0 to 1
function sizeWords(texts) {{
    if (useIdf && inverseFrequency === null) inverseFrequency = computeInverseFrequency();
    const words = Array.from(handlerTools.countWords(texts, stopWords), ([text, count]) => ({{
        text,
        size: Math.sqrt(count) * (useIdf ? inverseFrequency.get(text) || 0 : 1),
    }})).filter(d => d.size > 0).sort((a, b) => b.size - a.size).slice(0, {self.n_words});
    return words.map(({{ text, size }}) => ({{ text, size: size / words[0].size }}));
}}

function generateWordCloud(words) {{
  const width = {self.width};
  const height = {self.height};
  const wordCloudFont = {json.dumps(self.font_family) if self.font_family else "getComputedStyle(document.body).fontFamily"};

  const colorScale = {self._color_scale_js()};

  // Configure a cloud layout
  const layout = d3.layout.cloud()
    .size([width, height])
    .words(
        words.map(d => ({{text: d.text, size: d.size * width / 10}}))
            .filter(d => d.size >= 4)  // Smaller words are specks
    )
    .padding(1)
    .rotate(() => _ROTATIONS[~~(Math.random() * {self.n_rotations})])
    .font(wordCloudFont)
    .fontSize(d => d.size)
    .fontWeight(d => Math.max(300, Math.min(d.size * 9000 / width, 900)))
    .on("end", draw);

  layout.start();

  function draw(words) {{
    const t = d3.transition().duration(300);
    
    // Update existing words
    const text = wordCloudSvg.selectAll("text")
      .data(words, d => d.text);
    
    // Remove old words
    text.exit()
      .transition(t)
      .attr("fill-opacity", 0)
      .attr("font-size", 1)
      .remove();
    // Add new words
    text.enter()
      .append("text")
      .attr("text-anchor", "middle")
      .attr("fill-opacity", 0)
      .attr("font-size", 1)
      .attr("font-family", wordCloudFont)
      .text(d => d.text)
      .merge(text) // Merge enter and update selections
      .transition(t)
      .attr("transform", d => "translate(" + [d.x, d.y] + ")rotate(" + d.rotate + ")")
      .attr("fill-opacity", 1)
      .attr("font-size", d => d.size)
      .attr("font-weight", d => Math.max(300, Math.min(d.size * 9000 / width, 900)))
      .attr("fill", d => colorScale(d.size));
  }}
}}

const wordCloudCallback = handlerTools.withMetaData(selectedPoints => {{
    if (selectedPoints.length === 0) {{
        wordCloudItem.hideWidget();
        return;
    }}
    wordCloudItem.showWidget();
    generateWordCloud(sizeWords(handlerTools.texts(handlerTools.sample(selectedPoints, 10000), wordCloudColumn)));
}});
const debouncedWordCloudCallback = debounce(wordCloudCallback, 100);

{_add_handler("debouncedWordCloudCallback", self.other_triggers)}"""

    @property
    def html(self):
        # return """<div id="word-cloud" class="container-box more-opaque"></div>"""
        return ""

    @property
    def css(self):
        container_id = self._widgets[0].get_container_id()
        return f"""
#{container_id} > svg {{
    display: block;
    max-width: 100%;
    height: auto;
}}
"""


class CohereSummary(SelectionHandlerBase):
    """A selection handler that uses the Cohere API to generate a summary of selected text items.
    The handler requires an API key to be provided by the end-user in the resulting HTML page.
    The handler will generate a prompt based on the selected text items and keywords extracted
    from the text items, and get a Cohere model to summarize this. The summary will be displayed
    in a container on the page.

    This handler can likely be adapted to other API services that provide text summarization.

    Note that the API key handling here is secure enough for private or small-scale use,
    but is not suitable for enterprise or production use.

    Parameters
    ----------
    model : str, optional
        The Cohere model to use for summarization. Default is "command-a-03-2025". See the Cohere docs
        for more information on available models.

    stop_words : list, optional
        A list of stop words to exclude from the keyword extraction. Default is the English stop
        words from scikit-learn; with an empty list, no words are excluded.

    n_keywords : int, optional
        The number of keywords to extract from the text items. Default is 128.

    n_samples : int, optional
        The number of samples to use for the summary. Default is 64.

    width : int, optional
        The width of the summary container. Default is 500.

    location : str, optional
        The location of the summary container on the page. Default is "top-right".
        Should be one of "top-left", "top-right", "bottom-left", or "bottom-right".

    order : int, optional
        The stacking order within the location. Default is 50.

    cdn_url : str, optional
        Where to load the libraries it needs from. Default is "unpkg.com".

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.
    """

    @cfg.complete(unconfigurable={"self", "width", "n_keywords", "n_samples"})
    def __init__(
        self,
        model="command-a-03-2025",
        stop_words=None,
        n_keywords=128,
        n_samples=64,
        width=500,
        location="top-right",
        order=50,
        cdn_url="unpkg.com",
        other_triggers=None,
        **kwargs,
    ):
        super().__init__(
            location=location,
            order=order,
            dependencies=[
                f"https://{cdn_url}/jquery@3.7.1/dist/jquery.min.js",
            ],
            **kwargs,
        )
        self.model = model
        self.stop_words = _word_list(stop_words)
        self.n_keywords = n_keywords
        self.n_samples = n_samples
        self.width = width
        self.other_triggers = other_triggers

        inner_html = (
            '<div class="dmp-section dmp-field"><label for="api-key">API key</label>'
            '<input autocomplete="off" type="password" id="api-key"'
            ' placeholder="Enter your API key"></div>'
            '<div id="summary-container" class="dmp-section dmp-text"></div>'
        )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="cohere-summary",
                title="Cohere Summary",
                location=self.location,
                order=self.order,
                width=self.width + 32,
                inner_html=inner_html,
            )
        ]

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        return f"""
// CohereSummary handler
const stopWords = new Set({_js(self.stop_words)});
const summaryContainer = document.getElementById("summary-container");
document.getElementById("{container_id}").style.display = "block"; // Always visible
let currentRequest = null;

async function cohereChat(message, apiKey, signal) {{
  const response = await fetch('https://api.cohere.ai/v1/chat', {{
    method: 'POST',
    headers: {{
      'Authorization': `Bearer ${{apiKey}}`,
      'Content-Type': 'application/json'
    }},
    body: JSON.stringify({{ message, model: {_js(self.model)} }}),
    signal,
  }});
  if (response.status === 401) throw new Error("Unauthorized: please check your API key.");
  if (!response.ok) throw new Error(`HTTP ${{response.status}}`);
  return (await response.json()).text;
}}

function buildPrompt(texts) {{
    const keywords = handlerTools.topWords(texts, stopWords, {self.n_keywords});
    const samples = handlerTools.sample(texts, {self.n_samples});
    return `We have samples of items from a selection of items about a topic.
Keywords associated to the topic are: ${{keywords.join(", ")}}
Samples text items associated to the topic are: 
- ${{samples.join("\\n  - ")}}

Please provide a concise summary of the selection of items. Be as specific as possible.
The summary should be a few sentences long at most, and ideally just a single sentence.
`;
}}

const cohereSummaryCallback = handlerTools.withMetaData(async selectedPoints => {{
    // The summary of an earlier selection is no longer of interest
    if (currentRequest) currentRequest.abort();
    currentRequest = null;
    summaryContainer.style.display = selectedPoints.length > 0 ? "block" : "none";
    summaryContainer.textContent = "";
    if (selectedPoints.length === 0) return;

    const apiKey = document.getElementById("api-key").value;
    if (apiKey === "") {{
        summaryContainer.textContent = "No API Key provided ... cannot generate a summary!";
        return;
    }}
    const request = currentRequest = new AbortController();
    summaryContainer.textContent = "Generating summary…";
    try {{
        const text = await cohereChat(buildPrompt(handlerTools.texts(selectedPoints)), apiKey, request.signal);
        if (currentRequest === request) summaryContainer.textContent = text;
    }} catch (error) {{
        if (currentRequest === request) summaryContainer.textContent = `Error: ${{error.message}}`;
    }}
}});

{_add_handler("cohereSummaryCallback", self.other_triggers)}"""

    @property
    def html(self):
        return ""

    @property
    def css(self):
        return """
#summary-container {
    display: none;
    white-space: pre-line;
}
"""


_LLM_DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5-6",
    "openai": "gpt-6-luna",
    "gemini": "gemini-3.6-flash",
    "cohere": "command-a-03-2025",
    "mistral": "mistral-small-latest",
    "groq": "openai/gpt-oss-120b",
}

_LLM_PROVIDER_LABELS = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "gemini": "Google Gemini",
    "cohere": "Cohere",
    "mistral": "Mistral",
    "groq": "Groq",
}

_LLM_ALL_PROVIDERS = list(_LLM_DEFAULT_MODELS.keys())

_LLM_DEFAULT_N_SAMPLES = {
    "anthropic": 256,
    "openai": 256,
    "gemini": 256,
    "cohere": 64,
    "mistral": 128,
    "groq": 128,
}

_LLM_DEFAULT_PROMPT = (
    "We have samples of items from a selection of items about a topic.\n"
    "Keywords associated to the topic are: {keywords}\n"
    "Samples of text items associated to the topic are:\n"
    "- {samples}\n"
    "\n"
    "Please provide a concise summary of the selection of items. Be as specific as possible.\n"
    "The summary should be a few sentences long at most, and ideally just a single sentence.\n"
)


class LLMSummary(SelectionHandlerBase):
    """A selection handler that uses an LLM API to generate a summary of selected text items.

    Supports multiple LLM providers (Anthropic, OpenAI, Google Gemini, Cohere, Mistral, Groq)
    with a runtime-switchable dropdown selector. The handler extracts keywords and samples from
    the selected text, builds a prompt, and calls the chosen provider's REST API from the browser.

    For providers with OpenAI-compatible streaming APIs (OpenAI, Mistral, Groq), responses are
    streamed incrementally. For others (Anthropic, Gemini, Cohere), the full response is fetched
    and displayed at once.

    Note that API key handling here is done client-side and is suitable only for private or
    small-scale use. It is NOT suitable for production deployment. If you pre-fill the API key
    via the ``api_key`` parameter, be aware that the key will be embedded in the HTML output.
    **Never distribute HTML files containing your API key.**

    Parameters
    ----------
    providers : list of str, optional
        Which providers to offer in the dropdown. Must be a subset of
        ``["anthropic", "openai", "gemini", "cohere", "mistral", "groq"]``.
        Default is all six providers.

    default_provider : str, optional
        Which provider is initially selected in the dropdown. Default is ``"openai"``.

    models : dict, optional
        A mapping of provider key to model name, overriding the built-in defaults.
        For example ``{"openai": "gpt-6-luna", "anthropic": "claude-opus-5-6"}``.

    api_key : str, optional
        An API key to pre-fill into the input field. **Security warning**: this key will be
        embedded in plain text in the generated HTML. Only use this for local, private use.
        Default is ``None`` (user must enter the key at runtime).

    prompt_template : str, optional
        A custom prompt template with ``{keywords}`` and ``{samples}`` placeholders.
        Default is a built-in prompt that asks for a concise summary.

    stop_words : list, optional
        A list of stop words to exclude from keyword extraction. Default is the English stop
        words from scikit-learn; with an empty list, no words are excluded.

    n_keywords : int, optional
        The number of keywords to extract from the text items. Default is 128.

    n_samples : int or dict, optional
        The number of text samples to include in the prompt. Can be an int (used for all
        providers) or a dict mapping provider keys to sample counts. Default is a per-provider
        dict tuned to each provider's context window size (e.g. 256 for large-context models
        like OpenAI/Anthropic/Gemini, 128 for Mistral/Groq, 64 for Cohere).

    width : int, optional
        The width of the summary container in pixels. Default is 500.

    location : str, optional
        The location of the summary container on the page. Default is ``"top-right"``.

    order : int, optional
        The order of the widget in its location stack. Default is 50.

    other_triggers : list, optional
        Additional selection trigger names to bind the callback to.

    **kwargs
        Additional keyword arguments passed to the ``SelectionHandlerBase`` constructor.
    """

    @cfg.complete(unconfigurable={"self", "width", "n_keywords", "n_samples"})
    def __init__(
        self,
        providers=None,
        default_provider="openai",
        models=None,
        api_key=None,
        prompt_template=None,
        stop_words=None,
        n_keywords=128,
        n_samples=None,
        width=500,
        location="top-right",
        order=50,
        other_triggers=None,
        **kwargs,
    ):
        super().__init__(
            location=location,
            order=order,
            **kwargs,
        )
        self.providers = providers or list(_LLM_ALL_PROVIDERS)
        unknown = set(self.providers) - set(_LLM_ALL_PROVIDERS)
        if unknown:
            raise ValueError(
                f"Unknown LLM provider(s): {sorted(unknown)}. "
                f"Supported providers are: {sorted(_LLM_ALL_PROVIDERS)}"
            )
        if default_provider not in self.providers:
            raise ValueError(
                f"default_provider {default_provider!r} is not in providers "
                f"{self.providers}"
            )
        self.default_provider = default_provider
        for option, mapping in [("models", models), ("n_samples", n_samples)]:
            unknown = set(mapping if isinstance(mapping, dict) else ()) - set(
                _LLM_ALL_PROVIDERS
            )
            if unknown:
                raise ValueError(
                    f"Unknown LLM provider(s) in {option}: {sorted(unknown)}. "
                    f"Supported providers are: {sorted(_LLM_ALL_PROVIDERS)}"
                )
        resolved_models = dict(_LLM_DEFAULT_MODELS)
        if models:
            resolved_models.update(models)
        self.models = resolved_models
        self.api_key = api_key
        self.prompt_template = prompt_template or _LLM_DEFAULT_PROMPT
        self.stop_words = _word_list(stop_words)
        self.n_keywords = n_keywords
        if isinstance(n_samples, dict):
            resolved_n_samples = dict(_LLM_DEFAULT_N_SAMPLES)
            resolved_n_samples.update(n_samples)
            self.n_samples = resolved_n_samples
        elif n_samples is not None:
            self.n_samples = {p: n_samples for p in _LLM_ALL_PROVIDERS}
        else:
            self.n_samples = dict(_LLM_DEFAULT_N_SAMPLES)
        self.width = width
        self.other_triggers = other_triggers

        # Build provider dropdown options
        options_html = ""
        for p in self.providers:
            label = _LLM_PROVIDER_LABELS.get(p, p)
            selected = " selected" if p == self.default_provider else ""
            options_html += f'<option value="{p}"{selected}>{label}</option>'

        api_key_attr = f' value="{html.escape(self.api_key)}"' if self.api_key else ""

        inner_html = (
            '<div class="dmp-section">'
            '<div class="dmp-field"><label for="llm-provider">Provider</label>'
            f'<select id="llm-provider">{options_html}</select></div>'
            '<div class="dmp-field"><label for="llm-api-key">API key</label>'
            '<input autocomplete="off" type="password" id="llm-api-key"'
            f' placeholder="Enter your API key"{api_key_attr}></div>'
            "</div>"
            '<div id="llm-summary-output" class="dmp-section dmp-text"></div>'
        )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="llm-summary",
                title="LLM Summary",
                location=self.location,
                order=self.order,
                width=self.width + 32,
                inner_html=inner_html,
            )
        ]

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        models = {p: self.models[p] for p in self.providers}
        n_samples = {p: self.n_samples[p] for p in self.providers}

        return f"""
// LLM Summary handler
const stopWords = new Set({_js(self.stop_words)});
const _llmSummaryContainer = document.getElementById("llm-summary-output");
const _llmProviderSelect = document.getElementById("llm-provider");
const _llmApiKeyInput = document.getElementById("llm-api-key");
document.getElementById("{container_id}").style.display = "block"; // Always visible for API key entry

const _llmModels = {_js(models)};
const _llmNSamples = {_js(n_samples)};
const _llmPromptTemplate = {_js(self.prompt_template)};

// ---- Provider API configurations ----
const _llmProviders = {{
    openai: {{
        endpoint: "https://api.openai.com/v1/chat/completions",
        streaming: true,
        buildRequest: (message, model, apiKey) => ({{
            url: "https://api.openai.com/v1/chat/completions",
            options: {{
                method: "POST",
                headers: {{
                    "Authorization": `Bearer ${{apiKey}}`,
                    "Content-Type": "application/json"
                }},
                body: JSON.stringify({{
                    model: model,
                    messages: [{{role: "user", content: message}}],
                    stream: true
                }})
            }}
        }}),
        parseResponse: (json) => json.choices[0].message.content
    }},
    anthropic: {{
        endpoint: "https://api.anthropic.com/v1/messages",
        streaming: false,
        buildRequest: (message, model, apiKey) => ({{
            url: "https://api.anthropic.com/v1/messages",
            options: {{
                method: "POST",
                headers: {{
                    "x-api-key": apiKey,
                    "Content-Type": "application/json",
                    "anthropic-version": "2023-06-01",
                    "anthropic-dangerous-direct-browser-access": "true"
                }},
                body: JSON.stringify({{
                    model: model,
                    // Includes the tokens of the model's thinking
                    max_tokens: 8192,
                    messages: [{{role: "user", content: message}}]
                }})
            }}
        }}),
        parseResponse: (json) => json.content.filter(b => b.type === "text").map(b => b.text).join("")
    }},
    gemini: {{
        endpoint: "https://generativelanguage.googleapis.com/v1beta/models/",
        streaming: false,
        buildRequest: (message, model, apiKey) => ({{
            url: `https://generativelanguage.googleapis.com/v1beta/models/${{model}}:generateContent`,
            options: {{
                method: "POST",
                headers: {{
                    "x-goog-api-key": apiKey,
                    "Content-Type": "application/json"
                }},
                body: JSON.stringify({{
                    contents: [{{parts: [{{text: message}}]}}]
                }})
            }}
        }}),
        parseResponse: (json) => json.candidates[0].content.parts.map(part => part.text || "").join("")
    }},
    cohere: {{
        endpoint: "https://api.cohere.ai/v1/chat",
        streaming: false,
        buildRequest: (message, model, apiKey) => ({{
            url: "https://api.cohere.ai/v1/chat",
            options: {{
                method: "POST",
                headers: {{
                    "Authorization": `Bearer ${{apiKey}}`,
                    "Content-Type": "application/json"
                }},
                body: JSON.stringify({{
                    message: message,
                    model: model
                }})
            }}
        }}),
        parseResponse: (json) => json.text
    }},
    mistral: {{
        endpoint: "https://api.mistral.ai/v1/chat/completions",
        streaming: true,
        buildRequest: (message, model, apiKey) => ({{
            url: "https://api.mistral.ai/v1/chat/completions",
            options: {{
                method: "POST",
                headers: {{
                    "Authorization": `Bearer ${{apiKey}}`,
                    "Content-Type": "application/json"
                }},
                body: JSON.stringify({{
                    model: model,
                    messages: [{{role: "user", content: message}}],
                    stream: true
                }})
            }}
        }}),
        parseResponse: (json) => json.choices[0].message.content
    }},
    groq: {{
        endpoint: "https://api.groq.com/openai/v1/chat/completions",
        streaming: true,
        buildRequest: (message, model, apiKey) => ({{
            url: "https://api.groq.com/openai/v1/chat/completions",
            options: {{
                method: "POST",
                headers: {{
                    "Authorization": `Bearer ${{apiKey}}`,
                    "Content-Type": "application/json"
                }},
                body: JSON.stringify({{
                    model: model,
                    messages: [{{role: "user", content: message}}],
                    stream: true
                }})
            }}
        }}),
        parseResponse: (json) => json.choices[0].message.content
    }}
}};

// ---- Streaming helper for OpenAI-compatible SSE APIs ----
async function _llmStreamResponse(response, container, isCurrent) {{
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    container.textContent = "";
    while (true) {{
        const {{done, value}} = await reader.read();
        if (done || !isCurrent()) break;
        buffer += decoder.decode(value, {{stream: true}});
        const lines = buffer.split("\\n");
        buffer = lines.pop();
        for (const line of lines) {{
            const trimmed = line.trim();
            if (!trimmed || !trimmed.startsWith("data: ")) continue;
            const data = trimmed.slice(6);
            if (data === "[DONE]") return;
            try {{
                const parsed = JSON.parse(data);
                const delta = parsed.choices && parsed.choices[0] && parsed.choices[0].delta;
                if (delta && delta.content) {{
                    container.appendChild(document.createTextNode(delta.content));
                }}
            }} catch (e) {{
                // Skip malformed JSON chunks
            }}
        }}
    }}
}}

// ---- Unified LLM call ----
let _llmRequest = null;
function _llmCancel() {{
    if (_llmRequest) _llmRequest.abort();
    _llmRequest = null;
    _llmSummaryContainer.textContent = "";
}}

async function _callLLM(provider, message) {{
    const show = (text) => {{ _llmSummaryContainer.textContent = text; }};
    const apiKey = _llmApiKeyInput.value;
    if (!apiKey) {{
        show("No API Key provided — cannot generate a summary!");
        return;
    }}
    const request = _llmRequest = new AbortController();
    const isCurrent = () => _llmRequest === request;
    const config = _llmProviders[provider];
    const {{ url, options }} = config.buildRequest(message, _llmModels[provider], apiKey);
    show("Generating summary…");
    try {{
        const response = await fetch(url, {{ ...options, signal: request.signal }});
        if (response.status === 401) throw new Error("Unauthorized — please check your API key.");
        if (!response.ok) throw new Error(`HTTP ${{response.status}}`);
        if (config.streaming) {{
            await _llmStreamResponse(response, _llmSummaryContainer, isCurrent);
        }} else {{
            const text = config.parseResponse(await response.json());
            if (isCurrent()) show(text);
        }}
        if (isCurrent() && !_llmSummaryContainer.textContent) show("The model gave no answer.");
    }} catch (error) {{
        if (isCurrent()) show("Error: " + error.message);
    }}
}}

// ---- Build the prompt ----
function _llmBuildPrompt(provider, texts) {{
    const values = {{
        keywords: handlerTools.topWords(texts, stopWords, {self.n_keywords}).join(", "),
        samples: handlerTools.sample(texts, _llmNSamples[provider]).join("\\n- "),
    }};
    return _llmPromptTemplate.replace(/{{(keywords|samples)}}/g, (_, name) => values[name]);
}}

// ---- Selection callback ----
const _llmSummaryCallback = handlerTools.withMetaData(selectedPoints => {{
    // The summary of an earlier selection is no longer of interest
    _llmCancel();
    _llmSummaryContainer.style.display = selectedPoints.length > 0 ? "block" : "none";
    if (selectedPoints.length === 0) return;
    const provider = _llmProviderSelect.value;
    _callLLM(provider, _llmBuildPrompt(provider, handlerTools.texts(selectedPoints)));
}});

// ---- Clear summary on provider change ----
_llmProviderSelect.addEventListener("change", _llmCancel);

{_add_handler("_llmSummaryCallback", self.other_triggers)}"""

    @property
    def html(self):
        return ""

    @property
    def css(self):
        return """
#llm-summary-output {
    display: none;
    white-space: pre-line;
}
"""


class TagSelection(SelectionHandlerBase):
    """
    A selection handler that allows users to create and save tags for selected items.
    The handler provides a container for displaying existing tags, a button to create a new tag,
    and a button to save the tags to a JSON file.

    The handler also provides a visual indicator for selected items that have been tagged, and
    allows users to add selected items to existing tags.

    Parameters
    ----------
    tag_colors : list, optional
        A list of colors to use for the tags. Default is a set of default colors extending the tab10 palette.

    location : str, optional
        The location of the tag container on the page. Default is "top-right".
        Should be one of "top-left", "top-right", "bottom-left", or "bottom-right".

    max_height : str, optional
        The maximum height of the tag container as a CSS descriptor string. Default is "80vh".

    initial_tags : dict, optional
        Tags to start with, by name. Each is an array of the indices of its
        points, or a boolean mask with a value for each point. The contents of a
        file saved by the handler work too. Default is None.

    allow_import : bool, optional
        Whether to show a button for loading tags from a saved file. They are
        added to those there are. Default is False.

    order : int, optional
        The stacking order within the location. Default is 50.

    width : int, optional
        The width of the tag container in pixels. Default is 308.

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.
    """

    def __init__(
        self,
        tag_colors=None,
        location="top-right",
        order=50,
        width=308,
        max_height="80vh",
        other_triggers=None,
        initial_tags=None,
        allow_import=False,
        **kwargs,
    ):
        super().__init__(location=location, order=order, **kwargs)
        self.initial_tags = initial_tags or {}
        self.allow_import = allow_import
        self._page_tags = {}
        if not tag_colors:
            self.tag_colors = _DEFAULT_TAG_COLORS
        else:
            self.tag_colors = tag_colors
        self.width = width
        self.max_height = max_height
        self.other_triggers = other_triggers

        inner_html = (
            '<div class="dmp-row">'
            '<input id="tag-input" type="text" placeholder="Name of the tag" disabled>'
            '<button id="new-tag-button" class="dmp-button" disabled>Create</button>'
            "</div>"
            '<div id="tag-list" class="dmp-list"></div>'
        )
        heading_html = (
            '<button id="save-tags" class="dmp-button" title="Download the tags">'
            "Save</button>"
        )
        if self.allow_import:
            heading_html = (
                '<span class="dmp-row">'
                '<button id="load-tags" class="dmp-button" title="Load tags from a file">'
                f"Load</button>{heading_html}</span>"
            )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="tag",
                title="Tags",
                location=self.location,
                order=self.order,
                width=self.width,
                max_height=self.max_height,
                inner_html=inner_html,
                heading_html=heading_html,
            )
        ]

    def prepare(self, context):
        self._page_tags = {
            str(name): _point_indices(points, context.n_points, f"tag {name!r}")
            for name, points in self.initial_tags.items()
        }

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        return f"""
    // TagSelection handler
    const tagColors = {_js(list(self.tag_colors))};
    const selectionId = "tag-selection{self._widgets[0].instance_suffix}";

    // By name: the points of each tag, and its elements
    const tags = new Map();
    const selectedTags = new Set();
    let canTag = false;

    document.getElementById("{container_id}").style.display = "block"; // Always visible
    const tagButton = document.getElementById("new-tag-button");
    const tagInput = document.getElementById("tag-input");
    const tagList = document.getElementById("tag-list");

    tagButton.addEventListener("click", createNewTag);
    tagInput.addEventListener("keydown", (event) => {{
        if (event.key === "Enter") createNewTag();
    }});
    document.getElementById("save-tags").addEventListener("click", () => {{
        handlerTools.download(JSON.stringify(getPointsByTag(), null, 2), "application/json", "tags.json");
    }});
    document.getElementById("load-tags")?.addEventListener("click", () => {{
        const input = document.createElement("input");
        input.type = "file";
        input.accept = ".json,application/json";
        input.addEventListener("change", async () => {{
            try {{
                importTags(JSON.parse(await input.files[0].text()));
            }} catch (error) {{
                alert(`Could not load the tags: ${{error.message}}`);
            }}
        }});
        input.click();
    }});

    function getPointsByTag() {{
        return Object.fromEntries(Array.from(tags, ([name, tag]) => [name, Array.from(tag.points)]));
    }}

    // Add tags from a file, all or none; points are added to tags that exist
    function importTags(pointsByTag) {{
        const isPoint = i => Number.isInteger(i) && i >= 0 && i < datamap.selected.length;
        const isObject = pointsByTag !== null && typeof pointsByTag === "object" && !Array.isArray(pointsByTag);
        if (!isObject || !Object.values(pointsByTag).every(points => Array.isArray(points) && points.every(isPoint))) {{
            throw new Error("the file has no tags for the points of this map");
        }}
        for (const [name, points] of Object.entries(pointsByTag)) {{
            const tag = tags.get(name);
            if (tag) tag.points = tag.points.union(new Set(points));
            else addTag(name, points);
        }}
        if (selectedTags.size > 0) selectTags();
    }}

    function toggleTagSelection(name) {{
        if (!selectedTags.delete(name)) selectedTags.add(name);
        updateTags();
        selectTags();
    }}

    function selectTags() {{
        if (selectedTags.size === 0) {{
            datamap.removeSelection(selectionId);
            return;
        }}
        const points = new Set();
        selectedTags.forEach(name => tags.get(name).points.forEach(i => points.add(i)));
        datamap.addSelection(points, selectionId, {{ mode: "replace" }});
    }}

    function createNewTag() {{
        const name = tagInput.value.trim();
        if (!canTag) return;
        if (name === "") {{
            alert("Tag name cannot be empty!");
        }} else if (tags.has(name)) {{
            alert("Tag already exists! Try adding to the existing tag instead.");
        }} else {{
            addTag(name, datamap.getSelectedIndices());
            tagInput.value = "";
        }}
    }}

    function addTag(name, points) {{
        const item = document.createElement("div");
        item.className = "dmp-row";
        item.innerHTML = `
<button class="dmp-swatch" title="Select the points with this tag"></button>
<span class="dmp-grow"></span>
<button class="dmp-button add-to-tag-button" title="Add the selected points to this tag">Add</button>`;
        item.querySelector(".dmp-grow").textContent = name;
        const swatch = item.querySelector(".dmp-swatch");
        swatch.style.backgroundColor = tagColors[tags.size % tagColors.length];
        swatch.addEventListener("click", () => toggleTagSelection(name));
        const addButton = item.querySelector(".add-to-tag-button");
        addButton.addEventListener("click", () => {{
            const tag = tags.get(name);
            tag.points = tag.points.union(datamap.getSelectedIndices());
            addButton.style.visibility = "hidden";
            if (selectedTags.has(name)) selectTags();
        }});
        tagList.appendChild(item);
        tags.set(name, {{ points: new Set(points), item, addButton }});
        updateTags();
    }}

    function updateTags() {{
        tagButton.disabled = !canTag;
        tagInput.disabled = !canTag;
        tags.forEach(({{ item, addButton }}, name) => {{
            item.style.opacity = selectedTags.size === 0 || selectedTags.has(name) ? 1 : 0.25;
            addButton.style.visibility = canTag ? "visible" : "hidden";
        }});
    }}

    function taggerCallback(selectedPoints) {{
        canTag = selectedPoints.length > 0;
        updateTags();
    }}

    Object.entries({_js(self._page_tags)}).forEach(([name, points]) => addTag(name, points));

    datamap.widgets = datamap.widgets || {{}};
    datamap.widgets[{_js(self._widgets[0].widget_id)}] = {{
        importTags,
        getState: () => ({{ tags: getPointsByTag(), selected: [...selectedTags] }}),
        setState({{ tags: pointsByTag = {{}}, selected = [] }} = {{}}) {{
            tags.clear();
            selectedTags.clear();
            tagList.replaceChildren();
            importTags(pointsByTag);
            selected.filter(name => tags.has(name)).forEach(name => selectedTags.add(name));
            updateTags();
            selectTags();
        }},
    }};

    {_add_handler("taggerCallback", self.other_triggers)}"""

    @property
    def html(self):
        return ""

    @property
    def css(self):
        return """
#tag-list {
    margin-top: calc(var(--dmp-space) / 2);
}
"""


class DataTable(SelectionHandlerBase):
    """A selection handler that displays selected items in a sortable, filterable table with
    pagination and download capabilities. This handler displays all available metadata columns
    in a tabular format, allowing users to sort by any column, paginate through results, and
    export the data to CSV or JSON formats.

    The table is fully responsive and will adapt to the available space, with horizontal
    scrolling for wide tables. The "bottom-drawer" location is particularly well-suited for
    tables as it provides maximum width for viewing many columns.

    Parameters
    ----------
    columns : list of str or Field, or None, optional
        The list of metadata columns to display. If None, all available columns will be shown.
        Default is None. With ``show_index``, ``"index"`` is the index of the point.
        A :class:`~datamapplot.Field` sets the heading of a column, the format of
        its values, or that they are HTML, such as links.

    sort_by : str or tuple, optional
        The column to sort by at first: its name, or ``(name, "desc")`` for the
        largest first. Default is None (the first column).

    max_rows_per_page : int, optional
        The maximum number of rows to display per page. Default is 50.

    location : str, optional
        The location of the table container on the page. Default is "right-drawer".
        Should be one of "top-left", "top-right", "bottom-left", "bottom-right",
        "left-drawer", "right-drawer", or "bottom-drawer". Note: "bottom-drawer" is
        recommended for tables with many columns as it provides the most horizontal space.

    order : int, optional
        The stacking order within the location. Default is 20.

    show_index : bool, optional
        Whether to show the point index column. Default is True.

    sortable : bool, optional
        Whether columns should be sortable. Default is True.

    download_formats : list of str, optional
        The export formats to offer. Can include "csv" and/or "json". Default is ["csv", "json"].

    width : int, optional
        The width of the table container in pixels, when in a corner. In a drawer,
        the table is as wide as the drawer. Default is 700.

    cdn_url : str, optional
        Where to load the libraries it needs from. Default is "unpkg.com".

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.
    """

    @cfg.complete(unconfigurable={"self", "width", "max_rows_per_page"})
    def __init__(
        self,
        columns=None,
        max_rows_per_page=50,
        location="right-drawer",
        order=20,
        show_index=True,
        sortable=True,
        download_formats=None,
        width=700,
        cdn_url="unpkg.com",
        other_triggers=None,
        sort_by=None,
        **kwargs,
    ):
        self._fields = _as_fields(columns)
        super().__init__(
            location=location,
            order=order,
            dependencies=[
                f"https://{cdn_url}/jquery@3.7.1/dist/jquery.min.js",
                "https://cdn.datatables.net/1.13.8/js/jquery.dataTables.min.js",
                "https://cdn.datatables.net/1.13.8/css/jquery.dataTables.min.css",
                *_format_dependencies(self._fields),
            ],
            **kwargs,
        )
        self.sort_by = (sort_by, "asc") if isinstance(sort_by, str) else sort_by
        if self.sort_by is not None:
            if not sortable:
                raise ValueError("sort_by needs sortable=True")
            if len(self.sort_by) != 2 or self.sort_by[1] not in ("asc", "desc"):
                raise ValueError(
                    f"Invalid sort_by {sort_by!r}. Must be the name of a column, "
                    'or (name, "asc") or (name, "desc")'
                )
        self.columns = columns
        self.max_rows_per_page = max_rows_per_page
        self.show_index = show_index
        self.sortable = sortable
        if download_formats is None:
            download_formats = ["csv", "json"]
        unknown = set(download_formats) - {"csv", "json"}
        if unknown:
            raise ValueError(
                f"Unknown download format(s): {sorted(unknown)}. "
                "Supported formats are: csv, json"
            )
        self.download_formats = download_formats
        self.width = width
        self.other_triggers = other_triggers

        # Build inner HTML with conditional download buttons
        buttons = "".join(
            f'<button class="dmp-button" data-format="{file_format}"'
            f' title="Download as {file_format.upper()}">{file_format.upper()}</button>'
            for file_format in self.download_formats
        )
        heading_html = f'<span class="dmp-row">{buttons}</span>'
        inner_html = '<table id="selection-table" class="compact"></table>'
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="data-table",
                title="Selected Points",
                width=self.width,
                location=self.location,
                order=self.order,
                inner_html=inner_html,
                heading_html=heading_html,
            )
        ]

    def prepare(self, context):
        def resolve(field):
            if self.show_index and field.name in ("index", "point_index"):
                return field
            return field.resolve(context.metadata)

        if self._fields is not None:
            self._fields = [resolve(field) for field in self._fields]
        if self.sort_by is not None:
            name = self.sort_by[0]
            resolve(Field(name))
            if self._fields and name not in _names(self._fields):
                if not (self.show_index and name in ("index", "point_index")):
                    raise ValueError(f"sort_by {name!r} is not among the columns")

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        page_sizes = ", ".join(
            str(n) for n in sorted({10, 25, 50, 100, self.max_rows_per_page})
        )
        return f"""
// DataTable selection handler using DataTables library
const _dtContainer = document.getElementById("{container_id}");
_dtContainer.style.display = "block"; // Always visible

// Table state
let dataTable = null;
let tableContents = null;
const tableFields = {_fields_js(self._fields)};
const [sortColumn, sortDirection] = {_js(self.sort_by or [None, "asc"])};

// Fit the table's scrolling rows to the container after the user resizes it
const _dtContent = document.getElementById("{container_id}-content");
let _dtDefaultScrollHeight = null;
function fitTableToContainer() {{
    if (!dataTable || !_dtContent) return;
    const scrollBody = _dtContent.querySelector('.dataTables_scrollBody');
    if (!scrollBody) return;
    if (_dtContent.style.height) {{
        // Height of everything in the content area except the scrolling rows
        const contentHeight = [..._dtContent.children].reduce((total, el) => {{
            const style = getComputedStyle(el);
            return total + el.offsetHeight + parseFloat(style.marginTop) + parseFloat(style.marginBottom);
        }}, 0);
        const overhead = contentHeight - scrollBody.offsetHeight;
        // The stack may squash the container below the size the user chose
        const visibleHeight = Math.min(
            _dtContent.clientHeight,
            _dtContainer.getBoundingClientRect().bottom - _dtContent.getBoundingClientRect().top
                - parseFloat(getComputedStyle(_dtContainer).paddingBottom)
        );
        scrollBody.style.maxHeight = `${{Math.max(60, visibleHeight - overhead - 2)}}px`;
    }} else if (_dtDefaultScrollHeight) {{
        scrollBody.style.maxHeight = _dtDefaultScrollHeight;
    }}
    dataTable.columns.adjust();
}}
if (_dtContent) _dtContent.addEventListener('widgetresize', fitTableToContainer);

for (const button of _dtContainer.querySelectorAll('[data-format]')) {{
    button.addEventListener('click', () => {{
        if (!tableContents) {{
            alert('No data to download');
            return;
        }}
        handlerTools.downloadTable(tableContents, button.dataset.format, 'selection_data');
    }});
}}

// DataTable callback
const dataTableCallback = handlerTools.withMetaData(selectedPoints => {{
    if (dataTable) {{
        dataTable.destroy();
        $('#selection-table').empty();
        dataTable = null;
        tableContents = null;
    }}
    if (selectedPoints.length === 0) return;

    tableContents = handlerTools.table(selectedPoints, {_js(_names(self._fields))}, {_js(bool(self.show_index))});
    const shorten = text => text.length > 100
        ? `<span title="${{escapeHtml(text)}}">${{escapeHtml(text.substring(0, 97))}}...</span>`
        : escapeHtml(text);

    // Calculate responsive scroll height based on location
    let scrollHeight = '60vh';
    if ("{self.location}".includes("bottom")) {{
        // For bottom drawer (350px), account for controls, padding, and pagination
        // Drawer height 350px - padding 32px - controls ~40px - pagination ~50px = ~228px
        scrollHeight = '200px';
    }} else if ("{self.location}".includes("drawer")) {{
        scrollHeight = '50vh';
    }}
    
    // Initialize DataTables
    dataTable = $('#selection-table').DataTable({{
        data: tableContents.rows,
        columns: tableContents.columns.map(name => ({{ title: escapeHtml(tableFields[name]?.label ?? name) }})),
        order: tableContents.columns.includes(sortColumn)
            ? [[tableContents.columns.indexOf(sortColumn), sortDirection]] : [[0, 'asc']],
        pageLength: {self.max_rows_per_page},
        lengthMenu: [[{page_sizes}, -1], [{page_sizes}, "All"]],
        language: {{ search: "", searchPlaceholder: "Search" }},
        ordering: {str(self.sortable).lower()},
        searching: true,
        info: true,
        autoWidth: false,
        scrollX: true,
        scrollY: scrollHeight,
        scrollCollapse: true,
        responsive: true,
        columnDefs: [
            {{
                targets: '_all',
                render: (value, type, row, {{ col }}) => {{
                    if (type !== 'display') return value;
                    const field = tableFields[tableContents.columns[col]];
                    return field?.html ? String(value ?? '') : shorten(handlerTools.formatValue(value, field));
                }}
            }}
        ]
    }});
    _dtDefaultScrollHeight = scrollHeight;
    if (_dtContent && _dtContent.style.height) fitTableToContainer();
    
    // Open drawer if in drawer location
    if ("{self.location}".startsWith("drawer-") && window.drawerManager) {{
        const drawerDirection = "{self.location}".replace("drawer-", "");
        window.drawerManager.openDrawer(drawerDirection);
    }}
}});

{_add_handler("dataTableCallback", self.other_triggers)}"""

    @property
    def css(self):
        container_id = self._widgets[0].get_container_id()
        wrapper = f"#{container_id} .dataTables_wrapper"
        return f"""
.stack #{container_id} {{
    max-width: 95vw;
}}
/* In place of the look that DataTables' own stylesheet gives */
{wrapper},
{wrapper} table.dataTable {{
    font-size: var(--dmp-small-font-size);
    line-height: 1.4;
}}
{wrapper} table.dataTable {{
    font-size: 1em;
}}
{wrapper} .dataTables_length,
{wrapper} .dataTables_filter,
{wrapper} .dataTables_info,
{wrapper} .dataTables_paginate {{
    padding: 0;
    color: var(--dmp-text-muted-color);
}}
{wrapper} .dataTables_length,
{wrapper} .dataTables_filter {{
    margin: 0 0 var(--dmp-space);
}}
{wrapper} .dataTables_info,
{wrapper} .dataTables_paginate {{
    margin: var(--dmp-space) 0 0;
}}
{wrapper} .dataTables_length select,
{wrapper} .dataTables_filter input {{
    margin: 0;
    border: var(--dmp-input-border);
    border-radius: var(--dmp-control-radius);
    background-color: var(--dmp-input-background);
    color: var(--dmp-text-color);
    font-size: 1em;
}}
{wrapper} .dataTables_filter input {{
    padding: 4px;
}}
{wrapper} .dataTables_length select {{
    padding: 4px 1.8em 4px 4px;
}}
{wrapper} table.dataTable thead th {{
    border-bottom: var(--dmp-divider);
    color: var(--dmp-text-muted-color);
    font-weight: normal;
    text-align: left;
}}
{wrapper} table.dataTable tbody tr {{
    background: transparent;
}}
{wrapper} table.dataTable tbody tr:hover {{
    background: var(--dmp-hover-background);
}}
{wrapper} table.dataTable tbody td {{
    vertical-align: top;
}}
{wrapper}.no-footer .dataTables_scrollBody {{
    border-bottom: var(--dmp-divider);
}}
{wrapper} .dataTables_paginate .paginate_button {{
    min-width: 0;
    margin: 0;
    padding: calc(var(--dmp-space) / 4) calc(var(--dmp-space) / 2);
    border: 1px solid transparent;
    border-radius: var(--dmp-control-radius);
}}
{wrapper} .dataTables_paginate .paginate_button,
{wrapper} .dataTables_paginate .paginate_button.disabled {{
    color: inherit !important;
}}
{wrapper} .dataTables_paginate .paginate_button.current,
{wrapper} .dataTables_paginate .paginate_button.current:hover {{
    border: var(--dmp-control-border);
    background: transparent;
    color: var(--dmp-text-color) !important;
}}
{wrapper} .dataTables_paginate .paginate_button:hover:not(.disabled, .current) {{
    border-color: transparent;
    background: var(--dmp-hover-background);
}}
"""

    @property
    def html(self):
        return ""


class ExportSelection(SelectionHandlerBase):
    """A selection handler that provides simple export functionality for selected data.
    Allows exporting selected point indices, hover text, or full metadata in various formats
    including JSON, CSV, and TSV.

    Parameters
    ----------
    export_format : str, optional
        The default export format. One of "json", "csv", or "tsv". Default is "json".

    include_metadata : bool, optional
        Whether to include all metadata columns in the export. If False, only exports
        indices and hover_text (if available). Default is True.

    include_indices : bool, optional
        Whether to include the point indices in the export. Default is True.

    filename_prefix : str, optional
        The prefix to use for downloaded filenames. Default is "selection".

    location : str, optional
        The location of the export button on the page. Default is "top-right".
        Should be one of "top-left", "top-right", "bottom-left", or "bottom-right".

    order : int, optional
        The stacking order within the location. Default is 10.

    show_format_selector : bool, optional
        Whether to show a dropdown to select export format. If False, uses export_format.
        Default is True.

    columns : list of str or Field, optional
        The metadata columns to export, instead of all or none of them. The label
        of a :class:`~datamapplot.Field` is used as the heading. Default is None.

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.
    """

    @cfg.complete(unconfigurable={"self"})
    def __init__(
        self,
        export_format="json",
        include_metadata=True,
        include_indices=True,
        filename_prefix="selection",
        location="top-right",
        order=10,
        show_format_selector=True,
        other_triggers=None,
        columns=None,
        **kwargs,
    ):
        super().__init__(
            location=location,
            order=order,
            **kwargs,
        )
        if export_format not in ("json", "csv", "tsv"):
            raise ValueError(
                f"Invalid export_format {export_format!r}. "
                "Must be one of: json, csv, tsv"
            )
        self.columns = columns
        self._fields = _as_fields(columns)
        self.export_format = export_format
        self.include_metadata = include_metadata
        self.include_indices = include_indices
        self.filename_prefix = filename_prefix
        self.show_format_selector = show_format_selector
        self.other_triggers = other_triggers

        # Build inner HTML for the widget container
        format_selector_html = ""
        if self.show_format_selector:
            format_selector_html = (
                f'<select id="export-format" class="dmp-grow">'
                f'<option value="json">JSON</option>'
                f'<option value="csv">CSV</option>'
                f'<option value="tsv">TSV</option>'
                f"</select>"
            )
        inner_html = (
            '<div class="dmp-row">'
            f"{format_selector_html}"
            '<button id="export-button" class="dmp-button primary" disabled>Export</button>'
            '<span id="export-info" class="dmp-muted">No selection</span>'
            "</div>"
        )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="export",
                title="Export Selection",
                location=self.location,
                order=self.order,
                inner_html=inner_html,
            )
        ]

    def prepare(self, context):
        self._fields = _resolve(self._fields, context)

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        columns = "null" if self.include_metadata else '["hover_text"]'
        if self._fields is not None:
            columns = _js(_names(self._fields))
        return f"""
// ExportSelection handler
document.getElementById("{container_id}").style.display = "block"; // Always visible
const formatSelect = document.getElementById("export-format");
if (formatSelect) formatSelect.value = {_js(self.export_format)};
const exportButton = document.getElementById("export-button");
const exportInfo = document.getElementById("export-info");
let currentSelection = [];

exportButton.onclick = () => {{
    if (!datamap.metaData) {{
        alert('Metadata not loaded yet');
        return;
    }}
    const columns = ({columns})?.filter(name => name in datamap.metaData) ?? null;
    const exportFields = {_fields_js(self._fields)};
    const table = handlerTools.table(currentSelection, columns, {_js(bool(self.include_indices))});
    table.columns = table.columns.map(name => exportFields[name]?.label ?? name);
    handlerTools.downloadTable(
        table,
        formatSelect ? formatSelect.value : {_js(self.export_format)},
        {_js(str(self.filename_prefix))} + `_${{currentSelection.length}}_items`
    );
}};

function exportCallback(selectedPoints) {{
    currentSelection = selectedPoints;
    exportButton.disabled = selectedPoints.length === 0;
    exportInfo.textContent = selectedPoints.length === 0
        ? 'No selection'
        : `${{selectedPoints.length}} points selected`;
}}

{_add_handler("exportCallback", self.other_triggers)}"""

    @property
    def html(self):
        return ""


# The statistics of numbers, and the names to show for them
_STATISTICS = {
    "mean": "Mean",
    "median": "Median",
    "std": "Std",
    "min": "Min",
    "max": "Max",
    "sum": "Sum",
    "count": "Count",
    "missing": "Missing",
}


class Statistics(SelectionHandlerBase):
    """A selection handler that displays statistical summaries of the selected data compared
    to the overall dataset. Shows selection size, and if text data is available, provides
    text statistics such as average word count and unique words. Can also compute statistics
    for numeric columns if present in the metadata.

    Parameters
    ----------
    numeric_columns : list of str or Field, or None, optional
        List of numeric metadata columns to compute statistics for. If None, will attempt
        to auto-detect numeric columns. Default is None. A :class:`~datamapplot.Field`
        sets the name to show, and the format of the numbers.

    categorical_columns : list of str or Field, or None, optional
        List of categorical metadata columns to show distribution for. If None, no categorical
        distributions are shown. Default is None.

    statistics : list of str, optional
        What to show for each numeric column, in this order: "mean", "median", "std",
        "min", "max", "sum", "count" (of values that are not missing) and "missing".
        Default is the first five.

    n_categories : int, optional
        The number of categories to list for each categorical column. Default is 5.

    show_text_stats : bool, optional
        Whether to compute and show text statistics (word counts, unique words) from hover_text.
        Default is True.

    location : str, optional
        The location of the statistics container on the page. Default is "top-right".
        Should be one of "top-left", "top-right", "bottom-left", or "bottom-right".

    order : int, optional
        The stacking order within the location. Default is 50.

    width : int, optional
        The width of the statistics container in pixels. Default is 350.

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.
    """

    @cfg.complete(unconfigurable={"self", "width"})
    def __init__(
        self,
        numeric_columns=None,
        categorical_columns=None,
        show_text_stats=True,
        location="top-right",
        order=50,
        width=350,
        other_triggers=None,
        statistics=None,
        n_categories=5,
        **kwargs,
    ):
        self._numeric_fields = _as_fields(numeric_columns)
        self._categorical_fields = _as_fields(categorical_columns)
        super().__init__(
            location=location,
            order=order,
            dependencies=_format_dependencies(
                [*(self._numeric_fields or []), *(self._categorical_fields or [])]
            ),
            **kwargs,
        )
        if statistics is None:
            statistics = list(_STATISTICS)[:5]
        unknown = [name for name in statistics if name not in _STATISTICS]
        if unknown:
            raise ValueError(
                f"Unknown statistics: {unknown}. Must be among: {', '.join(_STATISTICS)}"
            )
        self.statistics = list(statistics)
        self.n_categories = n_categories
        self.numeric_columns = numeric_columns
        self.categorical_columns = categorical_columns
        self.show_text_stats = show_text_stats
        self.width = width
        self.other_triggers = other_triggers

        inner_html = (
            '<div id="stats-content"><div class="dmp-empty">No selection</div></div>'
        )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="stats",
                title="Selection Statistics",
                location=self.location,
                order=self.order,
                width=self.width,
                max_height="50vh",
                inner_html=inner_html,
            )
        ]

    def prepare(self, context):
        self._numeric_fields = _resolve(self._numeric_fields, context)
        self._categorical_fields = _resolve(self._categorical_fields, context)

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()
        return f"""
// Statistics handler
document.getElementById("{container_id}").style.display = "block"; // Always visible
const statsContent = document.getElementById("stats-content");
const showTextStats = {_js(bool(self.show_text_stats))};
const categoricalColumns = {_js(_names(self._categorical_fields) or [])};
let numericColumns = {_js(_names(self._numeric_fields))};
const categoricalFields = {_fields_js(self._categorical_fields)};
const numericFields = {_fields_js(self._numeric_fields)};
const shownStatistics = {_js([[_STATISTICS[name], name] for name in self.statistics])};

function computeStats(values) {{
    const sorted = handlerTools.numbers(values).sort((a, b) => a - b);
    const counts = {{ count: sorted.length, missing: values.length - sorted.length }};
    if (sorted.length === 0) return counts;
    const sum = sorted.reduce((a, b) => a + b, 0);
    const mean = sum / sorted.length;
    const variance = sorted.reduce((total, v) => total + (v - mean) ** 2, 0) / sorted.length;
    const middle = Math.floor(sorted.length / 2);
    return {{
        ...counts,
        sum,
        mean,
        std: Math.sqrt(variance),
        min: sorted[0],
        max: sorted[sorted.length - 1],
        median: sorted.length % 2 === 0 ? (sorted[middle - 1] + sorted[middle]) / 2 : sorted[middle],
    }};
}}

function computeTextStats(texts) {{
    const counts = handlerTools.countWords(texts);
    const totalWords = [...counts.values()].reduce((a, b) => a + b, 0);
    return {{ avgWords: totalWords / texts.length, totalWords, uniqueWords: counts.size }};
}}

// The statistics of all points, computed once
let globalStats = null;
function computeGlobalStats() {{
    const {{ metaData }} = datamap;
    numericColumns ??= Object.keys(metaData).filter(
        col => col !== 'hover_text' && handlerTools.isNumeric(metaData[col])
    );
    return {{
        columns: new Map(numericColumns.map(col => [col, computeStats(metaData[col])])),
        text: showTextStats && metaData.hover_text
            ? computeTextStats(handlerTools.texts(metaData.hover_text.keys()))
            : null,
    }};
}}

// A section of rows: a name, and two columns of numbers
const section = (title, columns, rows) => `
    <div class="dmp-section stats-section">
        <table class="dmp-table">
            <thead><tr>${{[title, ...columns].map(name => `<th>${{escapeHtml(name)}}</th>`).join('')}}</tr></thead>
            <tbody>${{rows.map(([name, ...values]) => `
                <tr><th title="${{escapeHtml(name)}}">${{escapeHtml(name)}}</th>${{values.map(value => `<td>${{value}}</td>`).join('')}}</tr>`).join('')}}
            </tbody>
        </table>
    </div>`;

function renderStats(selectedPoints) {{
    const {{ metaData }} = datamap;
    const totalPoints = datamap.selected.length;
    const percentage = (count, total) => ((count / total) * 100).toFixed(1) + '%';
    const compared = ['Selection', 'All'];
    let html = section('Points', compared, [
        ['Number', selectedPoints.length, totalPoints],
        ['Share', percentage(selectedPoints.length, totalPoints), '100%'],
    ]);

    if (globalStats.text) {{
        const stats = computeTextStats(handlerTools.texts(selectedPoints));
        const all = globalStats.text;
        html += section('Text', compared, [
            ['Words per item', stats.avgWords.toFixed(1), all.avgWords.toFixed(1)],
            ['Total words', stats.totalWords, all.totalWords],
            ['Unique words', stats.uniqueWords, all.uniqueWords],
        ]);
    }}

    globalStats.columns.forEach((all, col) => {{
        const stats = computeStats(selectedPoints.map(i => metaData[col][i]));
        const field = numericFields[col];
        const show = (values, key) => {{
            if (values[key] === undefined) return '–';
            if (key === 'count' || key === 'missing') return values[key];
            return field?.format ? escapeHtml(d3.format(field.format)(values[key])) : values[key].toFixed(2);
        }};
        html += section(field?.label ?? col, compared, shownStatistics.map(
            ([label, key]) => [label, show(stats, key), show(all, key)]
        ));
    }});

    categoricalColumns.forEach(col => {{
        const counts = new Map();
        selectedPoints.forEach(i => {{
            const value = handlerTools.formatValue(metaData[col][i] ?? null, categoricalFields[col]) || '(missing)';
            counts.set(value, (counts.get(value) || 0) + 1);
        }});
        const top = [...counts].sort((a, b) => b[1] - a[1]).slice(0, {self.n_categories});
        html += section(`${{categoricalFields[col].label}} (top {self.n_categories})`, ['Points', 'Share'], top.map(
            ([value, count]) => [value, count, percentage(count, selectedPoints.length)]
        ));
    }});

    statsContent.innerHTML = html;
}}

const statsCallback = handlerTools.withMetaData(selectedPoints => {{
    if (selectedPoints.length === 0) {{
        statsContent.innerHTML = '<div class="dmp-empty">No selection</div>';
        return;
    }}
    globalStats ??= computeGlobalStats();
    renderStats(selectedPoints);
}});

{_add_handler("statsCallback", self.other_triggers)}"""

    @property
    def html(self):
        return ""


_REFERENCES = {
    "nearby": "Nearby points",
    "all": "All other points",
    "groups": "Saved groups",
}


class CompareSelection(SelectionHandlerBase):
    """A selection handler that shows what sets the selected points apart from others.

    It lists the words that more of the selected points have, and the metadata that
    differs: categories with a larger share, and numbers and dates that tend to be
    larger or smaller. Below, there are the points that are most and least typical for
    the selection. What may well be due to chance is left out, so that there may be
    nothing to show, in particular for few points.

    Readers can click on a word or a category to select only the points that have it, and
    on one of the examples to see where it is.

    Parameters
    ----------
    compare_to : str, list or dict, optional
        What to compare the selected points with:

        - "nearby": the points around them, which tells why a cluster is separate from
          the next
        - "all": all other points
        - "groups": each of the groups that readers have saved, or that
          :class:`~datamapplot.SelectionControlWidget` has

        With several of them, readers can choose; the first one is used at first. A
        dictionary gives the name to show for each. In it, there can also be points of
        your own, as indices or a boolean mask: ``{"Around": "nearby", "Before 2000":
        years < 2000}``. Default is ``["nearby", "all"]``.

    text : str, Field or None, optional
        The metadata column with the text to take words from; None for no words. Default
        is "hover_text", if the plot has it.

    fields : list of str or Field, or None, optional
        The metadata columns to compare. Default is None: all columns of numbers, dates
        and categories. With an empty list, there are none.

    n_words : int, optional
        The number of words to list. Default is 10.

    n_values : int, optional
        The number of categories, numbers and dates to list. Default is 6.

    n_examples : int, optional
        The number of points to list that are most typical, and least typical. Default
        is 3.

    example_field : str, Field or None, optional
        The metadata column to show for these points, such as a title. Default is None
        (the text).

    n_nearby : int or None, optional
        The number of nearby points to compare with. Default is None: as many as are
        selected, but at least 200.

    max_points : int, optional
        Of larger selections, and more points to compare with, a sample of this many is
        used, to answer quickly. The shares are estimates then. Default is 5000.

    stop_words : list, optional
        Words to leave out. Default is the English stop words from scikit-learn; with an
        empty list, no words are left out.

    title : str, optional
        The title of the panel. Default is "What Sets These Apart".

    location : str, optional
        The location of the panel on the page. Default is "top-right".

    order : int, optional
        The stacking order within the location. Default is 50.

    width : int, optional
        The width of the panel in pixels. Default is 350.

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.
        In turn, other handlers can respond to a click on a word or a category
        with the key ``"compare-selection"``.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.
    """

    @cfg.complete(unconfigurable={"self", "width"})
    def __init__(
        self,
        compare_to=("nearby", "all"),
        text="hover_text",
        fields=None,
        n_words=10,
        n_values=6,
        n_examples=3,
        example_field=None,
        n_nearby=None,
        max_points=5000,
        stop_words=None,
        title="What Sets These Apart",
        location="top-right",
        order=50,
        width=350,
        other_triggers=None,
        **kwargs,
    ):
        self._fields = _as_fields(fields)
        super().__init__(
            location=location,
            order=order,
            dependencies=_format_dependencies(self._fields),
            **kwargs,
        )
        if isinstance(compare_to, str):
            compare_to = [compare_to]
        if not isinstance(compare_to, dict):
            compare_to = {_REFERENCES.get(item, item): item for item in compare_to}
        if not compare_to:
            raise ValueError("compare_to is empty")
        for item in compare_to.values():
            if isinstance(item, str) and item not in _REFERENCES:
                raise ValueError(
                    f"Cannot compare to {item!r}. It must be one of "
                    f"{', '.join(map(repr, _REFERENCES))}, or points: "
                    "{'name': indices or mask}"
                )
        for name, value, minimum in [
            ("n_words", n_words, 0),
            ("n_values", n_values, 0),
            ("n_examples", n_examples, 0),
            ("n_nearby", n_nearby, 5),
            ("max_points", max_points, 5),
        ]:
            if value is not None and value < minimum:
                raise ValueError(f"{name} must be at least {minimum}, not {value}")
        self.compare_to = compare_to
        self.text = None if text is None else Field.of(text).name
        self.fields = fields
        self.n_words = n_words
        self.n_values = n_values
        self.n_examples = n_examples
        self.example_field = (
            None if example_field is None else Field.of(example_field).name
        )
        self.n_nearby = n_nearby
        self.max_points = max_points
        self.stop_words = _word_list(stop_words)
        self.width = width
        self.other_triggers = other_triggers
        self._page_options = {}

        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="compare-selection",
                title=title,
                location=self.location,
                order=self.order,
                width=self.width,
                max_height="60vh",
                dependencies=["js:compare_selection", "css:compare_selection"],
            )
        ]

    def prepare(self, context):
        metadata = context.metadata
        text = self.text
        if text == "hover_text" and text not in metadata.columns:
            text = None
        for column in (text, self.example_field):
            if column is not None:
                Field(column).resolve(metadata)
        example = self.example_field or text

        if self._fields is None:
            columns = [Field(name) for name in metadata.columns if name != text]
            fields = [
                field
                for field in _resolve(columns, context)
                if field.kind != "text" and field.name != example
            ]
        else:
            fields = _resolve(self._fields, context)
            for field in fields:
                if field.kind == "text":
                    raise ValueError(
                        f"The column {field.name!r} has texts, which are different for "
                        "most points. Use it as text=, or if it has categories, give "
                        f"Field({field.name!r}, kind='category')"
                    )
        if text is None and not fields:
            raise ValueError(
                "CompareSelection has nothing to compare: the plot has no hover_text, "
                "and no columns of numbers, dates or categories in extra_point_data"
            )

        page_fields = []
        for field in fields:
            if field.kind == "category":
                page_fields.append(field.to_dict())
            else:
                # With the values, if those in the metadata are of another kind
                described = filter_field(field, metadata)
                page_fields.append(
                    {
                        name: described[name]
                        for name in (*field.to_dict(), "point_values")
                        if name in described
                    }
                )
        references = []
        for label, item in self.compare_to.items():
            if isinstance(item, str):
                references.append({"kind": item, "label": str(label)})
            else:
                points = _point_indices(item, context.n_points, f"{label!r}")
                references.append(
                    {"kind": "points", "label": str(label), "points": points}
                )
        self._page_options = {
            "compareTo": references,
            "text": None if text is None else str(text),
            "example": None if example is None else str(example),
            "fields": page_fields,
        }

    @property
    def javascript(self):
        widget = self._widgets[0]
        options = {
            "id": widget.widget_id,
            "nWords": self.n_words,
            "nValues": self.n_values,
            "nExamples": self.n_examples,
            "nNearby": self.n_nearby,
            "maxPoints": self.max_points,
            "stopWords": self.stop_words,
            **self._page_options,
        }
        return f"""
// CompareSelection handler
const comparison = new SelectionComparison(
    document.getElementById("{widget.get_container_id()}"), datamap, {_js(options)}
);
const comparisonCallback = debounce(handlerTools.withMetaData(points => comparison.update(points)), 100);

{_add_handler("comparisonCallback", self.other_triggers)}"""


_HISTOGRAM_MODES = (
    "overlaid",
    "small-multiples",
    "normalized",
    "grouped",
    "separate",
    "faceted",
)


class Histogram(SelectionHandlerBase):
    """A selection handler that displays histograms or bar charts showing the distribution
    of selected data across one or more fields. Supports multiple visualization modes for
    comparing distributions across fields.

    For categorical fields, displays bar charts of category frequencies. For numeric fields,
    displays histograms with configurable bins. Supports up to 5 fields simultaneously with
    various display modes:

    - **Small Multiples**: Separate stacked subplots for each field
    - **Overlaid**: Semi-transparent overlapping histograms on shared axes
    - **Normalized**: All histograms scaled to 0-1 range for comparison
    - **Grouped Bars**: Side-by-side bars (for categorical data)
    - **Separate Charts**: Individual bar charts stacked vertically (categorical)
    - **Faceted**: Side-by-side small bar charts (categorical)

    Parameters
    ----------
    field : str, Field, list of these, or None, optional
        The metadata field(s) to create histograms for. Can be a single field name,
        a list of field names, or None. If None, starts with first available non-hover_text
        field. Default is None. A :class:`~datamapplot.Field` sets the name to show,
        the format of the values, and the ``kind``: with "category", numbers get a bar
        for each value. Dates get a bar for each value as formatted, so the format
        "%Y" counts the points of each year.

    available_fields : list of str or Field, optional
        The metadata fields that readers can add. Default is None (all of them).

    bins : int, optional
        Number of bins for numeric field histograms. Default is 20.

    max_fields : int, optional
        Maximum number of fields that can be displayed simultaneously. Default is 5.

    default_mode : str, optional
        Default visualization mode. Options: "overlaid", "small-multiples", "normalized",
        "grouped", "separate", "faceted". Default is "overlaid".

    show_comparison : bool, optional
        Whether to show the distribution over all points behind that of the selection,
        scaled to the number of selected points. This applies to charts of a single
        field: with one field, and in the modes "small-multiples", "separate" and
        "faceted". Default is False.

    max_categories : int, optional
        Maximum number of categories to show in categorical bar charts. Default is 10.

    location : str, optional
        The location of the histogram container on the page. Default is "bottom-right".
        Should be one of "top-left", "top-right", "bottom-left", or "bottom-right".

    order : int, optional
        The stacking order within the location. Default is 40.

    width : int, optional
        The width of the histogram container in pixels. Default is 500.

    height : int, optional
        The height of the histogram chart in pixels. Default is 400.

    cdn_url : str, optional
        Where to load the libraries it needs from. Default is "unpkg.com".

    other_triggers : list of str, optional
        The keys of other selections that the handler responds to, besides the
        lasso: ``"text-search"`` for the search box, for instance. Default is None.

    **kwargs
        Additional keyword arguments to pass to the SelectionHandlerBase constructor.
    """

    @cfg.complete(unconfigurable={"self", "width", "height", "bins"})
    def __init__(
        self,
        field=None,
        bins=20,
        max_fields=5,
        default_mode="overlaid",
        show_comparison=False,
        max_categories=10,
        location="bottom-right",
        order=40,
        width=500,
        height=400,
        cdn_url="unpkg.com",
        other_triggers=None,
        available_fields=None,
        **kwargs,
    ):
        super().__init__(
            location=location,
            order=order,
            dependencies=[
                f"https://{cdn_url}/d3@latest/dist/d3.min.js",
            ],
            **kwargs,
        )
        # Support both single field and list of fields
        self._fields = _as_fields(field) or []
        self.initial_fields = [field.name for field in self._fields]
        self.available_fields = available_fields
        self._available_fields = _as_fields(available_fields)

        if len(self.initial_fields) > max_fields:
            raise ValueError(
                f"{len(self.initial_fields)} fields given, "
                f"but max_fields is {max_fields}"
            )
        if default_mode not in _HISTOGRAM_MODES:
            raise ValueError(
                f"Invalid default_mode {default_mode!r}. "
                f"Must be one of: {', '.join(_HISTOGRAM_MODES)}"
            )

        self.bins = bins
        self.max_fields = max_fields
        self.default_mode = default_mode
        self.show_comparison = show_comparison
        self.max_categories = max_categories
        self.width = width
        self.height = height
        self.other_triggers = other_triggers

        inner_html = (
            '<div class="dmp-row">'
            '<select id="histogram-field-select" class="dmp-grow">'
            '<option value="">Add a field…</option>'
            "</select>"
            '<select id="histogram-mode-select" title="Kind of chart"></select>'
            "</div>"
            '<div id="histogram-chips" class="histogram-chips"></div>'
            '<div id="histogram-warning" class="dmp-empty" style="display:none"></div>'
            '<div id="histogram-svg-wrapper"></div>'
        )
        self._widgets = [
            SelectionWidget(
                resizable=self.resizable,
                widget_id="histogram",
                title="Distribution",
                location=self.location,
                order=self.order,
                width=self.width,
                inner_html=inner_html,
            )
        ]

    def prepare(self, context):
        self._fields = _resolve(self._fields, context)
        self._available_fields = _resolve(self._available_fields, context)

    @property
    def javascript(self):
        container_id = self._widgets[0].get_container_id()

        return f"""
// Histogram handler - Multi-field visualization
const _histContainer = document.getElementById("{container_id}");
_histContainer.style.display = "block"; // Always visible

// Tableau 10 color palette
const TABLEAU_COLORS = [
    '#4e79a7', '#f28e2c', '#e15759', '#76b7b2', '#59a14f',
    '#edc949', '#af7aa1', '#ff9da7', '#9c755f', '#bab0ab'
];

const fieldSelector = document.getElementById("histogram-field-select");
const modeSelector = document.getElementById("histogram-mode-select");
const chipContainer = document.getElementById("histogram-chips");
const warningContainer = document.getElementById("histogram-warning");
const svgWrapper = document.getElementById("histogram-svg-wrapper");

const histogramSvg = d3.select("#histogram-svg-wrapper").append("svg")
    .attr("width", {self.width})
    .attr("height", {self.height})
    .attr("class", "histogram-svg");

// State variables
let selectedFields = {_js(self.initial_fields)};
const showComparison = {_js(bool(self.show_comparison))};
const fieldOptions = {_fields_js([*(self._available_fields or []), *self._fields])};
const getLabel = field => fieldOptions[field]?.label ?? field;
let availableFields = {_js(_names(self._available_fields))};
let fieldColors = {{}};
let currentMode = "{self.default_mode}";
let currentSelection = [];
const MAX_FIELDS = {self.max_fields};

const margin = {{top: 20, right: 20, bottom: 40, left: 50}};
const chartWidth = {self.width} - margin.left - margin.right;
const chartHeight = {self.height} - margin.top - margin.bottom;

// ============ Utility Functions ============

// Calculate required SVG height based on mode and field count
function calculateSvgHeight(mode, numFields) {{
    if (numFields === 0) return 0;
    
    const baseHeight = {self.height};
    const marginVertical = margin.top + margin.bottom;
    
    switch(mode) {{
        case 'small-multiples':
        case 'separate':
            // Stack vertically - each chart needs minimum height
            const minHeightPerChart = 100; // Minimum pixels per chart (more compact)
            const gapBetween = 10;
            const totalGaps = Math.max(0, numFields - 1) * gapBetween;
            const requiredHeight = (minHeightPerChart * numFields) + totalGaps + marginVertical;
            // Use at least baseHeight, but expand if needed
            return Math.max(baseHeight - 20, requiredHeight); // -20px buffer
        case 'faceted':
            // Side by side - standard height with buffer
            return baseHeight - 20;
        default:
            // Overlaid, normalized, grouped - standard height with buffer
            return baseHeight - 20;
    }}
}}

// Update the height of the chart; without one, nothing is shown
function updateSvgHeight(height) {{
    svgWrapper.style.display = height > 0 ? "block" : "none";
    histogramSvg.attr("height", height)
        .attr("viewBox", `0 0 {self.width} ${{height}}`);
}}

// Get consistent color for a field
function getFieldColor(field) {{
    if (!fieldColors[field]) {{
        const colorIndex = Object.keys(fieldColors).length % TABLEAU_COLORS.length;
        fieldColors[field] = TABLEAU_COLORS[colorIndex];
    }}
    return fieldColors[field];
}}

// Add a field to selection
function addField(field) {{
    if (!field || selectedFields.includes(field)) return;
    if (selectedFields.length >= MAX_FIELDS) {{
        warningContainer.textContent = `Maximum ${{MAX_FIELDS}} fields allowed`;
        warningContainer.style.display = "block";
        setTimeout(() => {{ warningContainer.style.display = "none"; }}, 3000);
        return;
    }}
    selectedFields.push(field);
    getFieldColor(field); // Assign color
    renderChips();
    updateFieldSelector();  // Update dropdown to exclude this field
    updateModeOptions();
    if (currentSelection.length > 0) {{
        renderHistogram(currentSelection);
    }}
    // Reset dropdown
    fieldSelector.value = "";
}}

// Remove a field from selection
function removeField(field) {{
    const index = selectedFields.indexOf(field);
    if (index > -1) {{
        selectedFields.splice(index, 1);
        renderChips();
        updateFieldSelector();  // Update dropdown to include this field again
        updateModeOptions();
        if (selectedFields.length === 0 || currentSelection.length === 0) {{
            histogramSvg.selectAll("*").remove();
            updateSvgHeight(0);  // Collapse container
        }} else if (currentSelection.length > 0) {{
            renderHistogram(currentSelection);
        }}
    }}
}}

// Render chip/tag elements
function renderChips() {{
    chipContainer.innerHTML = "";
    if (selectedFields.length === 0) {{
        chipContainer.style.display = "none";
        return;
    }}
    chipContainer.style.display = "flex";
    
    selectedFields.forEach(field => {{
        const chip = document.createElement("div");
        chip.className = "dmp-row";
        chip.innerHTML = `
            <span class="dmp-swatch"></span><span></span>
            <button class="dmp-button icon danger" title="Remove">${{widgetIcons.close}}</button>`;
        chip.children[0].style.backgroundColor = getFieldColor(field);
        chip.children[1].textContent = getLabel(field);
        const removeBtn = chip.children[2];
        removeBtn.onclick = (e) => {{
            e.stopPropagation();
            removeField(field);
        }};
        chipContainer.appendChild(chip);
    }});
}}

// Update available visualization modes based on selected field types
function updateModeOptions() {{
    if (selectedFields.length === 0) {{
        modeSelector.style.display = "none";
        return;
    }}
    modeSelector.style.display = "inline-block";
    
    // Detect field types
    let allNumeric = true;
    let allCategorical = true;
    
    selectedFields.forEach(field => {{
        if (!datamap.metaData || !datamap.metaData[field]) return;
        const isNumeric = isNumericField(field);
        
        if (isNumeric) allCategorical = false;
        else allNumeric = false;
    }});
    
    // Build mode options
    modeSelector.innerHTML = "";
    
    if (allNumeric) {{
        addModeOption("overlaid", "Overlaid");
        addModeOption("small-multiples", "Small Multiples");
        addModeOption("normalized", "Normalized");
    }} else if (allCategorical) {{
        addModeOption("grouped", "Grouped Bars");
        addModeOption("separate", "Separate Charts");
        addModeOption("faceted", "Faceted");
    }} else {{
        // Mixed types - show generic options
        addModeOption("small-multiples", "Small Multiples");
        addModeOption("separate", "Separate");
    }}
    
    // Set current mode if valid, otherwise first option
    if (!Array.from(modeSelector.options).some(opt => opt.value === currentMode)) {{
        currentMode = modeSelector.options[0].value;
    }}
    modeSelector.value = currentMode;
}}

function addModeOption(value, label) {{
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    modeSelector.appendChild(option);
}}

// Values of a field at the given points, without missing ones
function getValues(field, points) {{
    const values = points.map(i => datamap.metaData[field][i]).filter(v => v !== null && v !== undefined);
    const options = fieldOptions[field];
    return options?.format && !isNumericField(field)
        ? values.map(value => handlerTools.formatValue(value, options)) : values;
}}

// Whether a field is numeric does not depend on the selection
const numericFields = new Map();
function isNumericField(field) {{
    if (!numericFields.has(field)) {{
        const kind = fieldOptions[field]?.kind;
        numericFields.set(field, (!kind || kind === "number") && handlerTools.isNumeric(datamap.metaData[field]));
    }}
    return numericFields.get(field);
}}

// Create histogram bins, over the range of the values or a given one
function createHistogramBins(values, nBins, range = null) {{
    const numbers = handlerTools.numbers(values);
    let [min, max] = range || d3.extent(numbers);
    if (numbers.length === 0 || min === undefined) return [];
    if (min === max) {{
        // All values are the same: one bin around it
        [min, max, nBins] = [min - 0.5, max + 0.5, 1];
    }}
    const binWidth = (max - min) / nBins;
    const bins = Array.from({{ length: nBins }}, (_, i) => ({{
        x0: min + i * binWidth,
        x1: min + (i + 1) * binWidth,
        count: 0
    }}));
    numbers.forEach(val => {{
        bins[Math.max(0, Math.min(Math.floor((val - min) / binWidth), nBins - 1))].count++;
    }});
    return bins;
}}

// The distribution over all points, scaled to the size of the selection
const overallValues = new Map();
function getOverallValues(field) {{
    if (!overallValues.has(field)) {{
        overallValues.set(field, getValues(field, d3.range(datamap.metaData[field].length)));
    }}
    return overallValues.get(field);
}}
const scaleCounts = (items, factor) => items.map(item => ({{ ...item, count: item.count * factor }}));

// Create categorical distribution
function createCategoricalDistribution(values, maxCategories) {{
    const counts = d3.rollup(values, group => group.length, String);
    const sorted = [...counts].sort((a, b) => b[1] - a[1]).slice(0, maxCategories);
    
    return sorted.map(([category, count]) => ({{ category, count }}));
}}

// Initialize available fields
function initializeFields() {{
    if (!datamap.metaData) return;
    
    availableFields ??= Object.keys(datamap.metaData).filter(key => key !== 'hover_text');
    
    if (availableFields.length === 0) return;
    
    // Populate field selector dropdown (excluding already selected)
    updateFieldSelector();
    
    // Set up event handlers
    fieldSelector.onchange = (e) => {{
        if (e.target.value) {{
            addField(e.target.value);
        }}
    }};
    
    modeSelector.onchange = (e) => {{
        currentMode = e.target.value;
        if (currentSelection.length > 0) {{
            renderHistogram(currentSelection);
        }}
    }};
    
    // Initialize with specified fields or first available
    if (selectedFields.length === 0 && availableFields.length > 0) {{
        selectedFields = [availableFields[0]];
        getFieldColor(selectedFields[0]);
    }}
    
    renderChips();
    updateModeOptions();
}}

// Update field selector to exclude already selected fields
function updateFieldSelector() {{
    // Keep the default "Add field..." option
    const currentValue = fieldSelector.value;
    const defaultOption = fieldSelector.options[0];
    fieldSelector.innerHTML = "";
    fieldSelector.appendChild(defaultOption);
    
    // Add available fields that aren't already selected
    availableFields
        .filter(field => !selectedFields.includes(field))
        .forEach(field => {{
            const option = document.createElement("option");
            option.value = field;
            option.textContent = getLabel(field);
            fieldSelector.appendChild(option);
        }});
    
    fieldSelector.value = "";  // Reset to default
}}

// ============ Main Rendering Functions ============

// Render histogram
function renderHistogram(selectedPoints) {{
    if (selectedFields.length === 0 || selectedPoints.length === 0) {{
        histogramSvg.selectAll("*").remove();
        updateSvgHeight(0);  // Collapse container
        return;
    }}
    
    currentSelection = selectedPoints;
    
    // Calculate and set appropriate height
    const requiredHeight = calculateSvgHeight(currentMode, selectedFields.length);
    updateSvgHeight(requiredHeight);
    
    // Clear previous render
    histogramSvg.selectAll("*").remove();
    
    // Check for range warnings (numeric fields only)
    checkRangeWarnings(selectedPoints);
    
    // Route to appropriate renderer based on mode
    switch(currentMode) {{
        case 'overlaid':
            renderOverlaid(selectedPoints);
            break;
        case 'small-multiples':
            renderSmallMultiples(selectedPoints);
            break;
        case 'normalized':
            renderNormalized(selectedPoints);
            break;
        case 'grouped':
            renderGroupedBars(selectedPoints);
            break;
        case 'separate':
            renderSeparate(selectedPoints);
            break;
        case 'faceted':
            renderFaceted(selectedPoints);
            break;
        default:
            renderOverlaid(selectedPoints);
    }}
}}

// Check if numeric ranges differ significantly
function checkRangeWarnings(selectedPoints) {{
    const fields = selectedFields.filter(isNumericField);
    
    if (fields.length < 2) {{
        warningContainer.style.display = "none";
        return;
    }}
    
    // Calculate range ratios
    const ranges = fields.map(field => {{
        const [min, max] = d3.extent(handlerTools.numbers(getValues(field, selectedPoints)));
        return min === undefined ? 0 : max - min;
    }});
    
    const maxRange = Math.max(...ranges);
    const minRange = Math.min(...ranges.filter(r => r > 0));
    
    if (maxRange / minRange > 100 && currentMode === 'overlaid') {{
        warningContainer.textContent = "⚠ Field ranges differ significantly. Consider 'Normalized' or 'Small Multiples' mode.";
        warningContainer.style.display = "block";
    }} else {{
        warningContainer.style.display = "none";
    }}
}}

// ============ Rendering Mode Implementations ============

// Overlaid mode: Semi-transparent overlapping histograms
function renderOverlaid(selectedPoints) {{
    if (selectedFields.length === 1 && showComparison) {{
        renderSeparate(selectedPoints);
        return;
    }}
    const g = histogramSvg.append("g")
        .attr("transform", `translate(${{margin.left}},${{margin.top}})`);
    
    // Collect data for all fields
    const fieldsData = selectedFields.map(field => {{
        const values = getValues(field, selectedPoints);
        const isNumeric = isNumericField(field);
        
        if (isNumeric) {{
            return {{
                field,
                type: 'numeric',
                values,
                bins: createHistogramBins(values, {self.bins}),
                color: getFieldColor(field)
            }};
        }} else {{
            return {{
                field,
                type: 'categorical',
                values,
                distribution: createCategoricalDistribution(values, {self.max_categories}),
                color: getFieldColor(field)
            }};
        }}
    }});
    
    // Check if all numeric or all categorical
    const allNumeric = fieldsData.every(d => d.type === 'numeric');
    const allCategorical = fieldsData.every(d => d.type === 'categorical');
    
    if (allNumeric) {{
        renderOverlaidNumeric(g, fieldsData);
    }} else if (allCategorical) {{
        renderOverlaidCategorical(g, fieldsData);
    }} else {{
        // Mixed types - fall back to separate
        renderSeparate(selectedPoints);
    }}
}}

// Use the format of the fields on an axis, if they agree
function formatTicks(axis, fields) {{
    const formats = new Set(fields.map(field => fieldOptions[field]?.format));
    const [format] = formats;
    return formats.size === 1 && format ? axis.tickFormat(d3.format(format)) : axis;
}}

// Overlaid numeric histograms
function renderOverlaidNumeric(g, fieldsData) {{
    // Find global min/max across all fields
    const allBins = fieldsData.flatMap(d => d.bins);
    if (allBins.length === 0) return;
    const globalMin = Math.min(...allBins.map(b => b.x0));
    const globalMax = Math.max(...allBins.map(b => b.x1));
    
    const x = d3.scaleLinear()
        .domain([globalMin, globalMax])
        .range([0, chartWidth]);
    
    const maxCount = d3.max(allBins, b => b.count);
    const y = d3.scaleLinear()
        .domain([0, maxCount])
        .range([chartHeight, 0]);
    
    // Draw each field's histogram
    fieldsData.forEach(fieldData => {{
        g.selectAll(`.bar-${{fieldData.field.replace(/[^a-zA-Z0-9]/g, '_')}}`)
            .data(fieldData.bins)
            .enter().append("rect")
            .attr("class", `bar-${{fieldData.field.replace(/[^a-zA-Z0-9]/g, '_')}}`)
            .attr("x", d => x(d.x0))
            .attr("width", d => Math.max(0, x(d.x1) - x(d.x0) - 1))
            .attr("y", d => y(d.count))
            .attr("height", d => chartHeight - y(d.count))
            .attr("fill", fieldData.color)
            .attr("opacity", 0.6);
    }});
    
    // Axes
    g.append("g")
        .attr("transform", `translate(0,${{chartHeight}})`)
        .call(formatTicks(d3.axisBottom(x).ticks(5), selectedFields))
        .selectAll("text");
    
    g.append("g")
        .call(d3.axisLeft(y).ticks(5))
        .selectAll("text");
    
    // Y-axis label
    g.append("text")
        .attr("transform", "rotate(-90)")
        .attr("x", -chartHeight / 2)
        .attr("y", -35)
        .attr("text-anchor", "middle")
        .text("Count");
}}

// Overlaid categorical (grouped bars)
function renderOverlaidCategorical(g, fieldsData) {{
    // For categorical, overlaid mode shows grouped bars
    renderGroupedBarsInternal(g, fieldsData);
}}

// Separate mode: Individual charts stacked vertically
function renderSeparate(selectedPoints) {{
    const numFields = selectedFields.length;
    // Use actual SVG height minus margins
    const currentSvgHeight = parseInt(histogramSvg.attr("height"));
    const availableHeight = currentSvgHeight - margin.top - margin.bottom;
    const chartHeightEach = (availableHeight - (numFields - 1) * 10) / numFields;  // 10px gap
    
    selectedFields.forEach((field, i) => {{
        const values = getValues(field, selectedPoints);
        const isNumeric = isNumericField(field);
        
        const g = histogramSvg.append("g")
            .attr("transform", `translate(${{margin.left}},${{margin.top + i * (chartHeightEach + 10)}})`);
        
        if (isNumeric) {{
            renderSingleNumericHistogram(g, field, values, chartHeightEach);
        }} else {{
            renderSingleCategoricalChart(g, field, values, chartHeightEach);
        }}
    }});
}}

// Single numeric histogram for separate/small multiples mode
function renderSingleNumericHistogram(g, field, values, height) {{
    const overall = showComparison ? getOverallValues(field) : [];
    const bins = createHistogramBins(
        values, {self.bins}, showComparison ? d3.extent(handlerTools.numbers(overall)) : null
    );
    if (bins.length === 0) {{
        renderFieldLabel(g, `${{getLabel(field)}} (no values)`, chartWidth, getFieldColor(field));
        return;
    }}
    const overallBins = scaleCounts(createHistogramBins(overall, {self.bins}), values.length / overall.length);
    
    const x = d3.scaleLinear()
        .domain([bins[0].x0, bins[bins.length - 1].x1])
        .range([0, chartWidth]);
    
    const y = d3.scaleLinear()
        .domain([0, d3.max([...bins, ...overallBins], b => b.count)])
        .range([height, 0]);
    
    g.selectAll(".bar-global")
        .data(overallBins)
        .enter().append("rect")
        .attr("class", "bar-global")
        .attr("x", d => x(d.x0))
        .attr("width", d => Math.max(0, x(d.x1) - x(d.x0) - 1))
        .attr("y", d => y(d.count))
        .attr("height", d => height - y(d.count));

    // Bars
    g.selectAll(".bar")
        .data(bins)
        .enter().append("rect")
        .attr("class", "bar")
        .attr("x", d => x(d.x0))
        .attr("width", d => Math.max(0, x(d.x1) - x(d.x0) - 1))
        .attr("y", d => y(d.count))
        .attr("height", d => height - y(d.count))
        .attr("fill", getFieldColor(field));
    
    // Axes
    g.append("g")
        .attr("transform", `translate(0,${{height}})`)
        .call(formatTicks(d3.axisBottom(x).ticks(3), [field]))
        .selectAll("text");
    
    g.append("g")
        .call(d3.axisLeft(y).ticks(3))
        .selectAll("text");
    
    renderFieldLabel(g, getLabel(field), chartWidth, getFieldColor(field));
}}

// Single categorical chart for separate and faceted mode
function renderSingleCategoricalChart(g, field, values, height, width = chartWidth) {{
    const distribution = createCategoricalDistribution(values, {self.max_categories});
    let overall = [];
    if (showComparison) {{
        const allValues = getOverallValues(field);
        const shown = new Set(distribution.map(d => d.category));
        overall = scaleCounts(
            createCategoricalDistribution(allValues, Infinity).filter(d => shown.has(d.category)),
            values.length / allValues.length
        );
    }}
    
    const x = d3.scaleBand()
        .domain(distribution.map(d => d.category))
        .range([0, width])
        .padding(0.2);
    
    const y = d3.scaleLinear()
        .domain([0, d3.max([...distribution, ...overall], d => d.count) || 1])
        .range([height, 0]);
    
    for (const [className, data] of [["bar-global", overall], ["bar", distribution]]) {{
        g.selectAll(`.${{className}}`)
            .data(data)
            .enter().append("rect")
            .attr("class", className)
            .attr("x", d => x(d.category))
            .attr("width", x.bandwidth())
            .attr("y", d => y(d.count))
            .attr("height", d => height - y(d.count));
    }}
    g.selectAll(".bar").attr("fill", getFieldColor(field));
    
    // Axes
    g.append("g")
        .attr("transform", `translate(0,${{height}})`)
        .call(d3.axisBottom(x))
        .selectAll("text")
        .attr("transform", "rotate(-45)")
        .style("text-anchor", "end");
    
    g.append("g")
        .call(d3.axisLeft(y).ticks(3))
        .selectAll("text");
    
    renderFieldLabel(g, getLabel(field), width, getFieldColor(field));
}}

function renderFieldLabel(g, text, width, color) {{
    g.append("text")
        .attr("x", width / 2)
        .attr("y", -5)
        .attr("text-anchor", "middle")
        .style("font-weight", "bold")
        .style("fill", color)
        .text(text);
}}

// Small Multiples mode (alias for separate with better spacing)
function renderSmallMultiples(selectedPoints) {{
    renderSeparate(selectedPoints);
}}

// Normalized mode: Scale all to 0-1
function renderNormalized(selectedPoints) {{
    const g = histogramSvg.append("g")
        .attr("transform", `translate(${{margin.left}},${{margin.top}})`);
    
    // Collect and normalize data
    const fieldsData = selectedFields.map(field => {{
        const values = getValues(field, selectedPoints);
        const bins = createHistogramBins(values, {self.bins});
        
        // Normalize to 0-1
        const maxCount = Math.max(...bins.map(b => b.count));
        const normalizedBins = bins.map(b => ({{
            ...b,
            normalizedCount: maxCount > 0 ? b.count / maxCount : 0
        }}));
        
        return {{
            field,
            bins: normalizedBins,
            color: getFieldColor(field)
        }};
    }});
    
    // Common scale (0-1 for normalized data)
    const y = d3.scaleLinear()
        .domain([0, 1])
        .range([chartHeight, 0]);
    
    // Each field gets its own x-scale based on its data range
    fieldsData.forEach(fieldData => {{
        const bins = fieldData.bins;
        if (bins.length === 0) return;
        const x = d3.scaleLinear()
            .domain([bins[0].x0, bins[bins.length - 1].x1])
            .range([0, chartWidth]);
        
        g.selectAll(`.bar-${{fieldData.field.replace(/[^a-zA-Z0-9]/g, '_')}}`)
            .data(bins)
            .enter().append("rect")
            .attr("x", d => x(d.x0))
            .attr("width", d => Math.max(0, x(d.x1) - x(d.x0) - 1))
            .attr("y", d => y(d.normalizedCount))
            .attr("height", d => chartHeight - y(d.normalizedCount))
            .attr("fill", fieldData.color)
            .attr("opacity", 0.6);
    }});
    
    // Axes
    g.append("g")
        .attr("transform", `translate(0,${{chartHeight}})`)
        .call(d3.axisBottom(d3.scaleLinear().domain([0, 1]).range([0, chartWidth])).ticks(5))
        .selectAll("text");
    
    g.append("g")
        .call(d3.axisLeft(y).ticks(5).tickFormat(d => `${{(d * 100).toFixed(0)}}%`))
        .selectAll("text");
    
    // Labels
    g.append("text")
        .attr("transform", "rotate(-90)")
        .attr("x", -chartHeight / 2)
        .attr("y", -35)
        .attr("text-anchor", "middle")
        .text("Normalized (%)");
}}

// Grouped Bars mode (for categorical)
function renderGroupedBars(selectedPoints) {{
    const g = histogramSvg.append("g")
        .attr("transform", `translate(${{margin.left}},${{margin.top}})`);
    
    const fieldsData = selectedFields.map(field => {{
        const values = getValues(field, selectedPoints);
        return {{
            field,
            distribution: createCategoricalDistribution(values, {self.max_categories}),
            color: getFieldColor(field)
        }};
    }});
    
    renderGroupedBarsInternal(g, fieldsData);
}}

function renderGroupedBarsInternal(g, fieldsData) {{
    // Get all unique categories across all fields
    const allCategories = [...new Set(fieldsData.flatMap(d => d.distribution.map(item => item.category)))];
    
    // Create map of field -> category -> count
    const dataMap = new Map();
    fieldsData.forEach(fd => {{
        const countMap = new Map(fd.distribution.map(d => [d.category, d.count]));
        dataMap.set(fd.field, countMap);
    }});
    
    // Scales
    const x0 = d3.scaleBand()
        .domain(allCategories)
        .range([0, chartWidth])
        .padding(0.2);
    
    const x1 = d3.scaleBand()
        .domain(selectedFields)
        .range([0, x0.bandwidth()])
        .padding(0.05);
    
    const maxCount = Math.max(...fieldsData.flatMap(fd => fd.distribution.map(d => d.count)));
    const y = d3.scaleLinear()
        .domain([0, maxCount])
        .range([chartHeight, 0]);
    
    // Draw grouped bars
    allCategories.forEach(category => {{
        const categoryGroup = g.append("g")
            .attr("transform", `translate(${{x0(category)}},0)`);
        
        selectedFields.forEach(field => {{
            const count = dataMap.get(field).get(category) || 0;
            categoryGroup.append("rect")
                .attr("x", x1(field))
                .attr("y", y(count))
                .attr("width", x1.bandwidth())
                .attr("height", chartHeight - y(count))
                .attr("fill", getFieldColor(field));
        }});
    }});
    
    // Axes
    g.append("g")
        .attr("transform", `translate(0,${{chartHeight}})`)
        .call(d3.axisBottom(x0))
        .selectAll("text")
        .attr("transform", "rotate(-45)")
        .style("text-anchor", "end");
    
    g.append("g")
        .call(d3.axisLeft(y).ticks(5))
        .selectAll("text");
    
    // Y-axis label
    g.append("text")
        .attr("transform", "rotate(-90)")
        .attr("x", -chartHeight / 2)
        .attr("y", -35)
        .attr("text-anchor", "middle")
        .text("Count");
}}

// Faceted mode (side-by-side for categorical)
function renderFaceted(selectedPoints) {{
    const numFields = selectedFields.length;
    const facetWidth = (chartWidth - (numFields - 1) * 10) / numFields;
    
    selectedFields.forEach((field, i) => {{
        const g = histogramSvg.append("g")
            .attr("transform", `translate(${{margin.left + i * (facetWidth + 10)}},${{margin.top}})`);
        renderSingleCategoricalChart(g, field, getValues(field, selectedPoints), chartHeight, facetWidth);
    }});
}}

// Histogram callback
const histogramCallback = handlerTools.withMetaData(selectedPoints => {{
    currentSelection = selectedPoints;
    renderHistogram(selectedPoints);
}});

// Offer the fields as soon as they are known (the container starts collapsed)
datamap.metaDataLoaded.then(initializeFields);

datamap.widgets = datamap.widgets || {{}};
datamap.widgets[{_js(self._widgets[0].widget_id)}] = {{
    getState: () => ({{ fields: [...selectedFields], mode: currentMode }}),
    setState({{ fields = [], mode = currentMode }} = {{}}) {{
        selectedFields = fields.filter(field => field in datamap.metaData);
        currentMode = mode;
        renderChips();
        updateFieldSelector();
        updateModeOptions();
        renderHistogram(currentSelection);
    }},
}};

{_add_handler("histogramCallback", self.other_triggers)}"""

    @property
    def css(self):
        return """
.histogram-chips {
    flex-wrap: wrap;
    gap: 0 var(--dmp-space);
    margin: calc(var(--dmp-space) / 2) 0;
}
.histogram-svg {
    display: block;
    max-width: 100%;
    height: auto;
    font-size: var(--dmp-chart-font-size);
}
.histogram-svg g,
.histogram-svg text {
    font-family: inherit;
    font-size: inherit;
}
.histogram-svg text {
    fill: currentColor;
}
.histogram-svg .bar-global {
    fill: var(--dmp-text-muted-color);
    opacity: 0.4;
}
"""

    @property
    def html(self):
        return ""
