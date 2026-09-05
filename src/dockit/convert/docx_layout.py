"""docpack -> native Word flow (``--to docx-layout``).

Rebuilds a digital PDF as Word's OWN constructs -- real paragraphs with
real alignment, real tables whose borders come from the source's own
vector rules, real placed images -- instead of replicating coordinates.

The distinction from `docx_exact` is the whole point. That converter
positions text on an invisible grid, which fights Word's layout engine:
positionally accurate, never tidy, never editable, and every cell losing
an argument with Word's own cell metrics. This one supplies layout
*intent* and lets Word lay the page out. Ruling positions drift a few
points as a result; that is the trade, and it is recorded in the design's
non-goals rather than hidden.

Structure mirrors `docx_exact`: every piece of judgment is a pure
function over plain dicts, and `python-docx` is touched only at the
emission edge. The pure core is where the tests are.
"""

# Points of slack when deciding whether two edges "agree". Sized for the
# sub-point wobble in extracted line bboxes, not for design tolerance: a
# real centred title's two margins on the reference document agree to
# within 2pt, while a left-aligned block's disagree by hundreds.
ALIGN_TOL = 6.0


def text_column(blocks: list[dict]) -> list[float] | None:
    """The page's body text column as ``[x0, x1]``, or None if unknown.

    Measured from body-role blocks only. Headings are excluded because a
    centred masthead is wider than the column it sits above and would
    inflate it; table blocks because a full-bleed table would do the same.

    None -- not a guess -- when fewer than two body blocks exist. One
    block cannot establish a column (it IS the only evidence, so every
    alignment test against it is circular), and `infer_alignment` answers
    "left" rather than inventing one.
    """
    xs = [b["bbox"] for b in blocks if b.get("role") == "body"]
    if len(xs) < 2:
        return None
    return [min(b[0] for b in xs), max(b[2] for b in xs)]


def infer_alignment(line_bboxes: list[list[float]],
                    column: list[float] | None,
                    tol: float = ALIGN_TOL) -> str:
    """"left" | "center" | "right" | "justify" for one block's lines.

    Order matters, and it is not the obvious one. A SINGLE line satisfies
    "left edges are constant" and "right edges are constant" both,
    trivially -- so testing constancy first would call every centred title
    left-aligned. Centre is therefore tested before either edge rule, and
    it is the only test that consults the column: a centred line's two
    margins agree, and nothing about the line alone can tell you that.

    Without a column, the answer is "left". This design does not guess
    centre from one line -- the same principle as the report-anatomy
    design's "ambiguous regions warn rather than guess".
    """
    if not line_bboxes:
        return "left"

    lefts = [b[0] for b in line_bboxes]
    rights = [b[2] for b in line_bboxes]
    left_const = max(lefts) - min(lefts) <= tol
    right_const = max(rights) - min(rights) <= tol

    if column is not None:
        col_x0, col_x1 = column
        # Justified: every line but the last fills the column edge to edge.
        # Checked before centre because a justified block's margins also
        # happen to agree (both are ~zero).
        if len(line_bboxes) >= 2:
            body = line_bboxes[:-1]
            if all(abs(b[0] - col_x0) <= tol and abs(b[2] - col_x1) <= tol
                   for b in body):
                return "justify"
        if all(abs((b[0] - col_x0) - (col_x1 - b[2])) <= tol
               for b in line_bboxes):
            return "center"

    if len(line_bboxes) >= 2 and right_const and not left_const:
        return "right"
    return "left"
