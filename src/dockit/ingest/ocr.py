"""tesseract invocation. Produces the same block shape as the text layer,
so every downstream stage is indifferent to how a page was read."""

import statistics
import subprocess

from .. import backends
from ..errors import DockitError

LOW_CONFIDENCE = 0.80
HEADING_SIZE_RATIO = 1.15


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


def ocr_page(image, page_no: int, dpi: int, lang: str = "eng", psm: int = 3):
    """Return (blocks, mean_confidence). Confidence is 0.0-1.0.

    `dpi` must be the resolution `image` was rendered at -- the caller
    (ingest/__init__.py) passes the exact value it used to rasterize the
    page, so the render and the OCR pass can never drift apart. image.info's
    "dpi" metadata is deliberately not consulted as a source of scale:
    pdftoppm's PNGs happen to carry it today and PIL preserves it through
    preprocessing, but nothing enforces that for a hypothetical future
    caller, and a wrong scale here would silently corrupt every block's
    bbox -- coordinates that Task 14's PHP codegen consumes directly.

    Role heuristic
    --------------
    Mirrors textlayer._make_block/_line_size rather than comparing a
    block-wide max() word height to a page-wide median of individual word
    heights. That combination is biased in the wrong direction: a short
    word with no ascender/descender ("the", "and") drags the page median
    down, while a long multi-line body block is very likely to contain at
    least one word combining an ascender and a descender (e.g.
    "throughput,") that pushes the block's max height up -- so long body
    paragraphs read as headings, and the effect gets worse the longer the
    paragraph. Instead:
      - a LINE's height is the median of its words' heights (cancels
        per-word ascender/descender noise, same idea as textlayer._line_size)
      - a BLOCK is represented by its FIRST line's median height, never a
        block-wide max (mirrors textlayer._make_block's
        `_line_size(group[0])`)
      - the PAGE baseline is the median of the per-line medians, not of
        individual word heights
    """
    backends.require("pytesseract", "tesseract")
    import pytesseract

    data = pytesseract.image_to_data(
        image, lang=lang, config=f"--psm {psm}",
        output_type=pytesseract.Output.DICT)

    scale = 72.0 / dpi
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

    # Split every block into its lines (same line_num key the text join
    # below uses) up front, so we can take each line's median height. The
    # page baseline is the median of ALL lines' medians on the page; a
    # block's own size is its FIRST line's median -- never a block-wide
    # max, which is exactly what let a long body block outgrow a heading.
    block_lines: dict[tuple, list[list[dict]]] = {}
    all_line_medians: list[float] = []
    for key, words in grouped.items():
        lines: dict[int, list[dict]] = {}
        for word in words:
            lines.setdefault(word["line"], []).append(word)
        ordered = [group for _, group in sorted(lines.items())]
        block_lines[key] = ordered
        for group in ordered:
            all_line_medians.append(statistics.median([w["h"] for w in group]))

    body = statistics.median(all_line_medians) if all_line_medians else 1.0

    blocks = []
    for order, (key, words) in enumerate(sorted(grouped.items())):
        ordered_lines = block_lines[key]
        text = "\n".join(
            " ".join(w["text"] for w in sorted(group, key=lambda w: w["x0"]))
            for group in ordered_lines)
        size = statistics.median([w["h"] for w in ordered_lines[0]])
        blocks.append({
            "id": f"p{page_no:04d}_b{order + 1:02d}",
            "page": page_no,
            "bbox": [round(min(w["x0"] for w in words), 2),
                     round(min(w["top"] for w in words), 2),
                     round(max(w["x1"] for w in words), 2),
                     round(max(w["bottom"] for w in words), 2)],
            "role": "heading" if size >= body * HEADING_SIZE_RATIO else "body",
            "text": text,
            "font": {"name": "ocr", "size": round(size, 2)},
            "order": order,
        })

    mean = sum(confidences) / len(confidences) if confidences else 0.0
    return blocks, mean
