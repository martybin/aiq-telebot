from io import BytesIO

from PIL import Image, ImageOps


class InvalidImage(Exception):
    pass


class FileTooLarge(InvalidImage):
    pass


def attachment(message):
    photos = message.get("photo")
    if photos:
        return max(photos, key=lambda p: p["width"] * p["height"])
    return message.get("document")


def check_size(size, limit):
    if size > limit:
        raise FileTooLarge("The image exceeds the configured size limit.")


def prepare(data, mime, limit):
    check_size(len(data), limit)
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 24000000 or getattr(source, "is_animated", False):
                raise InvalidImage("Please send a still image up to 24 megapixels.")
            if mime and source.get_format_mimetype() != mime:
                raise InvalidImage("The file type does not match the image.")
            source.thumbnail((2048, 2048))
            ImageOps.exif_transpose(source, in_place=True)
            rgba = source.convert("RGBA")
            clean = Image.new("RGB", rgba.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            for quality in (92, 80, 65):
                output = BytesIO()
                clean.save(output, "JPEG", quality=quality)
                if output.tell() <= limit:
                    return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise InvalidImage("Cannot read this image. Try JPEG, PNG or WebP.") from error
    raise InvalidImage("Please send a smaller image.")
