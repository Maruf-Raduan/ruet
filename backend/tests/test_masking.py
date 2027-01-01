import logging

import pytest

from app.masking import MaskingFormatter, mask_data, mask_text


@pytest.mark.parametrize(
    "phone",
    ["01711234567", "+8801711234567", "880 1711-234567", "01711-234567", "01XXX-110234",
     "০১৭১১২৩৪৫৬৭", "01711 23 4567"],
)  # fmt: skip
def test_hides_phone_numbers(phone: str) -> None:
    assert mask_text(f"call {phone}, now") == "call [phone], now"


@pytest.mark.parametrize("text", ["TX-7043816", "BC-1029", "85000 Tk", "2027-01-01T23:10:00+06:00"])
def test_keeps_ids_amounts_and_times(text: str) -> None:
    assert mask_text(text) == text


def test_hides_secret_fields_at_any_depth() -> None:
    assert mask_data({"bank": {"token": "abc", "name": "BCB"}}) == {
        "bank": {"token": "[hidden]", "name": "BCB"}
    }


def test_log_arguments_and_keys_are_masked() -> None:
    record = logging.LogRecord(
        "x", logging.INFO, "", 1, "%s %s", ("01711234567", "Bearer abc"), None
    )
    assert MaskingFormatter("%(message)s").format(record) == "[phone] Bearer [hidden]"
