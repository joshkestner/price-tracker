"""Builds the static dashboard page (one self-contained HTML file) from price history."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .models import KNOWN_STORES, Item


def _num(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def _yesno(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v or "")


def _safe_url(u: str) -> str:
    return u if u.startswith(("https://", "http://")) else ""


def summarize(items: list[Item], history: list[dict]) -> list[dict]:
    out = []
    for item in items:
        rows = [r for r in history if r.get("item_id") == item.id]
        ok = [r for r in rows if r.get("status") == "ok" and _num(r.get("per_unit"))]

        # Latest reading per (store, size).
        latest: dict[tuple, dict] = {}
        for r in rows:
            latest[(r["store"], _num(r["size"]))] = r

        current = []
        for (store, size), r in sorted(latest.items(), key=lambda kv: (_store_rank(kv[0][0]), kv[0][1] or 0)):
            current.append({
                "store": store,
                "size": size,
                "price": _num(r.get("price")),
                "per_unit": _num(r.get("per_unit")),
                "regular_price": _num(r.get("regular_price")),
                "free_shipping": _yesno(r.get("free_shipping")),
                "shipping_note": r.get("shipping_note", ""),
                "status": r.get("status", ""),
                "note": r.get("note", ""),
                "checked_at": r.get("checked_at", ""),
                "url": _safe_url(r.get("source_url", "")),
            })

        # Chart series: per store, per day, the cheapest price per unit across tracked sizes.
        by_store_day: dict[str, dict[str, dict]] = defaultdict(dict)
        for r in ok:
            day = r["checked_at"][:10]
            prev = by_store_day[r["store"]].get(day)
            if prev is None or _num(r["per_unit"]) < prev["per_unit"]:
                by_store_day[r["store"]][day] = {
                    "date": day, "per_unit": _num(r["per_unit"]),
                    "price": _num(r["price"]), "size": _num(r["size"]),
                }
        series = [
            {"store": s, "points": [by_store_day[s][d] for d in sorted(by_store_day[s])]}
            for s in sorted(by_store_day, key=_store_rank)
        ]

        live = [c for c in current if c["status"] == "ok" and c["per_unit"]]
        best = min(live, key=lambda c: c["per_unit"]) if live else None
        lowest = min(ok, key=lambda r: _num(r["per_unit"])) if ok else None
        out.append({
            "id": item.id,
            "name": item.name,
            "unit": item.unit,
            "target_per_unit": item.target_per_unit,
            "best": best,
            "on_sale": bool(best and item.target_per_unit and best["per_unit"] <= item.target_per_unit),
            "lowest": {
                "per_unit": _num(lowest["per_unit"]), "store": lowest["store"],
                "date": lowest["checked_at"][:10], "size": _num(lowest["size"]),
            } if lowest else None,
            "current": current,
            "series": series,
        })
    return out


def _store_rank(store: str) -> tuple:
    return (KNOWN_STORES.index(store), "") if store in KNOWN_STORES else (len(KNOWN_STORES), store)


def build(items: list[Item], history: list[dict], out_dir: str | Path, sample: bool = False) -> Path:
    data = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "sample": sample,
        "stores": KNOWN_STORES,
        "items": summarize([i for i in items if i.active], history),
    }
    payload = json.dumps(data).replace("</", "<\\/")
    html = TEMPLATE.replace("__DATA__", payload)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "index.html"
    path.write_text(html)
    return path


TEMPLATE = r"""<title>Price Tracker</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
:root {
  color-scheme: light;
  --page: #f9f9f9; --surface: #ffffff; --ink: #191919; --ink-2: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
  --good: #006c10; --good-fill: #0aac23; --warn-ink: #8a5a00;
  --s1: #257de0; --s2: #f47230; --s3: #00b894; --s4: #f2a600; --s5: #ee7fac; --s6: #008a17; --s7: #6a4ce2; --s8: #ec4647;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
    --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
    --good: #53c556; --good-fill: #0aac23; --warn-ink: #fbb315;
    --s1: #338ced; --s2: #e76624; --s3: #00a888; --s4: #d28e05; --s5: #e24d8b; --s6: #0aac23; --s7: #9887ef; --s8: #eb6263;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
  --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
  --good: #53c556; --good-fill: #0aac23; --warn-ink: #fbb315;
  --s1: #338ced; --s2: #e76624; --s3: #00a888; --s4: #d28e05; --s5: #e24d8b; --s6: #0aac23; --s7: #9887ef; --s8: #eb6263;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--ink);
  font: 15px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 980px; margin: 0 auto; padding-block: 24px 48px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
header { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap; }
h1 { font-size: 22px; margin: 0; }
.meta { color: var(--ink-2); font-size: 13px; }
.banner { margin: 16px 0 0; padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border);
  background: var(--surface); color: var(--warn-ink); font-size: 14px; }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; margin-top: 20px; }
.card h2 { font-size: 18px; margin: 0 0 4px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 16px 0; }
.tile { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
.tile .label { color: var(--ink-2); font-size: 13px; }
.tile .value { font-size: 26px; font-weight: 650; margin: 2px 0; }
.tile .sub { color: var(--ink-2); font-size: 13px; }
.badge { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600;
  padding: 3px 10px; border-radius: 999px; border: 1px solid currentColor; }
.badge.sale { color: var(--good); }
.badge.wait { color: var(--ink-2); }
.badge svg { width: 14px; height: 14px; }
.chart-wrap { position: relative; margin-top: 8px; }
.chart-wrap svg { display: block; width: 100%; height: auto; overflow: visible; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 6px 0 4px; color: var(--ink-2); font-size: 13px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.key { display: inline-block; width: 14px; height: 2px; border-radius: 1px; }
.key.dash { background: none !important; border-top: 2px dashed var(--ink); height: 0; }
.tip { position: absolute; pointer-events: none; background: var(--surface); border: 1px solid var(--border);
  border-radius: 8px; padding: 8px 10px; font-size: 13px; box-shadow: 0 4px 16px rgba(0,0,0,.12);
  min-width: 170px; display: none; z-index: 2; }
.tip .date { color: var(--ink-2); margin-bottom: 4px; }
.tip .row { display: flex; align-items: center; gap: 8px; }
.tip .row b { font-variant-numeric: tabular-nums; }
.tip .row .who { color: var(--ink-2); }
.table-wrap { overflow-x: auto; margin-top: 16px; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--grid); white-space: nowrap; }
th { color: var(--ink-2); font-weight: 500; font-size: 13px; }
td.n { font-variant-numeric: tabular-nums; text-align: right; }
th.n { text-align: right; }
tr.best td { font-weight: 650; }
a { color: inherit; }
.muted { color: var(--ink-2); }
.empty { color: var(--ink-2); padding: 24px 0; }
@media (max-width: 520px) { .card { padding: 14px; } .tile .value { font-size: 22px; } }
</style>
<main>
  <header>
    <h1>Price Tracker</h1>
    <div class="meta" id="generated"></div>
  </header>
  <div id="banner"></div>
  <div id="items"></div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
(function () {
  const data = JSON.parse(document.getElementById("data").textContent);
  const NS = "http://www.w3.org/2000/svg";
  const $ = (tag, attrs = {}, text) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    if (text !== undefined) el.textContent = text;
    return el;
  };
  const S = (tag, attrs = {}) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    return el;
  };
  const money = (v) => v == null ? "–" : "$" + v.toFixed(2);
  const perU = (v, u) => v == null ? "–" : "$" + v.toFixed(v < 1 ? 3 : 2) + "/" + u;
  const sz = (v, u) => v == null ? "" : (+v).toString() + " " + u;
  const fmtDate = (d) => new Date(d + "T12:00:00Z").toLocaleDateString(undefined, { month: "short", day: "numeric" });

  // Color follows the store, in a fixed order (never by rank).
  const storeColor = (() => {
    const order = [...data.stores];
    for (const it of data.items) for (const s of it.series) if (!order.includes(s.store)) order.push(s.store);
    return (store) => { const i = order.indexOf(store); return i < 8 ? `var(--s${i + 1})` : "var(--ink-2)"; };
  })();

  document.getElementById("generated").textContent = "Updated " + data.generated_at;
  if (data.sample) {
    document.getElementById("banner").append($("p", { class: "banner" },
      "Sample data: these prices are made up for a preview. Real readings replace them after the first tracker run."));
  }

  const checkIcon = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const clockIcon = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M8 4.5V8l2.5 1.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';

  const root = document.getElementById("items");
  if (!data.items.length) root.append($("p", { class: "empty" }, "No items yet. Add a row to the Items tab of your sheet."));

  for (const item of data.items) {
    const card = $("section", { class: "card" });
    card.append($("h2", {}, item.name));

    const badge = $("span", { class: "badge " + (item.on_sale ? "sale" : "wait") });
    badge.innerHTML = item.on_sale ? checkIcon : clockIcon;
    badge.append(document.createTextNode(item.on_sale ? "Below your target: good time to buy" : "No sale right now"));
    card.append(badge);

    const tiles = $("div", { class: "tiles" });
    const tile = (label, value, sub) => {
      const t = $("div", { class: "tile" });
      t.append($("div", { class: "label" }, label), $("div", { class: "value" }, value), $("div", { class: "sub" }, sub));
      tiles.append(t);
    };
    const b = item.best;
    tile("Best price today", b ? perU(b.per_unit, item.unit) : "–", b ? `${b.store}, ${sz(b.size, item.unit)} for ${money(b.price)}` : "No readings yet");
    tile("Your target", item.target_per_unit ? perU(item.target_per_unit, item.unit) : "Not set",
         item.target_per_unit && b ? (item.on_sale ? "Reached" : `${perU(b.per_unit - item.target_per_unit, item.unit)} to go`) : "");
    const lo = item.lowest;
    tile("Lowest seen", lo ? perU(lo.per_unit, item.unit) : "–", lo ? `${lo.store}, ${fmtDate(lo.date)}` : "");
    card.append(tiles);

    const chartSlot = $("div");
    card.append(chartSlot, table(item));
    root.append(card);
    const draw = () => chartSlot.replaceChildren(chart(item, chartSlot.clientWidth));
    draw();
    let last = chartSlot.clientWidth, timer;
    window.addEventListener("resize", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { if (chartSlot.clientWidth !== last) { last = chartSlot.clientWidth; draw(); } }, 150);
    });
  }

  function chart(item, width) {
    const wrap = $("div", { class: "chart-wrap" });
    const series = item.series.filter(s => s.points.length);
    if (!series.length) { wrap.append($("p", { class: "empty" }, "The chart appears after the first readings.")); return wrap; }

    const legend = $("div", { class: "legend" });
    for (const s of series) {
      const sp = $("span"); const k = $("i", { class: "key" }); k.style.background = storeColor(s.store);
      sp.append(k, document.createTextNode(s.store)); legend.append(sp);
    }
    if (item.target_per_unit) {
      const sp = $("span"); sp.append($("i", { class: "key dash" }), document.createTextNode("Your target")); legend.append(sp);
    }
    wrap.append(legend);

    const dates = [...new Set(series.flatMap(s => s.points.map(p => p.date)))].sort();
    const vals = series.flatMap(s => s.points.map(p => p.per_unit));
    if (item.target_per_unit) vals.push(item.target_per_unit);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = Math.max((hi - lo) * 0.15, 0.05); lo = Math.max(0, lo - pad); hi = hi + pad;

    const W = Math.max(280, width || 900), H = W < 600 ? 230 : 300, m = { t: 10, r: 12, b: 28, l: 52 };
    const x = (d) => dates.length === 1 ? m.l + (W - m.l - m.r) / 2 :
      m.l + (dates.indexOf(d) / (dates.length - 1)) * (W - m.l - m.r);
    const y = (v) => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);

    const svg = S("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": `Price per ${item.unit} over time for ${item.name}` });

    // Grid + y ticks
    const step = niceStep((hi - lo) / 4);
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
      svg.append(S("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), stroke: "var(--grid)", "stroke-width": 1 }));
      const t = S("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end", fill: "var(--ink-2)", "font-size": 12 });
      t.textContent = "$" + v.toFixed(2); t.style.fontVariantNumeric = "tabular-nums"; svg.append(t);
    }
    // X ticks (about 6)
    const every = Math.max(1, Math.ceil(dates.length / (W < 600 ? 3 : 6)));
    dates.forEach((d, i) => {
      const last = i === dates.length - 1;
      if (!last && (i % every || dates.length - 1 - i < every * 0.7)) return;
      const t = S("text", { x: x(d), y: H - 8, "text-anchor": "middle", fill: "var(--ink-2)", "font-size": 12 });
      t.textContent = fmtDate(d); svg.append(t);
    });
    svg.append(S("line", { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, stroke: "var(--axis)", "stroke-width": 1 }));

    if (item.target_per_unit) {
      svg.append(S("line", { x1: m.l, x2: W - m.r, y1: y(item.target_per_unit), y2: y(item.target_per_unit),
        stroke: "var(--ink)", "stroke-width": 1.5, "stroke-dasharray": "6 5", opacity: 0.7 }));
    }

    for (const s of series) {
      const d = s.points.map((p, i) => (i ? "L" : "M") + x(p.date).toFixed(1) + " " + y(p.per_unit).toFixed(1)).join(" ");
      svg.append(S("path", { d, fill: "none", stroke: storeColor(s.store), "stroke-width": 2,
        "stroke-linejoin": "round", "stroke-linecap": "round" }));
      if (s.points.length === 1) {
        const p = s.points[0];
        svg.append(S("circle", { cx: x(p.date), cy: y(p.per_unit), r: 4, fill: storeColor(s.store),
          stroke: "var(--surface)", "stroke-width": 2 }));
      }
    }

    // Crosshair + tooltip
    const cross = S("line", { y1: m.t, y2: H - m.b, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" });
    const dots = S("g", { visibility: "hidden" });
    svg.append(cross, dots);
    const hit = S("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent" });
    svg.append(hit);
    wrap.append(svg);
    const tip = $("div", { class: "tip", role: "status" });
    wrap.append(tip);

    const show = (evt) => {
      const r = svg.getBoundingClientRect();
      const px = (evt.clientX - r.left) * (W / r.width);
      let best = dates[0], dist = Infinity;
      for (const d of dates) { const dd = Math.abs(x(d) - px); if (dd < dist) { dist = dd; best = d; } }
      cross.setAttribute("x1", x(best)); cross.setAttribute("x2", x(best)); cross.setAttribute("visibility", "visible");
      dots.replaceChildren(); dots.setAttribute("visibility", "visible");
      tip.replaceChildren($("div", { class: "date" }, fmtDate(best)));
      const rows = [];
      for (const s of series) {
        const p = s.points.find(p => p.date === best);
        if (!p) continue;
        rows.push([p.per_unit, s.store, p]);
        dots.append(S("circle", { cx: x(best), cy: y(p.per_unit), r: 4, fill: storeColor(s.store), stroke: "var(--surface)", "stroke-width": 2 }));
      }
      rows.sort((a, b) => a[0] - b[0]);
      for (const [, store, p] of rows) {
        const row = $("div", { class: "row" });
        const k = $("i", { class: "key" }); k.style.background = storeColor(store);
        row.append(k, $("b", {}, perU(p.per_unit, item.unit)), $("span", { class: "who" }, `${store} · ${sz(p.size, item.unit)} ${money(p.price)}`));
        tip.append(row);
      }
      tip.style.display = "block";
      const left = (x(best) / W) * r.width;
      tip.style.left = Math.min(Math.max(0, left + 12), r.width - tip.offsetWidth) + "px";
      tip.style.top = W < 600 ? (svg.getBoundingClientRect().bottom - wrap.getBoundingClientRect().top + 8) + "px" : "36px";
    };
    const hide = () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); dots.setAttribute("visibility", "hidden"); };
    hit.addEventListener("pointermove", show);
    hit.addEventListener("pointerdown", show);
    hit.addEventListener("pointerleave", hide);
    return wrap;
  }

  function niceStep(raw) {
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    for (const f of [1, 2, 2.5, 5, 10]) if (f * p >= raw) return f * p;
    return 10 * p;
  }

  function table(item) {
    const wrap = $("div", { class: "table-wrap" });
    const t = $("table");
    const head = $("tr");
    [["Store"], ["Size"], ["Price", "n"], ["Per " + item.unit, "n"], ["Was", "n"], ["Shipping"], ["Status"], ["Checked"]]
      .forEach(([h, c]) => head.append($("th", c ? { class: c } : {}, h)));
    const thead = $("thead"); thead.append(head); t.append(thead);
    const body = $("tbody");
    for (const c of item.current) {
      const tr = $("tr", item.best && c.store === item.best.store && c.size === item.best.size ? { class: "best" } : {});
      const storeCell = $("td");
      if (c.url) storeCell.append($("a", { href: c.url, target: "_blank", rel: "noopener noreferrer" }, c.store));
      else storeCell.textContent = c.store;
      const ship = c.free_shipping === "yes" ? "Free" : c.free_shipping === "no" ? (c.shipping_note || "Paid") : (c.shipping_note || "–");
      const status = { ok: "OK", suspect: "Needs a look", unavailable: "Not found", out_of_stock: "Out of stock", error: "Check failed" }[c.status] || c.status;
      const statusCell = $("td", {}, status);
      if (c.note) statusCell.title = c.note;
      if (c.status !== "ok") statusCell.className = "muted";
      tr.append(storeCell, $("td", {}, sz(c.size, item.unit)), $("td", { class: "n" }, money(c.price)),
        $("td", { class: "n" }, perU(c.per_unit, item.unit)), $("td", { class: "n" }, c.regular_price ? money(c.regular_price) : "–"),
        $("td", {}, ship), statusCell, $("td", { class: "muted" }, c.checked_at ? fmtDate(c.checked_at.slice(0, 10)) : "–"));
      body.append(tr);
    }
    t.append(body);
    wrap.append(t);
    return wrap;
  }
})();
</script>
"""
