"use strict";
const BOOK_MS = 5000;
const BOOK_RANGES = ["0.1", "0.5", "1", "2", "5"];
const EVEN = 55; // neither side above this percent = "about even"
let bookRange = "0.5";
let bookPair = null;
let bookShown = null; // last good answer for this coin and range
let bookRequest = 0;
let bookTimer;

function compact(n) {
  return n.toLocaleString("en-US", n >= 1e6 ? { notation: "compact", minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 });
}

function bookRow(row, kind, most, places) {
  const tr = document.createElement("tr");
  tr.className = kind;
  const bar = document.createElement("td");
  const i = document.createElement("i");
  i.style.width = `${most ? (row.money / most) * 100 : 0}%`;
  bar.append(i);
  tr.append(cell(row.edge.toFixed(places)), cell(compact(row.money), "last"), bar);
  return tr;
}

function drawBook(d) {
  const places = decimals(d.middle);
  const pct = d.buyersPercent;
  $("book-verdict").textContent = pct == null ? `No orders within ${d.range}% of the price. Try a wider range.`
    : pct > EVEN ? "BUYERS have more money near the price"
    : pct < 100 - EVEN ? "SELLERS have more money near the price"
    : "About even near the price";
  $("book-split").firstElementChild.style.width = `${pct ?? 50}%`;
  $("book-split").style.visibility = pct == null ? "hidden" : "";
  const [buy, sell] = $("book-totals").children;
  buy.textContent = pct == null ? "" : `Buyers ${compact(d.buyers)} ${d.money} (${pct.toFixed(0)}%)`;
  sell.textContent = pct == null ? "" : `(${(100 - pct).toFixed(0)}%) ${compact(d.sellers)} ${d.money} Sellers`;
  $("book-money").textContent = `${d.money} waiting`;

  const most = Math.max(...d.buyRows.map((r) => r.money), ...d.sellRows.map((r) => r.money));
  const middle = document.createElement("tr");
  middle.className = "middle";
  const td = cell(`Buy ${d.bid.toFixed(places)}  Sell ${d.ask.toFixed(places)}  Gap ${((d.ask / d.bid - 1) * 100).toFixed(3)}%`);
  td.colSpan = 3;
  middle.append(td);
  $("book-rows").replaceChildren(
    ...d.sellRows.toReversed().map((r) => bookRow(r, "sell", most, places)), middle,
    ...d.buyRows.map((r) => bookRow(r, "buy", most, places)),
  );
  $("book-info").textContent = `${d.source} only, orders at ${stamp(d.bookTime)}. Orders can be cancelled any time.`;
  $("book-body").hidden = false;
}

function bookWarn(text) {
  $("book-alert").textContent = text;
  $("book-alert").hidden = !text;
  $("book-panel").classList.toggle("stale", Boolean(text));
}

async function loadBook() {
  clearTimeout(bookTimer);
  if (!bookPair) return;
  const mine = ++bookRequest;
  let data;
  try {
    const answer = await fetch(`/api/book?symbol=${encodeURIComponent(bookPair)}&range=${bookRange}`, { signal: AbortSignal.timeout(25000) });
    data = await answer.json();
  } catch {
    data = { error: "program_down", message: "The terminal program on this computer is not answering." };
  }
  if (mine !== bookRequest) return;
  if (data.error) {
    bookWarn(`${data.message} ${bookShown ? `Old orders from ${stamp(bookShown.bookTime)}.` : "No data to show."} Retrying.`);
  } else {
    bookShown = data;
    drawBook(data);
    const age = Date.now() - data.bookTime;
    bookWarn(age > OLD_PRICE_MS ? `${data.source}'s order list is ${Math.round(age / 60000)} min old.` : "");
  }
  bookTimer = setTimeout(loadBook, BOOK_MS);
}

// A new coin or range never leaves the previous one's numbers on screen.
function resetBook() {
  bookShown = null;
  $("book-body").hidden = true;
  $("book-info").textContent = "Loading";
  $("book-pair").textContent = bookPair;
  bookWarn("");
  for (const b of $("book-ranges").children) b.setAttribute("aria-pressed", b.dataset.range === bookRange);
  loadBook();
}

for (const range of BOOK_RANGES) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = `${range}%`;
  b.dataset.range = range;
  b.setAttribute("aria-pressed", range === bookRange);
  b.onclick = () => { bookRange = range; if (bookPair) resetBook(); };
  $("book-ranges").append(b);
}

addEventListener("chart-opened", () => {
  if (shown.pair === bookPair) return;
  bookPair = shown.pair;
  resetBook();
});
