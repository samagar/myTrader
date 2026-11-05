from mytrader.providers.base import AuthExpired, ProviderError
from mytrader.providers.status import StatusRegistry


def test_ok_then_failure_keeps_last_ok():
    r = StatusRegistry()
    r.ok("alpaca")
    first = r.snapshot()["alpaca"].last_ok
    r.failed("alpaca", ProviderError("boom"))
    s = r.snapshot()["alpaca"]
    assert s.state == "down" and s.last_ok == first
    assert s.detail == "boom"


def test_auth_expired_is_reauth():
    r = StatusRegistry()
    r.failed("robinhood", AuthExpired("x"))
    assert r.snapshot()["robinhood"].state == "reauth"


def test_ok_sets_live_and_clears_detail():
    r = StatusRegistry()
    r.failed("alpaca", ProviderError("boom"))
    r.ok("alpaca")
    s = r.snapshot()["alpaca"]
    assert s.state == "live" and s.detail is None
    assert s.last_ok is not None and s.last_ok.tzinfo is not None


def test_snapshot_is_a_copy():
    r = StatusRegistry()
    r.ok("a")
    r.snapshot().clear()
    assert "a" in r.snapshot()
