from __future__ import annotations

import cv2
import numpy as np


SEGMENTS = {
    "1110111": "0", "0010010": "1", "1011101": "2", "1011011": "3", "0111010": "4",
    "1101011": "5", "1101111": "6", "1010010": "7", "1111111": "8", "1111011": "9",
}


def find_lcd(image: np.ndarray) -> np.ndarray | None:
    """Find a colored LCD and straighten its outline before reading the digits."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (25, 30, 48), (105, 255, 255))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(contour)
        if area < mask.size * 0.02:
            break
        outline = cv2.approxPolyDP(contour, cv2.arcLength(contour, True) * 0.02, True)
        if len(outline) == 4 and cv2.isContourConvex(outline):
            corners = outline.reshape(4, 2)
        else:
            corners = cv2.boxPoints(cv2.minAreaRect(contour))
        order = np.argsort(corners[:, 1])
        top, bottom = corners[order[:2]], corners[order[2:]]
        top = top[np.argsort(top[:, 0])]
        bottom = bottom[np.argsort(bottom[:, 0])]
        width = round(max(np.linalg.norm(top[1] - top[0]), np.linalg.norm(bottom[1] - bottom[0])))
        height = round(max(np.linalg.norm(bottom[0] - top[0]), np.linalg.norm(bottom[1] - top[1])))
        if width < 100 or height < 30 or not 1.8 <= width / height <= 8:
            continue
        if area / (width * height) < 0.68:
            continue
        source = np.float32([top[0], top[1], bottom[0], bottom[1]])
        target = np.float32([[0, 0], [width - 1, 0], [0, height - 1], [width - 1, height - 1]])
        matrix = cv2.getPerspectiveTransform(source, target)
        return cv2.warpPerspective(image, matrix, (width, height))
    return None


def read_segments(display: np.ndarray) -> str | None:
    result = read_segments_scored(display)
    return result[0] if result is not None else None


def read_segments_scored(display: np.ndarray) -> tuple[str, float] | None:
    """Return digits and the weakest digit's match to its segment pattern."""
    h, w = display.shape[:2]
    margin_y, margin_x = max(1, h // 35), max(1, w // 80)
    gray = cv2.cvtColor(display[margin_y:-margin_y, margin_x:-margin_x], cv2.COLOR_BGR2GRAY)
    if not gray.size:
        return None
    _, dark = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(dark)
    height, width = dark.shape
    digits_mask = np.zeros_like(dark)
    for index in range(1, count):
        x, y, cw, ch, area = stats[index]
        if x == 0 or y == 0 or x + cw >= width or y + ch >= height:
            continue
        if area >= 12 and ch >= height * 0.035:
            digits_mask[labels == index] = 255

    occupied = np.count_nonzero(digits_mask, axis=0) >= max(2, height // 38)
    columns = np.flatnonzero(occupied)
    if not columns.size:
        return None
    breaks = np.flatnonzero(np.diff(columns) > max(3, height // 30)) + 1
    runs = np.split(columns, breaks)
    if not 3 <= len(runs) <= 8:
        return None

    digits = []
    digit_scores = []
    for run in runs:
        start, stop = int(run[0]), int(run[-1]) + 1
        rows = np.flatnonzero(np.any(digits_mask[:, start:stop], axis=1))
        digit_height = int(rows[-1] - rows[0] + 1)
        if digit_height < height * 0.40:
            return None
        digit = digits_mask[rows[0]:rows[-1] + 1, start:stop]
        if (stop - start) / digit_height <= 0.28:
            digits.append("1")
            # A narrow one should have visible ink in both halves of its stroke.
            halves = np.array_split(digit, 2)
            digit_scores.append(min(np.count_nonzero(half) / half.size for half in halves))
            continue
        normalized = cv2.resize(digit, (40, 70), interpolation=cv2.INTER_AREA)
        regions = (
            normalized[0:13, 13:27], normalized[12:29, :13], normalized[12:29, 27:],
            normalized[28:42, 13:27], normalized[41:58, :13], normalized[41:58, 27:],
            normalized[57:, 13:27],
        )
        coverage = [np.count_nonzero(region > 127) / region.size for region in regions]
        if any(0.20 < fill < 0.33 for fill in coverage):
            return None
        value = SEGMENTS.get("".join("1" if fill >= 0.33 else "0" for fill in coverage))
        if value is None:
            return None
        digits.append(value)
        # Score visible strokes by filled area and blank positions by clear area.
        # A weak stroke can be hidden by stronger ones if scores are averaged.
        digit_scores.append(min(min(fill / 0.70, 1.0) if fill >= 0.33 else 1 - fill for fill in coverage))
    return "".join(digits), min(digit_scores)
