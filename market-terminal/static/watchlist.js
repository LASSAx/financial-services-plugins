"use strict";
const WATCH_MS = 10000;
const SHORT = { Coinbase: "CB" };
const lastGood = new Map(); // pair -> last quote that had real numbers
let watchItems = [];
let watchRequest = 0;
let watchTimer;

const signed = (n, places) => (n > 0 ? "+" : "") + n.toLocaleString("en-US", { minimumFractionDigits: places, maximumFractionDigits: places });
// Trades from an earlier day show the date, so an old price never looks fresh.
const shortTime = (ms) => (new Date(ms).toDateString() === new Date().toDateString() ? clock(ms) : day(new Date(ms)));

function cell(text, className) {
  const td = document.createElement("td");
  td.textContent = text;
  if (className) td.className = className;
  return td;
}
function buttonCell(text, label, action) {
  const td = document.createElement("td");
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  b.setAttribute("aria-label", label);
  b.dataset.key = label;
  b.onclick = action;
  td.append(b);
  return td;
}

function drawWatchlist() {
  const focused = document.activeElement?.dataset?.key;
  $("watch-rows").replaceChildren(...watchItems.map((item) => {
    const row = document.createElement("tr");
    const quote = lastGood.get(item.pair);
    row.classList.toggle("open", shown?.pair === item.pair);
    row.classList.toggle("old", Boolean(item.error));
    row.append(buttonCell(item.pair, `Open ${item.pair}`, () => openTicker(item.pair)));
    if (quote) {
      const places = decimals(quote.price);
      const color = quote.change > 0 ? "up" : quote.change < 0 ? "down" : "";
      row.append(
        cell(quote.price.toLocaleString("en-US", { minimumFractionDigits: places, maximumFractionDigits: places }), "last"),
        cell(quote.change == null ? "n/a" : signed(quote.change, places), color),
        cell(quote.percent == null ? "n/a" : signed(quote.percent, 2) + "%", color),
        cell(`${SHORT[quote.source]} ${shortTime(quote.priceTime)}`),
      );
    } else {
      const td = cell(item.error || "loading");
      td.colSpan = 4;
      row.append(td);
    }
    row.append(buttonCell("x", `Remove ${item.pair}`, () => editWatchlist("del", item.pair)));
    return row;
  }));
  if (focused) for (const b of $("watch-rows").querySelectorAll("button")) if (b.dataset.key === focused) b.focus();
}

function watchWarn(text) {
  $("watch-alert").textContent = text;
  $("watch-alert").hidden = !text;
}

async function loadWatchlist() {
  clearTimeout(watchTimer);
  const mine = ++watchRequest;
  let data;
  try {
    const answer = await fetch("/api/watchlist", { signal: AbortSignal.timeout(25000) });
    if (!answer.ok) throw new Error(answer.status);
    data = await answer.json();
  } catch {
    data = null;
  }
  if (mine !== watchRequest) return;
  if (data) {
    watchItems = data.items;
    for (const item of watchItems) if (!item.error) lastGood.set(item.pair, item);
    const down = watchItems.some((i) => i.error === "source down");
    watchWarn(down ? `${data.source} is not answering. Crossed-out prices are old. Retrying.` : data.notice);
    if (!down) $("watch-info").textContent = `CB = ${data.source}. Read ${stamp(Date.now())}. Change is from 24 hours ago.`;
  } else {
    watchItems = watchItems.map((i) => ({ ...i, error: "program down" }));
    watchWarn("The terminal program on this computer is not answering. Retrying.");
  }
  drawWatchlist();
  watchTimer = setTimeout(loadWatchlist, WATCH_MS);
}

async function editWatchlist(action, symbol) {
  if (!symbol) return reply(`Type a coin after ${action.toUpperCase()}, for example ${action.toUpperCase()} DOGE.`, true);
  let data;
  try {
    const answer = await fetch("/api/watchlist", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, symbol }), signal: AbortSignal.timeout(25000),
    });
    data = await answer.json();
  } catch {
    data = { error: "program_down", message: "The terminal program on this computer is not answering. List not changed." };
  }
  if (data.error) return reply(data.message, true);
  reply(`${data.pair} ${action === "add" ? "added to" : "removed from"} the watchlist.`);
  const old = new Map(watchItems.map((i) => [i.pair, i]));
  watchItems = data.pairs.map((pair) => old.get(pair) || { pair });
  drawWatchlist();
  loadWatchlist();
}

addEventListener("chart-opened", drawWatchlist);
loadWatchlist();
