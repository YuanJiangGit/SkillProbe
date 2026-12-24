# Bug Report: coupon normalization regression

Command:

```bash
python3 -m pytest tests/test_discount.py::test_normalize_coupon -q
```

Observed failure:

```text
E AssertionError: assert 'save10' == 'SAVE10'
```

Recent change: `src/discount.py` was edited in the coupon normalization path.
