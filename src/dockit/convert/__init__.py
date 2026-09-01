"""Dispatch to a conversion target. Each target is one module."""

from ..errors import DockitError
from .docx import to_docx
from .html import to_html

TARGETS = ("docx", "html", "json", "pdf-searchable")


def run(pack, target: str, out, **options):
    if target == "docx":
        return to_docx(pack, out)
    if target == "html":
        return to_html(pack, out, embed_images=options.get("embed_images", False))
    if target in ("json", "pdf-searchable"):
        raise DockitError(
            "UNSUPPORTED", f"{target} conversion is not implemented yet",
            hint="use --to docx or --to html")
    raise DockitError("BAD_INPUT", f"unknown conversion target: {target}",
                      hint=f"use one of {', '.join(TARGETS)}")
