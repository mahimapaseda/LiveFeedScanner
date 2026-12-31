import { WORDS } from "./words.js";

const $ = (id) => document.getElementById(id);
const main = $("main");
let tab = location.hash === "#items" ? "items" : "summary";
let month = null; // "2026-12"
let english = false;
try { english = localStorage.getItem("language") === "en"; } catch { /* not remembered */ }

const pick = (pair) => pair?.[english ? 1 : 0] ?? "";
const t = (key, values = {}) => pick(WORDS[key]).replace(/\{(\w)\}/g, (_, k) => values[k]);
const problem = (code) => pick(WORDS.problems[code] ?? WORDS.problems.unknown);
const number = (n) => n.toLocaleString("en-US");

// Builds an element. All text goes in as text, never as HTML.
function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

let toastTimer;
function toast(text, bad = false) {
  $("toast").textContent = text;
  $("toast").className = bad ? "show bad" : "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").className = ""), bad ? 6000 : 3000);
}

async function call(method, path, body) {
  const options = { method };
  if (body instanceof FormData) options.body = body;
  else if (method !== "GET") {
    options.body = JSON.stringify(body ?? {});
    options.headers = { "Content-Type": "application/json" };
  }
  let response;
  try { response = await fetch(path, options); } catch { throw new Error("no_connection"); }
  if (response.ok) return response.json();
  const { error } = await response.json().catch(() => ({}));
  if (error === "sign_in") showSignIn();
  throw new Error(typeof error === "string" ? error : "unknown");
}

const act = (work) => async (event) => {
  const button = event?.currentTarget;
  if (button) button.disabled = true;
  try { await work(event); } catch (error) { toast(problem(error.message), true); } finally { if (button?.isConnected) button.disabled = false; }
};

// Frame -----------------------------------------------------------------------------------

function drawHeader(signedIn) {
  document.documentElement.lang = english ? "en" : "si";
  $("tabs").replaceChildren(...(signedIn ? ["summary", "items"] : []).map((name) =>
    el("button", { "aria-current": name === tab ? "page" : null, onclick: () => { tab = name; history.replaceState(null, "", `#${name}`); show(); } }, t(name))));
  $("language").textContent = t("other_language");
  $("out").textContent = t("sign_out");
  $("out").hidden = !signedIn;
}
$("language").onclick = () => {
  english = !english;
  try { localStorage.setItem("language", english ? "en" : "si"); } catch { /* not remembered */ }
  show();
};
$("out").onclick = act(async () => { await call("POST", "/api/sign-out"); showSignIn(); });

function showSignIn() {
  drawHeader(false);
  if ($("dialog").open) $("dialog").close();
  const field = el("input", { type: "password", id: "password", autocomplete: "current-password", required: true });
  main.replaceChildren(el("form", { className: "panel stack sign-in", onsubmit: (e) => {
    e.preventDefault();
    act(async () => { await call("POST", "/api/sign-in", { password: field.value }); await show(); })();
  } }, el("h1", {}, t("sign_in")), el("p", { className: "soft" }, t("sign_in_help")), el("label", { htmlFor: "password" }, t("password")), field, el("button", { className: "main" }, t("sign_in"))));
  field.focus();
}

async function show() {
  try {
    await (tab === "items" ? showItems() : showSummary());
  } catch (error) {
    if (error.message !== "sign_in") toast(problem(error.message), true);
  }
}
// Fresh numbers without a reload, but never while someone is busy with the page.
setInterval(() => {
  if ($("out").hidden || document.hidden || $("dialog").open || main.contains(document.activeElement) && document.activeElement !== main) return;
  show();
}, 30000);

// Summary ---------------------------------------------------------------------------------

const EMPTY = { ok: 0, wrong: 0, unsure: 0 };
const add = (days) => days.reduce((sum, d) => ({ ok: sum.ok + d.ok, wrong: sum.wrong + d.wrong, unsure: sum.unsure + d.unsure }), EMPTY);
const all = (c) => c.ok + c.wrong + c.unsure;
const rate = (c) => (all(c) ? ((100 * c.wrong) / all(c)).toFixed(1) + "%" : "–");
const localDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const monthName = (m) => new Date(`${m}-15T12:00`).toLocaleDateString(english ? "en-GB" : "si-LK", { month: "long", year: "numeric" });
const move = (m, by) => { const d = new Date(`${m}-15T12:00`); d.setMonth(d.getMonth() + by); return localDay(d).slice(0, 7); };

const figures = (c) => el("div", { className: "figures" },
  [["total", number(all(c))], ["ok", number(c.ok)], ["wrong", number(c.wrong)], ["unsure", number(c.unsure)], ["rate", rate(c)]].map(([name, value]) => el("div", {}, el("span", { className: "soft" }, t(name)), el("b", {}, value))));

const table = (first, rows, total) => el("table", {},
  el("thead", {}, el("tr", {}, [t(first), t("total"), t("ok"), t("wrong"), t("unsure"), t("rate")].map((h) => el("th", { scope: "col" }, h)))),
  el("tbody", {}, rows.map(([name, c]) => el("tr", {}, [name, number(all(c)), number(c.ok), number(c.wrong), number(c.unsure), rate(c)].map((v) => el("td", {}, v))))),
  total && el("tfoot", {}, el("tr", {}, [t("sum"), number(all(total)), number(total.ok), number(total.wrong), number(total.unsure), rate(total)].map((v) => el("td", {}, v)))));

function chart(byDay) {
  const count = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate();
  const days = Array.from({ length: count }, (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`);
  const most = Math.max(1, ...days.map((d) => byDay.get(d)?.wrong ?? 0));
  const top = days.find((d) => (byDay.get(d)?.wrong ?? 0) === most);
  const tip = el("div", { id: "tip", hidden: true });
  const plot = el("div", { className: "chart" }, days.map((day, index) => {
    const c = byDay.get(day) ?? EMPTY;
    const bar = Math.round((100 * c.wrong) / most);
    const text = `${day}: ${t("wrong")} ${number(c.wrong)} / ${number(all(c))} (${rate(c)})`;
    const open = () => {
      tip.textContent = text;
      tip.hidden = false;
      tip.style.cssText = index < count / 2 ? `left:${(100 * (index + 1)) / count}%` : `right:${(100 * (count - index)) / count}%`;
    };
    const close = () => (tip.hidden = true);
    return el("button", { type: "button", "aria-label": text, onmouseenter: open, onmouseleave: close, onfocus: open, onblur: close },
      c.wrong > 0 && el("i", { style: `height:max(2px, ${bar}%)` }), day === top && c.wrong > 0 && el("span", { style: `bottom:${bar}%` }, number(c.wrong)));
  }), tip);
  return el("div", {}, plot, el("div", { className: "ticks", "aria-hidden": "true" }, days.map((_, i) => el("span", {}, (i + 1) % 5 === 0 || i === 0 ? String(i + 1) : ""))));
}

async function showSummary() {
  const data = await call("GET", "/api/summary");
  if (tab !== "summary") return;
  drawHeader(true);
  const today = localDay(new Date());
  month ??= today.slice(0, 7);
  const byDay = new Map(data.days.map((d) => [d.day, d]));
  const mine = data.days.filter((d) => d.day.startsWith(month));
  const months = [...new Set(data.days.map((d) => d.day.slice(0, 7)))].reverse().slice(0, 12);
  const at = data.seenAt && new Date(data.seenAt * 1000).toLocaleString("en-GB");
  const go = (by) => () => { month = move(month, by); show(); };
  main.replaceChildren(el("div", { className: "stack" },
    !at ? el("p", { className: "note" }, t("never")) : data.now - data.seenAt > 300 ? el("p", { className: "note" }, t("old", { t: at })) : el("p", { className: "soft" }, t("fresh", { t: at })),
    el("section", { className: "panel stack" }, el("h1", {}, t("today")), figures(byDay.get(today) ?? EMPTY)),
    el("section", { className: "panel stack" },
      el("div", { className: "row" }, el("h1", {}, monthName(month)), el("div", { className: "spacer" }),
        el("button", { onclick: go(-1) }, t("before")), el("button", { onclick: go(1), disabled: month >= today.slice(0, 7) }, t("after"))),
      figures(add(mine)),
      ...(mine.length ? [el("h2", {}, t("per_day")), chart(byDay), table("day", [...mine].reverse().map((d) => [d.day, d]), add(mine))] : [el("p", { className: "soft" }, t("no_data"))])),
    months.length > 0 && el("section", { className: "panel stack" }, el("h2", {}, t("per_month")), table("month", months.map((m) => [monthName(m), add(data.days.filter((d) => d.day.startsWith(m)))])))));
}

// Dialogs ---------------------------------------------------------------------------------

function openDialog(...children) {
  const box = $("dialog");
  box.replaceChildren(el("div", { className: "stack" }, children));
  if (!box.open) box.showModal();
  return box;
}

function ask(title, note, yes, { input, value = "", danger } = {}) {
  return new Promise((resolve) => {
    const field = input && el("input", { type: "text", value, maxLength: 80, "aria-label": input, placeholder: input, autocomplete: "off" });
    const done = (answer) => { box.onclose = null; box.close(); resolve(answer); };
    const box = openDialog(el("h2", {}, title), note && el("p", { className: "soft" }, note),
      el("form", { className: "stack", onsubmit: (e) => { e.preventDefault(); done(input ? field.value.trim() || null : true); } }, field,
        el("div", { className: "row" }, el("button", { className: danger ? "danger" : "main" }, yes), el("button", { type: "button", onclick: () => done(null) }, t("cancel")))));
    box.onclose = () => box.open || resolve(null); // the event of an earlier dialog can arrive late
    field?.focus();
  });
}

// Resolves with the marked part of the picture as a JPEG.
function crop(picture) {
  return new Promise((resolve) => {
    let quarter = 0, box = [0, 0, 1, 1], from = null;
    const canvas = el("canvas"), frame = el("i"), wrap = el("div", { className: "crop" }, canvas, frame);
    const place = () => Object.assign(frame.style, { left: box[0] * 100 + "%", top: box[1] * 100 + "%", width: (box[2] - box[0]) * 100 + "%", height: (box[3] - box[1]) * 100 + "%" });
    const draw = () => {
      const w = picture.naturalWidth, h = picture.naturalHeight, zoom = Math.min(1, 3000 / Math.max(w, h)), odd = quarter % 2;
      canvas.width = Math.round((odd ? h : w) * zoom);
      canvas.height = Math.round((odd ? w : h) * zoom);
      const pen = canvas.getContext("2d");
      pen.translate(canvas.width / 2, canvas.height / 2);
      pen.rotate((quarter * Math.PI) / 2);
      pen.drawImage(picture, (-w * zoom) / 2, (-h * zoom) / 2, w * zoom, h * zoom);
      place();
    };
    const at = (e) => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map((v) => Math.min(1, Math.max(0, v))); };
    wrap.onpointerdown = (e) => { from = at(e); wrap.setPointerCapture(e.pointerId); };
    wrap.onpointermove = (e) => {
      if (!from) return;
      const to = at(e);
      box = [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])];
      place();
    };
    wrap.onpointerup = () => { from = null; if (box[2] - box[0] < 0.1 || box[3] - box[1] < 0.1) box = [0, 0, 1, 1]; place(); };
    const finish = () => {
      const w = canvas.width * (box[2] - box[0]), h = canvas.height * (box[3] - box[1]);
      const part = el("canvas", { width: Math.round(w), height: Math.round(h) });
      part.getContext("2d").drawImage(canvas, canvas.width * box[0], canvas.height * box[1], w, h, 0, 0, part.width, part.height);
      dialog.onclose = null;
      dialog.close();
      part.toBlob(resolve, "image/jpeg", 0.95);
    };
    const dialog = openDialog(el("h2", {}, t("crop_title")), el("p", { className: "soft" }, t("crop_help")), wrap, el("div", { className: "row" },
      el("button", { className: "main", onclick: finish }, t("save")), el("button", { onclick: () => { quarter = (quarter + 1) % 4; draw(); } }, t("turn")), el("button", { onclick: () => dialog.close() }, t("cancel"))));
    dialog.onclose = () => dialog.open || resolve(null);
    draw();
  });
}

const chooseFile = () => new Promise((resolve) => {
  const field = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp" });
  field.onchange = () => resolve(field.files[0] ?? null);
  field.oncancel = () => resolve(null);
  field.click();
});

const loadPicture = (source) => new Promise((resolve, reject) => {
  const image = new Image();
  image.onload = () => resolve(image);
  image.onerror = () => reject(new Error("not_an_image"));
  image.src = source;
});

// Items -----------------------------------------------------------------------------------

function status(item, running) {
  const { report } = item;
  const arrived = report && report.name === item.name && item.photos.every((id) => id in report.photos)
    && Object.keys(report.photos).every((id) => item.photos.includes(id))
    && report.views.every((v) => !item.words[v.id] || item.words[v.id].slice().sort().join("\n") === v.words.filter((w) => w.required).map((w) => w.text).sort().join("\n"));
  if (!arrived) return [running ? "wait_stop" : "sending", false];
  if (report.ready) return ["ready", true];
  return [report.views.length || item.photos.length ? "not_ready" : "needs_photo", false];
}

async function showItems() {
  const [items, summary] = await Promise.all([call("GET", "/api/products"), call("GET", "/api/summary")]);
  if (tab !== "items") return;
  drawHeader(true);
  const create = act(async () => {
    const name = await ask(t("add_item"), "", t("add"), { input: t("name") });
    if (name) { await call("POST", "/api/products", { name }); await show(); }
  });
  const upload = (item) => act(async () => {
    const file = await chooseFile();
    if (!file) return;
    const address = URL.createObjectURL(file);
    try {
      const picture = await crop(await loadPicture(address));
      if (!picture) return;
      const form = new FormData();
      form.append("photo", picture, "photo.jpg");
      await call("POST", `/api/products/${item.id}/photos`, form);
      await show();
    } finally { URL.revokeObjectURL(address); }
  });

  const drawItem = (item) => {
    const [state, good] = status(item, summary.running);
    const errors = Object.values(item.report?.photos ?? {}).filter(Boolean);
    const views = item.report?.views ?? [];
    return el("section", { className: "panel stack" },
      el("div", { className: "row" }, el("h2", {}, item.name), el("span", { className: good ? "pill" : "pill no" }, t(state)), el("div", { className: "spacer" }),
        el("button", { className: item.photos.length || views.length ? "" : "main", onclick: upload(item) }, t("add_photo")),
        el("button", { onclick: act(async () => {
          const name = await ask(t("rename"), "", t("save"), { input: t("name"), value: item.name });
          if (name) { await call("PATCH", `/api/products/${item.id}`, { name }); await show(); }
        }) }, t("rename")),
        el("button", { className: "danger", onclick: act(async () => {
          if (await ask(t("delete_q", { n: item.name }), t("delete_note"), t("delete"), { danger: true })) { await call("DELETE", `/api/products/${item.id}`); await show(); }
        }) }, t("delete"))),
      errors.map((code) => el("p", { className: "note" }, problem(code))),
      item.photos.length > 0 && el("div", { className: "photos" }, item.photos.map((id) => el("figure", {}, el("img", { src: `/api/photos/${id}`, alt: item.name }),
        el("button", { onclick: act(async () => { await call("DELETE", `/api/photos/${id}`); await show(); }) }, t("delete_photo"))))),
      views.map((view) => {
        if (!view.words.length) return view.taught ? null : el("p", { className: "note" }, t("no_words"));
        // Shows what the office chose, also while it is still on its way.
        const chosen = new Set(item.words[view.id] ?? view.words.filter((w) => w.required).map((w) => w.text));
        return el("div", { className: "stack" }, el("div", {}, el("strong", {}, t("words_title")), view.taught > 0 && el("span", { className: "soft" }, ` · ${t("taught")}`), el("p", { className: "soft" }, t("words_help"))),
          el("div", { className: "words" }, view.words.map((word) => el("label", {}, el("input", { type: "checkbox", checked: chosen.has(word.text), onchange: act(async (e) => {
            if (e.target.checked) chosen.add(word.text); else chosen.delete(word.text);
            await call("PUT", `/api/products/${item.id}/words/${view.id}`, { words: [...chosen] });
            toast(t("saved"));
            await show();
          }) }), word.text))));
      }));
  };
  main.replaceChildren(el("div", { className: "stack" },
    el("div", { className: "row" }, el("h1", {}, t("items")), el("div", { className: "spacer" }), el("button", { className: "main", onclick: create }, t("add_item"))),
    !summary.seenAt && el("p", { className: "note" }, t("never")),
    items.length ? items.map(drawItem) : el("p", { className: "panel" }, t("no_items"))));
}

show();
