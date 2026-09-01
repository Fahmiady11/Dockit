"""PDF-level operations: split, insert, merge, rasterize, compress, compare."""

from pathlib import Path

from ..errors import DockitError


def open_reader(path):
    """A pypdf reader for `path`, with anticipated failures named honestly.

    A file that exists but is not a readable PDF is a normal thing for a
    caller to hand a PDF command; it must produce a `DAMAGED` receipt, not
    a bare pypdf traceback. Page access is forced here so a lazily-parsed
    structure (or a missing decryption key) fails at open time, next to the
    error message that explains it.
    """
    from pypdf import PdfReader
    from pypdf.errors import FileNotDecryptedError

    path = Path(path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {path}")
    try:
        reader = PdfReader(str(path))
        len(reader.pages)
    except FileNotDecryptedError as exc:
        raise DockitError("ENCRYPTED", f"{path.name} is password protected",
                          hint="decrypt the file before operating on it") from exc
    except DockitError:
        raise
    except Exception as exc:
        raise DockitError("DAMAGED", f"{path.name} could not be opened: {exc}",
                          hint="check the file opens in a PDF reader") from exc
    return reader
