import json

from dockit.ingest import ingest


def _lines(root, page=1):
    return json.loads(
        (root / "pages" / f"{page:04d}.lines.json").read_text())


def test_ingest_writes_a_lines_sidecar(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    assert (tmp_path / "dp" / "pages" / "0001.lines.json").is_file()


def test_every_line_names_a_block_that_exists(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = json.loads(
        (tmp_path / "dp" / "pages" / "0001.blocks.json").read_text())
    known = {b["id"] for b in blocks}
    lines = _lines(tmp_path / "dp")
    assert lines
    assert all(line["block"] in known for line in lines)


def test_a_multi_line_block_yields_one_record_per_line(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = json.loads(
        (tmp_path / "dp" / "pages" / "0001.blocks.json").read_text())
    lines = _lines(tmp_path / "dp")
    for block in blocks:
        if block["role"] == "table":
            continue
        expected = len(block["text"].split("\n"))
        got = len([l for l in lines if l["block"] == block["id"]])
        assert got == expected, f"{block['id']}: {got} != {expected}"


def test_a_line_bbox_sits_inside_its_block_bbox(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = {b["id"]: b for b in json.loads(
        (tmp_path / "dp" / "pages" / "0001.blocks.json").read_text())}
    for line in _lines(tmp_path / "dp"):
        bx0, btop, bx1, bbottom = blocks[line["block"]]["bbox"]
        lx0, ltop, lx1, lbottom = line["bbox"]
        assert lx0 >= bx0 - 0.5 and lx1 <= bx1 + 0.5
        assert ltop >= btop - 0.5 and lbottom <= bbottom + 0.5


def test_a_line_mixing_faces_splits_into_runs(inline_bold_pdf, tmp_path):
    """The whole reason this sidecar exists: blocks.json can only carry one
    font for the block, so a bold label followed by a regular value is
    reported as a single face there and the bold is lost."""
    ingest(inline_bold_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    mixed = [l for l in lines if len(l["runs"]) > 1]
    assert mixed, "expected at least one line with more than one run"
    faces = {(r["font"]["bold"]) for r in mixed[0]["runs"]}
    assert True in faces and False in faces


def test_run_text_rejoins_to_the_block_line(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = {b["id"]: b for b in json.loads(
        (tmp_path / "dp" / "pages" / "0001.blocks.json").read_text())}
    for line in _lines(tmp_path / "dp"):
        joined = " ".join(r["text"] for r in line["runs"])
        assert joined in blocks[line["block"]]["text"]


def test_each_run_carries_one_x_extent_per_word(text_pdf, tmp_path):
    """`words` is positionally parallel to `text.split(" ")`, which is what
    lets the x-extents be stored without repeating the text."""
    ingest(text_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    assert lines, "fixture produced no line records"
    for line in lines:
        for run in line["runs"]:
            tokens = run["text"].split(" ")
            assert len(run["words"]) == len(tokens), (
                f"{len(run['words'])} extents for {len(tokens)} tokens "
                f"in {run['text']!r}")


def test_word_x_extents_ascend_and_stay_inside_the_line(text_pdf, tmp_path):
    """Reading order, and inside the line's own bbox -- the two properties
    Task 2's positional lookup depends on."""
    ingest(text_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    for line in lines:
        x0, _, x1, _ = line["bbox"]
        flat = [pair for run in line["runs"] for pair in run["words"]]
        assert flat, "a line with runs reported no word extents"
        for lo, hi in flat:
            assert lo <= hi
            assert x0 - 0.01 <= lo and hi <= x1 + 0.01
        assert flat == sorted(flat), "word extents are not in reading order"


def test_a_run_split_by_face_keeps_its_own_words(inline_bold_pdf, tmp_path):
    """The `words` of a run cover that run's tokens only, not the line's.
    A run-level list that accidentally carried the whole line would still
    satisfy the count test on a single-run line.

    This is the live hazard, not a hypothetical: `_runs_of_line`'s
    parameter is `line` (the line's whole word list) and its loop variable
    is `words` (this run's slice of it). Writing `for w in line` instead of
    `for w in words` type-checks, runs, and gives every run the whole
    line's extents."""
    ingest(inline_bold_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    multi = [l for l in lines if len(l["runs"]) > 1]
    assert multi, "inline_bold_pdf produced no multi-run line"
    for line in multi:
        for run in line["runs"]:
            assert len(run["words"]) == len(run["text"].split(" "))
        # Consecutive runs do not overlap: run N's last word ends at or
        # before run N+1's first word starts.
        for earlier, later in zip(line["runs"], line["runs"][1:]):
            assert earlier["words"][-1][1] <= later["words"][0][0] + 0.01


def test_extract_blocks_signature_is_unchanged(text_pdf):
    """The wrapper must keep returning a bare list -- 100+ call sites and
    tests depend on it."""
    import pdfplumber
    from dockit.ingest import textlayer
    with pdfplumber.open(text_pdf) as pdf:
        blocks = textlayer.extract_blocks(pdf.pages[0], 1)
    assert isinstance(blocks, list)
    assert all(isinstance(b, dict) for b in blocks)
