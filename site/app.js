"use strict";
const view = document.getElementById("view"), note = document.getElementById("note"), input = document.getElementById("code");
let data = null;

const dollars = v => (v < -.004 ? "−$" : "$") + Math.abs(v).toFixed(2);
const gain = v => (v > .004 ? "+" : "") + dollars(v);
const percent = v => (v > 0 ? "+" : v < 0 ? "−" : "") + (100 * Math.abs(v)).toFixed(1) + "%";
const cents = v => (v > 0 ? "+" : v < 0 ? "−" : "") + (100 * Math.abs(v)).toFixed(1) + "¢";
const moment = at => new Date(at * 1000).toLocaleString("en-US", {dateStyle: "medium", timeStyle: "short"});
const day = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"});

function make(tag, text = "") {
  const e = document.createElement(tag);
  e.textContent = text;
  return e;
}

function table(rows, head) {
  const wrap = make("div");
  wrap.className = "scroll";
  const t = make("table"), body = make("tbody");
  if (head) {
    const h = make("thead"), line = make("tr");
    line.append(...head.map(x => make("th", x)));
    h.append(line);
    t.append(h);
  }
  for (const row of rows) {
    const line = make("tr");
    line.append(...row.map(x => make("td", x)));
    body.append(line);
  }
  t.append(body);
  wrap.append(t);
  return wrap;
}

// ---- the graph: worth, and the money put in ----

function graph(days, estimated) {
  const W = 520, H = 200, left = 34, right = 8, top = 12, bottom = 24, NS = "http://www.w3.org/2000/svg";
  const add = (tag, at, text) => {
    const e = document.createElementNS(NS, tag);
    for (const k in at) e.setAttribute(k, at[k]);
    if (text) e.textContent = text;
    svg.append(e);
    return e;
  };
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("role", "img");
  const last = days.at(-1);
  svg.setAttribute("aria-label", `Worth by day, ${day(days[0][0])} ${dollars(days[0][1])} to ${day(last[0])} ${dollars(last[1])}`);
  const highest = Math.max(...days.map(d => Math.max(d[1], d[2])));
  const step = [5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find(s => highest / s <= 4) || 10000;
  const most = Math.ceil(highest * 1.02 / step) * step;
  const x = i => left + i * (W - left - right) / Math.max(1, days.length - 1), y = v => top + (H - top - bottom) * (1 - v / most);
  for (let v = 0; v <= most; v += step) {
    add("line", {x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: "currentColor", "stroke-opacity": .15});
    add("text", {x: left - 6, y: y(v) + 4, "text-anchor": "end"}, "$" + v);
  }
  const every = Math.ceil(days.length / 5);
  days.forEach((d, i) => {
    if ((days.length - 1 - i) % every === 0) add("text", {x: x(i), y: H - 6, "text-anchor": i === days.length - 1 ? "end" : "middle"}, day(d[0]));
  });
  const path = column => days.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(d[column]).toFixed(1)}`).join("");
  add("path", {d: path(2), fill: "none", stroke: "currentColor", "stroke-width": 1, "stroke-dasharray": "4 4"});
  add("path", {d: path(1), fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linejoin": "round"});
  const line = add("line", {y1: top, y2: H - bottom, stroke: "currentColor", visibility: "hidden"});
  const dot = add("circle", {r: 4, fill: "currentColor", visibility: "hidden"});
  const figure = make("figure"), said = make("figcaption");
  const tell = i => {
    const d = days[i], about = estimated.includes(d[0]) ? "about " : "";
    said.textContent = `${day(d[0])}: worth ${about}${dollars(d[1])} (line), put in ${dollars(d[2])} (dashes)`;
  };
  svg.addEventListener("pointermove", e => {
    const box = svg.getBoundingClientRect(), at = (e.clientX - box.left) / box.width * W;
    const i = Math.max(0, Math.min(days.length - 1, Math.round((at - left) / (W - left - right) * (days.length - 1))));
    for (const [k, v] of [["x1", x(i)], ["x2", x(i)], ["visibility", "visible"]]) line.setAttribute(k, v);
    for (const [k, v] of [["cx", x(i)], ["cy", y(days[i][1])], ["visibility", "visible"]]) dot.setAttribute(k, v);
    tell(i);
  });
  svg.addEventListener("pointercancel", () => {
    line.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
  });
  svg.addEventListener("pointerleave", () => {
    line.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    tell(days.length - 1);
  });
  tell(days.length - 1);
  figure.append(svg, said);
  return figure;
}

// ---- the pages ----

// from the lowest to the highest of the last half hour, or one number if they look the same
function range(low, high, form) {
  const [a, b] = [form(low), form(high)];
  return a === b ? a : `${a} to ${b}`;
}

function front() {
  view.replaceChildren(table([
    ["P&L, over the last 30 min", range(...data.percent, percent)],
    ["Made per $1 bet", cents(data.per_dollar)],
  ]));
}

function head(name, d, came, out) {
  const [low, high] = d.swing;
  return [make("p", name), table([
    ["Worth", dollars(d.worth)],
    ["Over the last 30 min", range(d.worth + low, d.worth + high, dollars)],
    ["Put in", dollars(came)],
    ...(out > .004 ? [["Taken out", dollars(out)]] : []),
    ["Profit", gain(d.profit) + (came ? ` (${percent(d.profit / came)})` : "")],
    ["Over the last 30 min", range(d.profit + low, d.profit + high, gain)],
  ])];
}

function deposit(d) {
  view.replaceChildren(...head(`Deposit ${d.id}, if cashed out right now:`, d, d.amount, d.out), table([
    ["Came in", moment(d.at) + (d.bonus ? ", bonus" : "")],
    ["Share of the portfolio", (100 * d.share).toFixed(1) + "%"],
    ["Price of a unit then", "$" + d.price.toFixed(4)],
    ["Price of a unit now", "$" + d.now.toFixed(4)],
  ]), back());
}

function shadowCapacity(summary) {
  if (!summary) return make("p", "Shadow capacity · awaiting observations at 1×, 2×, 5×, 10× and 100×.");
  const box = make("div"), amount = n => n == null ? "–" : gain(n);
  box.className = "scroll";
  box.append(make("p", `Shadow capacity · simulated · updated ${moment(summary.at)}`),
    table(summary.rows.map(r => [r.scale + "×", r.filled + " / " + r.intended, r.events,
      amount(r.net), amount(r.without_best), amount(r.extra)]),
      ["Size", "Filled / wanted", "Resolved events", "Net", "Ex best", "Extra vs 1×"]));
  const one = summary.rows[0];
  box.append(make("p", `1× matched buys: ${one.matched}. Simulated ${one.modeled} contracts, actual ${one.actual}. ${one.pending} event groups pending.`));
  return box;
}

function owner(d, deposits) {
  const ofDay = x => x ? `${gain(x[1])}, ${day(x[0])}` : "–", box = make("div");
  box.className = "scroll";
  box.append(table(deposits.map(d => [d.id, moment(d.at), dollars(d.amount), dollars(d.worth), gain(d.profit)]),
                   ["ID", "Came in", "Put in", "Worth", "Profit"]));
  view.replaceChildren(...head("Whole portfolio, if everything was sold right now:", d, d.came, d.came - d.put_in),
                       graph(d.days, d.estimated), table([
    ["Today", d.today === null ? "–" : gain(d.today)],
    ["Last 7 days", gain(d.week)],
    ["Growth of $1 since day one", `$${(1 + d.growth).toFixed(3)} (${percent(d.growth)})`],
    ["Made per $1 bet", cents(d.per_dollar)],
    ["Made per $1 held overnight", cents(d.per_night)],
    ["Days up", `${d.up} of ${d.of}`],
    ["Best day", ofDay(d.best)],
    ["Worst day", ofDay(d.worst)],
    ["Deepest fall from a high", percent(d.fall)],
    ["Fees paid", dollars(d.fees)],
    ["Worth at middle prices", dollars(d.middle)],
  ]), shadowCapacity(d.shadow), make("p", "All deposits:"), box, back());
}

function back() {
  const a = make("a", "Back");
  a.href = "#";
  return a;
}

// ---- opening a page: its numbers are encrypted with its code ----

const bytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));

async function unlock(code) {
  const text = new TextEncoder(), key = await crypto.subtle.importKey("raw", text.encode(code), "PBKDF2", false, ["deriveBits"]);
  const made = new Uint8Array(await crypto.subtle.deriveBits(
    {name: "PBKDF2", hash: "SHA-256", salt: text.encode(data.salt), iterations: 300000}, key, 384));
  const found = data.sealed[Array.from(made.slice(0, 16), b => b.toString(16).padStart(2, "0")).join("")];
  if (!found) return null;
  const raw = bytes(found), aes = await crypto.subtle.importKey("raw", made.slice(16), "AES-GCM", false, ["decrypt"]);
  return JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({name: "AES-GCM", iv: raw.slice(0, 12)}, aes, raw.slice(12))));
}

// spaces and capitals do not matter
const tidy = text => (text.toLowerCase().match(/[0-9a-z]/g) || []).join("").slice(0, 64);

function age() {
  if (!data) return;
  const minutes = Math.max(0, Math.round((Date.now() / 1000 - data.updated) / 60));
  const ago = minutes < 90 ? `${minutes} min` : minutes < 2880 ? `${Math.round(minutes / 60)} hours` : `${Math.round(minutes / 1440)} days`;
  note.textContent = `Updated ${ago} ago.` + (data.fits ? "" : " The cash does not add up at the moment, so these numbers may be off.");
}

const asked = () => tidy(location.hash.replace(/%[0-9a-f]{2}/gi, ""));

async function draw() {
  if (!data) return;
  const code = asked();
  if (!code) return front();
  const found = await unlock(code);
  if (code !== asked()) return;  // another one was asked for meanwhile
  if (!found) view.replaceChildren(make("p", `No deposit has the ID ${code}. A new one can take some minutes to show up.`), back());
  else if (found.deposits) owner(found.whole, found.deposits);
  else deposit(found.deposit);
}

async function load() {
  try {
    const answer = await fetch("data.json?" + Date.now(), {cache: "no-store"});
    if (!answer.ok) throw new Error(answer.status);
    data = await answer.json();
    age();
    await draw();
  } catch (e) {
    if (!data) view.textContent = "The numbers could not be loaded. Try again in a minute.";
  }
}

document.getElementById("look").addEventListener("submit", e => {
  e.preventDefault();
  location.hash = tidy(input.value);
  input.value = "";
});
addEventListener("hashchange", draw);
setInterval(age, 30000);
setInterval(load, 60000);
load();
