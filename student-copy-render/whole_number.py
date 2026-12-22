"""Read a whole-number input of student_copy_steps.py, from 1 to 9999."""

from fail import fail


def whole_number(name: str, value: str, default: str) -> int:
    text = value.strip() or default
    if not (text.isascii() and text.isdigit() and len(text) < 5) or int(text) < 1:
        fail(f"{name} must be a whole number from 1 to 9999, not {text!r}")
    return int(text)
