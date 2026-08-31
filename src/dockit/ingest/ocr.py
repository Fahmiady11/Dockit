"""tesseract invocation. Produces the same block shape as the text layer,
so every downstream stage is indifferent to how a page was read."""

import subprocess

from .. import backends
from ..errors import DockitError

LOW_CONFIDENCE = 0.80


def available_languages() -> list[str]:
    backends.require("tesseract")
    done = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                          text=True)
    return [line.strip() for line in done.stdout.splitlines()[1:] if line.strip()]


def check_language(lang: str) -> None:
    have = available_languages()
    missing = [part for part in lang.split("+") if part not in have]
    if missing:
        raise DockitError(
            "BAD_INPUT", f"tesseract has no data for: {', '.join(missing)}",
            hint=f"installed languages are {', '.join(have)}; "
                 f"add more with `sudo apt install tesseract-ocr-<lang>`")


def ocr_page(image, page_no: int, lang: str = "eng", psm: int = 3):
    """Return (blocks, mean_confidence). Confidence is 0.0-1.0."""
    backends.require("pytesseract", "tesseract")
    import pytesseract

    data = pytesseract.image_to_data(
        image, lang=lang, config=f"--psm {psm}",
        output_type=pytesseract.Output.DICT)

    scale = 72.0 / (image.info.get("dpi", (200, 200))[0] or 200)
    grouped: dict[tuple, list[dict]] = {}
    confidences: list[float] = []

    for index, text in enumerate(data["text"]):
        text = (text or "").strip()
        conf = float(data["conf"][index])
        if not text or conf < 0:
            continue
        confidences.append(conf / 100.0)
        key = (data["block_num"][index], data["par_num"][index])
        grouped.setdefault(key, []).append({
            "text": text,
            "line": data["line_num"][index],
            "x0": data["left"][index] * scale,
            "top": data["top"][index] * scale,
            "x1": (data["left"][index] + data["width"][index]) * scale,
            "bottom": (data["top"][index] + data["height"][index]) * scale,
            "h": data["height"][index] * scale,
        })

    sizes = [w["h"] for words in grouped.values() for w in words]
    body = sorted(sizes)[len(sizes) // 2] if sizes else 1.0

    blocks = []
    for order, (_, words) in enumerate(sorted(grouped.items())):
        lines: dict[int, list[dict]] = {}
        for word in words:
            lines.setdefault(word["line"], []).append(word)
        text = "\n".join(
            " ".join(w["text"] for w in sorted(group, key=lambda w: w["x0"]))
            for _, group in sorted(lines.items()))
        height = max(w["h"] for w in words)
        blocks.append({
            "id": f"p{page_no:04d}_b{order + 1:02d}",
            "page": page_no,
            "bbox": [round(min(w["x0"] for w in words), 2),
                     round(min(w["top"] for w in words), 2),
                     round(max(w["x1"] for w in words), 2),
                     round(max(w["bottom"] for w in words), 2)],
            "role": "heading" if height >= body * 1.15 else "body",
            "text": text,
            "font": {"name": "ocr", "size": round(height, 2)},
            "order": order,
        })

    mean = sum(confidences) / len(confidences) if confidences else 0.0
    return blocks, mean
