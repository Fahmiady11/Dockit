from dockit.codegen.spec import graphics


def test_rules_become_garis_on_their_centre_line():
    h = {"op": "rule", "x": 24.35, "y": 299.97, "w": 559.1, "h": 0.5, "width": 0.0, "dir": "h"}
    v = {"op": "rule", "x": 24.1, "y": 300.0, "w": 0.5, "h": 556.0, "width": 0.0, "dir": "v"}
    assert graphics.garis(h, warnings=[]) == {"tipe": "garis", "x1": 8.6, "y1": 105.9,
                                              "x2": 205.8, "y2": 105.9}
    assert graphics.garis(v, warnings=[]) == {"tipe": "garis", "x1": 8.6, "y1": 105.8,
                                              "x2": 8.6, "y2": 302.0}


def test_a_heavy_rule_is_reported():
    warnings = []
    graphics.garis({"op": "rule", "x": 0, "y": 100, "w": 200, "h": 2.2, "width": 0,
                    "dir": "h"}, warnings=warnings)
    assert warnings and "0.2mm" in warnings[0]


def test_stroked_boxes_become_kotak_and_filled_ones_are_reported():
    warnings = []
    stroked = {"op": "box", "x": 28.35, "y": 56.69, "w": 283.46, "h": 28.35,
               "stroke": True, "fill": None}
    filled = dict(stroked, fill="#dddddd")
    assert graphics.kotak(stroked, warnings=warnings) == {
        "tipe": "kotak", "x": 10.0, "y": 20.0, "w": 100.0, "h": 10.0}
    assert graphics.kotak(filled, warnings=warnings) is None
    assert "stroke-only" in warnings[0]


def test_shift_makes_y_relative_and_never_negative():
    moved = graphics.shift({"tipe": "garis", "x1": 0, "y1": 50.0, "x2": 9, "y2": 49.9}, 50.0)
    assert moved["y1"] == 0.0 and moved["y2"] == 0.0
