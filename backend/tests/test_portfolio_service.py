import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from sqlalchemy import delete, func, select

from mytrader.config import Settings
from mytrader.db import make_engine, session_scope
from mytrader.models import AccountSnapshot, Position, Quote
from mytrader.portfolio.service import PortfolioService, PositionView, _open_day_pnl
from mytrader.portfolio.tables import DailyBaseline, DailyPnl, HoldingsSnapshot
from mytrader.providers.base import AuthExpired, ProviderError
from mytrader.providers.fake import FakePortfolioProvider, FakeQuoteProvider
from mytrader.providers.robinhood_mcp import ToolNotAllowed
from mytrader.providers.status import StatusRegistry

UTC = timezone.utc
THU_10AM_ET = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)
FRI_10AM_ET = THU_10AM_ET + timedelta(days=1)
WED_10AM_ET = THU_10AM_ET - timedelta(days=1)
THU_LAST_SYNC = datetime(2026, 11, 5, 20, 59, tzinfo=UTC)  # 3:59pm: stale_after before the close
SAT_NOON_ET = datetime(2026, 11, 7, 17, 0, tzinfo=UTC)
WED = date(2026, 11, 4)
THU = date(2026, 11, 5)
FRI = date(2026, 11, 6)
THANKSGIVING_NOON_ET = datetime(2026, 11, 26, 17, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def account(equity="100000", account_id="A1", buying_power="5000"):
    return AccountSnapshot(account_id, D(equity), D(buying_power), THU_10AM_ET)


def position(symbol="AAPL", qty="10", avg_cost="90", account_id="A1", broker_price=None):
    return Position(account_id, symbol, D(qty), D(avg_cost), broker_price)


def quote(symbol="AAPL", price="105", prior_close="100", ts=THU_10AM_ET):
    return Quote(symbol, D(price), D(prior_close), ts)


def count(engine, table):
    with session_scope(engine) as s:
        return s.scalar(select(func.count()).select_from(table))


def count_baselines(engine):
    return count(engine, DailyBaseline)


def by_symbol(view, symbol):
    return next(p for p in view.positions if p.symbol == symbol)


@pytest.fixture
def engine(tmp_path):
    return make_engine(f"sqlite:///{tmp_path}/test.db")


@pytest.fixture
def clock():
    return Clock(THU_10AM_ET)


@pytest.fixture
def saturday_clock(clock):
    clock.now = SAT_NOON_ET
    return clock


@pytest.fixture
def status():
    return StatusRegistry()


@pytest.fixture
def fake_portfolio():
    return FakePortfolioProvider([account()], [position()])


@pytest.fixture
def fake_quotes():
    return FakeQuoteProvider([quote()])


@pytest.fixture
def make_service(engine, fake_portfolio, fake_quotes, status, clock):
    def make():
        return PortfolioService(
            engine, fake_portfolio, fake_quotes, status, Settings(), clock=clock
        )

    return make


@pytest.fixture
def service(make_service):
    return make_service()


@pytest.fixture
def fakes(fake_portfolio, fake_quotes, status, clock):
    return (fake_portfolio, fake_quotes, status, Settings(), clock)


@pytest.fixture
def service_two_accounts(service, fake_portfolio):
    fake_portfolio.accounts = [account(account_id="A1"), account(account_id="A2")]
    fake_portfolio.positions = [
        position(qty="10", account_id="A1"),
        position(qty="20", account_id="A2"),
    ]
    return service


@pytest.fixture
def service_missing_quote(service, fake_portfolio, fake_quotes):
    fake_portfolio.positions = [position(broker_price=D("103")), position("MSFT", "1", "100")]
    fake_quotes.quotes = {"MSFT": quote("MSFT", "100", "100")}
    return service


# --- day P&L -----------------------------------------------------------------------------


async def test_deposit_is_not_profit(service, fake_portfolio):
    before = await service.sync()
    fake_portfolio.add_cash(D("5000"))
    after = await service.sync()
    assert after.day_pnl == before.day_pnl
    assert after.day_pnl_pct == before.day_pnl_pct
    assert after.equity == before.equity + D("5000")


async def test_withdrawal_is_not_a_loss(service, fake_portfolio):
    before = await service.sync()
    fake_portfolio.add_cash(D("-5000"))
    after = await service.sync()
    assert after.day_pnl == before.day_pnl


async def test_day_pnl_adds_realized_and_open(service, fake_portfolio):
    fake_portfolio.realized = {THU: D("25")}
    v = await service.sync()
    assert v.open_day_pnl == D("50")
    assert v.realized_today == D("25") and v.realized_broker == D("25")
    assert v.day_pnl == D("75")
    assert v.day_pnl_pct == D("75") / D("100000") * 100


async def test_pct_uses_baseline_equity_not_current(service, fake_portfolio):
    await service.sync()
    fake_portfolio.add_cash(D("100000"))
    assert (await service.sync()).day_pnl_pct == D("50") / D("100000") * 100


async def test_zero_baseline_with_a_nonzero_pnl_has_no_pct(service, fake_portfolio):
    fake_portfolio.accounts = [account(equity="0")]
    v = await service.sync()
    assert v.day_pnl == D("50") and v.day_pnl_pct is None


async def test_zero_baseline_with_zero_pnl_stays_zero(service, fake_portfolio, fake_quotes):
    fake_portfolio.accounts = [account(equity="0")]
    fake_quotes.quotes = {"AAPL": quote(price="100")}
    assert (await service.sync()).day_pnl_pct == D("0")


async def test_equity_comes_from_broker_not_positions(service, fake_portfolio):
    fake_portfolio.accounts = [
        account(equity="70000", buying_power="1"),
        account(equity="30000", account_id="A2"),
    ]
    v = await service.sync()
    assert v.equity == D("100000")
    assert v.buying_power == D("5001")
    assert by_symbol(v, "AAPL").market_value == D("1050")


async def test_short_position_values_and_gains(service, fake_portfolio, fake_quotes):
    fake_portfolio.positions = [position("TSLA", "-10", "120")]
    fake_quotes.quotes = {"TSLA": quote("TSLA", "95", "100")}
    p = by_symbol(await service.sync(), "TSLA")
    assert p.qty == D("-10")
    assert p.market_value == D("-950")
    assert p.day_pnl == D("50")
    assert p.total_pnl == D("250")


async def test_net_exposure_nets_long_against_short(service, fake_portfolio, fake_quotes):
    fake_portfolio.positions = [position("AAPL", "10"), position("TSLA", "-10", "120")]
    fake_quotes.quotes = {"AAPL": quote(), "TSLA": quote("TSLA", "95", "100")}
    v = await service.sync()
    assert sum(p.market_value for p in v.positions) == D("100")


async def test_fractional_quantity_stays_exact(service, fake_portfolio, fake_quotes):
    fake_portfolio.positions = [position(qty="0.123456", avg_cost="90.10")]
    fake_quotes.quotes = {"AAPL": quote(price="105.01")}
    p = by_symbol(await service.sync(), "AAPL")
    assert p.qty == D("0.123456")
    assert p.market_value == D("0.123456") * D("105.01")
    assert p.day_pnl == D("0.123456") * D("5.01")
    assert p.total_pnl == D("0.123456") * D("14.91")


# --- roll-up -----------------------------------------------------------------------------


async def test_same_symbol_in_two_accounts_rolls_up(service_two_accounts):
    v = await service_two_accounts.sync()
    aapl = [p for p in v.positions if p.symbol == "AAPL"]
    assert len(aapl) == 1 and aapl[0].qty == D("30") and len(aapl[0].accounts) == 2
    assert aapl[0].market_value == D("3150")
    assert aapl[0].day_pnl == D("150")
    assert v.open_day_pnl == D("150")


async def test_roll_up_keeps_each_accounts_cost(service, fake_portfolio):
    fake_portfolio.positions = [
        position(avg_cost="90", account_id="A1"),
        position(avg_cost="100", account_id="A2"),
    ]
    assert by_symbol(await service.sync(), "AAPL").total_pnl == D("200")


async def test_shares_added_in_a_second_account_use_that_accounts_cost(service, fake_portfolio):
    await service.sync()
    fake_portfolio.positions = [
        position(avg_cost="90", account_id="A1"),
        position(qty="5", avg_cost="104", account_id="A2"),
    ]
    assert by_symbol(await service.sync(), "AAPL").day_pnl == D("55")


async def test_zero_quantity_lots_are_dropped(service, fake_portfolio):
    fake_portfolio.positions = [position(), position("GONE", "0", "10")]
    assert [p.symbol for p in (await service.sync()).positions] == ["AAPL"]


# --- missing prices ----------------------------------------------------------------------


async def test_missing_quote_uses_broker_price(service_missing_quote):
    p = (await service_missing_quote.sync()).positions[0]
    assert p.price_source == "broker" and p.price > 0
    assert p.market_value == D("1030")
    assert p.total_pnl == D("130")


async def test_broker_price_with_no_prior_close_has_unknown_day_pnl(service_missing_quote):
    v = await service_missing_quote.sync()
    assert v.positions[0].day_pnl is None
    assert v.open_day_pnl == D("0")
    assert v.unpriced_symbols == [] and v.day_pnl_complete is False


async def test_broker_price_uses_stored_close_for_day_pnl(service, fake_portfolio, fake_quotes, clock):
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(broker_price=D("107")), position("MSFT", "1", "100")]
    fake_quotes.quotes = {"MSFT": quote("MSFT", "100", "100", ts=clock.now)}
    v = await service.sync()
    assert by_symbol(v, "AAPL").day_pnl == D("20")
    assert v.day_pnl == D("20") and v.day_pnl_complete is True


async def test_no_price_is_left_out_not_zero(service, fake_portfolio, fake_quotes):
    fake_portfolio.positions = [position(), position("XYZ", "7", "50")]
    v = await service.sync()
    p = by_symbol(v, "XYZ")
    assert p.price_source == "none"
    assert p.price is None and p.market_value is None
    assert p.day_pnl is None and p.total_pnl is None
    assert v.open_day_pnl == D("50")
    assert v.equity == D("100000")
    assert v.unpriced_symbols == ["XYZ"] and v.day_pnl_complete is False
    assert v.day_pnl == D("50")
    assert sum(p.market_value for p in v.positions if p.market_value is not None) == D("1050")


def row(symbol, day_pnl):
    return PositionView(symbol, D("1"), None, None, day_pnl, None, ["A1"], "none")


@pytest.mark.parametrize(
    "rows, complete, expected",
    [
        ([], True, D("0")),  # all cash: nothing is unknown
        ([row("A", D("5")), row("B", D("7"))], True, D("12")),
        ([row("A", D("5")), row("B", None)], False, D("5")),  # partial, and flagged
        ([row("A", D("5")), row("B", None)], True, None),  # partial with no flag
        ([row("A", None), row("B", None)], False, None),  # nothing known is not $0
    ],
)
def test_open_day_pnl_is_partial_only_when_flagged(rows, complete, expected):
    assert _open_day_pnl(rows, complete) == expected


async def test_every_symbol_priced_is_complete(service):
    v = await service.sync()
    assert v.unpriced_symbols == [] and v.day_pnl_complete is True


async def test_losing_every_quote_is_a_failed_alpaca_sync(service, fake_quotes, status, clock):
    good = await service.sync()
    clock.now += timedelta(seconds=30)
    fake_quotes.quotes = {}
    v = await service.sync()
    assert v.day_pnl == good.day_pnl and v.synced_at == good.synced_at
    assert v.positions == good.positions
    assert status.snapshot()["alpaca"].state == "down"
    assert status.snapshot()["robinhood"].state == "live"
    clock.now += timedelta(seconds=31)
    assert service.view().is_stale is True


async def test_no_quotes_on_the_first_sync_takes_no_baseline(service, fake_quotes, engine):
    fake_quotes.quotes = {}
    v = await service.sync()
    assert v.equity is None and count_baselines(engine) == 0


async def test_a_quote_only_for_a_sold_symbol_does_not_count(
    service, fake_portfolio, fake_quotes, status
):
    await service.sync()
    fake_portfolio.positions = [position("MSFT", "1", "100")]
    assert (await service.sync()).positions[0].symbol == "AAPL"
    assert status.snapshot()["alpaca"].state == "down"


async def test_no_positions_needs_no_quotes(service, fake_portfolio, fake_quotes, status):
    fake_portfolio.positions = []
    fake_quotes.quotes = {}
    v = await service.sync()
    assert v.day_pnl == D("0") and v.day_pnl_complete is True
    assert status.snapshot()["alpaca"].state == "live"


# --- the day P&L identity ----------------------------------------------------------------


async def thursday_then_friday(
    service, fake_portfolio, fake_quotes, clock, *, held, close, now, price, realized, symbol="AAPL"
):
    """Close Thursday holding `held` at `close`, then sync Friday holding `now` at `price`."""
    fake_portfolio.positions = held
    fake_quotes.quotes = {symbol: quote(symbol, close, close)}
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = now
    fake_portfolio.realized = {FRI: D(realized)}
    fake_quotes.quotes = {symbol: quote(symbol, price, close, ts=clock.now)}
    return await service.sync()


@pytest.mark.parametrize(
    "held,close,now,price,realized,expected",
    [
        pytest.param([position(qty="100", avg_cost="100")], "150", [], "151", "5100", "100",
                     id="sold-winner"),
        pytest.param([position(qty="100", avg_cost="100")], "50", [], "49", "-5100", "-100",
                     id="sold-loser"),
        pytest.param([position(avg_cost="90")], "100", [position(avg_cost="105")], "110", "150",
                     "100", id="round-trip"),
        pytest.param([position(avg_cost="90")], "100", [position(qty="15", avg_cost="100")],
                     "105", "0", "-25", id="added-at-a-loss"),
        pytest.param([position(avg_cost="90")], "100", [position(qty="6", avg_cost="90")],
                     "105", "60", "50", id="trimmed"),
        pytest.param([position(qty="-100", avg_cost="200")], "150", [], "149", "5100", "100",
                     id="covered-short-winner"),
        pytest.param([position(qty="-100", avg_cost="100")], "150", [], "151", "-5100", "-100",
                     id="covered-short-loser"),
    ],
)
async def test_day_pnl_identity(
    service, fake_portfolio, fake_quotes, clock, held, close, now, price, realized, expected
):
    v = await thursday_then_friday(
        service, fake_portfolio, fake_quotes, clock,
        held=held, close=close, now=now, price=price, realized=realized,
    )
    assert v.day_pnl == D(expected)
    assert v.day_pnl_complete is True
    assert v.realized_broker == D(realized)
    assert v.realized_today == v.day_pnl - v.open_day_pnl


async def test_added_shares_show_their_own_cost(service, fake_portfolio, fake_quotes, clock):
    v = await thursday_then_friday(
        service, fake_portfolio, fake_quotes, clock,
        held=[position(avg_cost="90")], close="100",
        now=[position(qty="15", avg_cost="100")], price="105", realized="0",
    )
    assert by_symbol(v, "AAPL").day_pnl == D("-25")
    assert v.open_day_pnl == D("-25") and v.realized_today == D("0")


async def test_added_to_short_uses_added_lot_cost(service, fake_portfolio, fake_quotes, clock):
    v = await thursday_then_friday(
        service, fake_portfolio, fake_quotes, clock,
        held=[position(qty="-10", avg_cost="110")], close="100",
        now=[position(qty="-15", avg_cost="108")], price="95", realized="0",
    )
    assert by_symbol(v, "AAPL").day_pnl == D("50") + D("5") * D("9")
    assert v.day_pnl == D("95")


async def test_sold_position_uses_a_fresh_prior_close_over_the_stored_one(
    service, fake_portfolio, fake_quotes, clock
):
    await service.sync()  # stored close 105
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = []
    fake_portfolio.realized = {FRI: D("150")}
    fake_quotes.quotes = {"AAPL": quote(price="106", prior_close="104", ts=clock.now)}
    assert (await service.sync()).day_pnl == D("150") - D("140")


async def test_sold_position_falls_back_to_the_stored_close(
    service, fake_portfolio, fake_quotes, clock
):
    await service.sync()  # stored close 105
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = []
    fake_portfolio.realized = {FRI: D("160")}
    fake_quotes.quotes = {}
    v = await service.sync()
    assert v.day_pnl == D("10") and v.day_pnl_complete is True


async def test_sold_position_with_no_close_anywhere_has_no_day_pnl(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.positions = [position(), position("XYZ", "7", "50")]
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position()]
    fake_portfolio.realized = {FRI: D("30")}
    fake_quotes.quotes = {"AAPL": quote(prior_close="105", ts=clock.now)}
    v = await service.sync()
    assert v.day_pnl is None and v.day_pnl_complete is False
    assert v.realized_broker == D("30")


async def test_trimmed_symbol_with_no_close_has_no_day_pnl(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.positions = [position(), position("XYZ", "7", "50")]
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(), position("XYZ", "2", "50")]
    fake_quotes.quotes = {"AAPL": quote(prior_close="105", ts=clock.now)}
    assert (await service.sync()).day_pnl is None


async def test_unchanged_symbol_with_no_close_is_left_out(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.positions = [position(), position("XYZ", "7", "50")]
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(price="106", prior_close="105", ts=clock.now)}
    v = await service.sync()
    assert v.day_pnl == D("10") and v.day_pnl_complete is False


async def test_opened_today_with_no_price_does_not_blank_day_pnl(service, fake_portfolio):
    await service.sync()
    fake_portfolio.positions = [position(), position("NEW", "7", "50")]
    v = await service.sync()
    assert v.day_pnl == D("50") and v.open_day_pnl == D("50")
    assert v.unpriced_symbols == ["NEW"] and v.day_pnl_complete is False


async def test_symbol_unpriced_today_holds_at_its_close(service, fake_portfolio, fake_quotes, clock):
    fake_portfolio.positions = [position(), position("MSFT", "1", "100")]
    fake_quotes.quotes["MSFT"] = quote("MSFT", "100", "100")
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"MSFT": quote("MSFT", "101", "100", ts=clock.now)}
    v = await service.sync()
    assert v.unpriced_symbols == ["AAPL"] and v.day_pnl_complete is False
    assert v.day_pnl == D("1")  # no -$150 from AAPL's prior term alone


async def test_trim_with_no_quote_keeps_both_terms(service, fake_portfolio, fake_quotes, clock):
    fake_portfolio.positions = [position(qty="100", avg_cost="100"), position("MSFT", "1", "100")]
    fake_quotes.quotes = {"AAPL": quote(price="150"), "MSFT": quote("MSFT", "100", "100")}
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(qty="10", avg_cost="100"), position("MSFT", "1", "100")]
    fake_portfolio.realized = {FRI: D("4590")}
    fake_quotes.quotes = {"MSFT": quote("MSFT", "100", "100", ts=clock.now)}
    v = await service.sync()
    assert v.day_pnl == D("90") and v.day_pnl_complete is False


async def test_first_run_with_realized_is_incomplete(service, fake_portfolio):
    fake_portfolio.realized = {THU: D("25")}
    v = await service.sync()
    assert v.day_pnl == D("75") and v.day_pnl_complete is False
    assert v.baseline_approximate is False


async def test_first_run_goes_incomplete_when_realized_arrives(service, fake_portfolio):
    assert (await service.sync()).day_pnl_complete is True
    fake_portfolio.realized = {THU: D("25")}
    assert (await service.sync()).day_pnl_complete is False


# --- failures ----------------------------------------------------------------------------


async def test_robinhood_down_keeps_last_view(service, fake_portfolio):
    good = await service.sync()
    fake_portfolio.fail_with(AuthExpired("x"))
    v = await service.sync()
    assert v.equity == good.equity and v.synced_at == good.synced_at
    assert v.day_pnl == good.day_pnl and v.positions == good.positions


@pytest.mark.parametrize(
    "error,state",
    [
        (AuthExpired("x"), "reauth"),
        (ProviderError("x"), "down"),
        (ToolNotAllowed("x"), "down"),
    ],
)
async def test_robinhood_failures_record_status(service, fake_portfolio, status, clock, error, state):
    good = await service.sync()
    clock.now += timedelta(seconds=5)
    fake_portfolio.fail_with(error)
    v = await service.sync()
    assert v.synced_at == good.synced_at
    assert status.snapshot()["robinhood"].state == state


async def test_alpaca_down_keeps_last_view(service, fake_quotes, status, clock):
    good = await service.sync()
    clock.now += timedelta(seconds=5)
    fake_quotes.fail_with(ProviderError("x"))
    v = await service.sync()
    assert v.synced_at == good.synced_at and v.equity == good.equity
    assert status.snapshot()["alpaca"].state == "down"
    assert status.snapshot()["robinhood"].state == "live"


async def test_both_sources_report_live(service, status):
    await service.sync()
    assert status.snapshot()["alpaca"].state == "live"
    assert status.snapshot()["robinhood"].state == "live"


async def test_first_sync_failure_has_no_numbers_and_no_baseline(service, fake_portfolio, engine):
    fake_portfolio.fail_with(ProviderError("x"))
    v = await service.sync()
    assert v.equity is None and v.day_pnl is None and v.synced_at is None
    assert v.positions == []
    assert count_baselines(engine) == 0


async def test_alpaca_failure_takes_no_baseline(service, fake_quotes, engine):
    fake_quotes.fail_with(ProviderError("x"))
    await service.sync()
    assert count_baselines(engine) == 0


async def test_no_accounts_is_a_failed_sync_not_zero_equity(service, fake_portfolio, status):
    good = await service.sync()
    fake_portfolio.accounts = []
    v = await service.sync()
    assert v.equity == good.equity
    assert status.snapshot()["robinhood"].state == "down"


async def test_realized_failure_keeps_last_realized_and_marks_stale(
    service, fake_portfolio, fake_quotes, status, clock
):
    fake_portfolio.realized = {THU: D("25")}
    await service.sync()
    clock.now += timedelta(seconds=5)
    fake_quotes.quotes = {"AAPL": quote(price="106", ts=clock.now)}
    fake_portfolio.fail_realized_with(ProviderError("x"))
    v = await service.sync()
    assert v.realized_today == D("25")
    assert v.open_day_pnl == D("60")
    assert v.day_pnl == D("85")
    assert v.is_stale is True
    assert service.view().is_stale is True
    assert status.snapshot()["robinhood"].state == "down"


async def test_sale_while_realized_is_down_has_no_day_pnl(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.positions = [position(qty="100", avg_cost="100")]
    fake_quotes.quotes = {"AAPL": quote(price="150", prior_close="150")}
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(price="151", prior_close="150", ts=clock.now)}
    assert (await service.sync()).day_pnl == D("100")
    fake_portfolio.fail_realized_with(ProviderError("x"), FRI)
    fake_portfolio.positions = [position(qty="10", avg_cost="100")]
    v = await service.sync()
    assert v.day_pnl is None and v.day_pnl_pct is None and v.realized_today is None
    assert v.realized_broker == D("0") and v.day_pnl_complete is False
    fake_portfolio.fail_realized_with(None)
    fake_portfolio.realized = {FRI: D("4590")}
    assert (await service.sync()).day_pnl == D("100")


async def test_lots_changed_while_down_stays_unknown_across_a_restart(
    make_service, fake_portfolio
):
    await make_service().sync()
    fake_portfolio.fail_realized_with(ProviderError("x"))
    fake_portfolio.positions = [position(qty="4")]
    await make_service().sync()
    v = await make_service().sync()
    assert v.day_pnl is None and v.realized_broker == D("0")


async def test_realized_recovery_clears_stale(service, fake_portfolio, status):
    await service.sync()
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    fake_portfolio.fail_realized_with(None)
    assert (await service.sync()).is_stale is False
    assert status.snapshot()["robinhood"].state == "live"


async def test_realized_unknown_on_first_sync_is_not_zero(service, fake_portfolio, engine):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    v = await service.sync()
    assert v.realized_today is None and v.day_pnl is None and v.day_pnl_pct is None
    assert v.open_day_pnl == D("50") and v.is_stale is True
    assert count_baselines(engine) == 1


async def test_realized_is_not_carried_into_the_next_day(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.realized = {THU: D("25")}
    await service.sync()
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    fake_portfolio.fail_realized_with(ProviderError("x"))
    assert (await service.sync()).realized_today is None


async def test_realized_uses_the_new_york_day(service, fake_portfolio, fake_quotes, clock):
    clock.now = datetime(2026, 11, 6, 1, 0, tzinfo=UTC)  # 8pm Thursday in New York
    fake_portfolio.realized = {THU: D("25"), FRI: D("99")}
    assert (await service.sync()).realized_today == D("25")


# --- baselines and restarts --------------------------------------------------------------


async def test_baseline_survives_restart(engine, fakes):
    a = PortfolioService(engine, *fakes)
    await a.sync()
    b = PortfolioService(engine, *fakes)
    await b.sync()
    assert count_baselines(engine) == 1


async def test_restart_keeps_baseline_equity_and_prior_quantities(
    make_service, fake_portfolio, engine
):
    await make_service().sync()
    fake_portfolio.add_cash(D("100000"))
    fake_portfolio.positions = [position(qty="15", avg_cost="100")]
    v = await make_service().sync()
    assert v.open_day_pnl == D("-25")
    assert v.day_pnl_pct == D("-25") / D("100000") * 100


async def test_restart_restores_last_view_when_providers_are_down(make_service, fake_portfolio):
    fake_portfolio.realized = {THU: D("25")}
    good = await make_service().sync()
    fake_portfolio.fail_with(AuthExpired("x"))
    restarted = make_service()
    assert restarted.view() == good
    assert (await restarted.sync()) == good


async def test_first_run_treats_positions_as_held_overnight(service):
    v = await service.sync()
    assert by_symbol(v, "AAPL").day_pnl == D("50")  # from prior close, not from the $90 cost


async def test_position_opened_after_the_baseline_uses_cost(service, fake_portfolio, fake_quotes):
    await service.sync()
    fake_portfolio.positions = [position(), position("MSFT", "10", "102")]
    fake_quotes.quotes["MSFT"] = quote("MSFT", "105", "100")
    assert by_symbol(await service.sync(), "MSFT").day_pnl == D("30")


async def test_next_day_prior_quantities_come_from_closing_state(
    service, fake_portfolio, fake_quotes, clock, engine
):
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {
        "AAPL": quote(ts=clock.now),
        "MSFT": quote("MSFT", "105", "100", ts=clock.now),
    }
    fake_portfolio.positions = [position(), position("MSFT", "10", "102")]
    v = await service.sync()
    assert by_symbol(v, "AAPL").day_pnl == D("50")
    assert by_symbol(v, "MSFT").day_pnl == D("30")
    assert count_baselines(engine) == 2


async def test_next_day_baseline_uses_that_days_first_equity(
    service, fake_portfolio, fake_quotes, clock
):
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    fake_portfolio.accounts = [account(equity="50000")]
    assert (await service.sync()).day_pnl_pct == D("50") / D("50000") * 100


# --- close_day ---------------------------------------------------------------------------


async def test_close_day_records_the_day(service, fake_portfolio, engine):
    fake_portfolio.realized = {THU: D("25")}
    await service.sync()
    service.close_day(THU)
    with session_scope(engine) as s:
        row = s.get(DailyPnl, THU)
        assert row.pnl == D("75")
        assert row.pct == D("75") / D("100000") * 100
        assert row.equity_start == D("100000")


async def test_close_day_twice_keeps_one_row_with_the_latest_numbers(
    service, fake_quotes, engine, clock
):
    await service.sync()
    service.close_day(THU)
    clock.now += timedelta(seconds=30)
    fake_quotes.quotes = {"AAPL": quote(price="106", ts=clock.now)}
    await service.sync()
    service.close_day(THU)
    assert count(engine, DailyPnl) == 1
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).pnl == D("60")
        closes = s.scalars(select(HoldingsSnapshot).where(HoldingsSnapshot.kind == "close"))
        assert len(closes.all()) == 1


async def test_close_day_without_a_sync_that_day_writes_nothing(service, engine):
    service.close_day(THU)
    assert count(engine, DailyPnl) == 0


async def test_close_day_after_a_failed_day_writes_nothing(service, fake_portfolio, engine):
    fake_portfolio.fail_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    assert count(engine, DailyPnl) == 0 and count(engine, HoldingsSnapshot) == 0


async def test_close_day_on_a_non_trading_day_writes_nothing(service, engine, clock):
    await service.sync()
    clock.now = SAT_NOON_ET
    service.close_day(date(2026, 11, 7))
    assert count(engine, DailyPnl) == 0


async def test_close_day_with_unknown_realized_still_stores_closing_quantities(
    service, fake_portfolio, fake_quotes, clock, engine
):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    assert count(engine, DailyPnl) == 0
    fake_portfolio.fail_realized_with(None)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    fake_portfolio.positions = [position(qty="15", avg_cost="100")]
    assert by_symbol(await service.sync(), "AAPL").day_pnl == D("-25")


async def test_close_day_holds_back_the_result_while_realized_fails(
    service, fake_portfolio, engine
):
    fake_portfolio.realized = {THU: D("25")}
    await service.sync()
    fake_portfolio.fail_realized_with(ProviderError("x"))
    v = await service.sync()
    assert v.realized_failed is True and v.realized_today == D("25")
    service.close_day(THU)
    assert count(engine, DailyPnl) == 0


async def test_held_back_close_finishes_on_the_next_good_read(
    service, fake_portfolio, fake_quotes, engine, clock
):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    await service.sync()
    assert count(engine, DailyPnl) == 0  # still failing
    fake_portfolio.fail_realized_with(None)
    fake_portfolio.realized = {THU: D("20"), FRI: D("7")}
    await service.sync()
    with session_scope(engine) as s:
        row = s.get(DailyPnl, THU)
        assert row.pnl == D("70") and row.equity_start == D("100000")
        kinds = s.scalars(select(HoldingsSnapshot.kind).where(HoldingsSnapshot.kind != "sync"))
        assert kinds.all() == ["close"]


async def test_held_back_close_finishes_on_a_weekend(service, fake_portfolio, engine, clock):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    clock.now = SAT_NOON_ET
    fake_portfolio.fail_realized_with(None)
    fake_portfolio.realized = {THU: D("0")}
    await service.sync()
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).pnl == D("50")


async def test_reclose_while_failing_keeps_the_good_row_flagged(
    service, fake_portfolio, engine, clock
):
    clock.now = THU_LAST_SYNC
    await service.sync()
    service.close_day(THU)
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    with session_scope(engine) as s:
        row = s.get(DailyPnl, THU)
        assert row.pnl == D("50") and row.complete is False
    fake_portfolio.fail_realized_with(None)
    await service.sync()
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).complete is True


def during_the_retry_read(fake_portfolio, engine, monkeypatch, change):
    """Run change on the sync's second realized read: the first is today's, the next the retry's."""
    real = fake_portfolio.get_realized_pnl
    reads = []

    async def read(day):
        reads.append(day)
        if len(reads) == 2:
            with session_scope(engine) as s:
                change(s)
        return await real(day)

    monkeypatch.setattr(fake_portfolio, "get_realized_pnl", read)


async def test_pending_row_gone_during_the_retry_is_skipped(
    service, fake_portfolio, engine, monkeypatch
):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    fake_portfolio.fail_realized_with(None)

    def delete_row(s):
        s.execute(delete(HoldingsSnapshot).where(HoldingsSnapshot.kind == "close_pending"))

    during_the_retry_read(fake_portfolio, engine, monkeypatch, delete_row)
    assert (await service.sync()).equity == D("100000")
    assert count(engine, DailyPnl) == 0


async def test_pending_row_already_closed_during_the_retry_is_skipped(
    service, fake_portfolio, engine, monkeypatch
):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    fake_portfolio.fail_realized_with(None)

    def finish_row(s):
        pending = select(HoldingsSnapshot).where(HoldingsSnapshot.kind == "close_pending")
        s.scalars(pending).one().kind = "close"

    during_the_retry_read(fake_portfolio, engine, monkeypatch, finish_row)
    await service.sync()
    assert count(engine, DailyPnl) == 0


async def test_incomplete_day_is_recorded_as_incomplete(service, fake_portfolio, engine):
    fake_portfolio.positions = [position(), position("XYZ", "7", "50")]
    await service.sync()
    service.close_day(THU)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).complete is False


async def test_complete_day_is_recorded_as_complete(service, engine, clock):
    clock.now = THU_LAST_SYNC
    await service.sync()
    service.close_day(THU)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).complete is True


@pytest.mark.parametrize(
    "last_sync,complete",
    [
        pytest.param(THU_LAST_SYNC, True, id="at-the-limit"),
        pytest.param(THU_LAST_SYNC - timedelta(seconds=1), False, id="just-before-the-limit"),
        pytest.param(datetime(2026, 11, 27, 17, 59, tzinfo=UTC), True, id="half-day-at-limit"),
        pytest.param(datetime(2026, 11, 27, 17, 58, tzinfo=UTC), False, id="half-day-early"),
    ],
)
async def test_day_is_complete_only_if_a_sync_reached_the_close(
    service, engine, clock, last_sync, complete
):
    clock.now = last_sync
    await service.sync()
    day = last_sync.date()
    service.close_day(day)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, day).complete is complete


async def test_catch_up_from_an_early_sync_is_incomplete(service, fake_quotes, clock, engine):
    await service.sync()  # 10am; the stock then falls and close_day never runs
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(price="85", prior_close="85", ts=clock.now)}
    await service.sync()
    with session_scope(engine) as s:
        row = s.get(DailyPnl, THU)
        assert row.pnl == D("50") and row.complete is False


async def test_held_back_close_from_an_early_sync_stays_incomplete(
    service, fake_portfolio, engine
):
    await service.sync()
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    fake_portfolio.fail_realized_with(None)
    await service.sync()
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).complete is False


async def test_figure_never_matched_to_the_lots_flags_both_days(
    make_service, fake_portfolio, fake_quotes, clock, engine
):
    service = make_service()
    clock.now = THU_LAST_SYNC
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    await service.sync()
    fake_portfolio.fail_realized_with(None)
    v = await service.sync()
    assert v.baseline_approximate is True and v.day_pnl_complete is False
    assert v.day_pnl == D("50")
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).complete is False
        assert json.loads(s.get(DailyBaseline, FRI).positions_json)["basis"] == "approximate"
    assert make_service().view().baseline_approximate is True


async def test_saved_figure_that_matched_flags_neither_day(
    service, fake_portfolio, fake_quotes, clock, engine
):
    clock.now = THU_LAST_SYNC
    await service.sync()
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    fake_portfolio.fail_realized_with(None)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    v = await service.sync()
    assert v.baseline_approximate is False and v.day_pnl_complete is True
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).complete is True


# --- missed close_day --------------------------------------------------------------------


async def test_missed_close_is_caught_up_from_that_days_last_sync(
    service, fake_portfolio, fake_quotes, clock, engine
):
    await service.sync()  # Thursday; close_day never runs
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(), position("MSFT", "10", "102")]
    fake_quotes.quotes = {
        "AAPL": quote(ts=clock.now),
        "MSFT": quote("MSFT", "105", "100", ts=clock.now),
    }
    v = await service.sync()
    assert by_symbol(v, "MSFT").day_pnl == D("30")
    assert v.baseline_approximate is False and v.day_pnl_complete is True
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).pnl == D("50")


async def test_catch_up_runs_once(service, fake_quotes, clock, engine):
    await service.sync()
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    await service.sync()
    await service.sync()
    assert count(engine, DailyPnl) == 1


async def test_catch_up_with_failing_realized_holds_the_result_back(
    service, fake_portfolio, fake_quotes, clock, engine
):
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    await service.sync()
    assert count(engine, DailyPnl) == 0
    fake_portfolio.fail_realized_with(None)
    await service.sync()
    assert count(engine, DailyPnl) == 1


async def test_session_with_no_sync_at_all_gives_an_approximate_baseline(
    make_service, fake_portfolio, fake_quotes, clock, engine
):
    clock.now = WED_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    service = make_service()
    await service.sync()
    service.close_day(WED)
    clock.now = FRI_10AM_ET  # Thursday was missed entirely
    fake_portfolio.positions = [position(), position("MSFT", "10", "102")]
    fake_quotes.quotes = {
        "AAPL": quote(ts=clock.now),
        "MSFT": quote("MSFT", "105", "100", ts=clock.now),
    }
    v = await service.sync()
    assert v.baseline_approximate is True and v.day_pnl_complete is False
    assert by_symbol(v, "AAPL").day_pnl == D("50")
    assert make_service().view() == v
    again = await make_service().sync()
    assert again.baseline_approximate is True and again.day_pnl_complete is False
    service.close_day(FRI)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, FRI).complete is False


# --- sales the app never saw -------------------------------------------------------------


async def hold_through_thursday(service, fake_portfolio, fake_quotes, avg_cost="100", close="150"):
    fake_portfolio.positions = [position(qty="100", avg_cost=avg_cost)]
    fake_quotes.quotes = {"AAPL": quote(price=close, prior_close=close)}
    return await service.sync()


def sold_by_friday(fake_portfolio, fake_quotes, clock, realized, close="150"):
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = []
    fake_portfolio.realized = realized
    fake_quotes.quotes = {"AAPL": quote(price=close, prior_close=close, ts=clock.now)}


MON_10AM_ET = FRI_10AM_ET + timedelta(days=3)


async def sold_friday_with_an_empty_reply(service, fake_portfolio, fake_quotes, clock):
    """100 shares at cost 150, prior close 198, sold Friday. True day +200, broker realized 5000."""
    await hold_through_thursday(service, fake_portfolio, fake_quotes, "150", "198")
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {}, close="198")
    return await service.sync()


async def test_sale_day_with_an_empty_reply_is_unknown_not_a_loss(
    service, fake_portfolio, fake_quotes, clock
):
    v = await sold_friday_with_an_empty_reply(service, fake_portfolio, fake_quotes, clock)
    assert v.day_pnl is None and v.day_pnl_pct is None and v.realized_today is None
    assert v.day_pnl_complete is False and v.realized_failed is True


async def test_sale_day_recovers_on_a_real_read(service, fake_portfolio, fake_quotes, clock):
    await sold_friday_with_an_empty_reply(service, fake_portfolio, fake_quotes, clock)
    fake_portfolio.realized = {FRI: D("5000")}
    v = await service.sync()
    assert v.day_pnl == D("200") and v.day_pnl_complete is True


async def test_empty_reply_does_not_replace_a_good_read_after_a_sale(
    service, fake_portfolio, fake_quotes, clock
):
    await sold_friday_with_an_empty_reply(service, fake_portfolio, fake_quotes, clock)
    fake_portfolio.realized = {FRI: D("5000")}
    await service.sync()
    fake_portfolio.realized = {}
    assert (await service.sync()).day_pnl == D("200")


async def test_partial_sale_with_an_empty_reply_is_unknown(
    service, fake_portfolio, fake_quotes, clock
):
    await hold_through_thursday(service, fake_portfolio, fake_quotes, "150", "198")
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {}, close="198")
    fake_portfolio.positions = [position(qty="40", avg_cost="150")]
    assert (await service.sync()).day_pnl is None


async def test_sale_day_with_an_empty_reply_records_no_result_until_read(
    service, fake_portfolio, fake_quotes, clock, engine
):
    await sold_friday_with_an_empty_reply(service, fake_portfolio, fake_quotes, clock)
    service.close_day(FRI)
    await service.sync()  # still empty, still Friday
    with session_scope(engine) as s:
        assert s.get(DailyPnl, FRI) is None
    fake_portfolio.realized = {FRI: D("5000")}
    await service.sync()
    with session_scope(engine) as s:
        assert s.get(DailyPnl, FRI).pnl == D("200")


async def test_empty_sale_day_gives_way_at_the_next_session_with_no_false_loss(
    service, fake_portfolio, fake_quotes, clock, engine
):
    await sold_friday_with_an_empty_reply(service, fake_portfolio, fake_quotes, clock)
    service.close_day(FRI)
    clock.now = MON_10AM_ET
    fake_quotes.quotes = {}
    v = await service.sync()
    with session_scope(engine) as s:
        assert s.get(DailyPnl, FRI) is None  # unknown, never -4800
    assert v.day_pnl == D("0") and v.baseline_approximate is True  # Monday is not held up


async def test_empty_re_read_leaves_carry_unread(service, fake_portfolio, fake_quotes, clock):
    fake_portfolio.realized = {THU: D("5000")}
    await hold_through_thursday(service, fake_portfolio, fake_quotes, "150", "198")
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(price="200", prior_close="198", ts=clock.now)}
    fake_portfolio.realized = {}
    v = await service.sync()
    assert v.day_pnl is None and v.day_pnl_complete is False
    fake_portfolio.realized = {THU: D("5000")}
    v = await service.sync()
    assert v.day_pnl == D("200") and v.day_pnl_complete is True


async def test_no_sale_day_with_zero_realized_is_known(service, fake_portfolio, fake_quotes, clock):
    await hold_through_thursday(service, fake_portfolio, fake_quotes, "150", "198")
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(price="200", prior_close="198", ts=clock.now)}
    v = await service.sync()
    assert v.day_pnl == D("200") and v.day_pnl_complete is True
    assert v.realized_failed is False


async def test_buying_more_with_zero_realized_is_known(service, fake_portfolio, fake_quotes, clock):
    await hold_through_thursday(service, fake_portfolio, fake_quotes, "150", "198")
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(qty="110", avg_cost="155")]
    fake_quotes.quotes = {"AAPL": quote(price="200", prior_close="198", ts=clock.now)}
    assert (await service.sync()).day_pnl_complete is True


@pytest.mark.parametrize(
    "avg_cost,gain",
    [pytest.param("100", "5000", id="winner"), pytest.param("200", "-5000", id="loser")],
)
async def test_sale_after_the_close_is_not_a_false_day_pnl(
    service, fake_portfolio, fake_quotes, clock, avg_cost, gain
):
    await hold_through_thursday(service, fake_portfolio, fake_quotes, avg_cost)
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D(gain)})
    v = await service.sync()
    assert v.day_pnl == D("0") and v.day_pnl_complete is True
    assert v.realized_today == D("0") and v.realized_broker == D("0")


async def test_phone_sale_before_a_missed_close_is_not_a_false_day_pnl(
    service, fake_portfolio, fake_quotes, clock
):
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5000")})
    assert (await service.sync()).day_pnl == D("0")


async def test_carry_is_only_what_arrived_after_the_saved_figure(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.realized = {THU: D("70")}
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5070")})
    assert (await service.sync()).day_pnl == D("0")


async def test_sale_in_a_session_the_app_missed_is_carried(
    make_service, fake_portfolio, fake_quotes, clock
):
    clock.now = WED_10AM_ET
    service = make_service()
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    service.close_day(WED)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5000")})
    v = await service.sync()
    assert v.day_pnl == D("0") and v.baseline_approximate is True


async def test_carry_reads_trading_days_only(service, fake_portfolio, fake_quotes, clock):
    clock.now = THU_10AM_ET
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    service.close_day(THU)
    clock.now = datetime(2026, 11, 9, 15, 0, tzinfo=UTC)  # Monday; Friday missed
    fake_quotes.quotes = {"AAPL": quote(price="150", prior_close="150", ts=clock.now)}
    fake_portfolio.realized_days.clear()
    await service.sync()
    assert set(fake_portfolio.realized_days) == {THU, FRI, date(2026, 11, 9)}


async def test_carry_survives_a_restart_and_is_read_once(
    make_service, fake_portfolio, fake_quotes, clock, engine
):
    service = make_service()
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5000")})
    await service.sync()
    with session_scope(engine) as s:
        assert json.loads(s.get(DailyBaseline, FRI).positions_json)["carry"] == "5000"
    fake_portfolio.realized = {}  # a later read must not change the stored carry
    fake_portfolio.realized_days.clear()
    assert (await make_service().sync()).day_pnl == D("0")
    assert fake_portfolio.realized_days == [FRI]


async def test_failed_carry_read_leaves_day_pnl_unknown_then_retries(
    service, fake_portfolio, fake_quotes, clock, status, engine
):
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5000")})
    fake_portfolio.fail_realized_with(ProviderError("x"), THU)
    v = await service.sync()
    assert v.day_pnl is None and v.day_pnl_complete is False and v.realized_failed is True
    assert v.realized_broker == D("0")
    assert status.snapshot()["robinhood"].state == "down"
    service.close_day(FRI)
    assert count(engine, DailyPnl) == 1  # Thursday only
    fake_portfolio.fail_realized_with(None)
    v = await service.sync()
    assert v.day_pnl == D("0") and v.day_pnl_complete is True and v.realized_failed is False
    with session_scope(engine) as s:
        assert s.get(DailyPnl, FRI).pnl == D("0")


async def test_recorded_day_includes_carry(service, fake_portfolio, fake_quotes, clock, engine):
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5000")})
    await service.sync()
    service.close_day(FRI)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, FRI).pnl == D("0")


async def test_close_after_a_good_read_keeps_that_figure_when_realized_drops_out(
    service, fake_portfolio, fake_quotes, clock, engine
):
    fake_portfolio.realized = {THU: D("70")}
    await hold_through_thursday(service, fake_portfolio, fake_quotes)
    fake_portfolio.fail_realized_with(ProviderError("x"))
    await service.sync()
    service.close_day(THU)
    sold_by_friday(fake_portfolio, fake_quotes, clock, {THU: D("5070")})
    fake_portfolio.fail_realized_with(None)
    assert (await service.sync()).day_pnl == D("0")
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).pnl == D("70")


# --- non-trading days --------------------------------------------------------------------


async def test_weekend_view_keeps_last_trading_day(
    service, fake_portfolio, fake_quotes, clock, engine
):
    fake_portfolio.realized = {FRI: D("25")}
    clock.now = FRI_10AM_ET
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now)}
    friday = await service.sync()
    clock.now = SAT_NOON_ET
    fake_quotes.quotes = {"AAPL": quote(price="105", prior_close="105", ts=FRI_10AM_ET)}
    v = await service.sync()
    assert v.day_pnl == friday.day_pnl and v.equity == friday.equity
    assert service.view().day_pnl == friday.day_pnl
    assert v.is_stale is False
    assert v.trading_day == FRI
    assert count_baselines(engine) == 1


async def test_weekend_sync_applies_fresh_balances_and_holdings(
    make_service, fake_portfolio, fake_quotes, clock, engine
):
    fake_portfolio.realized = {THU: D("25")}
    thursday = await make_service().sync()
    clock.now = SAT_NOON_ET
    fake_portfolio.accounts = [account(equity="120000", buying_power="25000")]
    fake_portfolio.positions = [position(), position("MSFT", "3", "200")]
    fake_quotes.quotes = {
        "AAPL": quote(price="105", prior_close="105", ts=FRI_10AM_ET),
        "MSFT": quote("MSFT", "210", "210", ts=FRI_10AM_ET),
    }
    v = await make_service().sync()
    assert v.equity == D("120000") and v.buying_power == D("25000")
    assert [p.symbol for p in v.positions] == ["AAPL", "MSFT"]
    assert by_symbol(v, "MSFT").market_value == D("630")
    assert v.synced_at == SAT_NOON_ET
    assert v.as_of == FRI_10AM_ET
    assert v.day_pnl == thursday.day_pnl and v.day_pnl_pct == thursday.day_pnl_pct
    assert v.realized_today == thursday.realized_today
    assert v.open_day_pnl == thursday.open_day_pnl
    assert v.day_pnl_complete == thursday.day_pnl_complete
    assert v.baseline_equity == D("100000") and v.trading_day == THU
    assert count_baselines(engine) == 1


async def test_weekend_sync_survives_a_restart(make_service, fake_portfolio, clock):
    await make_service().sync()
    clock.now = SAT_NOON_ET
    fake_portfolio.add_cash(D("20000"))
    await make_service().sync()
    assert make_service().view().equity == D("120000")
    assert make_service().view().synced_at == SAT_NOON_ET


async def test_weekend_sync_keeps_day_pnl_only_on_unchanged_rows(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.positions = [position(), position("MSFT", "2", "90")]
    fake_quotes.quotes["MSFT"] = quote("MSFT")
    thursday = await service.sync()
    clock.now = SAT_NOON_ET
    fake_portfolio.positions = [position(), position("MSFT", "5", "90"), position("NEW", "1", "90")]
    fake_quotes.quotes["NEW"] = quote("NEW")
    v = await service.sync()
    assert by_symbol(v, "AAPL").day_pnl == by_symbol(thursday, "AAPL").day_pnl
    assert by_symbol(v, "MSFT").day_pnl is None
    assert by_symbol(v, "NEW").day_pnl is None
    assert v.open_day_pnl == thursday.open_day_pnl


async def test_weekend_sync_leaves_the_closed_day_and_next_baseline_alone(
    service, fake_portfolio, fake_quotes, clock, engine, monkeypatch
):
    fake_portfolio.realized = {THU: D("25"), FRI: D("0")}
    await service.sync()
    clock.now = SAT_NOON_ET
    fake_portfolio.positions = []
    fake_portfolio.add_cash(D("20000"))
    fake_quotes.quotes = {"AAPL": quote(price="105", prior_close="105", ts=FRI_10AM_ET)}
    await service.sync()
    service.close_day(THU)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).pnl == D("75")
    clock.now = SAT_NOON_ET + timedelta(days=2) - timedelta(hours=2)  # Monday 10am
    asked = []
    read = fake_quotes.get_quotes

    async def spy(symbols):
        asked.extend(symbols)
        return await read(symbols)

    monkeypatch.setattr(fake_quotes, "get_quotes", spy)
    await service.sync()
    assert "AAPL" in asked  # still in Thursday's closing lots


async def test_failed_weekend_sync_changes_nothing(service, fake_portfolio, clock):
    thursday = await service.sync()
    clock.now = SAT_NOON_ET
    fake_portfolio.add_cash(D("20000"))
    fake_portfolio.fail_with(ProviderError("x"))
    v = await service.sync()
    assert v.equity == thursday.equity and v.synced_at == thursday.synced_at


async def test_first_run_on_a_weekend_has_unknown_day_pnl(service, saturday_clock, engine):
    v = await service.sync()
    assert v.equity == D("100000") and v.buying_power == D("5000")
    assert v.day_pnl is None and v.day_pnl_pct is None and v.realized_today is None
    assert v.open_day_pnl is None and v.day_pnl_complete is False
    assert v.positions[0].market_value == D("1050") and v.positions[0].day_pnl is None
    assert v.baseline_equity is None
    assert count_baselines(engine) == 0


async def test_flat_price_on_a_first_run_weekend_is_still_unknown(
    service, saturday_clock, fake_quotes
):
    fake_quotes.quotes = {"AAPL": quote(price="100")}
    v = await service.sync()
    assert v.day_pnl is None and v.day_pnl_pct is None and v.day_pnl_complete is False


async def test_second_weekend_sync_after_a_first_run_stays_unknown(
    service, saturday_clock, fake_portfolio
):
    await service.sync()
    saturday_clock.now += timedelta(days=1)
    fake_portfolio.add_cash(D("20000"))
    v = await service.sync()
    assert v.equity == D("120000") and v.day_pnl is None and v.open_day_pnl is None


async def test_first_session_after_a_first_run_weekend_takes_a_baseline(
    service, saturday_clock, fake_quotes, engine
):
    await service.sync()
    saturday_clock.now += timedelta(days=2) - timedelta(hours=2)  # Monday 10am
    fake_quotes.quotes = {"AAPL": quote(ts=saturday_clock.now)}
    v = await service.sync()
    assert v.day_pnl == D("50") and v.day_pnl_complete is True
    assert count_baselines(engine) == 1


async def test_holiday_writes_no_baseline(service, clock, engine):
    clock.now = THANKSGIVING_NOON_ET
    await service.sync()
    assert count_baselines(engine) == 0


async def test_weekend_failure_is_still_reported(service, fake_portfolio, status, clock):
    await service.sync()
    clock.now = SAT_NOON_ET
    fake_portfolio.fail_with(AuthExpired("x"))
    await service.sync()
    assert status.snapshot()["robinhood"].state == "reauth"


# --- staleness ---------------------------------------------------------------------------


async def test_stale_only_during_market_hours(service, saturday_clock):
    assert (await service.sync()).is_stale is False


async def test_fresh_during_market_hours(service):
    assert (await service.sync()).is_stale is False


async def test_old_quotes_with_a_fresh_sync_are_not_stale(service, fake_quotes, clock):
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now - timedelta(hours=2))}
    assert (await service.sync()).is_stale is False


async def test_exactly_at_the_limit_is_not_stale(service, clock):
    await service.sync()
    clock.now += timedelta(seconds=60)
    assert service.view().is_stale is False


async def test_one_quiet_symbol_does_not_make_the_view_stale(
    service, fake_portfolio, fake_quotes, clock
):
    fake_portfolio.positions = [position(), position("QUIET", "1", "10")]
    fake_quotes.quotes["QUIET"] = quote("QUIET", ts=clock.now - timedelta(hours=2))
    assert (await service.sync()).is_stale is False


async def test_view_goes_stale_as_the_sync_ages(service, clock):
    await service.sync()
    clock.now += timedelta(seconds=61)
    assert service.view().is_stale is True


async def test_failed_sync_goes_stale_once_old(service, fake_portfolio, clock):
    await service.sync()
    fake_portfolio.fail_with(ProviderError("x"))
    clock.now += timedelta(seconds=61)
    assert (await service.sync()).is_stale is True


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 11, 5, 14, 29, tzinfo=UTC),  # before the 9:30 open
        datetime(2026, 11, 5, 21, 0, tzinfo=UTC),  # the 4pm close
        THANKSGIVING_NOON_ET,
        datetime(2026, 11, 27, 18, 0, tzinfo=UTC),  # 1pm half-day close
        datetime(2026, 11, 27, 19, 0, tzinfo=UTC),  # 2pm on the half day
    ],
)
async def test_not_stale_outside_market_hours(service, fake_quotes, clock, now):
    clock.now = now
    fake_quotes.quotes = {"AAPL": quote(ts=now - timedelta(hours=3))}
    assert (await service.sync()).is_stale is False


async def test_half_day_is_stale_before_its_early_close(service, clock):
    clock.now = datetime(2026, 11, 27, 17, 58, tzinfo=UTC)
    await service.sync()
    clock.now += timedelta(seconds=61)
    assert service.view().is_stale is True


async def test_no_data_is_stale_only_while_the_market_is_open(service, clock):
    assert service.view().is_stale is True
    clock.now = SAT_NOON_ET
    assert service.view().is_stale is False


async def test_all_cash_account_is_not_stale(service, fake_portfolio, clock):
    fake_portfolio.positions = []
    fake_portfolio.accounts = [
        AccountSnapshot("A1", D("100000"), D("5000"), clock.now)
    ]
    v = await service.sync()
    assert v.is_stale is False and v.open_day_pnl == D("0")


# --- view identity -----------------------------------------------------------------------


async def test_view_says_which_day_and_baseline(service, fake_portfolio):
    await service.sync()
    fake_portfolio.add_cash(D("5000"))
    v = await service.sync()
    assert v.trading_day == THU and v.baseline_equity == D("100000")


async def test_trading_day_is_the_last_session_on_a_weekend(service, saturday_clock):
    assert (await service.sync()).trading_day == FRI


async def test_empty_view_is_labelled_and_not_complete(service):
    v = service.view()
    assert v.trading_day == THU and v.baseline_equity is None
    assert v.day_pnl_complete is False and v.realized_failed is False


async def test_realized_failed_is_separate_from_stale(service, fake_portfolio, clock):
    clock.now = datetime(2026, 11, 5, 22, 0, tzinfo=UTC)  # after the close
    fake_portfolio.fail_realized_with(ProviderError("x"))
    v = await service.sync()
    assert v.realized_failed is True and v.is_stale is False
    assert v.day_pnl_complete is False


# --- storage -----------------------------------------------------------------------------


async def test_storage_keeps_decimals_as_strings_and_utc_times(service, fake_portfolio, engine):
    fake_portfolio.positions = [position(qty="0.123456", avg_cost="90.10")]
    v = await service.sync()
    with session_scope(engine) as s:
        baseline = s.get(DailyBaseline, THU)
        assert baseline.equity == D("100000")
        lot = json.loads(baseline.positions_json)["lots"][0]
        assert lot["qty"] == "0.123456" and lot["close"] == "100"
        assert lot["avg_cost"] == "90.10"
        snapshot = s.scalars(select(HoldingsSnapshot)).one()
        assert snapshot.ts == v.synced_at and snapshot.ts.tzinfo is not None
        stored = json.loads(snapshot.payload_json)
        assert stored["view"]["equity"] == "100000"
        assert stored["view"]["positions"][0]["qty"] == "0.123456"


# --- live ticks --------------------------------------------------------------------------


LATER = THU_10AM_ET + timedelta(seconds=5)


def tick(symbol="AAPL", price="110", ts=LATER, prior_close="100"):
    return Quote(symbol, D(price), D(prior_close), ts)


async def test_tick_reprices_and_advances_as_of_not_synced_at(service, clock):
    synced = await service.sync()
    clock.now = LATER
    assert service.apply_tick(tick()) is True
    view = service.view()
    assert view.day_pnl == D("100")
    assert by_symbol(view, "AAPL").price == D("110")
    assert view.as_of == LATER
    assert view.synced_at == synced.synced_at


async def test_tick_matches_a_sync_at_the_same_price_after_a_partial_sale(
    make_service, fake_portfolio, fake_quotes, clock
):
    """Same identity: carry, realized P&L and shares sold today all stay in the sum."""
    service = make_service()
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(qty="4")]
    fake_portfolio.realized[FRI] = D("120")
    fake_quotes.quotes["AAPL"] = quote(price="108", prior_close="104", ts=FRI_10AM_ET)
    await service.sync()

    at = FRI_10AM_ET + timedelta(seconds=5)
    clock.now = at
    assert service.apply_tick(tick(price="112", ts=at, prior_close="999")) is True
    ticked = service.view()

    fake_quotes.quotes["AAPL"] = quote(price="112", prior_close="104", ts=at)
    synced = await service.sync()
    assert ticked.day_pnl is not None
    assert replace(ticked, synced_at=None) == replace(synced, synced_at=None)


async def test_tick_keeps_the_prior_close_the_sync_read(service, clock):
    await service.sync()
    service.apply_tick(tick(prior_close="50"))
    assert service.view().day_pnl == D("100")


async def test_older_tick_is_ignored(service, fake_quotes, clock):
    fake_quotes.quotes["AAPL"] = quote(ts=LATER)
    await service.sync()
    assert service.apply_tick(tick(price="1", ts=THU_10AM_ET)) is False
    assert by_symbol(service.view(), "AAPL").price == D("105")


async def test_sync_cannot_overwrite_a_newer_tick(service, fake_quotes, clock):
    await service.sync()
    clock.now = LATER
    service.apply_tick(tick())
    view = await service.sync()  # the fake still returns 105 from before the tick
    assert by_symbol(view, "AAPL").price == D("110")
    assert view.as_of == LATER


async def test_tick_during_a_sync_survives_it(engine, fake_portfolio, status, clock):
    class TickMidFetch(FakeQuoteProvider):
        service = None

        async def get_quotes(self, symbols):
            result = await super().get_quotes(symbols)
            if self.service.view().synced_at is not None:
                self.service.apply_tick(tick())
            return result

    quotes = TickMidFetch([quote()])
    service = PortfolioService(engine, fake_portfolio, quotes, status, Settings(), clock=clock)
    quotes.service = service
    await service.sync()
    view = await service.sync()
    assert by_symbol(view, "AAPL").price == D("110")


async def test_sync_newer_than_a_tick_wins(service, fake_quotes, clock):
    await service.sync()
    service.apply_tick(tick())
    fake_quotes.quotes["AAPL"] = quote(price="120", ts=LATER + timedelta(seconds=1))
    view = await service.sync()
    assert by_symbol(view, "AAPL").price == D("120")


async def test_tick_before_any_sync_does_nothing(service):
    assert service.apply_tick(tick()) is False
    assert service.view().equity is None


async def test_tick_for_a_symbol_not_held_changes_nothing(service):
    view = await service.sync()
    assert service.apply_tick(tick("SPY", ts=LATER)) is False
    assert service.view().as_of == view.as_of


async def test_tick_outside_market_hours_is_ignored(service):
    await service.sync()
    after_close = datetime(2026, 11, 5, 21, 30, tzinfo=UTC)
    assert service.apply_tick(tick(ts=after_close)) is False
    assert by_symbol(service.view(), "AAPL").price == D("105")


async def test_tick_cannot_reprice_an_earlier_days_view(service, clock):
    await service.sync()
    clock.now = FRI_10AM_ET
    assert service.apply_tick(tick(ts=FRI_10AM_ET)) is False
    assert by_symbol(service.view(), "AAPL").price == D("105")


async def test_yesterdays_tick_is_not_merged_into_todays_sync(service, fake_quotes, clock):
    await service.sync()
    service.apply_tick(tick(ts=LATER))
    clock.now = FRI_10AM_ET
    fake_quotes.quotes["AAPL"] = quote(price="106", prior_close="110", ts=THU_10AM_ET)
    view = await service.sync()
    assert by_symbol(view, "AAPL").price == D("106")


async def test_ticks_are_not_written_to_snapshots(service, engine):
    await service.sync()
    before = count(engine, HoldingsSnapshot)
    service.apply_tick(tick())
    assert count(engine, HoldingsSnapshot) == before


async def test_close_uses_the_last_sync_not_a_tick(service, engine, clock):
    await service.sync()
    service.apply_tick(tick())
    service.close_day(THU)
    with session_scope(engine) as s:
        assert s.get(DailyPnl, THU).pnl == D("50")


async def test_tick_needs_a_sync_after_a_restart(service, make_service):
    await service.sync()
    assert make_service().apply_tick(tick()) is False


async def test_last_sync_ok_reports_each_sync(service, fake_portfolio):
    await service.sync()
    assert service.last_sync_ok is True
    fake_portfolio.fail_with(ProviderError("down"))
    await service.sync()
    assert service.last_sync_ok is False


async def test_a_missing_price_is_logged_once_not_every_sync(
    service, fake_portfolio, fake_quotes, caplog, monkeypatch
):
    monkeypatch.setattr("mytrader.portfolio.service._logged_no_price", set())
    fake_portfolio.positions = [position(), position("MSFT", "1", "100")]
    fake_quotes.quotes = {"MSFT": quote("MSFT", "100", "100")}
    await service.sync()
    await service.sync()
    assert sum("No price for" in r.getMessage() for r in caplog.records) == 1


# --- ignored symbols --------------------------------------------------------------------------

IGNORING = Settings(market={"ignored_symbols": ["ZYNE^"]})


def with_zyne(fake_portfolio):
    fake_portfolio.positions = [position(), position("ZYNE^", qty="5", avg_cost="1")]


async def test_an_ignored_symbol_is_left_out_of_the_portfolio(engine, fake_portfolio, fake_quotes, status, clock):
    with_zyne(fake_portfolio)
    view = await PortfolioService(engine, fake_portfolio, fake_quotes, status, IGNORING, clock=clock).sync()
    assert [p.symbol for p in view.positions] == ["AAPL"] and view.unpriced_symbols == []


async def test_a_symbol_not_ignored_still_counts_as_unpriced(service, fake_portfolio):
    with_zyne(fake_portfolio)
    assert (await service.sync()).unpriced_symbols == ["ZYNE^"]


async def test_an_ignored_symbol_in_yesterdays_close_leaves_todays_pnl_complete(
    make_service, engine, fake_portfolio, fake_quotes, status, clock
):
    with_zyne(fake_portfolio)
    before = make_service()  # Thursday, before it was ignored
    await before.sync()
    before.close_day(THU)
    clock.now = FRI_10AM_ET
    service = PortfolioService(engine, fake_portfolio, fake_quotes, status, IGNORING, clock=clock)
    view = await service.sync()
    assert view.day_pnl is not None and view.day_pnl_complete and view.unpriced_symbols == []
    assert "ZYNE^" not in service._prior_symbols(FRI_10AM_ET.date())


def test_closed_day_lots_keep_the_last_sessions_move_not_the_gain_since_purchase():
    from mytrader.portfolio.service import PositionLot, _closed_day_rows

    fresh = PositionView("AAPL", D("2"), D("200"), D("100"), None, None, ["a"], "alpaca",
                         [PositionLot("a", D("2"), D("200"), D("90"), D("90"))])  # gain since purchase
    last = PositionView("AAPL", D("2"), D("200"), D("100"), D("4"), D("90"), ["a"], "alpaca",
                        [PositionLot("a", D("2"), D("200"), D("90"), D("90"))])  # an older, wrong lot figure
    row = _closed_day_rows([fresh], [last])[0]
    assert row.day_pnl == D("4") and row.by_account[0].day_pnl == D("4")
    assert _closed_day_rows([fresh], [])[0].by_account[0].day_pnl is None
