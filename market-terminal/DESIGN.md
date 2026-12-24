# Market terminal: design

**Goal:** a personal, read-only market screen that runs on the owner's computer and opens in a browser.

**Rules**
- Real data only. A failed source is named on its panel; gaps are never filled.
- Every number shows its source and time.
- Paper trading only. No wallet, seed phrase or exchange keys.
- Every package is pinned to an exact version.
- Classic trading-desk colours: black screen, amber labels, white prices, green up, red down,
  amber entry field, dark red menu bar, steel-blue tabs, navy strip. Dense, command line on top, readable on a phone.

**Approach:** one small Python program (`server.py`) reads public data and serves one plain web page (`static/`).
- Rejected: browser talks to every source directly. Many sources block that, and most of the tools are Python.
- Rejected: a hosted website. The owner wants it on their own computer.

**Step 2 (built):** Coinbase candles and last price through ccxt, refreshed every 3 seconds and drawn with lightweight-charts.
Coinbase serves old saved candles unless asked for an exact time window, so the program always sends one.

**Step 3, watchlist (built):** Coinbase last price against the one-minute candle from 24 hours ago, refreshed every 10 seconds.
Coinbase's own 24-hour "open" proved unreliable (it does not start exactly 24 hours ago), so it is not used.
Edited with `ADD` and `DEL`, or the x on a row. Saved in `watchlist.json` on this computer, never in git.

**Step 3, order book (built):** follows the open coin. Adds up every order waiting on Coinbase within a chosen
distance (0.1% to 5%) of the middle price. Called "about even" when neither side has more than 55%.

**Later, one at a time:** whale trades, stocks, SEC filings, DeFi TVL, strategy tester, AI analysts.
