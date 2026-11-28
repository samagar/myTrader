"""Day P&L for one position. Short positions carry a negative qty."""
from decimal import Decimal


def held_overnight(qty: Decimal, prior_qty: Decimal) -> Decimal:
    """Shares of qty that were already held at the prior close, as a positive number."""
    if qty * prior_qty <= 0:
        return Decimal("0")
    return min(abs(qty), abs(prior_qty))


def position_day_pnl(
    qty: Decimal, prior_qty: Decimal, price: Decimal, prior_close: Decimal, avg_cost: Decimal
) -> Decimal:
    """Shares held at the prior close move from prior_close; shares added today from avg_cost."""
    held = held_overnight(qty, prior_qty)
    added = abs(qty) - held
    move = held * (price - prior_close) + added * (price - avg_cost)
    return move if qty >= 0 else -move
