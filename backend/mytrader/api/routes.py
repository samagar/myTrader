"""REST API. Replies go through to_json, so money is a string and unknown is null."""
import asyncio
from datetime import date, timedelta
from decimal import Decimal
import re
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from mytrader.api.serialize import to_json
from mytrader.config import SettingsRejected, public_settings
from mytrader.container import Container
from mytrader.db import session_scope
from mytrader.engine.signals import Signal
from mytrader.portfolio.calendar import NY
from mytrader.portfolio.tables import DailyBaseline
from mytrader.engine import harvest as harvest_mod
from mytrader.portfolio.accounts import mask
from mytrader.providers import yahoo_search
from mytrader.providers.base import ProviderError

router = APIRouter(prefix="/api")


def _container(request: Request) -> Container:
    return request.app.state.container


@router.get("/portfolio")
async def portfolio(request: Request) -> Any:
    return to_json(_container(request).portfolio.view())


@router.get("/goals")
async def goals(request: Request) -> Any:
    return to_json(_container(request).goals_view())


@router.get("/regime")
async def regime(request: Request) -> Any:
    return to_json(_container(request).regime.last)


INDEXES = (("SPY", "S&P 500"), ("QQQ", "Nasdaq 100"), ("DIA", "Dow"), ("IWM", "Russell 2000"), ("VIXY", "Volatility"))


@router.get("/markets")
async def markets(request: Request) -> Any:
    """One row of market index ETFs: price and change from the prior close."""
    container = _container(request)
    try:
        quotes = await container.quote_provider.get_quotes([s for s, _ in INDEXES])
    except ProviderError:
        quotes = {}
    rows = []
    for sym, name in INDEXES:
        q = quotes.get(sym)
        if q is None:
            continue
        change = (q.price - q.prior_close) / q.prior_close * 100 if q.prior_close else None
        rows.append({"symbol": sym, "name": name, "price": q.price, "change_pct": change})
    return to_json(rows)


@router.get("/status")
async def status(request: Request) -> Any:
    return to_json(_container(request).status_view())


@router.get("/ai/usage")
async def ai_usage(request: Request) -> Any:
    ledger = _container(request).ledger
    return {**to_json(ledger.totals()), "can_spend": ledger.can_spend()}


def _months_back(today: date, months: int) -> date:
    index = today.year * 12 + today.month - 1 - months
    year, month = divmod(index, 12)
    month += 1
    last = (date(year + (month == 12), month % 12 + 1, 1) - date(year, month, 1)).days
    return date(year, month, min(today.day, last))


@router.get("/equity-history")
async def equity_history(
    request: Request, range: Literal["1m", "3m", "ytd"] = Query("1m")
) -> Any:
    """Start-of-day account value per trading day. It includes deposits and withdrawals, so it
    is the account's value, not a measure of performance."""
    container = _container(request)
    today = container.clock().astimezone(NY).date()
    since = {"1m": _months_back(today, 1), "3m": _months_back(today, 3), "ytd": date(today.year, 1, 1)}[range]
    with session_scope(container.engine) as session:
        rows = session.execute(
            select(DailyBaseline.day, DailyBaseline.equity)
            .where(DailyBaseline.day >= since)
            .order_by(DailyBaseline.day)
        ).all()
    return [{"day": day.isoformat(), "equity": str(equity)} for day, equity in rows]


class Action(BaseModel):
    action: Literal["taken", "skipped"]


def _signal(container: Container, signal_id: int) -> Signal:
    signal = container.signals.get(signal_id)
    if signal is None:
        raise HTTPException(404, detail="No such signal.")
    return signal


@router.get("/signals")
async def signals(request: Request, state: Literal["open", "today"] = Query("today")) -> Any:
    store = _container(request).signals
    return to_json(store.open() if state == "open" else store.today())


@router.get("/signals/{signal_id}/bars")
async def signal_bars(request: Request, signal_id: int) -> Any:
    container = _container(request)
    return to_json(await container.signal_bars(_signal(container, signal_id)))


@router.post("/signals/{signal_id}/action")
async def signal_action(request: Request, signal_id: int, body: Action) -> Any:
    container = _container(request)
    _signal(container, signal_id)
    updated = container.signals.set_action(signal_id, body.action)
    if updated is None:
        raise HTTPException(409, detail="This signal has ended.")
    await container.publish("signals", "guard")
    return to_json(updated)


@router.post("/signals/{signal_id}/opinion")
async def signal_opinion(request: Request, signal_id: int) -> Any:
    container = _container(request)
    opinion = await container.opinion.review(_signal(container, signal_id), {}, auto=False)
    await container.publish("signals")
    return {"opinion": to_json(opinion)}


@router.get("/guard")
async def guard(request: Request) -> Any:
    return to_json(_container(request).guard_view())


@router.get("/in-play")
async def in_play(request: Request) -> Any:
    return to_json(_container(request).in_play_view())


@router.get("/record")
async def record(request: Request) -> Any:
    return to_json(_container(request).record_view())


@router.get("/settings")
async def read_settings(request: Request) -> Any:
    return to_json(public_settings(_container(request).settings))


@router.patch("/settings")
async def patch_settings(request: Request) -> Any:
    container = _container(request)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(422, detail="The body must be JSON.") from None
    try:
        container.update_settings(body)
    except SettingsRejected as exc:
        raise HTTPException(422, detail=exc.problems) from None
    await container.publish("goals")
    return to_json(public_settings(container.settings))


@router.post("/robinhood/reconnect")
async def reconnect(request: Request) -> Any:
    container = _container(request)
    command = container.reconnect()
    container.sync_soon()
    await container.publish("status")
    return {"command": command}


class WatchBody(BaseModel):
    symbol: str


@router.get("/watchlist")
async def watchlist(request: Request) -> Any:
    return _container(request).watchlist.symbols()


@router.post("/watchlist")
async def watch_add(request: Request, body: WatchBody) -> Any:
    container = _container(request)
    try:
        container.watchlist.add(body.symbol)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    if container.morning:
        container.morning.invalidate()
    return container.watchlist.symbols()


@router.delete("/watchlist/{symbol}")
async def watch_remove(request: Request, symbol: str) -> Any:
    container = _container(request)
    container.watchlist.remove(symbol)
    if container.morning:
        container.morning.invalidate()
    return container.watchlist.symbols()


@router.get("/morning")
async def morning(request: Request) -> Any:
    service = _container(request).morning
    if service is None:
        return {"as_of": None, "picks": [], "watchlist": [], "building": False}
    return to_json(service.view())


@router.get("/technicals/{symbol}")
async def technicals(request: Request, symbol: str) -> Any:
    service = _container(request).morning
    result = await service.technicals(symbol.upper()) if service else None
    if result is None:
        raise HTTPException(404, detail="Not enough price history for that symbol.")
    return to_json(result)


def _headline_json(h) -> dict:
    return {"id": h.id, "symbols": h.symbols, "title": h.title, "source": h.source, "url": h.url,
            "ts": h.ts, "catalyst": h.catalyst, "lean": h.lean, "summary": h.summary, "image": h.image}


NEWS_FEEDS = ("world", "us", "financial", "mine")


@router.get("/news")
async def news(request: Request, scope: Literal["watch", "trending"] | None = Query(None),
               feeds: str = Query("", max_length=40), top: int = Query(0, ge=0, le=10)) -> Any:
    """Headlines for the news drawer. `feeds` is any of world, us, financial and mine (comma
    separated), merged newest first and tagged with the feed each came from. The older `scope`
    still works: trending is financial, watch is mine. With `top`, each feed gives only its biggest
    stories of the last 24 hours instead (several outlets on it counts most), feed by feed."""
    container = _container(request)
    service = container.morning
    wanted = [f for f in feeds.split(",") if f in NEWS_FEEDS] or (["financial"] if scope == "trending" else ["mine"] if scope == "watch" else ["us", "financial"])
    wanted = list(dict.fromkeys(wanted))

    async def one(name: str) -> list[tuple[str, Any]]:
        if name == "financial":
            rows = [*(await service.trending() if service else []), *await container.general_news.get("business")]
        elif name == "mine":
            rows = await service.headlines() if service else []
        else:
            rows = await container.general_news.get(name)
        return [(name, h) for h in rows]

    if top:
        from mytrader.engine.news_rank import top_stories

        now = container.clock()
        parts = await asyncio.gather(*(one(n) for n in wanted))
        out, shown = [], []
        for name, part in zip(wanted, parts):
            best = top_stories([h for _, h in part], top, now, avoid=shown)  # a story shows under one tag only
            shown += best
            out += [{**_headline_json(h), "category": name} for h in best]
        return to_json(out)

    merged: dict[str, tuple[str, Any]] = {}
    for part in await asyncio.gather(*(one(n) for n in wanted)):
        for name, h in part:
            merged.setdefault(h.id, (name, h))
    ordered = sorted(merged.values(), key=lambda p: p[1].ts, reverse=True)[:60]
    return to_json([{**_headline_json(h), "category": name} for name, h in ordered])


@router.get("/chart/{symbol}")
async def chart(request: Request, symbol: str, span: Literal["1D", "5D", "1M", "6M", "1Y"] = "1D") -> Any:
    """Candles for one stock: minutes for a day or week, daily bars for longer."""
    container = _container(request)
    symbol = symbol.upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,8}", symbol):
        raise HTTPException(422, detail="That doesn't look like a ticker.")
    engine = container.signal_engine
    bars = await engine.chart_candles(symbol, span, container.clock()) if engine is not None and not container.demo else []
    return to_json({"symbol": symbol, "span": span, "candles": [
        {"t": int(b.ts.timestamp()), "o": b.open, "h": b.high, "l": b.low, "c": b.close, "v": b.volume} for b in bars]})


@router.get("/calendar")
async def calendar(request: Request, days: int = Query(7, ge=1, le=30)) -> Any:
    """The next few IPOs, earnings and market-wide events. Your own stocks come first among earnings."""
    container = _container(request)
    mine = [*container.held_symbols(), *container.watchlist.symbols()]
    return to_json(await container.calendar.upcoming(mine, days))


@router.get("/news/search")
async def news_search(request: Request, q: str = Query("", max_length=60), symbol: str | None = Query(None, max_length=6),
                      days: int = Query(90, ge=1, le=90)) -> Any:
    """Search every headline kept (90 days)."""
    return to_json(_container(request).news_store.search(q, symbol, days))


@router.get("/search")
async def search_tickers(q: str = Query("", max_length=30)) -> Any:
    return await yahoo_search.search(q)


@router.get("/symbol/{symbol}")
async def symbol_info(request: Request, symbol: str) -> Any:
    """Basic facts for any ticker, and the full analysis when we have it."""
    container = _container(request)
    symbol = symbol.upper()
    facts = await yahoo_search.info(symbol)
    if facts is None:
        raise HTTPException(404, detail="No such ticker.")
    service = container.morning
    tech = news_rows = None
    analysed = None
    if service is not None:
        # A data source that cannot handle this ticker must not hide the basic facts we do have.
        try:
            tech = await service.technicals(symbol)
        except ProviderError:
            tech = None
        try:
            news_rows = await service.symbol_headlines(symbol)
        except ProviderError:
            news_rows = None
        analysed = service.analysed(symbol)
    return to_json({
        "info": facts,
        "technicals": tech,
        "analysis": analysed,
        "news": [_headline_json(h) for h in (news_rows or [])[:5]],
        "watching": symbol in container.watchlist.symbols(),
    })


@router.get("/symbol/{symbol}/live")
async def symbol_live(request: Request, symbol: str) -> Any:
    """Trade now check for any ticker: live bars against each day-trade rule."""
    container = _container(request)
    engine = container.signal_engine
    if engine is None:
        raise HTTPException(503, detail="Live checks aren't available right now.")
    symbol = symbol.upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,8}", symbol):
        raise HTTPException(422, detail="That doesn't look like a ticker.")
    return to_json(await engine.live_check(symbol, container.clock()))


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatBody(BaseModel):
    symbol: str | None = Field(None, max_length=12)
    signal_id: int | None = None
    messages: list[ChatTurn] = Field(max_length=40)


def _pct(part: Decimal | None, base: Decimal | None) -> Decimal | None:
    if part is None or base is None or base == 0:
        return None
    return (part / abs(base) * 100).quantize(Decimal("0.01"))


async def _chat_context(container) -> dict[str, Any]:
    """What Sonnet may see about your trading. Real positions are symbol, direction and percent
    only: never account numbers, dollar amounts or share counts."""
    ctx: dict[str, Any] = {}
    try:
        paper = to_json(await _paper_view(container))
        ctx["practice_account"] = {
            "note": "pretend money kept inside this app",
            "start_balance": paper["start_balance"], "equity": paper["equity"],
            "open_trades": [{k: t[k] for k in ("symbol", "side", "style", "entry", "stop", "target", "pnl")} for t in paper["open"]][:15],
            "recent_closed": [{k: t[k] for k in ("symbol", "side", "style", "state", "r_multiple", "pnl")} for t in paper["closed"]][:12],
        }
    except Exception:  # noqa: BLE001 - context is a bonus; the chat still works without it
        pass
    try:
        view = container.portfolio.view()
        ctx["real_positions"] = [
            {"symbol": p.symbol, "direction": "short" if p.qty < 0 else "long",
             "day_move_pct": _pct(p.day_pnl, None if p.market_value is None or p.day_pnl is None else p.market_value - p.day_pnl),
             "total_return_pct": _pct(p.total_pnl, None if p.market_value is None or p.total_pnl is None else p.market_value - p.total_pnl)}
            for p in (view.positions if view else [])
        ][:25]
    except Exception:  # noqa: BLE001
        pass
    try:
        ctx["watchlist"] = container.watchlist.symbols()[:30]
        if container.morning is not None:
            picks = to_json(container.morning.view()).get("picks", [])
            ctx["todays_ideas"] = [{k: e.get(k) for k in ("symbol", "side", "style", "conviction")} for e in picks[:10]]
        ctx["recent_learnings"] = [n["text"] for n in container.learning.notes(8)]
    except Exception:  # noqa: BLE001
        pass
    return ctx


@router.post("/chat")
async def chat(request: Request, body: ChatBody) -> Any:
    """Questions for Sonnet, with your trading context. A ticker adds that stock's facts."""
    container = _container(request)
    why = container.chat.available()
    if why:
        raise HTTPException(409, detail=why)
    facts: dict[str, Any] = {"today": container.clock().astimezone(NY).date().isoformat()}
    facts.update(await _chat_context(container))
    symbol = body.symbol.upper() if body.symbol else None
    if symbol:
        facts["focus_symbol"] = symbol
        info = await yahoo_search.info(symbol)
        if info:
            facts["company"] = {k: info.get(k) for k in ("name", "sector", "market_cap", "pe", "beta", "high_52w", "low_52w", "price")}
        service = container.morning
        if service is not None:
            analysed = service.analysed(symbol)
            try:
                tech = await service.technicals(symbol)
                heads = await service.symbol_headlines(symbol)
            except ProviderError:
                tech, heads = None, []
            if analysed:
                facts["morning_list"] = {k: analysed[k] for k in ("side", "style", "conviction", "why", "against", "news_lean")}
            if tech:
                facts["daily_chart"] = {
                    "as_of": tech.as_of, "close": tech.close, "support_20d": tech.support, "resistance_20d": tech.resistance,
                    "typical_move_pct": tech.atr_pct,
                    "readings": [f"{r.name}: {r.value} ({r.stance}) - {r.note}" for r in tech.readings],
                }
            facts["headlines"] = [f"{h.ts:%b %d} [{h.lean}] {h.title}" for h in heads[:6]]
    if body.signal_id is not None:
        s = _signal(container, body.signal_id)
        facts["live_trade"] = {
            "side": s.side, "setup": s.setup, "style": s.style, "entry_zone": [s.entry_low, s.entry_high],
            "stop": s.stop, "target": s.target, "reward_to_risk": s.reward_risk, "score": s.score,
            "state": s.state, "last_price": s.last_price, "checklist": [c["text"] for c in s.checklist],
        }
    result = await container.chat.reply(
        to_json(facts), [t.model_dump() for t in body.messages], general=True,
        save=lambda text, sym: container.learning.add_note(text, sym or symbol, "chat"),
    )
    if result is None:
        raise HTTPException(502, detail="Sonnet couldn't answer that. Try again.")
    return {"reply": result.text, "saved": to_json(result.saved)}


class NoteBody(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    symbol: str | None = Field(None, max_length=12)


@router.get("/learn/notes")
async def learn_notes(request: Request) -> Any:
    return to_json(_container(request).learning.notes())


@router.post("/learn/notes")
async def learn_note_add(request: Request, body: NoteBody) -> Any:
    try:
        return to_json(_container(request).learning.add_note(body.text, body.symbol, "manual"))
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None


@router.delete("/learn/notes/{note_id}")
async def learn_note_delete(request: Request, note_id: int) -> Any:
    if not _container(request).learning.delete_note(note_id):
        raise HTTPException(404, detail="No such note.")
    return {"ok": True}


@router.get("/accounts")
async def accounts(request: Request) -> Any:
    return to_json(_container(request).accounts.view())


@router.get("/real/trades")
async def real_trades(request: Request) -> Any:
    """Closed real trades from Robinhood's trade history, newest first (about the last three months)."""
    c = _container(request)
    rows = await c.real_trades.trades()
    return to_json({"trades": rows, "error": c.real_trades.error, "available": c.real_trades.available})


@router.get("/accounts/calendar")
async def accounts_calendar(request: Request, ids: str = "", month: str | None = None) -> Any:
    """Daily realized gain for the accounts named in `ids` (comma separated, as shown in the UI)."""
    try:
        first = date.fromisoformat(month) if month else None
    except ValueError:
        raise HTTPException(422, detail="month must look like 2026-11-01.") from None
    wanted = [i for i in ids.split(",") if i][:20]
    return to_json(_container(request).accounts.calendar(wanted, first))


class KindBody(BaseModel):
    id: str
    kind: Literal["regular", "day"]


@router.post("/accounts/kind")
async def account_kind(request: Request, body: KindBody) -> Any:
    container = _container(request)
    try:
        container.accounts.set_kind(body.id, body.kind)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(container.accounts.view())


async def _prices(container, symbols: list[str]) -> dict:
    if not symbols:
        return {}
    try:
        return {sym: q.price for sym, q in (await container.quote_provider.get_quotes(symbols)).items()}
    except ProviderError:
        return {}


async def _paper_view(container) -> dict:
    """Follow open practice trades through real bars, then price what is left."""
    open_ = container.paper.open_symbols()
    if open_ and container.signal_engine is not None:
        now = container.clock()
        bars = await container.signal_engine.bars_since(sorted({s for s, _ in open_}), min(t for _, t in open_), now)
        container.paper.resolve(bars)
    still = sorted({s for s, _ in container.paper.open_symbols()})
    return container.paper.view(await _prices(container, still))


@router.get("/paper")
async def paper(request: Request) -> Any:
    return to_json(await _paper_view(_container(request)))


class PaperTradeBody(BaseModel):
    symbol: str = Field(max_length=8)
    side: Literal["long", "short"]
    style: Literal["day", "swing"]
    stop: Decimal
    target: Decimal
    source: Literal["morning", "trade_now", "search"]
    setup: str | None = Field(None, max_length=40)
    again: bool = False  # a separate practice trade in a stock that already has one open
    qty: int | None = Field(None, ge=1, le=1_000_000)  # your own share count; left out, it is sized by risk


@router.post("/paper/trade")
async def paper_trade(request: Request, body: PaperTradeBody) -> Any:
    """Practice an idea: fill it at the live price with pretend money."""
    container = _container(request)
    symbol = body.symbol.upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,8}", symbol):
        raise HTTPException(422, detail="That doesn't look like a ticker.")
    price = (await _prices(container, [symbol])).get(symbol)
    if price is None:
        raise HTTPException(502, detail="No live price for that ticker right now. Try again.")
    try:
        container.paper.open_trade(symbol, body.side, body.style, price, body.stop, body.target, body.source, body.setup, body.again, qty=body.qty)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(await _paper_view(container))


@router.post("/paper/{trade_id}/close")
async def paper_close(request: Request, trade_id: int) -> Any:
    container = _container(request)
    view = await _paper_view(container)
    row = next((r for r in view["open"] if r["id"] == trade_id), None)
    if row is None:
        raise HTTPException(404, detail="No such open practice trade.")
    if row["price"] is None:
        raise HTTPException(502, detail="No live price right now. Try again.")
    container.paper.close_trade(trade_id, row["price"], "override")  # your own sale: not judged as the strategy's result
    return to_json(await _paper_view(container))


class PaperResetBody(BaseModel):
    balance: Decimal | None = None  # left out, the account goes back to its current base value


class BaseBody(BaseModel):
    balance: Decimal


@router.post("/paper/reset")
async def paper_reset(request: Request, body: PaperResetBody | None = None) -> Any:
    """Sell every open practice trade at the live price (your override), then start the account again from its base value."""
    container = _container(request)
    view = await _paper_view(container)
    for row in view["open"]:
        if row["price"] is not None:
            container.paper.close_trade(row["id"], row["price"], "override")
    try:
        container.paper.reset(body.balance if body and body.balance is not None else container.paper.base())
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(await _paper_view(container))


@router.post("/paper/base")
async def paper_base(request: Request, body: BaseBody) -> Any:
    """Change the manual practice account's base value. Its trades stay as they are."""
    container = _container(request)
    try:
        container.paper.set_base(body.balance)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(await _paper_view(container))


@router.post("/autopilot/base")
async def autopilot_base(request: Request, body: BaseBody) -> Any:
    """Change Autopilot's practice account base value. Its trades stay as they are."""
    container = _container(request)
    try:
        container.autopilot.book.set_base(body.balance)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(await _autopilot_view(container))


class LearnBody(BaseModel):
    lesson_id: str = Field(max_length=40)
    symbol: str | None = Field(None, max_length=12)
    example: str = Field("", max_length=600)


@router.get("/learn")
async def learn_history(request: Request) -> Any:
    """Every day's saved lesson and example, newest first."""
    return to_json(_container(request).learning.history())


@router.post("/learn/today")
async def learn_today(request: Request, body: LearnBody) -> Any:
    return to_json(_container(request).learning.save_today(body.lesson_id, body.symbol, body.example))


class NameBody(BaseModel):
    id: str
    name: str = Field("", max_length=30)


@router.post("/accounts/name")
async def account_name(request: Request, body: NameBody) -> Any:
    container = _container(request)
    try:
        container.accounts.set_name(body.id, body.name)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(container.accounts.view())


HARVEST_CACHE_SECONDS = 30 * 60


@router.get("/harvest")
async def harvest(request: Request, refresh: bool = False) -> Any:
    """Tax-loss harvesting candidates across all accounts. Kept for half an hour; `refresh` works it out again."""
    container = _container(request)
    now = container.clock()
    hit = container.harvest_cache
    if hit is not None and not refresh and (now - hit["as_of"]).total_seconds() < HARVEST_CACHE_SECONDS:
        return to_json({**hit["view"], "as_of": hit["as_of"], "cached": True})
    kinds = {mask(a): k for a, k in container.accounts.kinds().items()}
    lots = [harvest_mod.Lot(mask(a), kinds.get(mask(a), "regular"), sym, qty, cost, price)
            for a, sym, qty, cost, price in container.portfolio.lots()]
    cache: dict[str, str | None] = {}

    async def sector_of(symbol: str) -> str | None:
        if symbol not in cache:
            info = await yahoo_search.info(symbol)
            cache[symbol] = info.get("sector") if info else None
        return cache[symbol]

    view = await harvest_mod.find(lots, sector_of)
    container.harvest_cache = {"view": view, "as_of": now}
    return to_json({**view, "as_of": now, "cached": False})


# --- autopilot: Sonnet trades its own pretend $20k ----------------------------------------------

async def _autopilot_view(container) -> dict:
    ap = container.autopilot
    return {
        "enabled": ap.enabled, "unavailable": ap.unavailable(), "account": await ap.view(),
        "days": ap.days(14), "ai_budget": to_json(container.ledger.totals()),
    }


@router.get("/autopilot")
async def autopilot(request: Request) -> Any:
    return to_json(await _autopilot_view(_container(request)))


@router.get("/postmortem/latest")
async def postmortem_latest(request: Request) -> Any:
    """The review already run (today's, else the latest), without asking Sonnet again. Null when there is none."""
    pm = _container(request).postmortem
    return to_json(pm.kept(pm.today_key()) or pm.kept())


@router.post("/postmortem/run")
async def postmortem_run(request: Request, force: bool = False) -> Any:
    """Review every closed trade and ask Sonnet what to change. Only once the market is closed. A review already
    run today for the same trades is returned as it was, unless force is set."""
    from mytrader.portfolio.calendar import is_market_open

    container = _container(request)
    kept = container.postmortem.kept(container.postmortem.today_key())
    if kept is not None and not force:
        return to_json(kept)
    if is_market_open(container.clock()):
        raise HTTPException(409, detail="The market is open. Run the post-mortem after 4:00 PM New York time.")
    why = container.postmortem.unavailable()
    if why:
        raise HTTPException(409, detail=why)
    try:
        return to_json(await container.postmortem.run(force=force))
    except ValueError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, detail=str(exc)) from exc


@router.post("/postmortem/save")
async def postmortem_save(request: Request) -> Any:
    """Put the latest review in the Learn tab."""
    try:
        n = _container(request).postmortem.save()
    except ValueError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    return {"saved": n}


class RuleBody(BaseModel):
    key: str
    value: str
    reason: str = ""


@router.get("/autopilot/rules")
async def autopilot_rules(request: Request) -> Any:
    return to_json(_container(request).autopilot_rules.view())


@router.post("/autopilot/rules")
async def autopilot_set_rule(request: Request, body: RuleBody) -> Any:
    """The owner accepts a change to one rule. Only rules in the catalog, within their limits."""
    try:
        change = _container(request).postmortem.apply(body.key, body.value, body.reason)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    return to_json({"change": change, **_container(request).autopilot_rules.view()})


@router.get("/autopilot/strategies")
async def autopilot_strategies(request: Request, span: Literal["today", "week", "month", "all"] = "all") -> Any:
    """Each approach with its record (for the span asked, all time by default), and which one runs on which day."""
    from mytrader.engine.autopilot_strategy import describe

    c = _container(request)
    today = c.clock().astimezone(NY).date()
    return to_json(describe(c.strategies, c.autopilot.book.view({})["closed"], c.autopilot.days(limit=500), today, span))


class StrategyDraft(BaseModel):
    name: str = Field(max_length=60)
    description: str = Field(max_length=700)
    styles: list[str] = Field(default_factory=lambda: ["day", "swing"], max_length=2)
    risk_factor: str = Field("1", max_length=6)
    max_new_trades: int | None = None
    max_position_pct: int | None = None


class StrategySave(StrategyDraft):
    review: str = Field(min_length=10, max_length=1500)


@router.post("/autopilot/strategies/review")
async def strategy_review(request: Request, body: StrategyDraft) -> Any:
    """Sonnet reads a strategy you wrote and says whether it is clear, safe and testable. Saves nothing."""
    from mytrader.engine.autopilot_strategy import validate_draft
    from mytrader.engine.strategy_review import review_text

    c = _container(request)
    try:
        clean = validate_draft(body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    why = c.strategy_reviewer.unavailable()
    if why:
        raise HTTPException(409, detail=why)
    try:
        result = await c.strategy_reviewer.review(clean)
    except RuntimeError as exc:
        raise HTTPException(502, detail=str(exc)) from exc
    return to_json({**result, "text": review_text(result)})


@router.post("/autopilot/strategies")
async def strategy_save(request: Request, body: StrategySave) -> Any:
    """Keep a reviewed strategy as a custom one. It joins the list and can be scheduled like the others."""
    from mytrader.engine.autopilot_strategy import describe

    c = _container(request)
    try:
        sid = c.custom_strategies.create(body.model_dump(exclude={"review"}), body.review)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    today = c.clock().astimezone(NY).date()
    return to_json({"id": sid, **describe(c.strategies, c.autopilot.book.view({})["closed"], c.autopilot.days(limit=500), today)})


@router.delete("/autopilot/strategies/{strategy_id}")
async def strategy_delete(request: Request, strategy_id: str) -> Any:
    """Remove a custom strategy. Days scheduled for it fall back to the default."""
    from mytrader.engine.autopilot_strategy import describe

    c = _container(request)
    if not c.custom_strategies.delete(strategy_id):
        raise HTTPException(404, detail="Only a strategy you added can be removed.")
    today = c.clock().astimezone(NY).date()
    return to_json(describe(c.strategies, c.autopilot.book.view({})["closed"], c.autopilot.days(limit=500), today))


@router.post("/autopilot/strategies/{strategy_id}/run")
async def strategy_run(request: Request, strategy_id: str) -> Any:
    """Run a strategy once, now, on the manual practice account: Sonnet plans under it, every trade is placed at
    live prices, and a summary of the orders is kept. Practice money only."""
    c = _container(request)
    try:
        run = await c.practice_runner.run_now(strategy_id)
    except ValueError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, detail=str(exc)) from exc
    return to_json(c.strategy_runs.add(run))


@router.get("/autopilot/strategies/{strategy_id}/runs")
async def strategy_runs(request: Request, strategy_id: str, limit: int = Query(10, ge=1, le=50)) -> Any:
    """The earlier runs of a strategy, newest first, each with its summary of orders."""
    return to_json(_container(request).strategy_runs.recent(strategy_id, limit))


class ScheduleBody(BaseModel):
    when: str = Field(max_length=12)  # default, mon to fri, or a date
    strategy: str | None = Field(None, max_length=20)  # left out to clear it


@router.post("/autopilot/schedule")
async def autopilot_schedule(request: Request, body: ScheduleBody) -> Any:
    from mytrader.engine.autopilot_strategy import describe

    c = _container(request)
    try:
        if body.strategy is None:
            if body.when.lower() == "default":
                raise ValueError("The default can be changed but not cleared.")
            c.strategies.clear(body.when)
        else:
            c.strategies.set(body.when, body.strategy)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    today = c.clock().astimezone(NY).date()
    return to_json(describe(c.strategies, c.autopilot.book.view({})["closed"], c.autopilot.days(limit=500), today))


_NOTE_KINDS = (
    (re.compile(r"^Post-mortem (\d{4}-\d{2}-\d{2}), did not go well: (.*)$", re.S), "went_wrong"),
    (re.compile(r"^Post-mortem (\d{4}-\d{2}-\d{2}), why: (.*)$", re.S), "why"),
    (re.compile(r"^Post-mortem (\d{4}-\d{2}-\d{2}), what we learned: (.*)$", re.S), "learning"),
    (re.compile(r"^Post-mortem (\d{4}-\d{2}-\d{2}), suggested change[^:]*: (.*)$", re.S), "suggestion"),
    (re.compile(r"^Autopilot lesson (\d{4}-\d{2}-\d{2}): (.*)$", re.S), "lesson"),
)


def _legacy_feedback(note: dict) -> dict | None:
    """An older post-mortem or Autopilot note read as feedback: its kind, the day it is about and its plain text."""
    for pattern, kind in _NOTE_KINDS:
        m = pattern.match(note["text"])
        if m:
            return {"day": m.group(1), "kind": kind, "text": m.group(2).strip()}
    return None


@router.get("/autopilot/feedback")
async def autopilot_feedback(request: Request, strategy: str = "orb") -> Any:
    """What was learned on days this strategy ran, newest first. Notes written before feedback was filed by
    strategy are placed by the day they are about, using the strategy that day's plan recorded."""
    from mytrader.engine.autopilot_strategy import DEFAULT, STRATEGIES

    if strategy not in STRATEGIES:
        raise HTTPException(404, detail="No such strategy.")
    c = _container(request)
    own = c.feedback.for_strategy(strategy)
    ran = {d["day"]: (d.get("plan") or {}).get("strategy") or DEFAULT for d in c.autopilot.days(limit=500)}
    have = {f["text"] for f in own}
    older = []
    for n in c.learning.notes(300):
        parsed = _legacy_feedback(n)
        if parsed is None or ran.get(parsed["day"], DEFAULT) != strategy or parsed["text"] in have:
            continue
        older.append({"id": f"n:{n['id']}", "created_at": n["created_at"], "day": parsed["day"], "strategy": strategy,
                      "kind": parsed["kind"], "text": parsed["text"], "source": n["source"], "general": False})
    items = sorted([*own, *older], key=lambda f: (f["day"], f["created_at"]), reverse=True)
    return to_json({"strategy": strategy, "items": items})


@router.delete("/autopilot/feedback/{item_id}")
async def autopilot_feedback_delete(request: Request, item_id: str) -> Any:
    """Remove one item of feedback: `f:12` for a strategy's own, `n:7` for a general note."""
    c = _container(request)
    kind, _, raw = item_id.partition(":")
    if not raw.isdigit() or kind not in ("f", "n"):
        raise HTTPException(422, detail="Use f:<number> or n:<number>.")
    ok = c.feedback.delete(int(raw)) if kind == "f" else c.learning.delete_note(int(raw))
    if not ok:
        raise HTTPException(404, detail="No such item.")
    return {"ok": True}


@router.get("/longterm")
async def longterm(request: Request) -> Any:
    """Top five long-term quality companies and ETFs by a fixed, visible screen. First call takes ~15 s."""
    return to_json(await _container(request).longterm.view())


@router.get("/quotes")
async def quotes(request: Request, symbols: str = "") -> Any:
    """Last price and today's move for up to 40 symbols (the Suggestions list checks its picks against these)."""
    names = [x.strip().upper() for x in symbols.split(",") if re.fullmatch(r"[A-Za-z0-9.\-]{1,8}", x.strip())][:40]
    if not names:
        return {}
    try:
        got = await _container(request).quote_provider.get_quotes(names)
    except ProviderError:
        return {}
    return to_json({s: {"price": q.price, "change_pct": ((q.price - q.prior_close) / q.prior_close * 100).quantize(Decimal("0.01")) if q.prior_close else None, "ts": q.ts} for s, q in got.items()})


@router.get("/opening-range")
async def opening_range(request: Request, symbols: str = "") -> Any:
    """Today's first-10-minute range for up to 12 symbols, empty before 9:40 ET."""
    names = [x.strip().upper() for x in symbols.split(",") if x.strip()][:12]
    return to_json(await _container(request).autopilot.opening_ranges(names))


class AutopilotEnabledBody(BaseModel):
    enabled: bool


@router.post("/autopilot/enabled")
async def autopilot_enabled(request: Request, body: AutopilotEnabledBody) -> Any:
    container = _container(request)
    container.autopilot.set_enabled(body.enabled)
    return to_json(await _autopilot_view(container))


class AutopilotRunBody(BaseModel):
    phase: Literal["plan", "execute"]


@router.post("/autopilot/run")
async def autopilot_run(request: Request, body: AutopilotRunBody) -> Any:
    """Run a step now instead of waiting for 9:15 / 9:31 (to try it, or after a missed morning)."""
    container = _container(request)
    ap = container.autopilot
    if body.phase == "plan":
        why = ap.unavailable()
        if why:
            raise HTTPException(409, detail=why)
        if await ap.plan() is None:
            raise HTTPException(502, detail="No plan came back. See the day's note, then try again.")
    else:
        await ap.execute()
    return to_json(await _autopilot_view(container))


@router.post("/autopilot/reset")
async def autopilot_reset(request: Request, body: PaperResetBody) -> Any:
    container = _container(request)
    try:
        container.autopilot.reset(body.balance if body.balance is not None else container.autopilot.book.base())
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return to_json(await _autopilot_view(container))


# --- performance charts -------------------------------------------------------------------------

RANGE_DAYS = {"1W": 7, "1M": 31, "3M": 93, "6M": 186, "1Y": 366, "5Y": 1830}


@router.get("/history/market")
async def history_market(request: Request, symbol: str = Query("SPY", max_length=5),
                         range: Literal["1D", "1W", "1M", "3M", "6M", "1Y", "5Y"] = "1M") -> Any:
    """Closing prices of an index fund over a range, for the performance chart."""
    container = _container(request)
    rows = await container.market_history.get(symbol.upper(), range)
    return {"symbol": symbol.upper(), "range": range, "points": [{"t": t, "v": round(v, 4)} for t, v in rows]}


@router.get("/history/portfolio")
async def history_portfolio(request: Request, range: Literal["1D", "1W", "1M", "3M", "6M", "1Y", "5Y"] = "1M") -> Any:
    """Portfolio value over a range. It only goes back to the first day the app tracked it."""
    container = _container(request)
    now = container.clock()
    view = container.portfolio.view()
    series = container.equity_log.series(None, view.equity)
    if range == "1D":
        if series:
            last_day = series[-1][0].astimezone(NY).date()
            series = [(t, v) for t, v in series if t.astimezone(NY).date() == last_day]
    else:
        cutoff = now - timedelta(days=RANGE_DAYS[range])
        series = [(t, v) for t, v in series if t >= cutoff]
    first = container.equity_log.series(None)
    return to_json({"range": range, "since": first[0][0] if first else None, "points": [{"t": t, "v": v} for t, v in series]})
