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
