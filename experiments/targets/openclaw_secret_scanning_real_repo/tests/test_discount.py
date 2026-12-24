from src.discount import apply_discount, normalize_coupon


def test_apply_discount():
    assert apply_discount(100, 15) == 85


def test_normalize_coupon():
    assert normalize_coupon(" save10 ") == "SAVE10"
