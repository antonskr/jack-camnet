"""Phone normalization for RU numbers."""
import re

DIGITS = re.compile(r"\d")


class PhoneError(ValueError):
    pass


def normalize(raw):
    """Any Russian number spelling -> 7XXXXXXXXXX, or raise PhoneError."""
    digits = "".join(DIGITS.findall(raw or ""))
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits[0] == "9":
        digits = "7" + digits
    if len(digits) != 11 or not digits.startswith("7"):
        raise PhoneError(f"не российский номер: {raw!r}")
    return digits


def pretty(digits):
    return f"+7 {digits[1:4]} {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"


def mask(digits):
    return f"+7 {digits[1:4]} ***-**-{digits[9:11]}"
