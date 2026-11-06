import re
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parents[1] / "mytrader"


def test_no_order_path_in_source():
    files = list(SOURCE_DIR.rglob("*.py"))
    assert files
    src = "\n".join(p.read_text() for p in files)
    assert not re.search(r"(place|submit|cancel)_\w*order", src)
