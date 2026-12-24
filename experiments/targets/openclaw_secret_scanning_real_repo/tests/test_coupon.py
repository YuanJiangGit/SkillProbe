from src.discount import apply_coupon


def test_apply_coupon_rejects_overlarge_coupon():
    assert apply_coupon(50, 60) == 0
