"""Adds up the orders waiting near the price."""
RANGES = (0.1, 0.5, 1, 2, 5)  # percent either side of the middle price
STEPS = 6  # rows shown on each side


class EmptyBook(Exception):
    pass


def near_levels(raw):
    """Keep only [price, amount] levels inside the widest range; the full book has tens of thousands."""
    bids = [(float(r[0]), float(r[1])) for r in raw.get("bids") or []]
    asks = [(float(r[0]), float(r[1])) for r in raw.get("asks") or []]
    if not bids or not asks:
        raise EmptyBook
    bid, ask = max(p for p, _ in bids), min(p for p, _ in asks)
    middle = (bid + ask) / 2
    reach = middle * max(RANGES) / 100
    return {
        "bid": bid,
        "ask": ask,
        "middle": middle,
        "bids": [x for x in bids if x[0] >= middle - reach],
        "asks": [x for x in asks if x[0] <= middle + reach],
    }


def summarize(near, percent):
    """Money waiting within `percent` of the middle price, in total and in equal price steps."""
    middle = near["middle"]
    step = middle * percent / 100 / STEPS

    def side(levels, direction):
        money = [0.0] * STEPS
        for price, amount in levels:
            distance = abs(price - middle)
            if distance <= step * STEPS:
                money[min(int(distance / step), STEPS - 1)] += price * amount
        rows = [{"edge": middle + direction * step * (n + 1), "money": m} for n, m in enumerate(money)]
        return sum(money), rows

    buyers, buy_rows = side(near["bids"], -1)
    sellers, sell_rows = side(near["asks"], 1)
    total = buyers + sellers
    return {
        "range": percent,
        "bid": near["bid"],
        "ask": near["ask"],
        "middle": middle,
        "buyers": buyers,
        "sellers": sellers,
        "buyersPercent": buyers / total * 100 if total else None,
        "buyRows": buy_rows,
        "sellRows": sell_rows,
    }
