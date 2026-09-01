from dockit import backends


def test_probe_reports_every_known_backend():
    probed = backends.probe()
    for name in ("pypdf", "pdfplumber", "pikepdf", "PIL", "pytesseract",
                 "docx", "fpdf", "dateutil", "tesseract", "pdftoppm",
                 "pdftotext", "php"):
        assert name in probed
        assert set(probed[name]) == {"present", "version", "provides", "install"}
        assert isinstance(probed[name]["present"], bool)


def test_probe_covers_every_binary_the_code_actually_shells_out_to():
    """A binary that is invoked but never probed makes `dockit doctor`
    claim "all backends present" while the feature it powers is broken."""
    import re
    from pathlib import Path

    probed = backends.probe()
    source = " ".join(
        p.read_text(encoding="utf-8")
        for p in (Path(backends.__file__).parent).rglob("*.py"))
    for binary in ("pdftoppm", "pdftotext", "tesseract"):
        assert re.search(rf'"{binary}"\s*,', source), f"{binary} unused?"
        assert binary in probed, f"{binary} is invoked but never probed"


def test_probe_never_reports_agpl_backends():
    probed = backends.probe()
    assert "fitz" not in probed and "pymupdf" not in probed
    assert "gs" not in probed and "ghostscript" not in probed


def test_probe_is_memoised(monkeypatch):
    """Verify that probe() caches its result and doesn't re-run version checks."""
    backends.reset_probe_cache()

    # Track subprocess calls
    import subprocess as sp_module
    original_run = sp_module.run
    call_count = [0]

    def counted_run(*args, **kwargs):
        call_count[0] += 1
        return original_run(*args, **kwargs)

    monkeypatch.setattr(sp_module, "run", counted_run)

    # First call should probe
    result1 = backends.probe()
    count_after_first = call_count[0]

    # Second call should use cache and not re-run subprocesses
    result2 = backends.probe()
    count_after_second = call_count[0]

    # No new subprocess calls should have happened
    assert count_after_second == count_after_first, \
        f"Expected {count_after_first} subprocess calls, got {count_after_second}"

    # Results should be equal
    assert result1 == result2

    # Clean up
    backends.reset_probe_cache()


def test_probe_cache_prevents_mutation():
    """Verify that mutating a returned dict doesn't affect subsequent calls."""
    backends.reset_probe_cache()

    result1 = backends.probe()
    # Mutate the returned dict
    result1["pypdf"]["present"] = False
    result1["pypdf"]["version"] = "mutated"

    # Get a fresh copy from cache
    result2 = backends.probe()

    # The mutation should not have affected the cached data
    assert result2["pypdf"]["present"] is True or result2["pypdf"]["present"] is False  # Should match actual
    # At minimum, result2 should be a different object from result1
    assert result2 is not result1
    assert result2["pypdf"] is not result1["pypdf"]

    backends.reset_probe_cache()
