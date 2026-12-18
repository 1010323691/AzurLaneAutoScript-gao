"""Match 1280x720 JP fleet thumbnails against dorm and ship-selection cards."""
from typing import NamedTuple

import cv2


class PortraitMatch(NamedTuple):
    score: float
    x: int
    y: int


def sortie_portraits(image, fleet):
    """Rows in the event/hard-mode fleet dialog, not permanent formation IDs."""
    if image.shape[:2] != (720, 1280) or fleet not in (1, 2):
        raise ValueError('Unexpected fleet selection layout')
    y = 179 if fleet == 1 else 293
    return [image[y:y + 80, x - 40:x + 40] for x in (432, 535, 637, 748, 851, 953)]


def portrait_match(region, portrait, angles=(0,), sizes=range(76, 107, 2)):
    """Avoid level, rarity and ship-type overlays in the thumbnail."""
    best = PortraitMatch(0., 0, 0)
    h, w = region.shape[:2]
    for angle in angles:
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
        rotated = cv2.warpAffine(region, matrix, (w, h)) if angle else region
        for size in sizes:
            tile = cv2.resize(portrait, (size, size))
            x, y = int(size * .16), int(size * .29)
            face = tile[y:int(size * .77), x:-x]
            if face.std() < 5 or face.shape[0] > h or face.shape[1] > w:
                continue
            scores = cv2.matchTemplate(rotated, face, cv2.TM_CCOEFF_NORMED)
            _, score, _, (a, b) = cv2.minMaxLoc(scores)
            if score > best.score:
                center = (a + face.shape[1] / 2, b + face.shape[0] / 2, 1)
                cx, cy = cv2.invertAffineTransform(matrix).dot(center)
                best = PortraitMatch(score, round(cx), round(cy))
    return best


def unique_match(matches, threshold=.80, margin=.10):
    """Return a card index only when the best candidate is unambiguous."""
    ordered = sorted(range(len(matches)), key=lambda i: matches[i].score, reverse=True)
    if not ordered or matches[ordered[0]].score < threshold:
        return None
    if len(ordered) > 1 and matches[ordered[0]].score - matches[ordered[1]].score < margin:
        return None
    return ordered[0]


def match_floor(image, portraits, strict=False):
    if image.shape[:2] != (720, 1280):
        raise ValueError('Unexpected dorm layout')
    cards = [image[218:475, 141 + i * 170:299 + i * 170] for i in range(6)]
    found = {}
    for index, portrait in enumerate(portraits):
        matches = [portrait_match(card, portrait, angles=(0, 6, -6, 10, -10), sizes=range(76, 105, 4))
                   for card in cards]
        slot = unique_match(matches)
        if strict and slot is None and any(hit.score >= .80 for hit in matches):
            raise ValueError('Ambiguous dorm residents')
        if slot is not None:
            if slot in found:
                raise ValueError('Multiple ships matched a single dorm slot')
            found[slot] = (index, matches[slot].score)
    return found


def match_picker(image, portrait, strict=False):
    """Locate an unobscured face in a picker column. Never use the bottom action bar."""
    if image.shape[:2] != (720, 1280):
        raise ValueError('Unexpected picker layout')
    columns = [round(93 + i * 164 + i * 2 / 3) for i in range(7)]
    matches = []
    for x in columns:
        region = image[60:618, x:x + 138].copy()
        for _ in range(3):
            hit = portrait_match(region, portrait, sizes=range(78, 109, 2))
            if hit.score < .70:
                break
            matches.append(PortraitMatch(hit.score, x + hit.x, 60 + hit.y))
            region[max(0, hit.y - 78):hit.y + 78] = 0
    index = unique_match(matches)
    if strict and index is None and any(hit.score >= .80 for hit in matches):
        raise ValueError("Ambiguous picker candidates")
    return matches[index] if index is not None else None
