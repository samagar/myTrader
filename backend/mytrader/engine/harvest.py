"""Tax-loss harvesting, on request: which holdings are down enough to sell for a loss, and what
similar (not identical) funds could keep the market exposure meanwhile. Rules of thumb, not tax
advice: the broker feed has no purchase dates, so short or long term and recent buys are unknown."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

MIN_LOSS = Decimal("100")
MIN_LOSS_PCT = Decimal("3")

# A fund in the same sector, a different security: the usual way to stay invested through the 30 days.
SECTOR_FUNDS = {
    "Technology": ["XLK", "VGT"], "Healthcare": ["XLV", "VHT"], "Financial Services": ["XLF", "VFH"],
    "Consumer Cyclical": ["XLY", "VCR"], "Consumer Defensive": ["XLP", "VDC"], "Energy": ["XLE", "VDE"],
    "Industrials": ["XLI", "VIS"], "Utilities": ["XLU", "VPU"], "Real Estate": ["XLRE", "VNQ"],
    "Basic Materials": ["XLB", "VAW"], "Communication Services": ["XLC", "VOX"],
}
# Funds on a different index than the one sold, so they are less likely to count as substantially identical.
FUND_SWAPS = {
    "SPY": ["IWB", "SCHX"], "VOO": ["IWB", "SCHX"], "IVV": ["IWB", "SCHX"],
    "QQQ": ["XLK", "VGT"], "IWM": ["VTWO", "IJR"], "VTI": ["ITOT", "SCHB"],
    "DIA": ["IWD", "VTV"],
}


@dataclass(frozen=True)
class Lot:
    account: str  # masked id
    kind: str  # regular | day
    symbol: str
    qty: Decimal
    avg_cost: Decimal
    price: Decimal | None


async def find(lots: list[Lot], sector_of: Callable[[str], Awaitable[str | None]],
               min_loss: Decimal = MIN_LOSS, min_pct: Decimal = MIN_LOSS_PCT) -> dict:
    held_in: dict[str, set[str]] = {}
    for lot in lots:
        if lot.qty > 0:
            held_in.setdefault(lot.symbol, set()).add(lot.account)
    candidates = []
    skipped_shorts = 0
    for lot in lots:
        if lot.qty < 0:
            skipped_shorts += 1
            continue
        if lot.price is None or lot.avg_cost <= 0:
            continue
        basis, value = lot.avg_cost * lot.qty, lot.price * lot.qty
        loss = basis - value
        pct = loss / basis * 100
        if loss < min_loss or pct < min_pct:
            continue
        candidates.append({"lot": lot, "basis": basis, "value": value, "loss": loss, "pct": pct})
    candidates.sort(key=lambda c: -c["loss"])
    out = []
    for c in candidates[:20]:
        lot: Lot = c["lot"]
        sector = await sector_of(lot.symbol)
        swaps = FUND_SWAPS.get(lot.symbol) or SECTOR_FUNDS.get(sector or "", [])
        others = sorted(held_in.get(lot.symbol, set()) - {lot.account})
        notes = []
        if others:
            notes.append(f"Also held in {', '.join(others)}. Do not buy more there for 30 days before or after selling.")
        notes.append("Do not rebuy this stock in any account for 31 days, or the loss is disallowed (wash sale).")
        out.append({
            "symbol": lot.symbol, "account": lot.account, "kind": lot.kind, "qty": lot.qty,
            "avg_cost": lot.avg_cost, "price": lot.price, "loss": c["loss"], "loss_pct": c["pct"],
            "sector": sector, "replacements": swaps, "notes": notes,
        })
    return {
        "candidates": out,
        "total_loss": sum((c["loss"] for c in out), Decimal("0")),
        "skipped_shorts": skipped_shorts,
        "caveats": [
            "Purchase dates are not available from the broker feed, so short-term and long-term gains are not separated.",
            "Wash-sale rules count purchases in all your accounts, including IRAs and a spouse's. This list cannot see recent buys.",
            "Replacements are similar funds, not guaranteed to be treated as different securities. Check with a tax professional.",
        ],
    }
