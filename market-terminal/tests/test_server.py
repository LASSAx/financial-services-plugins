import sys
import tempfile
import time
import unittest
from pathlib import Path

import ccxt.async_support as ccxt
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).parents[1]))
import server
from watchlist import DEFAULT, LIMIT, Watchlist, WatchlistError

MARKETS = {"BTC/USD": {"active": True}, "USDT/USD": {"active": True}, "ABC/USDC": {"active": True}, "OLD/USD": {"active": False}}


class FakeExchange:
    down = False

    async def load_markets(self):
        return MARKETS

    async def fetch_ohlcv(self, pair, tf, since, limit):
        if self.down:
            raise ccxt.NetworkError("offline")
        if time.time() - since / 1000 > 86400:  # the 24-hours-ago question
            target = time.time() - 86400
            return [[(target - 120) * 1000, 1, 3, 0.5, 1.6, 10], [(target - 30) * 1000, 1, 9, 0.5, 9, 10]]
        return [[since, 1, 3, 0.5, 2, 10]]

    async def fetch_ticker(self, pair):
        if self.down:
            raise ccxt.NetworkError("offline")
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
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "watchlist.json"
        self.client = TestClient(TestServer(server.make_app(self.exchange, self.file)))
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

    async def edit(self, action, symbol):
        r = await self.client.post("/api/watchlist", json={"action": action, "symbol": symbol})
        return r.status

    async def items(self):
        return (await (await self.client.get("/api/watchlist")).json())["items"]

    async def test_watchlist_change_is_measured_from_24_hours_ago(self):
        btc = (await self.items())[0]
        self.assertAlmostEqual(btc["change"], 0.4)
        self.assertAlmostEqual(btc["percent"], 25)
        self.assertEqual((btc["source"], btc["priceTime"]), ("Coinbase", 123))

    async def test_watchlist_add_and_delete(self):
        self.assertEqual(await self.edit("add", "abc"), 200)
        self.assertEqual(await self.edit("add", "ABC"), 409)
        self.assertEqual(await self.edit("add", "ZZZZFAKE"), 404)
        self.assertEqual(await self.edit("del", "sol"), 200)
        self.assertEqual(await self.edit("del", "sol"), 409)
        self.assertEqual(await self.edit("buy", "btc"), 400)
        self.assertEqual(Watchlist(self.file).pairs, ["BTC/USD", "ETH/USD", "ABC/USDC"])

    async def test_watchlist_source_down_gives_errors_without_numbers(self):
        self.exchange.down = True
        for item in await self.items():
            self.assertIn("error", item)
            self.assertNotIn("price", item)
        self.assertEqual(await self.edit("del", "eth"), 200)

    async def test_other_websites_cannot_edit(self):
        r = await self.client.post("/api/watchlist", data='{"action":"del","symbol":"btc"}', headers={"Content-Type": "text/plain"})
        self.assertEqual(r.status, 415)


class SavedList(unittest.TestCase):
    def test_damaged_file_is_kept_and_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "watchlist.json"
            file.write_text("[broken")
            saved = Watchlist(file)
            self.assertEqual(saved.pairs, DEFAULT)
            self.assertIn("damaged", saved.notice)
            self.assertEqual((Path(folder) / "watchlist.damaged").read_text(), "[broken")

    def test_full_list_refuses_more(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = Watchlist(Path(folder) / "watchlist.json")
            for n in range(LIMIT - len(DEFAULT)):
                saved.add(f"C{n}/USD")
            with self.assertRaises(WatchlistError):
                saved.add("ONE/USD")


if __name__ == "__main__":
    unittest.main()
