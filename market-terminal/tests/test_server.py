import sys
import time
import unittest
from pathlib import Path

import ccxt.async_support as ccxt
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).parents[1]))
import server

MARKETS = {"BTC/USD": {"active": True}, "USDT/USD": {"active": True}, "ABC/USDC": {"active": True}, "OLD/USD": {"active": False}}


class FakeExchange:
    down = False

    async def load_markets(self):
        return MARKETS

    async def fetch_ohlcv(self, pair, tf, since, limit):
        if self.down:
            raise ccxt.NetworkError("offline")
        return [[since, 1, 3, 0.5, 2, 10]]

    async def fetch_ticker(self, pair):
        return {"last": 2, "timestamp": 123}

    async def close(self):
        pass


class FindMarket(unittest.TestCase):
    def test_accepts_common_spellings(self):
        for text in ("btc", " BTC ", "BTC/USD", "btc-usd", "BTCUSD"):
            self.assertEqual(server.find_market(MARKETS, text), "BTC/USD")
        self.assertEqual(server.find_market(MARKETS, "abc"), "ABC/USDC")
        self.assertEqual(server.find_market(MARKETS, "usdt"), "USDT/USD")

    def test_rejects_fake_delisted_and_junk(self):
        for text in ("ZZZZFAKE", "OLD", "", "<script>", "BTC/EUR"):
            with self.assertRaises(server.UnknownTicker):
                server.find_market(MARKETS, text)


class CandleWindow(unittest.IsolatedAsyncioTestCase):
    async def test_real_ccxt_request_window_ends_now(self):
        exchange = ccxt.coinbaseexchange()
        sent = {}

        async def no_markets():
            return MARKETS

        async def capture(params):
            sent.update(params)
            return []

        async def ticker(pair):
            return {"last": 2, "timestamp": 123}

        exchange.load_markets = no_markets
        exchange.market = lambda pair: {"id": "BTC-USD", "symbol": pair}
        exchange.publicGetProductsIdCandles = capture
        exchange.fetch_ticker = ticker
        await server.load_chart(exchange, "BTC", "1m")
        await exchange.close()
        self.assertAlmostEqual(exchange.parse8601(sent["end"]) / 1000, time.time(), delta=5)


class Api(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.exchange = FakeExchange()
        self.client = TestClient(TestServer(server.make_app(self.exchange)))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def get(self, query):
        r = await self.client.get("/api/chart?" + query)
        return r.status, await r.json()

    async def test_good_answer_has_source_and_times(self):
        status, body = await self.get("symbol=btc&tf=1m")
        self.assertEqual(status, 200)
        self.assertEqual((body["source"], body["price"], body["priceTime"]), ("Coinbase", 2, 123))
        self.assertTrue(body["fetchedAt"])

    async def test_source_down_returns_no_numbers(self):
        self.exchange.down = True
        status, body = await self.get("symbol=btc&tf=1m")
        self.assertEqual((status, body["error"]), (502, "source_down"))
        self.assertNotIn("price", body)
        self.assertNotIn("candles", body)

    async def test_fake_ticker_and_bad_timeframe(self):
        self.assertEqual((await self.get("symbol=ZZZZFAKE"))[0], 404)
        self.assertEqual((await self.get("symbol=btc&tf=9m"))[0], 400)


if __name__ == "__main__":
    unittest.main()
