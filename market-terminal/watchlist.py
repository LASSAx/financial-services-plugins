"""The saved watchlist: a small file on this computer holding pair names only."""
import json
import os
from pathlib import Path

DEFAULT = ["BTC/USD", "ETH/USD", "SOL/USD"]
LIMIT = 20


class WatchlistError(Exception):
    pass


class Watchlist:
    def __init__(self, path):
        self.path = Path(path)
        self.notice = ""
        self.pairs = self._read()

    def _read(self):
        try:
            pairs = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(pairs, list) or not all(isinstance(p, str) and "/" in p for p in pairs):
                raise ValueError("not a list of pairs")
            return pairs[:LIMIT]
        except FileNotFoundError:
            return list(DEFAULT)
        except ValueError:
            # Keep the damaged file so nothing is lost, and say what happened.
            kept = self.path.with_suffix(".damaged")
            os.replace(self.path, kept)
            self.notice = f"The saved list was damaged. Starting list loaded; old file kept as {kept.name}."
            return list(DEFAULT)

    def _save(self, pairs):
        spare = self.path.with_suffix(".tmp")
        try:
            spare.write_text(json.dumps(pairs), encoding="utf-8")
            os.replace(spare, self.path)
        except OSError as e:
            raise WatchlistError(f"Could not save the list: {e.strerror}.")
        self.pairs = pairs
        self.notice = ""

    def add(self, pair):
        if pair in self.pairs:
            raise WatchlistError(f"{pair} is already on the list.")
        if len(self.pairs) >= LIMIT:
            raise WatchlistError(f"The list is full ({LIMIT}). Remove one first.")
        self._save([*self.pairs, pair])

    def remove(self, text):
        """Needs no internet: matches only against the saved list."""
        text = text.strip().upper().replace("-", "/")
        for pair in self.pairs:
            if text in (pair, pair.split("/")[0], pair.replace("/", "")):
                self._save([p for p in self.pairs if p != pair])
                return pair
        raise WatchlistError(f'"{text[:30]}" is not on the list.')
