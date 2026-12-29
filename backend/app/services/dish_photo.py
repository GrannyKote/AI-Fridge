"""Единое ограничение миниатюр общего каталога и семейных рецептов."""
import base64
from io import BytesIO

from PIL import Image


def clean_photo(photo: str) -> str:
    prefix = "data:image/jpeg;base64,"
    try:
        if not photo.startswith(prefix):
            raise ValueError
        raw = base64.b64decode(photo[len(prefix):], validate=True)
        with Image.open(BytesIO(raw), formats=["JPEG"]) as img:
            if max(img.size) > 480:
                raise ValueError
            # Не сохранять метаданные и дополнительные байты загруженного файла.
            clean = BytesIO()
            img.convert("RGB").save(clean, format="JPEG", quality=74)
            photo = prefix + base64.b64encode(clean.getvalue()).decode("ascii")
            if len(photo) > 200000:
                raise ValueError
    except (ValueError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Нужна миниатюра JPEG до 480 пикселей") from exc
    return photo
