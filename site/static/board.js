/* HaulTimes homepage Rate board: tabs, search, equipment filter, reader lanes from /api/summary, Post a rate. */
(function () {
  var board = document.querySelector(".board");
  if (!board) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  };
  var CA = ["AB","BC","MB","NB","NL","NS","NT","NU","ON","PE","QC","SK","YT"];
  var EQ = { van: "Dry van", reefer: "Reefer", flatbed: "Flatbed", stepdeck: "Step deck" };
  var NAMES = {};
  $$("#rb-post select[name=o] option").forEach(function (o) { if (o.value) NAMES[o.value] = o.textContent; });
  var country = function (r) { return CA.indexOf(r) >= 0 ? "CA" : "US"; };
  var mkt = function (o, d) { var a = country(o), b = country(d); return a === b ? a : "XB"; };

  var tab = store.get("ht_rb_tab") || "US", eq = "all", q = "", showAll = false, LIMIT = window.innerWidth < 640 ? 5 : 8;
  var body = $("#rb-body"), empty = $("#rb-empty"), more = $("#rb-more");
  var waiting = 0;

  function paint() {
    $$(".board .tab").forEach(function (t) { t.setAttribute("aria-selected", t.dataset.m === tab ? "true" : "false"); });
    $$(".board .eqs .chip").forEach(function (c) { c.classList.toggle("on", c.dataset.eq === eq); });
    var rows = $$("tr", body), shown = 0, match = 0;
    rows.forEach(function (tr) {
      var ok = tr.dataset.m === tab && (eq === "all" || tr.dataset.eq === eq) && (!q || tr.textContent.toLowerCase().indexOf(q) >= 0);
      if (ok) match++;
      var vis = ok && (showAll || q || match <= LIMIT);
      tr.hidden = !vis;
      if (vis) shown++;
    });
    ["XB", "US", "CA"].forEach(function (m) {
      var n = rows.filter(function (tr) { return tr.dataset.m === m; }).length;
      var el = $("#n-" + m); if (el) el.textContent = n ? n : "";
    });
    more.hidden = showAll || q || match <= LIMIT;
    more.textContent = "Show all " + match + " lanes";
    if (!match) {
      var where = { XB: "cross-border", US: "US", CA: "Canadian" }[tab];
      empty.innerHTML = q ? "No lane matches “" + esc(q) + "”." :
        "<b>No " + where + " lane has enough reports yet" + (waiting ? " · " + waiting + (waiting === 1 ? " lane is" : " lanes are") + " filling up" : "") +
        ".</b> Hauled one this week? <a href=\"#rb-post\">Post the rate</a> — it takes 20 seconds and stays anonymous.";
      empty.hidden = false;
    } else empty.hidden = true;
  }

  $$(".board .tab").forEach(function (t) { t.addEventListener("click", function () { tab = t.dataset.m; showAll = false; store.set("ht_rb_tab", tab); paint(); }); });
  $$(".board .eqs .chip").forEach(function (c) { c.addEventListener("click", function () { eq = c.dataset.eq; showAll = false; paint(); }); });
  $("#rb-q").addEventListener("input", function (e) { q = e.target.value.trim().toLowerCase(); paint(); });
  more.addEventListener("click", function () { showAll = true; paint(); });

  // Reader lanes
  function readerRow(l) {
    var cur = l.market === "CA" ? "C$" : "$";
    var ch = l.change == null ? "" : ' <em class="' + (l.change > 0 ? "up" : "dn") + '">' + (l.change > 0 ? "▲" : "▼") + Math.abs(l.change).toFixed(2) + "</em>";
    var tr = document.createElement("tr");
    tr.dataset.m = l.market; tr.dataset.eq = l.equipment; tr.className = "reader";
    tr.innerHTML = '<td class="ln"><b>' + esc(NAMES[l.o] || l.o) + " → " + esc(NAMES[l.d] || l.d) + "</b><span>" + EQ[l.equipment] + "</span></td>" +
      '<td class="rpm">' + cur + Number(l.median).toFixed(2) + ch + "</td>" +
      '<td class="rg"><span class="mid">middle half ' + Number(l.p25).toFixed(2) + "–" + Number(l.p75).toFixed(2) + "</span></td>" +
      '<td class="tot">' + l.n + " reports</td><td class=\"sr2\">Readers</td>";
    return tr;
  }
  function load() {
    fetch("/api/summary?eq=all").then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (j) {
      $$("tr.reader", body).forEach(function (tr) { tr.remove(); });
      var first = body.firstChild;
      (j.lanes || []).forEach(function (l) { body.insertBefore(readerRow(l), first); });
      waiting = j.lanes_waiting || 0;
      var d = new Date(j.updated);
      $("#rb-upd").textContent = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
      $("#rb-live").hidden = false;
      paint();
    }).catch(function () { paint(); });
  }
  // Open on a tab that has rows
  paint();
  if (!$$("tr", body).some(function (tr) { return tr.dataset.m === tab; })) {
    var m = ["US", "XB", "CA"].filter(function (x) { return $$("tr", body).some(function (tr) { return tr.dataset.m === x; }); })[0];
    if (m) { tab = m; paint(); }
  }
  load();

  // Post a rate
  var f = $("#rb-post"), postEq = "van";
  $$(".seg button", f).forEach(function (b) {
    b.addEventListener("click", function () { postEq = b.dataset.v; $$(".seg button", f).forEach(function (x) { x.classList.toggle("on", x === b); }); });
  });
  function calc() {
    var a = Number(String(f.amount.value).replace(/[$,\s]/g, "")), d = Number(String(f.distance.value).replace(/[,\s]/g, ""));
    if (f.unit.value === "km") d = d / 1.609344;
    $("#rb-calc").textContent = a > 0 && d > 0 ? "≈ " + (f.currency.value === "CAD" ? "C$" : "$") + (a / d).toFixed(2) + " per mile" : "";
  }
  function autoCurrency() {
    if (f.o.value && f.d.value) f.currency.value = mkt(f.o.value, f.d.value) === "CA" ? "CAD" : "USD";
    if (f.o.value && f.d.value && mkt(f.o.value, f.d.value) === "CA" && f.unit.value === "mi") f.unit.value = "km";
    calc();
  }
  ["o", "d"].forEach(function (k) { f[k].addEventListener("change", autoCurrency); });
  ["amount", "distance", "unit", "currency"].forEach(function (k) { f[k].addEventListener("input", calc); f[k].addEventListener("change", calc); });
  f.addEventListener("submit", function (e) {
    e.preventDefault();
    var out = $("#rb-out");
    var body = { o: f.o.value, d: f.d.value, equipment: postEq, amount: f.amount.value, currency: f.currency.value,
                 distance: f.distance.value, unit: f.unit.value, date: f.date.value, website: f.website.value };
    if (!body.o || !body.d) { out.className = "out bad"; out.textContent = "Pick where the load picked up and delivered."; return; }
    var btn = $("button.go", f); btn.disabled = true;
    fetch("/api/rate", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json(); }).then(function (j) {
        btn.disabled = false;
        if (!j.ok) { out.className = "out bad"; out.textContent = j.error || "That didn't go through. Please try again."; return; }
        out.className = "out ok";
        out.textContent = "Thanks — " + (j.currency === "CAD" ? "C$" : "$") + j.rpm.toFixed(2) + "/mi recorded. It counts toward this lane's rate.";
        f.amount.value = ""; f.distance.value = ""; calc();
        tab = mkt(body.o, body.d); store.set("ht_rb_tab", tab); load();
      }).catch(function () { btn.disabled = false; out.className = "out bad"; out.textContent = "That didn't go through. Please try again."; });
  });
})();
