def apply_discount(price, percent):
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


def normalize_coupon(code):
    return code.strip()


def apply_coupon(price, coupon):
    return price - coupon
