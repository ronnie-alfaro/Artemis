"""Validate and normalize an uploaded character portrait before storing it."""

from io import BytesIO

from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
PORTRAIT_FORMATS = ("PNG", "JPEG", "WEBP")


def normalize_portrait(data: bytes) -> bytes:
    try:
        with Image.open(BytesIO(data), formats=PORTRAIT_FORMATS) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError("La imagen supera los 16 megapíxeles.")
            if getattr(image, "is_animated", False):
                raise ValueError("El retrato debe ser una imagen estática.")
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((768, 768))
            # Re-encoding through a fresh bitmap strips the original file metadata.
            pixels = Image.new("RGBA", oriented.size)
            pixels.paste(oriented.convert("RGBA"))
            output = BytesIO()
            pixels.save(output, format="WEBP", quality=88)
            return output.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Elige una imagen PNG, JPG o WebP válida.") from None
