"""Tests for the density overview tile pyramid: tiles of one level must share
their shading so that neighbouring tiles match at the shared edge."""

import base64
import io

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("datashader")

from PIL import Image

from datamapplot.interactive_helpers import (
    _density_tile_bounds,
    _density_tile_statistics,
    _density_value_range,
    _DensityCountNormalizer,
    _DensityValueNormalizer,
    _points_in_bounds,
    render_and_encode_all_density_tiles,
    render_density_overview_image,
)

BOUNDS = [0.0, 1.0, 0.0, 1.0]


@pytest.fixture
def lopsided_points():
    """A dense blob in the left half, sparse uniform points elsewhere."""
    rng = np.random.default_rng(0)
    dense = rng.normal([0.25, 0.5], 0.05, size=(40_000, 2))
    sparse = rng.uniform(0, 1, size=(5_000, 2))
    coords = np.clip(np.vstack([dense, sparse]), 0, 1)
    palette = np.array(
        [[200, 30, 30, 255], [30, 30, 200, 255], [30, 160, 30, 255]], dtype=np.uint8
    )
    colors = palette[rng.integers(0, len(palette), len(coords))]
    return coords, colors


def _alpha(img):
    return np.asarray(img)[..., 3]


def _counts(coords, bounds, resolution):
    import datashader as ds
    from datamapplot.interactive_helpers import _density_canvas

    df = pd.DataFrame({"x": coords[:, 0], "y": coords[:, 1]})
    agg = _density_canvas(bounds, resolution).points(df, "x", "y", agg=ds.count())
    # PIL images are flipped vertically relative to the aggregate.
    return np.flipud(agg.data)


def _datashader_reference(coords, colors, bounds, resolution):
    """The categorical image as datashader renders it: ``count_cat`` shaded
    with a colour key and ``how="eq_hist"``."""
    import datashader as ds
    import datashader.transfer_functions as tf
    from datamapplot.interactive_helpers import _density_canvas

    hexes = np.array(["#{:02x}{:02x}{:02x}".format(*c[:3]) for c in colors])
    df = pd.DataFrame(
        {"x": coords[:, 0], "y": coords[:, 1], "c": pd.Categorical(hexes)}
    )
    agg = _density_canvas(bounds, resolution).points(
        df, "x", "y", agg=ds.count_cat("c")
    )
    img = tf.shade(
        agg,
        color_key={h: h for h in np.unique(hexes)},
        how="eq_hist",
        rescale_discrete_levels=True,
    )
    return np.asarray(img.to_pil())


@pytest.mark.parametrize("shared", [False, True])
def test_single_image_matches_datashader(lopsided_points, shared):
    coords, colors = lopsided_points
    norm = (
        _DensityCountNormalizer(_density_tile_statistics(coords, BOUNDS, 128))
        if shared
        else None
    )
    ours = np.asarray(
        render_density_overview_image(
            coords, colors, BOUNDS, 128, count_normalizer=norm
        )
    ).astype(int)
    ref = _datashader_reference(coords, colors, BOUNDS, 128).astype(int)
    np.testing.assert_array_equal(ours[..., 3] > 0, ref[..., 3] > 0)
    assert np.abs(ours[..., 3] - ref[..., 3]).max() <= 1
    drawn = ref[..., 3] > 0
    assert np.abs(ours[..., :3][drawn] - ref[..., :3][drawn]).max() <= 1


def test_many_colours_tiles_match_one_big_image():
    """With far more distinct colours than the old 64-colour quantisation
    allowed, the tiles of a level equal one image of the whole level, cut up:
    no seams in colour or alpha."""
    rng = np.random.default_rng(1)
    coords = rng.uniform(0.001, 0.999, size=(60_000, 2))
    coords[:30_000] = np.clip(rng.normal([0.5, 0.5], 0.08, (30_000, 2)), 0, 1)
    # Colour varies smoothly with position: thousands of distinct colours.
    colors = np.column_stack(
        [
            (coords[:, 0] * 255).astype(np.uint8),
            (coords[:, 1] * 255).astype(np.uint8),
            ((1 - coords[:, 0]) * 200).astype(np.uint8),
            np.full(len(coords), 255, np.uint8),
        ]
    )
    level, res = 1, 64
    big = np.asarray(
        render_density_overview_image(coords, colors, BOUNDS, res * 2)
    ).astype(int)

    hist = None
    specs = []
    for row in range(2):
        for col in range(2):
            tb = _density_tile_bounds(BOUNDS, level, row, col)
            m = _points_in_bounds(coords, tb)
            specs.append((row, col, tb, m))
            h = _density_tile_statistics(coords[m], tb, res)
            hist = h if hist is None else _add(hist, h)
    norm = _DensityCountNormalizer(hist)
    stitched = np.zeros_like(big)
    for row, col, tb, m in specs:
        tile = render_density_overview_image(
            coords[m], colors[m], tb, res, count_normalizer=norm
        )
        # Image rows run top to bottom; tile rows count up from the bottom.
        r0 = (1 - row) * res
        stitched[r0 : r0 + res, col * res : (col + 1) * res] = np.asarray(tile)

    drawn = big[..., 3] > 0
    assert (stitched[..., 3] > 0).sum() == pytest.approx(drawn.sum(), rel=1e-3)
    both = drawn & (stitched[..., 3] > 0)
    assert (np.abs(stitched - big)[both].max(axis=1) <= 1).mean() > 0.999


def _add(a, b):
    n = max(len(a), len(b))
    return np.pad(a, (0, n - len(a))) + np.pad(b, (0, n - len(b)))


def test_count_normalizer_single_level():
    norm = _DensityCountNormalizer(np.bincount([3, 3, 3]))
    assert norm(np.array([0, 3])).tolist() == [0, 255]
    assert _DensityCountNormalizer([])(np.array([0, 5])).tolist() == [0, 0]


def test_tiles_of_a_level_share_alpha(lopsided_points):
    coords, colors = lopsided_points
    level, resolution = 1, 64
    specs = []
    hist = None
    for row in range(2):
        for col in range(2):
            tb = _density_tile_bounds(BOUNDS, level, row, col)
            mask = _points_in_bounds(coords, tb)
            specs.append((tb, mask))
            h = _density_tile_statistics(coords[mask], tb, resolution)
            hist = (
                h
                if hist is None
                else np.pad(hist, (0, max(0, len(h) - len(hist))))
                + np.pad(h, (0, max(0, len(hist) - len(h))))
            )
    norm = _DensityCountNormalizer(hist)

    def alpha_by_count(normalizer):
        seen = []
        for tb, mask in specs:
            img = render_density_overview_image(
                coords[mask],
                colors[mask],
                tb,
                resolution,
                count_normalizer=normalizer,
            )
            counts = _counts(coords[mask], tb, resolution)
            seen.append(
                pd.Series(_alpha(img).ravel())
                .groupby(counts.ravel())
                .agg(["min", "max"])
            )
        both = pd.concat(seen, axis=1, keys=range(len(seen)))
        return both

    shared = alpha_by_count(norm)
    mins = shared.xs("min", axis=1, level=1)
    maxs = shared.xs("max", axis=1, level=1)
    # Every count gets one alpha in all four tiles.
    assert (mins.min(axis=1) == maxs.max(axis=1)).all()

    # Equalising each tile on its own does not (this is the seam).
    own = alpha_by_count(None)
    mins = own.xs("min", axis=1, level=1)
    maxs = own.xs("max", axis=1, level=1)
    assert (mins.min(axis=1) != maxs.max(axis=1)).any()


def test_value_normalizer_close_to_eq_hist(lopsided_points):
    coords, _ = lopsided_points
    values = coords[:, 0] * 0.5 + coords[:, 1] * 0.5
    value_range = _density_value_range(values)
    hist = _density_tile_statistics(
        coords, BOUNDS, 128, values=values, value_range=value_range
    )
    norm = _DensityValueNormalizer(hist, value_range)
    kwargs = dict(cmap_name="viridis", values=values)
    shared = np.asarray(
        render_density_overview_image(
            coords, None, BOUNDS, 128, value_normalizer=norm, **kwargs
        )
    ).astype(int)
    own = np.asarray(
        render_density_overview_image(coords, None, BOUNDS, 128, **kwargs)
    ).astype(int)
    np.testing.assert_array_equal(shared[..., 3], own[..., 3])
    assert np.abs(shared - own).max() <= 3


def _decode(uri):
    return Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))


def test_render_all_tiles_seamless_and_thread_independent(lopsided_points):
    coords, colors = lopsided_points
    df = pd.DataFrame(
        {
            "x": coords[:, 0],
            "y": coords[:, 1],
            "r": colors[:, 0],
            "g": colors[:, 1],
            "b": colors[:, 2],
            "a": colors[:, 3],
        }
    )
    values = coords[:, 0]
    color_data = pd.DataFrame(
        {"v_r": colors[:, 0], "v_g": colors[:, 1], "v_b": colors[:, 2], "v_a": 255}
    )
    meta = [{"field": "v", "kind": "continuous", "cmapName": "viridis"}]
    kwargs = dict(
        n_levels=2,
        tile_resolution=64,
        inline_data=True,
        colormap_rawdata=[values],
    )
    serial = render_and_encode_all_density_tiles(
        df, color_data, meta, BOUNDS, n_jobs=1, **kwargs
    )
    threaded = render_and_encode_all_density_tiles(
        df, color_data, meta, BOUNDS, n_jobs=4, **kwargs
    )
    assert set(serial) == {"none", "v"}
    for field in serial:
        assert [len(level) for level in serial[field]] == [1, 4]
        for a, b in zip(serial[field][1], threaded[field][1]):
            assert a["image"] == b["image"]

    # Left and right tiles of level 1 share an edge: the alpha either side
    # of it should be about as similar as two neighbouring columns inside a
    # tile, not offset by a per-tile normalisation.
    tiles = {
        (t["row"], t["col"]): _alpha(_decode(t["image"])).astype(int)
        for t in serial["none"][1]
    }
    left, right = tiles[(0, 0)], tiles[(0, 1)]
    both = (left[:, -1] > 0) & (right[:, 0] > 0)
    across = np.abs(left[both, -1] - right[both, 0]).mean()
    inside = (left[:, -2] > 0) & (left[:, -1] > 0)
    within = np.abs(left[inside, -2] - left[inside, -1]).mean()
    assert across <= within * 2 + 5


def test_transparent_pixels_take_local_colour():
    from datamapplot.interactive_helpers import _fill_transparent_rgb

    rgba = np.zeros((64, 64, 4), dtype=np.uint8)
    rgba[10, 5] = [200, 0, 0, 255]  # a red point on the left
    rgba[50, 60] = [0, 0, 200, 255]  # a blue point on the right
    _fill_transparent_rgb(rgba)
    # Alpha is untouched; drawn pixels keep their colour.
    assert (rgba[..., 3] > 0).sum() == 2
    assert rgba[10, 5].tolist() == [200, 0, 0, 255]
    # Transparent pixels take the nearby colour, not a tile-wide average.
    assert rgba[11, 4, :3].tolist() == [200, 0, 0]
    assert rgba[49, 61, :3].tolist() == [0, 0, 200]
    assert rgba[0, 0, 0] > rgba[0, 0, 2]
    assert rgba[63, 63, 2] > rgba[63, 63, 0]


def test_tile_edges_survive_texture_minification():
    """Browsers average RGB and alpha separately when they shrink a texture,
    so the RGB hidden in transparent pixels leaks into the result.  Shrunk
    tiles must still meet without a colour step at their shared edge."""
    rng = np.random.default_rng(2)
    coords = rng.uniform(0.001, 0.999, size=(40_000, 2))
    left = coords[:, 0] < 0.5
    colors = np.where(
        left[:, None], [[220, 60, 160, 255]], [[90, 90, 230, 255]]
    ).astype(np.uint8)
    # Points near the shared edge have one colour on both sides of it.
    colors[np.abs(coords[:, 0] - 0.5) < 0.1] = [150, 150, 150, 255]

    def shrunk_rgb(tile, f=8):
        a = np.asarray(tile).astype(float)
        h, w = a.shape[0] // f * f, a.shape[1] // f * f
        return a[:h, :w, :3].reshape(h // f, f, w // f, f, 3).mean(axis=(1, 3))

    tiles = []
    for col in range(2):
        tb = _density_tile_bounds(BOUNDS, 1, 0, col)
        m = _points_in_bounds(coords, tb)
        tiles.append(
            shrunk_rgb(render_density_overview_image(coords[m], colors[m], tb, 256))
        )
    step = np.abs(tiles[0][:, -1].mean(0) - tiles[1][:, 0].mean(0)).sum()
    inside = np.abs(tiles[0][:, -1].mean(0) - tiles[0][:, -2].mean(0)).sum()
    assert step <= inside + 3


def test_fade_levels_follow_crowding():
    from datamapplot.interactive_helpers import density_overview_fade_levels

    rng = np.random.default_rng(3)
    bounds = [0.0, 1.0, 0.0, 1.0]
    dense = rng.uniform(0, 1, size=(200_000, 2))
    sparse = rng.uniform(0, 1, size=(2_000, 2))
    d_start, d_end, d_shares = density_overview_fade_levels(dense, bounds, 64)
    s_start, s_end, _ = density_overview_fade_levels(sparse, bounds, 64)
    # Shares fall level by level, and the fade spans the 90% -> 25% crossing.
    assert all(a >= b for a, b in zip(d_shares, d_shares[1:]))
    assert 0 <= d_start < d_end
    # More points stay crowded to finer levels, so they fade later.
    assert d_end > s_end and d_start > s_start
    # At the end level about a quarter of points share their pixel.
    level = int(np.ceil(d_end))
    pixel = 1.0 / (64 * 2**level)
    _, counts = np.unique(
        (dense // pixel).astype(np.int64) @ np.array([1 << 32, 1]),
        return_counts=True,
    )
    assert 1 - np.count_nonzero(counts == 1) / len(dense) <= 0.25
    # Points outside the bounds are ignored; no points at all is harmless.
    assert density_overview_fade_levels(dense + 5, bounds, 64)[:2] == (0.0, 1.0)
