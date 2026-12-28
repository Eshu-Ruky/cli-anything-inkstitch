"""Open the picture a command was given."""

from __future__ import annotations

from cli_anything_inkstitch.errors import UserError


def open_image(image_path):
    """The picture, loaded and the way up its viewer shows it.

    A camera saves a photo as the sensor saw it and notes the turn in an EXIF
    tag; without exif_transpose an upright phone photo is traced lying down,
    with width and height swapped (AU-4).
    """
    from PIL import Image, ImageOps
    try:
        with Image.open(str(image_path)) as img:
            img.load()
            return ImageOps.exif_transpose(img)
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        # UnidentifiedImageError is an OSError; PIL's PNG reader raises SyntaxError
        raise UserError(f"cannot read {image_path} as an image: {e}") from e


def grow(mask, size: int):
    """The mask (h, w) with a size x size max filter run over it, edges repeated.

    The same pixels as PIL's MaxFilter, whose cost rises with size^2: on a
    3000 px picture the filters were 80 % of a 90 s import (AU-4a).  scipy
    runs rows, then columns, and takes the same time at any size.
    """
    from scipy import ndimage
    return ndimage.maximum_filter(mask, size=size, mode="nearest")


def shrink(mask, size: int):
    """As grow, with the min filter (PIL's MinFilter)."""
    from scipy import ndimage
    return ndimage.minimum_filter(mask, size=size, mode="nearest")


def unique_rgb(px):
    """np.unique(px, axis=0, return_inverse, return_counts) for (n, 3) uint8,
    several times faster: one number per colour sorts in the same order."""
    import numpy as np
    key = px[:, 0].astype(np.uint32) << 16 | px[:, 1].astype(np.uint32) << 8 | px[:, 2]
    found, where, counts = np.unique(key, return_inverse=True, return_counts=True)
    rgb = np.stack([found >> 16, found >> 8 & 255, found & 255], axis=-1).astype(np.uint8)
    return rgb, where.reshape(-1), counts


CLEAR_EDGE_FRAC = 0.01      # of the short side: how deep a clear edge can be and...
CLEAR_EDGE_MIN_PX = 3       # ...still be left over from cropping, not the background
PAPER_DELTA_E = 12.0        # CIE76 from white: JPG whites and scanned paper sit under it
PAPER_BORDER_SHARE = 0.5    # of the page's edge that must be paper


def paper_with_clear_edge(rgb, clear) -> bool:
    """True when the see-through pixels are only the trimmed edge of a white page.

    Transparency is the clearest sign of a background, except when it is a
    sliver round the outside: a logo on a white page, cropped a pixel or two
    past the paper, had the page itself sewn white.  Only white counts, and
    only a sliver, so a dark patch cut out on purpose keeps its own fill.

    rgb: (h, w, 3) uint8, flattened onto white.  clear: (h, w) bool.
    """
    import numpy as np

    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    h, w = clear.shape
    edge = max(CLEAR_EDGE_MIN_PX, round(CLEAR_EDGE_FRAC * min(h, w)))
    if not clear.any() or min(h, w) <= 2 * edge + 2 or clear[edge:-edge, edge:-edge].any():
        return False
    page = rgb[edge:-edge, edge:-edge]
    ring = np.concatenate([page[0], page[-1], page[:, 0], page[:, -1]])
    away = np.linalg.norm(srgb_to_lab(ring) - np.array([100.0, 0.0, 0.0]), axis=-1)
    return bool((away < PAPER_DELTA_E).mean() >= PAPER_BORDER_SHARE)
