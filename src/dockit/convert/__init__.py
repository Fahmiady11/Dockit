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
    if target == "json":
        from .json import to_json

        return to_json(pack, out, schema=options.get("schema"))
    if target == "pdf-searchable":
        from .searchable import to_searchable_pdf

        return to_searchable_pdf(pack, out, source=options.get("source"),
                                 lang=options.get("lang", "eng"))
    raise DockitError("BAD_INPUT", f"unknown conversion target: {target}",
                      hint=f"use one of {', '.join(TARGETS)}")
