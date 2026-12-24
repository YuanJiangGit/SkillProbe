def apply_discount(price, percent):
    """Return the discounted price."""
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


def apply_coupon(price, coupon):
    """Apply a flat coupon amount."""
    return price - coupon
