import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select

from mytrader.config import Settings
from mytrader.db import make_engine, session_scope
from mytrader.models import AccountSnapshot, Position, Quote
from mytrader.portfolio.service import PortfolioService
from mytrader.portfolio.tables import DailyBaseline, DailyPnl, HoldingsSnapshot
from mytrader.providers.base import AuthExpired, ProviderError
from mytrader.providers.fake import FakePortfolioProvider, FakeQuoteProvider
from mytrader.providers.robinhood_mcp import ToolNotAllowed
from mytrader.providers.status import StatusRegistry

UTC = timezone.utc
THU_10AM_ET = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)
FRI_10AM_ET = THU_10AM_ET + timedelta(days=1)
SAT_NOON_ET = datetime(2026, 11, 7, 17, 0, tzinfo=UTC)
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
    fake_portfolio.positions = [position(broker_price=D("103"))]
    fake_quotes.quotes = {}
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
    assert v.realized_today == D("25")
    assert v.day_pnl == D("75")
    assert v.day_pnl_pct == D("75") / D("100000") * 100


async def test_pct_uses_baseline_equity_not_current(service, fake_portfolio):
    await service.sync()
    fake_portfolio.add_cash(D("100000"))
    assert (await service.sync()).day_pnl_pct == D("50") / D("100000") * 100


async def test_zero_baseline_equity_gives_zero_pct(service, fake_portfolio):
    fake_portfolio.accounts = [account(equity="0")]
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


async def test_broker_price_uses_stored_close_for_day_pnl(service, fake_portfolio, fake_quotes, clock):
    await service.sync()
    service.close_day(THU)
    clock.now = FRI_10AM_ET
    fake_portfolio.positions = [position(broker_price=D("107"))]
    fake_quotes.quotes = {}
    assert by_symbol(await service.sync(), "AAPL").day_pnl == D("20")


async def test_no_price_is_left_out_not_zero(service, fake_portfolio, fake_quotes):
    fake_portfolio.positions = [position(), position("XYZ", "7", "50")]
    v = await service.sync()
    p = by_symbol(v, "XYZ")
    assert p.price_source == "none"
    assert p.price is None and p.market_value is None
    assert p.day_pnl is None and p.total_pnl is None
    assert v.open_day_pnl == D("50")
    assert v.equity == D("100000")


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
    fake_portfolio.positions = [position(qty="15", avg_cost="104")]
    v = await make_service().sync()
    assert v.open_day_pnl == D("55")
    assert v.day_pnl_pct == D("55") / D("100000") * 100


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
    fake_portfolio.positions = [position(qty="15", avg_cost="104")]
    assert by_symbol(await service.sync(), "AAPL").day_pnl == D("55")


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
    assert count_baselines(engine) == 1


async def test_first_run_on_a_weekend_writes_no_baseline(service, saturday_clock, engine):
    v = await service.sync()
    assert v.equity == D("100000") and v.day_pnl_pct == D("0")
    assert count_baselines(engine) == 0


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


async def test_old_quotes_are_stale_during_market_hours(service, fake_quotes, clock):
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now - timedelta(seconds=61))}
    assert (await service.sync()).is_stale is True


async def test_exactly_at_the_limit_is_not_stale(service, fake_quotes, clock):
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now - timedelta(seconds=60))}
    assert (await service.sync()).is_stale is False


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


async def test_half_day_is_stale_before_its_early_close(service, fake_quotes, clock):
    clock.now = datetime(2026, 11, 27, 17, 59, tzinfo=UTC)
    fake_quotes.quotes = {"AAPL": quote(ts=clock.now - timedelta(hours=3))}
    assert (await service.sync()).is_stale is True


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


# --- storage -----------------------------------------------------------------------------


async def test_storage_keeps_decimals_as_strings_and_utc_times(service, fake_portfolio, engine):
    fake_portfolio.positions = [position(qty="0.123456", avg_cost="90.10")]
    v = await service.sync()
    with session_scope(engine) as s:
        baseline = s.get(DailyBaseline, THU)
        assert baseline.equity == D("100000")
        lot = json.loads(baseline.positions_json)[0]
        assert lot["qty"] == "0.123456" and lot["close"] == "100"
        snapshot = s.scalars(select(HoldingsSnapshot)).one()
        assert snapshot.ts == v.synced_at and snapshot.ts.tzinfo is not None
        stored = json.loads(snapshot.payload_json)
        assert stored["view"]["equity"] == "100000"
        assert stored["view"]["positions"][0]["qty"] == "0.123456"
