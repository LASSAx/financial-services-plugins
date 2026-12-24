# Market terminal

Needs Python 3.12 or newer. From this folder:

    python -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt      (Windows: .venv\Scripts\python)
    .venv/bin/python server.py

Then open http://127.0.0.1:8900. Type a coin such as `ETH` and press Enter.
`ADD DOGE` and `DEL SOL` change the watchlist, which is saved in `watchlist.json`.

Tests: `.venv/bin/python -m unittest discover tests`

Charts by [TradingView Lightweight Charts](https://www.tradingview.com/) 5.4.0 (Apache 2.0).
