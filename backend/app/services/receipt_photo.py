"""Bounded, local preprocessing for grayscale paper receipts only."""
from time import monotonic

from PIL import Image, ImageChops, ImageFilter


_THUMB = 640
_BUDGET = 0.45  # cooperative deadline between Pillow operations


def _percentile(image, fraction):
    remaining = image.width * image.height * fraction
    for value, count in enumerate(image.histogram()):
        remaining -= count
        if remaining <= 0:
            return value
    return 255


def _angle(sample, deadline):
    # Local dark strokes, rather than the border of a tilted sheet on a desk.
    edges = ImageChops.subtract(sample.filter(ImageFilter.GaussianBlur(3)), sample)
    threshold = max(5, _percentile(edges, .98) // 2)
    ink = edges.point([255 if i >= threshold else 0 for i in range(256)])
    density = ink.histogram()[255] / (ink.width * ink.height)
    if not .006 <= density <= .22:
        return 0

    def score(degrees):
        if monotonic() >= deadline:
            raise TimeoutError
        rotated = ink.rotate(degrees, expand=True) if degrees else ink
        projection = rotated.resize((1, rotated.height), Image.Resampling.BOX)
        # Undo the horizontal averaging for the different expanded widths.
        return sum(n * n for n in projection.tobytes()) * rotated.width ** 2

    baseline = score(0)
    coarse = [(score(a), a) for a in range(-7, 8) if a]
    best, angle = max(coarse)
    if abs(angle) == 7 or best < baseline * 1.06:
        return 0
    fine = [(score(angle + step / 4), angle + step / 4) for step in (-3, -2, -1, 1, 2, 3)]
    best, angle = max((best, angle), *fine)
    return angle if abs(angle) <= 6 and best >= baseline * 1.10 else 0


def _paper_box(sample):
    # Require a bright, almost rectangular page bounded on all four sides.
    dark, light = _percentile(sample, .10), _percentile(sample, .90)
    if light - dark < 45:
        return None
    level = (dark + light) // 2
    mask = sample.point([255 if i >= level else 0 for i in range(256)])
    box = mask.getbbox()
    if not box:
        return None
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    if (min(left, top, sample.width - right, sample.height - bottom) < 3
            or width < sample.width * .45 or height < sample.height * .45
            or mask.histogram()[255] < .88 * width * height):
        return None
    return box


def _sample(image):
    ratio = min(1, _THUMB / max(image.size))
    size = tuple(max(1, round(n * ratio)) for n in image.size)
    return image.resize(size, Image.Resampling.BOX)


def prepare_receipt(image):
    """Return the untouched input if analysis is uncertain, slow or unsupported."""
    if image.mode != "L" or min(image.size) < 120 or max(image.size) > 2600:
        return image
    deadline = monotonic() + _BUDGET
    try:
        sample = _sample(image)
        if _percentile(sample, .995) - _percentile(sample, .005) < 12:
            return image
        angle = _angle(sample, deadline)
        if monotonic() >= deadline:
            return image
        result = image
        if angle:
            # Expand, never clip corners. Match the border to the existing background.
            border = _percentile(sample.crop((0, 0, sample.width, 3)), .5)
            result = image.rotate(angle, Image.Resampling.BILINEAR, expand=True, fillcolor=border)
            sample = _sample(result)
        if monotonic() >= deadline:
            return image
        expanded_size = result.size
        offset = (0, 0)
        box = _paper_box(sample)
        if box:
            sx, sy = result.width / sample.width, result.height / sample.height
            left, top, right, bottom = box
            # Exclude the single mixed background/paper pixel at thumbnail scale.
            offset = (round((left + 1) * sx), round((top + 1) * sy))
            result = result.crop((*offset,
                                  round((right - 1) * sx), round((bottom - 1) * sy)))
        # Trim sparse JPEG outliers, not all darker print. Avoid magnifying noise.
        low, high = _percentile(result, .01), _percentile(result, .95)
        if monotonic() >= deadline:
            return image
        if 12 <= high - low < 190 and (box or low > 35):
            result = result.point([max(0, min(255, round((i - low) * 255 / (high - low))))
                                   for i in range(256)])
        if result is not image:
            result.info["pd_geometry"] = (image.size, angle, expanded_size, offset)
        return result if monotonic() < deadline else image
    except (OSError, ValueError, MemoryError):
        return image
