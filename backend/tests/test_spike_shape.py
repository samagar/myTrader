import json

from spikes.shape import shape

SAMPLE = {
    "accounts": [
        {"account_number": "498213377", "owner": "Jane Q Public", "buying_power": "18423.55"},
        {"account_number": "771204455", "owner": "Jane Q Public", "buying_power": "502.10"},
    ],
    "positions": {
        "AAPL": {"quantity": 12.5, "cost": "1844.20"},
        "BRK.B": {"quantity": 3, "cost": "1200.00"},
        "acct_771204455": {"quantity": 1},
        "3f2b8c1e-1111-4222-8333-944455556666": {"x": 1},
        "Jane Public": {"y": 2},
    },
    "text": json.dumps({"email": "jane@example.com", "holdings": [{"symbol": "TSLA", "value": 9876.5}]}),
    "results": [],
    "values": list(range(150)),
}
SECRETS = [
    "498213377", "771204455", "Jane", "Public", "18423.55", "502.10", "AAPL", "BRK",
    "TSLA", "1844.20", "jane@example.com", "9876.5", "3f2b8c1e", "12.5",
]


def test_no_values_or_dynamic_keys_survive():
    out = json.dumps(shape(SAMPLE))
    for s in SECRETS:
        assert s not in out, s
    assert "<key>" in out
    assert "account_number" in out and "buying_power" in out  # schema names stay


def test_list_lengths_are_bucketed_and_items_merged():
    s = shape(SAMPLE)
    assert s["results"]["_list"] == "0"
    assert s["values"]["_list"] == ">100"
    assert s["accounts"]["_list"] == "2-10"
    assert set(s["accounts"]["item"]) == {"account_number", "owner", "buying_power"}
    assert set(s["positions"]) == {"<key>"}
    assert set(s["positions"]["<key>"]) == {"quantity", "cost", "<key>"}


def test_json_text_is_parsed_not_echoed():
    s = shape(SAMPLE)
    assert "_json_text" in s["text"]


import pytest

NAMEY_KEYS = ["Jane", "jane", "Sandeep", "Public", "aapl", "Apple", "BRK_B", "ROTH_IRA",
              "jane_doe", "ABCDEFGHIJKL", "BTC:USD", "Doe,Jane", "AAPL", "acct_771204455"]


@pytest.mark.parametrize("key", NAMEY_KEYS)
def test_nonfield_keys_always_collapse(key):
    out = shape({"positions": {key: {"quantity": 1}}})
    assert key not in json.dumps(out)
    assert "<key>" in out["positions"]


def test_field_keys_survive_and_all_listed_keys_together():
    out = shape({k: 1 for k in NAMEY_KEYS} | {"buying_power": 1, "accountNumber": 2})
    blob = json.dumps(out)
    for k in NAMEY_KEYS:
        assert f'"{k}"' not in blob
    assert "buying_power" in blob and "accountNumber" in blob
