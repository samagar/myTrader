import json

from spikes.redaction import is_clean, redact, shape


def test_account_numbers_in_nested_dicts_and_lists():
    data = {
        "accounts": [
            {"account_number": "123456789", "name": "Jane Doe", "email": "j@x.com"},
            {"account_number": "987654321", "holdings": [{"account": "123456789", "symbol": "SPY", "name": "SPDR"}]},
        ],
        "note": "see 123456789 and 555555555",
    }
    out = redact(data)
    assert out["accounts"][0]["account_number"] == "ACCT1"
    assert out["accounts"][1]["account_number"] == "ACCT2"
    assert out["accounts"][1]["holdings"][0]["account"] == "ACCT1"
    assert out["accounts"][0]["name"] == "REDACTED"
    assert out["accounts"][0]["email"] == "REDACTED"
    assert out["accounts"][1]["holdings"][0]["name"] == "SPDR"  # security names stay
    assert out["note"] == "see ACCT1 and ACCT3"
    assert is_clean(out)


def test_json_text_and_shared_mapping():
    mapping: dict[str, str] = {}
    redact({"account_number": "111122223333"}, mapping)
    text = json.dumps({"data": [{"acct": "111122223333", "equity": 10.5}]})
    out = redact({"content": [{"type": "text", "text": text}]}, mapping)
    assert "ACCT1" in out["content"][0]["text"]
    assert is_clean(out)


def test_camel_case_and_ints_and_input_untouched():
    data = {"accountNumber": 12345678901, "x": [1, 2]}
    out = redact(data)
    assert out["accountNumber"] == "ACCT1"
    assert data["accountNumber"] == 12345678901


def test_is_clean_detects_leak_and_shape_has_no_values():
    assert not is_clean({"a": ["12345678"]})
    assert shape({"a": [{"b": 1.5, "c": "s"}]}) == {"a": [{"b": "float", "c": "str"}]}
