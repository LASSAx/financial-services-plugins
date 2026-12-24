"""Market terminal: reads public market data and serves the page. Never trades."""
import argparse
import re
import time
from pathlib import Path

import ccxt.async_support as ccxt
from aiohttp import web

STATIC = Path(__file__).parent / "static"
SOURCE = "Coinbase"
TIMEFRAMES = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "6h": 21600, "1d": 86400}
BARS = 300
CACHE_SECONDS = 2
QUOTES = ("USD", "USDC", "USDT")

EXCHANGE = web.AppKey("exchange", object)
CACHE = web.AppKey("cache", dict)


class UnknownTicker(Exception):
    pass


def find_market(markets, text):
    """Turn what the user typed (btc, BTC/USD, eth-usd, BTCUSD) into a listed pair."""
    text = text.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{1,20}([/-][A-Z0-9]{1,10})?", text):
        raise UnknownTicker(text[:30])
    pair = text.replace("-", "/")
    tries = [pair] if "/" in pair else [f"{pair}/{q}" for q in QUOTES]
    if "/" not in pair:
        tries += [f"{pair[:-len(q)]}/{q}" for q in QUOTES if pair.endswith(q) and pair != q]
    for name in tries:
        if name in markets and markets[name].get("active") is not False:
            return name
    raise UnknownTicker(text)


async def load_chart(exchange, text, tf):
    markets = await exchange.load_markets()
    pair = find_market(markets, text)
    # An exact, second-by-second window: without it Coinbase returns minutes-old saved candles.
    # ccxt ends the window BARS - 1 candles after the start, so this one ends now and
    # includes the candle still being formed.
    since = int((time.time() - (BARS - 1) * TIMEFRAMES[tf]) * 1000)
    rows = await exchange.fetch_ohlcv(pair, tf, since=since, limit=BARS)
    ticker = await exchange.fetch_ticker(pair)
    return {
        "pair": pair,
        "tf": tf,
        "source": SOURCE,
        "price": ticker["last"],
        "priceTime": ticker["timestamp"],
        "fetchedAt": int(time.time() * 1000),
        "candles": [
            {"time": r[0] // 1000, "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]}
            for r in rows
        ],
    }


def problem(status, kind, message):
    return web.json_response({"error": kind, "message": message, "source": SOURCE}, status=status)


async def chart(request):
    text = request.query.get("symbol", "")
    tf = request.query.get("tf", "1m")
    if tf not in TIMEFRAMES:
        return problem(400, "bad_timeframe", "Pick one of: " + " ".join(TIMEFRAMES))
    cache, key = request.app[CACHE], (text.upper(), tf)
    hit = cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return web.json_response(hit[1])
    try:
        data = await load_chart(request.app[EXCHANGE], text, tf)
    except UnknownTicker as e:
        return problem(404, "unknown_ticker", f'"{e}" is not a coin on {SOURCE}. Stocks are not connected yet.')
    except ccxt.BaseError as e:
        print(f"{SOURCE} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
        return problem(502, "source_down", f"{SOURCE} is not answering.")
    if len(cache) > 50:
        cache.clear()
    cache[key] = (time.monotonic(), data)
    return web.json_response(data)


async def index(_request):
    return web.FileResponse(STATIC / "index.html")


@web.middleware
async def no_browser_cache(request, handler):
    response = await handler(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


def make_app(exchange):
    app = web.Application(middlewares=[no_browser_cache])
    app[EXCHANGE] = exchange
    app[CACHE] = {}
    app.router.add_get("/", index)
    app.router.add_get("/api/chart", chart)
    app.router.add_static("/static", STATIC)

    async def close(_app):
        await exchange.close()

    app.on_cleanup.append(close)
    return app


async def start():
    # Public data only: no keys are ever given to the exchange.
    return make_app(ccxt.coinbaseexchange({"timeout": 8000, "aiohttp_trust_env": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8900)
    port = parser.parse_args().port
    print(f"Market terminal: open http://127.0.0.1:{port}", flush=True)
    web.run_app(start(), host="127.0.0.1", port=port, print=None)
