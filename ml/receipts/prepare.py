"""Серый кадр, выравнивание листа и одна ширина перед OCR.

Четырёхугольник бумаги ищется контурами, не нейросетью. Если лист не найден,
остаётся поворот текста и сжатие. Вырез списка покупок сюда не входит.
"""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

WIDTH = 1000


def frame(source) -> np.ndarray:
    """Вернуть серый кадр шириной 1000 px: лист в прямоугольник, текст горизонтально.

    Args:
        source: Путь к снимку или уже серый массив страницы PDF.

    Returns:
        Массив ``uint8`` формы ``(высота, 1000)``.
    """
    image = _gray(source)
    quad = _receipt_quad(image)
    if quad is not None:
        image = _warp(image, quad)
    image = _level_text(image)
    return _fit_width(image, WIDTH)


def _gray(source) -> np.ndarray:
    if isinstance(source, np.ndarray):
        if source.ndim == 3:
            return cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
        return np.ascontiguousarray(source)
    with Image.open(source) as image:
        return np.array(ImageOps.exif_transpose(image).convert("L"))


def _fit_width(image: np.ndarray, width: int) -> np.ndarray:
    height = max(1, round(image.shape[0] * width / image.shape[1]))
    interpolation = cv2.INTER_AREA if width < image.shape[1] else cv2.INTER_CUBIC
    return cv2.resize(image, (width, height), interpolation=interpolation)


def _receipt_quad(image: np.ndarray) -> np.ndarray | None:
    height, width = image.shape[:2]
    best: tuple[float, np.ndarray] | None = None
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    for level in range(150, 221, 10):
        mask = ((image >= level).astype(np.uint8)) * 255
        closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        closed = cv2.morphologyEx(closed, cv2.MORPH_OPEN, kernel)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(contour) / (height * width)
        if not 0.12 <= area <= 0.8:
            continue
        peri = cv2.arcLength(contour, True)
        for epsilon in (0.02, 0.03, 0.04, 0.05, 0.06):
            approx = cv2.approxPolyDP(contour, epsilon * peri, True)
            if len(approx) != 4 or not cv2.isContourConvex(approx):
                continue
            points = _order(approx.reshape(4, 2).astype(np.float32))
            if _hugs_border(points, width, height) or not _edges_parallel(points):
                continue
            if best is None or area > best[0]:
                best = (area, points)
            break
    return None if best is None else best[1]


def _edges_parallel(points: np.ndarray) -> bool:
    top_left, top_right, bottom_right, bottom_left = points
    top = _edge_angle(top_left, top_right)
    bottom = _edge_angle(bottom_left, bottom_right)
    left = _edge_angle(top_left, bottom_left)
    right = _edge_angle(top_right, bottom_right)
    return abs(top - bottom) <= 25 and abs(left - right) <= 25


def _edge_angle(start: np.ndarray, end: np.ndarray) -> float:
    angle = float(np.degrees(np.arctan2(end[1] - start[1], end[0] - start[0])))
    return angle + 180 if angle < 0 else angle


def _hugs_border(points: np.ndarray, width: int, height: int) -> bool:
    xs, ys = points[:, 0], points[:, 1]
    touches = (
        int(xs.min() < 8)
        + int(xs.max() > width - 8)
        + int(ys.min() < 8)
        + int(ys.max() > height - 8)
    )
    return touches >= 3


def _order(points: np.ndarray) -> np.ndarray:
    total = points.sum(axis=1)
    diff = np.diff(points, axis=1).reshape(-1)
    ordered = np.zeros((4, 2), dtype=np.float32)
    ordered[0] = points[np.argmin(total)]
    ordered[2] = points[np.argmax(total)]
    ordered[1] = points[np.argmin(diff)]
    ordered[3] = points[np.argmax(diff)]
    return ordered


def _warp(image: np.ndarray, quad: np.ndarray) -> np.ndarray:
    top_left, top_right, bottom_right, bottom_left = quad
    width = int(max(np.linalg.norm(bottom_right - bottom_left),
                    np.linalg.norm(top_right - top_left)))
    height = int(max(np.linalg.norm(top_right - bottom_right),
                     np.linalg.norm(top_left - bottom_left)))
    width, height = max(width, 1), max(height, 1)
    target = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
                      dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(quad, target)
    return cv2.warpPerspective(image, matrix, (width, height), borderValue=255)


def _level_text(image: np.ndarray) -> np.ndarray:
    image = _upright(image)
    angle = _text_angle(image)
    if abs(angle) < 0.5:
        return image
    return _rotate(image, angle)


def _upright(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    if height >= width:
        return image  # Уже вертикальный кадр: не класть высокий чек набок.
    angles = _hough_angles(image)
    horizontal = sum(1 for angle in angles if abs(angle) <= 35)
    vertical = sum(1 for angle in angles if abs(abs(angle) - 90) <= 35)
    if vertical >= 8 and vertical > horizontal * 1.5:
        return np.ascontiguousarray(np.rot90(image, 1))
    return image


def _hough_angles(image: np.ndarray) -> list[float]:
    small = image
    scale = 800 / max(image.shape[:2])
    if scale < 1:
        small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    edges = cv2.Canny(small, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=60, minLineLength=40, maxLineGap=8)
    if lines is None:
        return []
    angles = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        angle = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if angle > 90:
            angle -= 180
        if angle < -90:
            angle += 180
        angles.append(angle)
    return angles


def _text_angle(image: np.ndarray) -> float:
    angles = [angle for angle in _hough_angles(image) if abs(angle) <= 35]
    if len(angles) < 8:
        return 0.0
    return float(np.median(angles))


def _rotate(image: np.ndarray, angle: float) -> np.ndarray:
    height, width = image.shape[:2]
    center = (width / 2, height / 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    cosine, sine = abs(matrix[0, 0]), abs(matrix[0, 1])
    new_width = int(height * sine + width * cosine)
    new_height = int(height * cosine + width * sine)
    matrix[0, 2] += new_width / 2 - center[0]
    matrix[1, 2] += new_height / 2 - center[1]
    return cv2.warpAffine(image, matrix, (new_width, new_height), borderValue=255)
