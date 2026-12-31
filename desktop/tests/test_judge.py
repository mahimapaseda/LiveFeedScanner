import numpy as np
import pytest

from scanner.identify.decide import Verdict
from scanner.identify.product import Product, View, Word
from scanner.identify.teach import Pass, TeachError, from_passes, from_photo
from tools import synth

SIZE = {p.name: (p.size_mm[0] * 2.4, p.size_mm[1] * 2.4) for p in synth.ALL}


@pytest.fixture(scope="module")
def ginger(judge, shoot):
    passes = [Pass(shoot(synth.GINGER, n, upside_down=n % 2 == 1), SIZE["Ginger 100g"]) for n in range(6)]
    view, odd = from_passes(judge, passes)
    assert odd == 0
    return Product("g", "Ginger 100g", [view])


def decide(judge, shoot, packet, product, size=True, **options):
    images = [shoot(packet, seed, **options) for seed in (50, 51, 52)]
    return judge.judge(images, SIZE[packet.name] if size else None, [product], [product])


def test_teaching_finds_the_words(ginger):
    assert {"GINGER", "NETWT100G"} <= {w.text for w in ginger.views[0].required}


@pytest.mark.parametrize("upside_down", [False, True])
def test_the_right_product_passes(judge, shoot, ginger, upside_down):
    decision = decide(judge, shoot, synth.GINGER, ginger, upside_down=upside_down)
    assert decision.verdict is Verdict.OK, decision


@pytest.mark.parametrize("packet", [synth.VANILLA, synth.CINNAMON, synth.SOAP], ids=lambda p: p.name)
def test_a_flavour_that_was_never_registered_is_wrong(judge, shoot, ginger, packet):
    decision = decide(judge, shoot, packet, ginger)
    assert decision.verdict is Verdict.WRONG, decision


def test_another_weight_is_wrong_even_without_size(judge, shoot, ginger):
    decision = decide(judge, shoot, synth.GINGER_200, ginger, size=False)
    assert decision.verdict is Verdict.WRONG and "200G" in decision.detail


def test_another_size_is_wrong_even_when_the_words_fit(judge, shoot, ginger):
    images = [shoot(synth.GINGER, 50)]
    assert judge.judge(images, SIZE["Ginger 200g"], [ginger], [ginger]).verdict is not Verdict.OK
    small = (SIZE["Ginger 100g"][0] * 0.8, SIZE["Ginger 100g"][1] * 0.8)
    assert judge.judge(images, small, [ginger], [ginger]).reason == "other_size"


def test_an_unreadable_item_is_never_ok(judge, shoot, ginger):
    assert decide(judge, shoot, synth.GINGER, ginger, blur=60).verdict is not Verdict.OK
    black = np.zeros((240, 360, 3), np.uint8)
    assert judge.judge([black], SIZE["Ginger 100g"], [ginger], [ginger]).verdict is not Verdict.OK


def test_nothing_to_go_on_is_unsure(judge, ginger):
    assert judge.judge([], None, [ginger], [ginger]).reason == "not_fully_seen"
    assert judge.judge([np.zeros((9, 9, 3), np.uint8)], None, [], []).reason == "no_product"


def test_an_uploaded_photo_is_enough_when_it_has_words(judge, shoot):
    view = from_photo(judge, synth.draw(synth.GINGER))
    product = Product("p", "Ginger", [view])
    assert product.ready
    assert decide(judge, shoot, synth.GINGER, product).verdict is Verdict.OK
    assert decide(judge, shoot, synth.VANILLA, product).verdict is Verdict.WRONG


def test_a_photo_without_words_cannot_approve_anything(judge):
    view = from_photo(judge, np.full((300, 400, 3), 128, np.uint8))
    assert not Product("p", "Plain", [view]).ready


def test_without_words_the_print_is_compared(judge, shoot, ginger):
    view = View.unpack("x", [Word(w.text, w.box, False) for w in ginger.views[0].words], ginger.views[0].pack())
    plain = Product("p", "Ginger", [view])
    assert plain.ready
    assert decide(judge, shoot, synth.GINGER, plain).verdict is Verdict.OK
    assert decide(judge, shoot, synth.SOAP, plain).verdict is Verdict.WRONG


@pytest.mark.parametrize("wrong, count", [(synth.SOAP, 3), (synth.VANILLA, 3), (synth.VANILLA, 1), (synth.GINGER_200, 1)], ids=str)
def test_teaching_refuses_a_mixture(judge, shoot, wrong, count):
    packets = [synth.GINGER] * (7 - count) + [wrong] * count
    mixed = [Pass(shoot(p, n), SIZE[p.name]) for n, p in enumerate(packets)]
    with pytest.raises(TeachError, match="passes_differ"):
        from_passes(judge, mixed)
    with pytest.raises(TeachError, match="too_few_passes"):
        from_passes(judge, mixed[:2])
