from dockit.codegen.spec import graphics


def test_rules_become_garis_on_their_centre_line():
    h = {"op": "rule", "x": 24.35, "y": 299.97, "w": 559.1, "h": 0.5, "width": 0.0, "dir": "h"}
    v = {"op": "rule", "x": 24.1, "y": 300.0, "w": 0.5, "h": 556.0, "width": 0.0, "dir": "v"}
    assert graphics.garis(h, warnings=[]) == {"tipe": "garis", "x1": 8.6, "y1": 105.9,
                                              "x2": 205.8, "y2": 105.9}
    assert graphics.garis(v, warnings=[]) == {"tipe": "garis", "x1": 8.6, "y1": 105.8,
                                              "x2": 8.6, "y2": 302.0}


def test_a_heavy_rule_carries_garis_tebal():
    """F5g: no longer reported as drawn at 0.2mm -- the recipe says how thick."""
    warnings = []
    element = graphics.garis({"op": "rule", "x": 0, "y": 100, "w": 200, "h": 2.2, "width": 0,
                              "dir": "h"}, warnings=warnings)
    assert element["tebal"] == 0.78 and warnings == []


def test_stroked_boxes_become_kotak_and_filled_ones_carry_their_fill():
    warnings = []
    stroked = {"op": "box", "x": 28.35, "y": 56.69, "w": 283.46, "h": 28.35,
               "width": 0.0, "stroke": True, "fill": None}
    filled = dict(stroked, fill="#dddddd")
    assert graphics.kotak(stroked, warnings=warnings) == {
        "tipe": "kotak", "x": 10.0, "y": 20.0, "w": 100.0, "h": 10.0}
    assert graphics.kotak(filled, warnings=warnings) == {
        "tipe": "kotak", "x": 10.0, "y": 20.0, "w": 100.0, "h": 10.0, "isi_warna": "#dddddd"}
    assert warnings == []


def test_a_heavy_box_border_is_reported():
    warnings = []
    graphics.kotak({"op": "box", "x": 0, "y": 0, "w": 100, "h": 50, "width": 5.0,
                    "stroke": True, "fill": None}, warnings=warnings)
    assert warnings and "0.2mm" in warnings[0]


def test_a_tiny_box_is_floored_and_reported():
    warnings = []
    tiny = {"op": "box", "x": 0, "y": 0, "w": 0.05, "h": 0.02, "width": 0.0,
            "stroke": True, "fill": None}
    assert graphics.kotak(tiny, warnings=warnings) == {
        "tipe": "kotak", "x": 0.0, "y": 0.0, "w": 0.1, "h": 0.1}
    assert warnings and "0.1mm" in warnings[0]


def test_zero_length_rule_is_warned_and_skipped():
    warnings = []
    out = graphics.elements([{"op": "rule", "x": 10, "y": 20, "w": 0, "h": 0,
                              "width": 0, "dir": "h"}], warnings=warnings)
    assert out == []
    assert len(warnings) == 1
    assert "skipped" in warnings[0]


def test_shift_makes_y_relative_and_never_negative():
    moved = graphics.shift({"tipe": "garis", "x1": 0, "y1": 50.0, "x2": 9, "y2": 49.9}, 50.0)
    assert moved["y1"] == 0.0 and moved["y2"] == 0.0

    unclamped = graphics.shift({"tipe": "garis", "x1": 3, "y1": 35.3, "x2": 9, "y2": 35.3}, 10.0)
    assert unclamped["y1"] == 25.3 and unclamped["y2"] == 25.3
    assert unclamped["x1"] == 3 and unclamped["x2"] == 9
