"""The closed set of error codes every command may raise."""

CODES = frozenset({
    "BAD_INPUT",       # caller passed something malformed
    "NOT_FOUND",       # a path does not exist
    "ENCRYPTED",       # PDF needs a password
    "DAMAGED",         # PDF structure is unrecoverable
    "NO_TEXT_LAYER",   # asked for text-layer work on an image-only page
    "MISSING_BACKEND", # a required library or binary is absent
    "UNSUPPORTED",     # a valid request this build cannot serve
    "VERIFY_FAILED",   # generated output did not match the source
    "TOO_MANY_ELEMENTS",  # a recipe list over the SIAKAD validator's 200 (codegen --target spec)
    "PENUTUP_TIDAK_LENGKAP",  # a penutup part the recipe cannot place (codegen --target spec, F4b B4)
    "TABEL_MK_GANDA",  # a second course table on a page the recipe draws (codegen --target spec, FW-D)
    "DOKUMEN_GANDA",   # the PDF holds more than one document, e.g. two students' transcripts (codegen --target spec, F5e)
})


class DockitError(Exception):
    """An error with a stable machine-readable code and a repair hint."""

    def __init__(self, code: str, message: str, hint: str | None = None):
        if code not in CODES:
            raise ValueError(f"unknown error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
