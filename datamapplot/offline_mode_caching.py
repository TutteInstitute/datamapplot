import base64
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
import io
import json
import numpy as np
from pathlib import Path
import platformdirs
import re
import requests
import sys
from typing import Any, Protocol
from urllib.parse import urlparse
from zipfile import ZipFile, ZIP_DEFLATED

from warnings import warn

DEFAULT_URLS = [
    # deck.gl pinned to 9.1 (see get_js_dependency_urls in interactive_helpers
    # for the reason); keep this version in sync with that one.
    "https://unpkg.com/deck.gl@9.1/dist.min.js",
    "https://unpkg.com/apache-arrow@latest/Arrow.es2015.min.js",
    "https://unpkg.com/d3@latest/dist/d3.min.js",
    "https://unpkg.com/jquery@3.7.1/dist/jquery.min.js",
    "https://unpkg.com/d3-cloud@1.2.7/build/d3.layout.cloud.js",
    "https://cdn.datatables.net/1.13.8/js/jquery.dataTables.min.js",
]

DEFAULT_CSS_URLS = [
    "https://cdn.datatables.net/1.13.8/css/jquery.dataTables.min.css",
]

BASE_FONTS = [
    "Roboto",
    "Open Sans",
    "Montserrat",
    "Oswald",
    "Merriweather",
    "Merriweather Sans",
    "Playfair Display",
    "Playfair Display SC",
    "Roboto Condensed",
    "Ubuntu",
    "Cinzel",
    "Cormorant",
    "Cormorant SC",
    "Marcellus",
    "Marcellus SC",
    "Anton",
    "Anton SC",
    "Arsenal",
    "Arsenal SC",
    "Baskervville",
    "Baskervville SC",
    "Lora",
    "Quicksand",
    "Bebas Neue",
]

_DATA_DIRECTORY = platformdirs.user_data_dir("datamapplot")
DEFAULT_CACHE_FILES = {
    "javascript": f"{_DATA_DIRECTORY}/datamapplot_js_encoded.json",
    "css": f"{_DATA_DIRECTORY}/datamapplot_css_encoded.json",
    "fonts": f"{_DATA_DIRECTORY}/datamapplot_fonts_encoded.json",
}

_REFRESH_INSTRUCTIONS = """\
The cache is keyed by exact URL, so a cache built by an older version of
DataMapPlot has no entry for a dependency whose URL has changed since (for
example when a dependency gets pinned to a specific version). Refresh it with:

    dmp_offline_cache --refresh

If this machine has no internet access, build the cache on a connected machine
and carry it across:

    dmp_offline_cache --export dmp-cache.zip   # on the connected machine
    dmp_offline_cache --import dmp-cache.zip   # on this machine\
"""


class OfflineCacheError(Exception):
    """Raised when offline mode is requested but the cache cannot satisfy it.

    Attributes
    ----------
    missing_urls : list of str
        The dependency URLs that had no entry in the cache.
    """

    def __init__(self, message: str, missing_urls: Sequence[str]) -> None:
        super().__init__(message)
        self.missing_urls = list(missing_urls)


def missing_cache_entries(cache, urls):
    """List the URLs that have no entry in a loaded cache dictionary.

    Parameters
    ----------
    cache : dict or None
        A loaded cache dictionary, keyed by dependency URL.
    urls : iterable of str
        The dependency URLs that are required for rendering.

    Returns
    -------
    list of str
        The required URLs that are absent from the cache, in the given order.
    """
    if not cache:
        return list(urls)
    return [url for url in urls if url not in cache]


def _describe_missing(missing, kind, cache_file):
    location = f" at\n{cache_file}" if cache_file is not None else ""
    count = (
        f"1 required {kind} dependency is"
        if len(missing) == 1
        else f"{len(missing)} required {kind} dependencies are"
    )
    listing = "\n".join(f"    {url}" for url in missing)
    return (
        f"Offline mode is enabled but {count} missing from the "
        f"DataMapPlot cache{location}:\n\n{listing}"
    )


def check_js_cache_coverage(js_cache, js_urls, cache_file=None):
    """Verify that every required JavaScript dependency is cached.

    A JavaScript dependency that is missing from the cache is fatal: the
    rendered plot loads none of it and hangs on the loading screen, so this
    raises rather than letting a broken plot be written out.

    Parameters
    ----------
    js_cache : dict or None
        The loaded JavaScript cache, keyed by dependency URL.
    js_urls : iterable of str
        The JavaScript dependency URLs required for this plot.
    cache_file : str or Path, optional
        Path of the cache file, used to make the error message actionable.

    Raises
    ------
    OfflineCacheError
        If any required URL is absent from the cache.
    """
    missing = missing_cache_entries(js_cache, js_urls)
    if not missing:
        return
    raise OfflineCacheError(
        f"{_describe_missing(missing, 'JavaScript', cache_file)}\n\n"
        f"The rendered plot would not load, so nothing has been written.\n\n"
        f"{_REFRESH_INSTRUCTIONS}",
        missing,
    )


def check_css_cache_coverage(css_cache, css_urls, cache_file=None):
    """Warn about any required CSS dependency that is not cached.

    Unlike JavaScript, missing CSS only degrades appearance, so this warns and
    lets rendering continue.

    Parameters
    ----------
    css_cache : dict or None
        The loaded CSS cache, keyed by dependency URL.
    css_urls : iterable of str
        The CSS dependency URLs required for this plot.
    cache_file : str or Path, optional
        Path of the cache file, used to make the warning message actionable.
    """
    missing = missing_cache_entries(css_cache, css_urls)
    if not missing:
        return
    warn(
        f"{_describe_missing(missing, 'CSS', cache_file)}\n\n"
        f"The plot will still load, but the affected components will be "
        f"unstyled.\n\n{_REFRESH_INSTRUCTIONS}"
    )


def fetch_js_content(url):
    response = requests.get(url)
    if response.status_code == 200:
        return response.text
    else:
        raise Exception(
            f"Failed to fetch content from {url}. Status code: {response.status_code}"
        )


def fetch_css_content(url):
    response = requests.get(url)
    if response.status_code == 200:
        return response.text
    else:
        raise Exception(
            f"Failed to fetch content from {url}. Status code: {response.status_code}"
        )


def encode_js_content(content):
    return base64.b64encode(content.encode("utf-8")).decode("utf-8")


def encode_css_content(content):
    return base64.b64encode(content.encode("utf-8")).decode("utf-8")


def generate_script_loader(url, encoded_content):
    parsed_url = urlparse(url)
    variable_name = f"{parsed_url.netloc.replace('.', '_')}_{parsed_url.path.split('/')[-1].replace('.', '_')}"
    return f"""
    // Base64 encoded content from {url}
    const {variable_name} = "{encoded_content}";
    loadBase64Script({variable_name});
    """


def build_js_encoded_dictionary(urls):
    js_loader_dict = {}

    print(f"\nCaching {len(urls)} JavaScript files...")
    for url in urls:
        try:
            print(f"  Fetching: {url}")
            content = fetch_js_content(url)
            encoded_content = encode_js_content(content)
            js_loader_dict[url] = {}
            js_loader_dict[url]["encoded_content"] = encoded_content
            parsed_url = urlparse(url)
            js_loader_dict[url][
                "name"
            ] = f"{parsed_url.netloc.replace('.', '_')}_{parsed_url.path.split('/')[-1].replace('.', '_')}"
            print(f"  ✓ Cached: {url} ({len(content)} bytes)")
        except Exception as e:
            print(f"  ✗ Error processing {url}: {str(e)}")

    return js_loader_dict


def build_css_encoded_dictionary(urls):
    css_loader_dict = {}

    print(f"\nCaching {len(urls)} CSS files...")
    for url in urls:
        try:
            print(f"  Fetching: {url}")
            content = fetch_css_content(url)
            encoded_content = encode_css_content(content)
            css_loader_dict[url] = {}
            css_loader_dict[url]["encoded_content"] = encoded_content
            parsed_url = urlparse(url)
            css_loader_dict[url][
                "name"
            ] = f"{parsed_url.netloc.replace('.', '_')}_{parsed_url.path.split('/')[-1].replace('.', '_')}"
            print(f"  ✓ Cached: {url} ({len(content)} bytes)")
        except Exception as e:
            print(f"  ✗ Error processing {url}: {str(e)}")

    return css_loader_dict


def _parse_font_face(css_block):
    result = {}

    # Extract font-style
    style_match = re.search(r"font-style: (\w+)", css_block)
    result["style"] = style_match.group(1) if style_match else "normal"

    # Extract font-weight
    weight_match = re.search(r"font-weight: (\w+)", css_block)
    result["weight"] = weight_match.group(1) if weight_match else "400"

    # Extract unicode-range
    unicode_match = re.search(r"unicode-range: ([^;]+)", css_block)
    result["unicode_range"] = unicode_match.group(1) if unicode_match else ""

    # Extract URL and format
    url_match = re.findall(r'url\(([^)]+)\)\s+format\([\'"](\w+)[\'"]\)', css_block)[0]
    url, format_type = url_match
    result["type"] = format_type

    # Get font and encode it
    font_response = requests.get(url, timeout=10)
    if font_response.ok:
        encoded_font = base64.b64encode(font_response.content).decode("utf-8")
        result["content"] = encoded_font
    else:
        warn(f"Failed to fetch font from {url}")
        return None

    return result


def download_and_encode_font(fontname):
    api_fontname = fontname.replace(" ", "+")
    print(f"  Fetching font: {fontname}")
    api_response = requests.get(
        f"https://fonts.googleapis.com/css?family={api_fontname}:black,extrabold,bold,demibold,semibold,medium,regular,light,extralight,thin,italic",
        timeout=10,
    )
    if api_response.ok:
        encoded_fonts = [
            font
            for css_block in re.findall(r"@font-face\s*{[^}]+}", api_response.text)
            if (font := _parse_font_face(css_block))
        ]
        print(f"  ✓ Cached: {fontname} ({len(encoded_fonts)} font faces)")
        return encoded_fonts
    else:
        print(f"  ✗ Failed to fetch font from Google Fonts API for {fontname}")
        warn(f"Failed to fetch font from Google Fonts API for {fontname}")
        return []


def cache_css_files(urls=DEFAULT_CSS_URLS, file_path=None):
    css_loader_dict = build_css_encoded_dictionary(urls)
    if file_path:
        json.dump(css_loader_dict, open(file_path, "w"))
        print(f"\n✓ CSS cache saved to: {file_path}")
    else:
        data_directory = platformdirs.user_data_dir("datamapplot", ensure_exists=True)
        cache_file = f"{data_directory}/datamapplot_css_encoded.json"
        json.dump(css_loader_dict, open(cache_file, "w"))
        print(f"\n✓ CSS cache saved to: {cache_file}")
    print(f"  Total CSS files cached: {len(css_loader_dict)}")


def load_css_files(file_path=None):
    if file_path:
        return json.load(open(file_path, "r"))
    else:
        data_directory = platformdirs.user_data_dir("datamapplot", ensure_exists=True)
        return json.load(open(f"{data_directory}/datamapplot_css_encoded.json", "r"))


def cache_js_files(urls=DEFAULT_URLS, file_path=None):
    js_loader_dict = build_js_encoded_dictionary(urls)
    if file_path:
        json.dump(js_loader_dict, open(file_path, "w"))
        print(f"\n✓ JS cache saved to: {file_path}")
    else:
        data_directory = platformdirs.user_data_dir("datamapplot", ensure_exists=True)
        cache_file = f"{data_directory}/datamapplot_js_encoded.json"
        json.dump(js_loader_dict, open(cache_file, "w"))
        print(f"\n✓ JS cache saved to: {cache_file}")
    print(f"  Total JS files cached: {len(js_loader_dict)}")


def load_js_files(file_path=None):
    if file_path:
        return json.load(open(file_path, "r"))
    else:
        data_directory = platformdirs.user_data_dir("datamapplot", ensure_exists=True)
        return json.load(open(f"{data_directory}/datamapplot_js_encoded.json", "r"))


def cache_fonts(fonts=BASE_FONTS, file_path=None):
    font_dict = {}
    print(f"\nCaching {len(fonts)} fonts...")
    for font in fonts:
        font_dict[font] = download_and_encode_font(font)

    if file_path:
        json.dump(font_dict, open(file_path, "w"))
        print(f"\n✓ Font cache saved to: {file_path}")
    else:
        data_directory = platformdirs.user_data_dir("datamapplot", ensure_exists=True)
        cache_file = f"{data_directory}/datamapplot_fonts_encoded.json"
        json.dump(font_dict, open(cache_file, "w"))
        print(f"\n✓ Font cache saved to: {cache_file}")
    print(f"  Total fonts cached: {len(font_dict)}")


def load_fonts(file_path=None):
    if file_path:
        return json.load(open(file_path, "r"))
    else:
        data_directory = platformdirs.user_data_dir("datamapplot", ensure_exists=True)
        return json.load(open(f"{data_directory}/datamapplot_fonts_encoded.json", "r"))


class Store(Protocol):
    class Reading(Protocol):
        def open(self, name) -> io.TextIOBase: ...

    class Writing(Protocol):
        def open(self, name) -> io.TextIOBase: ...

    @property
    def path(self) -> Path: ...
    def reading(self) -> AbstractContextManager["Store.Reading"]: ...
    def writing(self) -> AbstractContextManager["Store.Writing"]: ...


class Confirm(Protocol):
    def confirm(self, header: str, entries: Sequence[str]) -> set[str]: ...


@dataclass
class Cache:
    js: dict[str, dict[str, str]]
    css: dict[str, dict[str, str]]
    fonts: dict[str, list[dict[str, str]]]
    confirm: Confirm
    store: Store

    @classmethod
    def from_path(cls, path: Path, confirm: Confirm) -> "Cache":
        store = make_store(path)
        data = {}
        with store.reading() as reading:
            for name in [
                "datamapplot_js_encoded.json",
                "datamapplot_css_encoded.json",
                "datamapplot_fonts_encoded.json",
            ]:
                try:
                    with reading.open(name) as file:
                        data[name] = json.load(file)
                except KeyError:
                    data[name] = {}
        return cls(
            js=data["datamapplot_js_encoded.json"],
            css=data["datamapplot_css_encoded.json"],
            fonts=data["datamapplot_fonts_encoded.json"],
            confirm=confirm,
            store=store,
        )

    def update(self, src_cache: "Cache") -> "Cache":
        for attr, resource in [
            ("js", "Javascript file"),
            ("css", "CSS file"),
            ("fonts", "font"),
        ]:
            src = getattr(src_cache, attr)
            dest = getattr(self, attr)
            entries_to_pull = []
            entries_to_confirm = []
            for key in src.keys():
                if key in dest:
                    entries_to_confirm.append(key)
                else:
                    entries_to_pull.append(key)

            if entries_to_confirm:
                msg_resource = (
                    f"These {resource}s"
                    if len(entries_to_confirm) > 1
                    else f"This {resource}"
                )
                entries_to_pull += list(
                    self.confirm.confirm(
                        (
                            f"\n{msg_resource} would be replaced in cache at "
                            f"{self.store.path}. Select to confirm:"
                        ),
                        sorted(entries_to_confirm),
                    )
                )
            dest.update({k: src[k] for k in entries_to_pull})
        return self

    def save(self) -> None:
        with self.store.writing() as writing:
            for name, obj in [
                ("datamapplot_js_encoded.json", self.js),
                ("datamapplot_css_encoded.json", self.css),
                ("datamapplot_fonts_encoded.json", self.fonts),
            ]:
                with writing.open(name) as file:
                    json.dump(obj, file)


@dataclass
class StoreDirectory:
    path: Path

    @dataclass
    class Reading:
        dir: Path

        def open(self, name: str) -> io.TextIOBase:
            try:
                return (self.dir / name).open(mode="r", encoding="utf-8")
            except OSError:
                raise KeyError(f"The directory has no file named {name}")

    @contextmanager
    def reading(self) -> Iterator[Store.Reading]:
        yield self.Reading(self.path)

    @dataclass
    class Writing:
        dir: Path

        def open(self, name: str) -> io.TextIOBase:
            return (self.dir / name).open(mode="w", encoding="utf-8")

    @contextmanager
    def writing(self) -> Iterator[Store.Writing]:
        yield self.Writing(self.path)


@dataclass
class StoreZipFile:
    path: Path

    @dataclass
    class Reading:
        file: ZipFile

        def open(self, name: str) -> io.TextIOBase:
            return io.TextIOWrapper(self.file.open(name, "r"), encoding="utf-8")

    @contextmanager
    def reading(self) -> Iterator[Store.Reading]:
        if not self.path.is_file():
            # Create an empty Zip file so reading does not fail.
            with ZipFile(self.path, mode="w"):
                pass
        with ZipFile(self.path, mode="r") as z:
            yield self.Reading(z)

    @dataclass
    class Writing:
        file: ZipFile

        def open(self, name: str) -> io.TextIOBase:
            return io.TextIOWrapper(self.file.open(name, "w"), encoding="utf-8")

    @contextmanager
    def writing(self) -> Iterator[Store.Writing]:
        with ZipFile(self.path, mode="w", compression=ZIP_DEFLATED) as z:
            yield self.Writing(z)


def make_store(path: Path) -> Store:
    if path.is_dir():
        return StoreDirectory(path)
    return StoreZipFile(path)


class EquivalenceClass:

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, type(self))


class ConfirmInteractiveStdio(EquivalenceClass):

    def confirm(self, header: str, entries: Sequence[str]) -> set[str]:
        w = 1 + int(np.log10(len(entries)))
        confirmed: set[str] = set()
        try:
            is_finished = False
            while not is_finished:
                print(header)
                for i, entry in enumerate(entries, start=1):
                    print(f"{'*' if entry in confirmed else ' '} {i:{w}d}. {entry}")
                line = input(
                    "NUMBER single item, FIRST-LAST interval, a all, ? help, . finish> "
                ).strip()
                for match in re.finditer(
                    r"(?P<indices>a|\d+(-(?P<to>\d+))?)|(?P<cmd>[.?])", line
                ):
                    if (cmd := match.group("cmd")) is not None:
                        if cmd == "?":
                            self.print_help()
                        elif cmd == ".":
                            is_finished = True
                            break
                    elif (indices := match.group("indices")) is not None:
                        if indices == "a":
                            start = 0
                            end = len(entries)
                        else:
                            s, *e_maybe = indices.split("-")
                            start = int(s)
                            end = (int(e_maybe[0]) if e_maybe else start) + 1
                        for i in range(start, end):
                            try:
                                e = entries[i - 1]
                                if e in confirmed:
                                    confirmed.remove(e)
                                else:
                                    confirmed.add(e)
                            except IndexError:
                                pass  # Ignore indices to entries that don't exist.
                    else:
                        # This condition can be ignored, but when debugging we should
                        # break on it so it gets fixed.
                        assert (
                            False
                        ), "Either one of the conditions above should be true."
        except EOFError:
            print(
                (
                    "Standard input has been exhausted. "
                    "Please type '.' at the prompt (without the quotes) "
                    "for the update process to carry on. "
                    "Cancelling this operation, lest entries to update were "
                    "misselected."
                ),
                file=sys.stderr,
            )
            sys.exit(11)
        return confirmed

    def print_help(self) -> None:
        print("""\

Type the number of an item to select it: 2

You can select an interval of items: 2-4
selects items 2, 3 and 4.

You can toggle all items: a

Selecting again an item then deselects it, whether using single number,
interval or a.

Type . to complete the selection process and go ahead with the replacements.

Type Enter to make the command happen, forcing the selection menu to refresh.

You can type multiple commands ahead of Enter: 1 3 2-4 7 .
selects items 1, 2, 4 and 7 (3 was selected, then deselected by the interval),
then proceeds.""")


class ConfirmYes(EquivalenceClass):

    def confirm(self, header: str, entries: Sequence[str]) -> set[str]:
        return set(entries)


_MAP_CONFIRM = {True: ConfirmYes, False: ConfirmInteractiveStdio}


import argparse


def main():
    print("DataMapPlot Offline Mode Cache Builder")
    print("=" * 50)
    parser = argparse.ArgumentParser(
        description="Cache JS and font files for offline mode",
        epilog="""
            For the --import and --export options, by default, the cache is stored as
            a Zip file (with the Zip-standard DEFLATE compression). However, if the
            path given through --import or --export is an existing directory, the cache
            files are stored as is into this directory, without any compression.
        """,
    )
    parser.add_argument(
        "--js_urls", nargs="+", help="CDN URLs to fetch and cache js from"
    )
    parser.add_argument(
        "--font_names", nargs="+", help="Names of google font fonts to cache"
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        default=True,
        help=(
            "Force refresh cached files from Internet repositories. "
            "This is the default."
        ),
    )
    parser.add_argument(
        "--no-refresh",
        dest="refresh",
        action="store_false",
        help="Omit refreshing cached files from Internet repositories.",
    )
    parser.add_argument("--js_cache_file", help="Path to save JS cache file")
    parser.add_argument("--font_cache_file", help="Path to save font cache file")
    parser.add_argument(
        "--import",
        default=None,
        help="""
            Imports fonts and resources from the named directory or archive into the
            user's cache directory. This omits updating cache fonts and Javascript files
            from the Internet. If any font or Javascript entry from the given cache
            dump already exists, confirmation to replace it is requested first.
        """,
    )
    parser.add_argument(
        "--export",
        help="""
            Exports the user's cache to the given directory or archive after
            updating it. If the cache archive or directory already exists, and a font
            or Javascript entry from the export would clobber it, confirmation is
            requested first (unless option --yes is also used).
        """,
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        default=False,
        help="""
            Forgo confirmation of cache entry replacement; just go ahead and do it.
        """,
    )

    args = parser.parse_args()

    dir_cache_home = Path(_DATA_DIRECTORY)
    dir_cache_home.mkdir(parents=True, exist_ok=True)
    path_import = getattr(args, "import")
    if path_import is None:
        if args.refresh:
            if args.js_urls:
                all_urls = list(set(DEFAULT_URLS + args.js_urls))
                cache_js_files(urls=all_urls, file_path=args.js_cache_file)
            else:
                cache_js_files(file_path=args.js_cache_file)
            cache_css_files()
            if args.font_names:
                cache_fonts(fonts=args.font_names, file_path=args.font_cache_file)
            else:
                cache_fonts(file_path=args.font_cache_file)

        if args.export is not None:
            path_export = Path(args.export)
            if not path_export.is_dir() and (
                path_export.suffix[-4:] not in {".zip", ".ZIP"}
            ):
                print(
                    (
                        "WARNING: exporting the cache to a Zip archive, but "
                        f"the path to export to, {path_export}, does not carry "
                        "the usual .zip or .ZIP extension. If you rather meant to "
                        "export the cache to a directory, create it before running "
                        "this program."
                    ),
                    file=sys.stderr,
                )
            cache_home = Cache.from_path(dir_cache_home, ConfirmYes())
            cache_dest = Cache.from_path(path_export, _MAP_CONFIRM[args.yes]())
            cache_dest.update(cache_home)
            cache_dest.save()
    else:
        cache_home = Cache.from_path(dir_cache_home, _MAP_CONFIRM[args.yes]())

        cache_src = Cache.from_path(Path(path_import), ConfirmYes())
        cache_home.update(cache_src)
        cache_home.save()


if __name__ == "__main__":
    main()
