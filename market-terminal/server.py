"""Market terminal: reads public market data and serves the page. Never trades."""
import argparse
import asyncio
import re
import time
from pathlib import Path

import ccxt.async_support as ccxt
from aiohttp import web

from orderbook import RANGES, EmptyBook, near_levels, summarize
from watchlist import Watchlist, WatchlistError

STATIC = Path(__file__).parent / "static"
SOURCE = "Coinbase"
TIMEFRAMES = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "6h": 21600, "1d": 86400}
BARS = 300
CACHE_SECONDS = 2
QUOTES_SECONDS = 8  # how long watchlist prices are reused
BOOK_SECONDS = 3
DAY_AGO_SECONDS = 60  # how long the 24-hours-ago price is reused
QUOTES = ("USD", "USDC", "USDT")

EXCHANGE = web.AppKey("exchange", object)
CACHE = web.AppKey("cache", dict)
BOOKS = web.AppKey("books", dict)
WATCHLIST = web.AppKey("watchlist", object)
BOARD = web.AppKey("board", object)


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


async def price_day_ago(exchange, pair):
    """Last traded price 24 hours ago, or None if nothing traded in the 5 hours before that.

    Coinbase's own 24-hour "open" is not used: it jumps by up to an hour's worth of prices.
    """
    target = time.time() - 86400
    rows = await exchange.fetch_ohlcv(pair, "1m", since=int((target - (BARS - 1) * 60) * 1000), limit=BARS)
    closed = [r for r in rows if r[0] / 1000 + 60 <= target]
    return closed[-1][4] if closed else None


class QuoteBoard:
    """Last price and 24-hour change for every pair on the watchlist."""

    def __init__(self, exchange):
        self.exchange = exchange
        self.lock = asyncio.Lock()
        self.quotes = {}  # pair -> (when read, quote)
        self.day_ago = {}  # pair -> (when read, price 24 hours ago)

    async def _quote(self, pair):
        ticker = await self.exchange.fetch_ticker(pair)
        saved = self.day_ago.get(pair)
        if not saved or time.monotonic() - saved[0] > DAY_AGO_SECONDS:
            saved = self.day_ago[pair] = (time.monotonic(), await price_day_ago(self.exchange, pair))
        price, before = ticker["last"], saved[1]
        if price is None:
            return {"pair": pair, "source": SOURCE, "error": "no price"}
        change = price - before if before else None
        return {
            "pair": pair,
            "source": SOURCE,
            "price": price,
            "priceTime": ticker["timestamp"],
            "change": change,
            "percent": change / before * 100 if before else None,
        }

    async def read(self, pairs):
        """One entry per pair. A pair that fails carries an error and no numbers."""
        async with self.lock:
            down = False
            slots = asyncio.Semaphore(3)  # leaves room for the chart's own requests

            async def one(pair):
                nonlocal down
                saved = self.quotes.get(pair)
                if saved and time.monotonic() - saved[0] < QUOTES_SECONDS:
                    return saved[1]
                async with slots:
                    if down:
                        return {"pair": pair, "source": SOURCE, "error": "source down"}
                    try:
                        quote = await self._quote(pair)
                    except ccxt.NetworkError as e:
                        down = True
                        print(f"{SOURCE} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
                        return {"pair": pair, "source": SOURCE, "error": "source down"}
                    except ccxt.BaseError:
                        return {"pair": pair, "source": SOURCE, "error": "not available"}
                    self.quotes[pair] = (time.monotonic(), quote)
                    return quote

            try:
                await self.exchange.load_markets()
            except ccxt.BaseError:
                down = True
            return await asyncio.gather(*(one(p) for p in pairs))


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


async def load_book(exchange, books, text):
    pair = find_market(await exchange.load_markets(), text)
    saved = books.get(pair)
    if saved and time.monotonic() - saved[0] < BOOK_SECONDS:
        return saved[1]
    # Level 2 is every waiting order, added up by price.
    raw = await exchange.publicGetProductsIdBook({"id": exchange.market(pair)["id"], "level": 2})
    book = {
        "pair": pair,
        "money": pair.split("/")[1],
        "bookTime": exchange.parse8601(raw.get("time")),
        "near": near_levels(raw),
    }
    books.clear()
    books[pair] = (time.monotonic(), book)
    return book


async def order_book(request):
    text = request.query.get("symbol", "")
    percent = next((r for r in RANGES if str(r) == request.query.get("range", "0.5")), None)
    if percent is None:
        return problem(400, "bad_range", "Pick one of: " + " ".join(f"{r}%" for r in RANGES))
    try:
        book = await load_book(request.app[EXCHANGE], request.app[BOOKS], text)
    except UnknownTicker as e:
        return problem(404, "unknown_ticker", f'"{e}" is not a coin on {SOURCE}.')
    except EmptyBook:
        return problem(502, "empty", f"{SOURCE} shows no waiting orders on one side for {text.upper()[:30]}.")
    except ccxt.BaseError as e:
        print(f"{SOURCE} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
        return problem(502, "source_down", f"{SOURCE} is not answering.")
    return web.json_response({
        "pair": book["pair"], "money": book["money"], "bookTime": book["bookTime"], "source": SOURCE, **summarize(book["near"], percent),
    })


async def show_watchlist(request):
    saved = request.app[WATCHLIST]
    items = await request.app[BOARD].read(list(saved.pairs))
    return web.json_response({"items": items, "notice": saved.notice, "source": SOURCE})


async def edit_watchlist(request):
    # Insisting on JSON stops other websites from editing the list through the browser.
    if request.content_type != "application/json":
        return problem(415, "bad_request", "Send JSON.")
    try:
        body = await request.json()
        action, text = body["action"], str(body["symbol"])
    except (ValueError, KeyError, TypeError):
        return problem(400, "bad_request", "Use ADD or DEL and a coin.")
    saved = request.app[WATCHLIST]
    try:
        if action == "add":
            pair = find_market(await request.app[EXCHANGE].load_markets(), text)
            saved.add(pair)
        elif action == "del":
            pair = saved.remove(text)
        else:
            return problem(400, "bad_request", "Use ADD or DEL and a coin.")
    except UnknownTicker as e:
        return problem(404, "unknown_ticker", f'"{e}" is not a coin on {SOURCE}. Stocks are not connected yet.')
    except WatchlistError as e:
        return problem(409, "watchlist", str(e))
    except ccxt.BaseError:
        return problem(502, "source_down", f"{SOURCE} is not answering, so {text.upper()[:30]} could not be checked. Nothing added.")
    return web.json_response({"pair": pair, "pairs": saved.pairs})


async def index(_request):
    return web.FileResponse(STATIC / "index.html")


@web.middleware
async def no_browser_cache(request, handler):
    response = await handler(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


def make_app(exchange, watchlist_file):
    app = web.Application(middlewares=[no_browser_cache])
    app[EXCHANGE] = exchange
    app[CACHE] = {}
    app[BOOKS] = {}
    app[WATCHLIST] = Watchlist(watchlist_file)
    app[BOARD] = QuoteBoard(exchange)
    app.router.add_get("/", index)
    app.router.add_get("/api/chart", chart)
    app.router.add_get("/api/book", order_book)
    app.router.add_get("/api/watchlist", show_watchlist)
    app.router.add_post("/api/watchlist", edit_watchlist)
    app.router.add_static("/static", STATIC)

    async def close(_app):
        await exchange.close()

    app.on_cleanup.append(close)
    return app


async def start(watchlist_file):
    # Public data only: no keys are ever given to the exchange.
    return make_app(ccxt.coinbaseexchange({"timeout": 8000, "aiohttp_trust_env": True}), watchlist_file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8900)
    parser.add_argument("--watchlist", default=Path(__file__).parent / "watchlist.json")
    args = parser.parse_args()
    port = args.port
    print(f"Market terminal: open http://127.0.0.1:{port}", flush=True)
    web.run_app(start(args.watchlist), host="127.0.0.1", port=port, print=None)
