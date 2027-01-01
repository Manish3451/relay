"""The extraction eval's scorer (eval/extraction.py): it must catch the mistakes we care about."""

from eval.extraction import CASES, score, text_ok


def _simple():
    c = CASES[0]
    return c, {**c.expected, "items": [dict(r) for r in c.expected["items"]]}


def test_a_perfect_answer_scores_full():
    c, got = _simple()
    assert score(c.fields, got, c.expected)["right"] == score(c.fields, got, c.expected)["total"]


def test_wording_and_plurals_do_not_matter():
    assert text_ok("copper wire 2.5mm", "2.5 mm copper wire")
    assert text_ok("Modular switch boards", "modular switch board")
    assert not text_ok("ceiling fan", "junction box")


def test_a_wrong_quantity_an_extra_row_and_an_invented_value_are_caught():
    c, got = _simple()
    got["items"][0]["quantity"] = 20
    got["items"].append({"product": "conduit", "quantity": 5, "unit": "metres"})
    got["company"] = "Kumar Electricals"  # the caller never said a company
    s = score(c.fields, got, c.expected)
    assert s["made_up"] == 2
    assert "items.2.5 mm copper wire.quantity" in s["wrong"] and "company" in s["wrong"]
    assert s["total"] - s["right"] == 1 + 3 + 1


def test_plurals_and_number_words():
    assert text_ok("junction boxes", "junction box")
    assert text_ok("cable, four mm", "4 mm cable")
