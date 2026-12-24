"use strict";
const $ = (id) => document.getElementById(id);
const SECONDS = { "1m": 60, "5m": 300, "15m": 900, "1h": 3600, "6h": 21600, "1d": 86400 };
const TIMEFRAMES = Object.keys(SECONDS);
const REFRESH_MS = 3000;
const OLD_PRICE_MS = 60000;

let view = { symbol: "BTC", tf: "1m" }; // what is on screen
let shown = null;                       // last good answer for that view
let request = 0;                        // newest request; older answers are ignored
let timer;

const two = (n) => String(n).padStart(2, "0");
const offset = -new Date().getTimezoneOffset() / 60;
const ZONE = "UTC" + (offset < 0 ? "" : "+") + offset;
const clock = (ms) => { const d = new Date(ms); return [d.getHours(), d.getMinutes(), d.getSeconds()].map(two).join(":"); };
const day = (d) => `${d.getDate()} ${d.toLocaleString("en", { month: "short" })}`;
const stamp = (ms) => `${day(new Date(ms))} ${clock(ms)} ${ZONE}`;

// Daily bars are UTC days, so they are labelled by UTC date; shorter bars use this computer's time.
function barLabel(seconds, long) {
  const d = new Date(seconds * 1000);
  if (view.tf === "1d") return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: long ? "numeric" : undefined, timeZone: "UTC" });
  const hm = `${two(d.getHours())}:${two(d.getMinutes())}`;
  return long ? `${day(d)} ${hm}` : hm;
}
function axisLabel(seconds, type) {
  if (view.tf !== "1d" && type <= 2) return day(new Date(seconds * 1000));
  return barLabel(seconds, false);
}

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const chart = LightweightCharts.createChart($("chart"), {
  autoSize: true,
  layout: { background: { color: "#000" }, textColor: css("--amber"), fontFamily: getComputedStyle(document.body).fontFamily },
  grid: { vertLines: { color: css("--grid") }, horzLines: { color: css("--grid") } },
  rightPriceScale: { borderColor: css("--line") },
  timeScale: { borderColor: css("--line"), timeVisible: true, tickMarkFormatter: axisLabel },
  localization: { timeFormatter: (t) => barLabel(t, true) },
  crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
});
const candles = chart.addSeries(LightweightCharts.CandlestickSeries, {
  upColor: css("--up"), downColor: css("--down"), borderVisible: false, wickUpColor: css("--up"), wickDownColor: css("--down"),
});
const volume = chart.addSeries(LightweightCharts.HistogramSeries, {
  priceScaleId: "", priceFormat: { type: "volume" }, color: css("--volume"), lastValueVisible: false, priceLineVisible: false,
});
volume.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
candles.priceScale().applyOptions({ scaleMargins: { top: 0.06, bottom: 0.2 } });

function decimals(price) {
  return price >= 100 ? 2 : Math.min(10, Math.max(2, 4 - Math.floor(Math.log10(price))));
}

function reply(text, bad = false) {
  $("reply").textContent = text;
  $("reply").className = bad ? "bad" : "";
}

function warn(text) {
  $("alert").textContent = text;
  $("alert").hidden = !text;
  $("chart-panel").classList.toggle("stale", Boolean(text));
}

function draw(data, isNew) {
  const places = decimals(data.price);
  candles.applyOptions({ priceFormat: { type: "price", precision: places, minMove: 10 ** -places } });
  candles.setData(data.candles);
  volume.setData(data.candles.map((c) => ({ time: c.time, value: c.volume })));
  if (isNew) chart.timeScale().setVisibleLogicalRange({ from: data.candles.length - Math.min(120, $("chart").clientWidth / 8), to: data.candles.length + 3 });
  const price = data.price.toLocaleString("en-US", { minimumFractionDigits: places, maximumFractionDigits: places });
  $("pair").textContent = data.pair;
  $("price").textContent = price;
  $("price-info").textContent = `${data.source}, last trade ${stamp(data.priceTime)}`;
  $("chart-info").textContent = `${data.candles.length} candles of ${data.tf} from ${data.source}, read ${stamp(data.fetchedAt)}`;
  const newest = data.candles.at(-1).time;
  if (data.priceTime / 1000 >= newest + 2 * SECONDS[data.tf]) $("chart-info").textContent += `. CANDLES ARE BEHIND: newest is ${barLabel(newest, true)}`;
  document.title = `${data.pair} ${price}`;
  const age = data.fetchedAt - data.priceTime;
  warn(age > OLD_PRICE_MS ? `No trade reported by ${data.source} for ${Math.round(age / 60000)} min. This price is old.` : "");
}

async function load(next) {
  clearTimeout(timer);
  const mine = ++request;
  const isNew = next !== view || !shown;
  let data;
  try {
    const answer = await fetch(`/api/chart?symbol=${encodeURIComponent(next.symbol)}&tf=${next.tf}`, { signal: AbortSignal.timeout(25000) });
    data = await answer.json();
  } catch {
    data = { error: "program_down", message: "The terminal program on this computer is not answering." };
  }
  if (mine !== request) return;
  if (!data.error && (!data.candles.length || data.price == null)) data = { error: "empty", message: `${data.source} sent no prices for ${data.pair}.` };

  if (!data.error) {
    view = next;
    shown = data;
    markTimeframe();
    draw(data, isNew);
    dispatchEvent(new Event("chart-opened"));
    if (isNew) reply(`${data.pair} open.`);
  } else if (isNew && shown) {
    // A failed switch leaves the old chart up, clearly still the old one.
    reply(`${data.message} Still showing ${shown.pair} ${shown.tf}.`, true);
  } else {
    warn(shown ? `${data.message} Old data from ${stamp(shown.fetchedAt)}. Retrying.` : `${data.message} No data to show. Retrying.`);
    if (!shown) $("pair").textContent = next.symbol;
  }
  timer = setTimeout(() => load(view), REFRESH_MS);
}

function markTimeframe() {
  for (const b of $("timeframes").children) b.setAttribute("aria-pressed", b.textContent === view.tf);
}
for (const tf of TIMEFRAMES) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = tf;
  b.onclick = () => load({ ...view, tf });
  $("timeframes").append(b);
}

$("command").onsubmit = (event) => {
  event.preventDefault();
  const symbol = $("ticker").value.trim().toUpperCase();
  if (!symbol) return;
  $("ticker").value = "";
  const [word, ...rest] = symbol.split(/\s+/);
  if (word === "ADD" || word === "DEL") return void editWatchlist(word.toLowerCase(), rest.join(""));
  openTicker(symbol);
};
function openTicker(symbol) {
  reply(`Opening ${symbol}`);
  load({ ...view, symbol });
}

const tick = () => { $("clock").textContent = `${clock(Date.now())} ${ZONE}`; };
tick();
setInterval(tick, 1000);
markTimeframe();
load(view);
