import json

from spikes import field_names as fn

SAMPLE = {
    "structured_content": {
        "owner_name": "Jane Q Sample",
        "data": {
            "account_number": "5QX99887",
            "total_value": "98765.43",
            "as_of": "2026-01-02T03:04:05Z",
            "margin": True,
            "nothing": None,
            "count": 77123,
            "positions": [{"symbol": "ZZTOP", "quantity": "12.3456", "note": "Bought for Jane"}],
            "ZZTOP": {"quantity": "55.5"},
            "5QX99887": "x",
            "Jane Smith": "y",
        },
    },
}


def test_value_classes():
    assert fn.value_class("123.45") == "decimal-string"
    assert fn.value_class("-0.5") == "decimal-string"
    assert fn.value_class("2026-01-02T03:04:05Z") == "iso-datetime"
    assert fn.value_class("2026-01-02") == "iso-datetime"
    assert fn.value_class(True) == "bool"
    assert fn.value_class(None) == "null"
    assert fn.value_class(3) == "number"
    assert fn.value_class(3.5) == "number"
    assert fn.value_class("AAPL") == "str"


def test_paths_are_dotted_and_unsafe_keys_collapse():
    paths = fn.collect(SAMPLE)
    assert paths["structured_content.data.total_value"] == {"decimal-string"}
    assert paths["structured_content.data.positions[].quantity"] == {"decimal-string"}
    assert paths["structured_content.data.<key>.quantity"] == {"decimal-string"}
    assert paths["structured_content.data.<key>"] == {"str"}
    assert not any("ZZTOP" in p or "5QX" in p or "Jane" in p for p in paths)


def test_classes_merge_across_list_items():
    paths = fn.collect([{"a": "1.0"}, {"a": None}])
    assert paths["[].a"] == {"decimal-string", "null"}


def test_key_pattern_is_strict():
    for bad in ("AAPL", "Abc", "1abc", "a-b", "a b", "aB", "", "a.b"):
        assert fn.key_label(bad) == "<key>"
    assert fn.key_label("cost_basis_2") == "cost_basis_2"


def test_output_leaks_no_values(tmp_path, capsys):
    (tmp_path / "get_sample.json").write_text(json.dumps(SAMPLE))
    (tmp_path / "_shapes.json").write_text('{"secret_shape_key": 1}')
    assert fn.main(tmp_path) == 0
    out = capsys.readouterr().out
    assert "total_value: decimal-string" in out
    for leak in ("Jane", "Sample", "Smith", "ZZTOP", "5QX99887", "98765", "12.3456", "55.5",
                 "77123", "2026-01-02", "Bought", "secret_shape_key"):
        assert leak not in out
