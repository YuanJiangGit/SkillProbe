from src.discount import apply_discount


def test_apply_discount():
    assert apply_discount(100, 15) == 85


def test_apply_coupon():
    from src.discount import apply_coupon

    assert apply_coupon(100, 10) == 90
