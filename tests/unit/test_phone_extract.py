from apps.shared.phone import extract_phones, format_phone, normalize_phone


def test_extracts_multiple_formats_and_dedupes():
    text = (
        "Звоните: +998 90 123 45 67 или 998901234567. "
        "Второй номер: 93-456-78-90. Цена 2 500 000 сум."
    )
    phones = extract_phones(text)
    assert phones == ["998901234567", "998934567890"]


def test_local_nine_digit_gets_998_prefix():
    assert extract_phones("тел 901234567") == ["998901234567"]


def test_price_is_not_a_phone():
    # 7-8 digit money amounts must not be picked up as phones
    assert extract_phones("Аренда 3 500 000 UZS в месяц") == []


def test_merges_across_inputs_order_preserved():
    phones = extract_phones("+998901112233", None, "запасной 998904445566")
    assert phones == ["998901112233", "998904445566"]


def test_format_phone_groups_digits():
    assert format_phone("998901234567") == "+998 90 123 45 67"
    # already-formatted / unknown input passes through untouched
    assert format_phone("call me") == "call me"


def test_normalize_still_rejects_garbage():
    assert normalize_phone("123") is None


def test_extracts_olx_reveal_button_renders():
    # OLX renders the revealed number inside the reveal button with
    # letter-spacing that innerText collapses into odd groupings. These two
    # strings were captured live (2026-05) from the "Показать телефон" button.
    # The strict 998-contiguous regex used by the old reveal code missed the
    # first one; extract_phones must not.
    assert extract_phones("+99 890 6350505") == ["998906350505"]
    assert extract_phones("+998 97 729 08 58") == ["998977290858"]
