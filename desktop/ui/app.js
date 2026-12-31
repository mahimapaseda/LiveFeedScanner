import { WORDS } from "./words.js";

const $ = (id) => document.getElementById(id);
const main = $("main");
let state = null;
let tab = "live";
let shown = null; // what the main area was last built for
let lastSeen = null;
let lastMessage = Date.now();

// Text ------------------------------------------------------------------------------------

const lang = () => (state?.language === "en" ? 1 : 0);
const pick = (pair) => pair?.[lang()] ?? "";
const t = (key, values = {}) => pick(WORDS[key]).replace(/\{(\w)\}/g, (_, k) => values[k]);
const problem = (code) => pick(WORDS.problems[code] ?? WORDS.problems.unknown);
const reason = (code) => pick(WORDS.reasons[code]);

// Builds an element. All text goes in as text, never as HTML.
function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

let toastTimer;
function toast(text, bad = false) {
  const box = $("toast");
  box.textContent = text;
  box.className = bad ? "show bad" : "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.className = ""), bad ? 6000 : 3000);
}

// Server ----------------------------------------------------------------------------------

async function call(method, path, body) {
  const options = { method };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.body = JSON.stringify(body);
    options.headers = { "Content-Type": "application/json" };
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("no_connection");
  }
  if (response.ok) return response.headers.get("Content-Type")?.includes("json") ? response.json() : null;
  if (response.status === 423) {
    if (await askPin()) return call(method, path, body);
    throw new Error("locked");
  }
  const answer = await response.json().catch(() => ({}));
  throw new Error(typeof answer.error === "string" ? answer.error : "unknown");
}

// Runs an action from a button: shows problems, and blocks double clicks.
const act = (work) => async (event) => {
  const button = event?.currentTarget;
  if (button) button.disabled = true;
  try {
    await work(event);
  } catch (error) {
    toast(problem(error.message), true);
  } finally {
    if (button?.isConnected) button.disabled = false;
  }
};

function connect() {
  const socket = new WebSocket(`ws://${location.host}/api/live`);
  socket.onmessage = (event) => {
    lastMessage = Date.now();
    const before = state;
    state = JSON.parse(event.data);
    update(before);
  };
  socket.onclose = () => setTimeout(connect, 1000);
}

// Dialogs ---------------------------------------------------------------------------------

function openDialog(...children) {
  const box = $("dialog");
  box.replaceChildren(el("div", { className: "stack" }, children));
  if (!box.open) box.showModal();
  return box;
}
const closeDialog = () => $("dialog").close();

function ask(title, note, yes, { input, danger, value = "", type = "text" } = {}) {
  return new Promise((resolve) => {
    const field = input && el("input", { type, value, maxLength: 80, "aria-label": input, autocomplete: "off" });
    const done = (answer) => {
      box.onclose = null;
      closeDialog();
      resolve(answer);
    };
    const box = openDialog(
      el("h2", {}, title),
      note && el("p", { className: "soft" }, note),
      el("form", { className: "stack", onsubmit: (e) => { e.preventDefault(); done(input ? field.value.trim() || null : true); } },
        field,
        el("div", { className: "row" },
          el("button", { className: danger ? "danger" : "main" }, yes),
          el("button", { type: "button", onclick: () => done(null) }, t("cancel")))),
    );
    box.onclose = () => box.open || resolve(null); // the event of an earlier dialog can arrive late
    field?.focus();
  });
}

async function askPin() {
  const pin = await ask(t("pin_enter"), "", t("unlock"), { input: t("pin"), type: "password" });
  if (!pin) return false;
  await call("POST", "/api/unlock", { pin });
  return true;
}

// Lets a person drag a box on a picture. Resolves with fractions and the drawn canvas.
function markBox(title, note, picture, { turnable = false, start = null } = {}) {
  return new Promise((resolve) => {
    let quarter = 0;
    let box = start ?? [0.05, 0.05, 0.95, 0.95];
    const canvas = el("canvas");
    const frame = el("i");
    const wrap = el("div", { className: "crop wrap" }, canvas, frame);
    const show = () => {
      Object.assign(frame.style, { left: box[0] * 100 + "%", top: box[1] * 100 + "%", width: (box[2] - box[0]) * 100 + "%", height: (box[3] - box[1]) * 100 + "%" });
    };
    const draw = () => {
      const w = picture.naturalWidth, h = picture.naturalHeight;
      const zoom = Math.min(1, 1600 / Math.max(w, h));
      const odd = quarter % 2;
      canvas.width = Math.round((odd ? h : w) * zoom);
      canvas.height = Math.round((odd ? w : h) * zoom);
      const pen = canvas.getContext("2d");
      pen.translate(canvas.width / 2, canvas.height / 2);
      pen.rotate((quarter * Math.PI) / 2);
      pen.drawImage(picture, (-w * zoom) / 2, (-h * zoom) / 2, w * zoom, h * zoom);
      show();
    };
    let from = null;
    const at = (e) => {
      const r = canvas.getBoundingClientRect();
      return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map((v) => Math.min(1, Math.max(0, v)));
    };
    wrap.onpointerdown = (e) => { from = at(e); wrap.setPointerCapture(e.pointerId); };
    wrap.onpointermove = (e) => {
      if (!from) return;
      const to = at(e);
      box = [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])];
      show();
    };
    wrap.onpointerup = () => {
      from = null;
      if (box[2] - box[0] < 0.1 || box[3] - box[1] < 0.1) box = [0, 0, 1, 1];
      show();
    };
    const done = (answer) => { dialog.onclose = null; closeDialog(); resolve(answer); };
    const dialog = openDialog(
      el("h2", {}, title), el("p", { className: "soft" }, note), wrap,
      el("div", { className: "row" },
        el("button", { className: "main", onclick: () => done({ box, canvas }) }, t("save")),
        turnable && el("button", { onclick: () => { quarter = (quarter + 1) % 4; draw(); } }, t("turn")),
        el("button", { onclick: () => done(null) }, t("cancel"))),
    );
    dialog.onclose = () => dialog.open || resolve(null);
    draw();
  });
}

function loadPicture(source) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("not_an_image"));
    image.src = source;
  });
}

function chooseFile(accept) {
  return new Promise((resolve) => {
    const field = el("input", { type: "file", accept });
    field.onchange = () => resolve(field.files[0] ?? null);
    field.oncancel = () => resolve(null);
    field.click();
  });
}

// Frame of the page -----------------------------------------------------------------------

function drawHeader() {
  document.documentElement.lang = lang() ? "en" : "si";
  $("tabs").replaceChildren(...["live", "products", "history", "settings"].map((name) =>
    el("button", { "aria-current": name === tab ? "page" : null, onclick: () => go(name) }, t(name))));
  $("language").textContent = t("other_language");
  $("office").textContent = pick(WORDS.office_status[state.office]);
  $("office").hidden = state.office === "off";
  $("office").className = state.office === "ok" ? "pill" : "pill no";
  $("lock").textContent = t("lock");
  $("lock").hidden = !state.hasPin || state.locked;
}
$("language").onclick = act(() => call("PUT", "/api/settings", { language: lang() ? "si" : "en" }));
$("lock").onclick = act(() => call("POST", "/api/lock"));

function go(name) {
  tab = name;
  shown = null;
  update(state);
}

function update(before) {
  if (!state) return;
  const key = `${tab}/${state.language}`;
  if (!before || before.language !== state.language || before.locked !== state.locked || before.hasPin !== state.hasPin || before.office !== state.office || shown !== key) drawHeader();
  drawAlarm();
  if (shown !== key) {
    shown = key;
    ({ live: buildLive, products: buildProducts, history: buildHistory, settings: buildSettings })[tab]();
  }
  if (tab === "live") updateLive();
  updateTeaching(before);
}

function drawAlarm() {
  const lost = Date.now() - lastMessage > 4000;
  const active = lost || (state?.running && state.fault);
  $("alarm").hidden = !active;
  if (!active) return;
  const [title, text, button] = $("alarm").children;
  title.textContent = t("not_scanning");
  text.textContent = problem(lost ? "no_connection" : state.fault);
  button.textContent = t("acknowledge");
  button.hidden = lost;
}
$("alarm").lastElementChild.onclick = act(() => call("POST", "/api/scan", { on: false }));
setInterval(drawAlarm, 1000);

// Live ------------------------------------------------------------------------------------

let live = {};
async function buildLive() {
  const camera = el("img", { src: `/api/picture?${Date.now()}`, alt: t("camera") });
  live = {
    camera,
    choice: el("select", { "aria-label": t("expected") }),
    verdict: el("div", { className: "verdict", "aria-live": "assertive" }),
    counts: el("div", { className: "counts" }),
    button: el("button", { className: "big main", onclick: act(() => call("POST", "/api/scan", { on: !state.running })) }),
    sound: el("p", { className: "note", hidden: true }),
  };
  live.choice.onchange = act(async () => call("POST", "/api/active", { products: live.choice.value ? [live.choice.value] : [] }));
  main.replaceChildren(el("div", { className: "live" },
    el("div", { className: "camera" }, camera),
    el("div", { className: "side" },
      el("label", { className: "stack" }, el("span", { className: "soft" }, t("expected")), live.choice),
      live.verdict, live.sound, live.counts, live.button)));
  lastSeen = null;
  const mine = live;
  mine.products = await call("GET", "/api/products").catch(() => []);
  if (mine === live) updateLive();
}

function updateLive() {
  if (!live.products) return;
  const active = state.active;
  // Rebuilt only on a change, because a rebuild would close the list while someone is choosing.
  const choices = JSON.stringify([active, live.products.map((p) => [p.id, p.name, p.ready])]);
  if (choices !== live.choices) live.choice.replaceChildren(
    el("option", { value: "" }, active.length > 1 ? t("several") : t("choose")),
    ...live.products.filter((p) => p.ready).map((p) => el("option", { value: p.id, selected: active.length === 1 && active[0] === p.id }, p.name)));
  live.choices = choices;
  live.choice.disabled = state.running;

  const setUp = [
    ["step_camera", !["no_camera", "camera_lost"].includes(state.fault), () => go("settings")],
    ["step_belt", state.belt, () => go("settings")],
    ["step_product", live.products.some((p) => p.ready), () => go("products")],
    ["step_choose", active.length > 0, null],
  ];
  const ready = setUp.every(([, done]) => done) && !state.fault;
  live.button.textContent = t(state.running ? "stop" : "start");
  live.button.className = state.running ? "big stop" : "big main";
  live.button.disabled = !state.running && !ready;

  const silent = !state.sound || state.soundFailed;
  live.sound.hidden = !silent;
  live.sound.textContent = t(state.soundFailed ? "sound_failed" : "sound_off");

  live.counts.replaceChildren(...["ok", "wrong", "unsure"].map((v) =>
    el("div", { className: v }, el("b", {}, String(state.today[v] ?? 0)), t(v))));

  const last = state.last;
  const key = JSON.stringify([last?.at, last?.id, state.running, ready, state.fault, setUp.map((s) => s[1])]);
  if (key === lastSeen) return;
  lastSeen = key;
  if (!state.running && !(last && ready)) {
    live.verdict.className = "verdict";
    live.verdict.replaceChildren(ready ? el("div", { className: "word" }, t("ready")) : el("div", { className: "stack" },
      el("ol", { className: "steps" }, setUp.map(([name, done, open]) =>
        el("li", { className: done ? "done" : "" }, done || !open ? t(name) : el("button", { onclick: open }, t(name))))),
      state.fault && el("p", { className: "note" }, problem(state.fault))));
  } else if (!last) {
    live.verdict.className = "verdict";
    live.verdict.replaceChildren(el("div", { className: "word" }, t("waiting")));
  } else {
    live.verdict.className = `verdict ${last.verdict} new`;
    live.verdict.replaceChildren(...[
      el("div", { className: "word" }, t(last.verdict)),
      last.name && el("div", { className: "detail" }, last.name),
      reason(last.reason) && el("div", {}, reason(last.reason)),
      last.detail && el("div", { className: "detail" }, last.detail),
      last.id && last.verdict !== "ok" && el("img", { src: `/api/events/${last.id}/picture`, alt: "", onerror: (e) => e.target.remove() }),
      el("div", {}, new Date(last.at * 1000).toLocaleTimeString("en-GB")),
    ].filter(Boolean));
  }
}

// Products --------------------------------------------------------------------------------

async function buildProducts() {
  const page = el("div", { className: "page stack" });
  main.replaceChildren(page);
  const products = await call("GET", "/api/products").catch(() => []);
  const refresh = () => tab === "products" && buildProducts();
  const office = state.office !== "off";

  const add = act(async () => {
    const name = await ask(t("add_product"), "", t("add"), { input: t("name") });
    if (!name) return;
    await call("POST", "/api/products", { name });
    refresh();
  });

  const upload = (product) => act(async () => {
    const file = await chooseFile("image/*");
    if (!file) return;
    const address = URL.createObjectURL(file);
    try {
      const marked = await markBox(t("crop_title"), t("crop_help"), await loadPicture(address), { turnable: true });
      if (!marked) return;
      const picture = await new Promise((resolve) => marked.canvas.toBlob(resolve, "image/jpeg", 0.95));
      const form = new FormData();
      form.append("photo", picture, "photo.jpg");
      form.append("crop", marked.box.join(","));
      await call("POST", `/api/products/${product.id}/photos`, form);
      refresh();
    } finally {
      URL.revokeObjectURL(address);
    }
  });

  const remove = (product) => act(async () => {
    if (!(await ask(t("delete_product_q", { n: product.name }), t("delete_note"), t("delete"), { danger: true }))) return;
    await call("DELETE", `/api/products/${product.id}`);
    refresh();
  });
  const rename = (product) => act(async () => {
    const name = await ask(t("rename"), "", t("save"), { input: t("name"), value: product.name });
    if (!name) return;
    await call("PATCH", `/api/products/${product.id}`, { name });
    refresh();
  });

  page.replaceChildren(
    el("div", { className: "row" }, el("h1", {}, t("products")), el("div", { className: "spacer" }), !office && el("button", { className: "main", onclick: add }, t("add_product"))),
    ...(office ? [el("p", { className: "panel" }, t("from_office"))] : []),
    ...(products.length ? [] : [el("p", { className: "panel" }, t("no_products"))]),
    ...products.map((product) => el("section", { className: "panel stack" },
      el("div", { className: "row" },
        el("h2", {}, product.name),
        el("span", { className: product.ready ? "pill" : "pill no" }, t(product.ready ? "product_ready" : "product_not_ready")),
        el("div", { className: "spacer" }),
        el("button", { className: product.ready ? "" : "main", onclick: act(() => call("POST", `/api/products/${product.id}/teach`)) }, t("teach")),
        !office && [
          el("button", { onclick: upload(product) }, t("upload")),
          el("button", { onclick: rename(product) }, t("rename")),
          el("button", { className: "danger", onclick: remove(product) }, t("delete"))]),
      product.sameWordsAs.length > 0 && el("p", { className: "note" }, `${t("same_words")} ${product.sameWordsAs.join(", ")}`),
      product.views.map((view) => drawView(view, refresh)))));
}

function drawView(view, refresh) {
  const save = act(async () => {
    try {
      await call("PUT", `/api/views/${view.id}/words`, view.words);
      toast(t("saved"));
    } finally {
      refresh();
    }
  });
  return el("div", { className: "view" },
    el("div", { className: "stack" },
      el("img", { src: `/api/views/${view.id}/picture`, alt: "" }),
      el("span", { className: "soft" }, view.taught ? t("taught_from", { n: view.taught }) : t("from_photo")),
      (view.taught > 0 || state.office === "off") && el("button", { onclick: act(async () => { await call("DELETE", `/api/views/${view.id}`); refresh(); }) }, t("delete_side"))),
    el("div", { className: "stack" },
      el("h2", {}, t("words_title")),
      view.words.some((w) => w.required) ? el("p", { className: "soft" }, t("words_help")) : el("p", { className: "note" }, t("no_words")),
      el("div", { className: "words" }, view.words.map((word) => el("label", {},
        el("input", { type: "checkbox", checked: word.required, disabled: state.office !== "off", onchange: (e) => { word.required = e.target.checked; save(); } }), word.text)))));
}

let teachingShown = false;
function updateTeaching(before) {
  const now = state.teaching;
  if (!now) {
    if (teachingShown) closeDialog();
    teachingShown = false;
    return;
  }
  if (now.state === "done" || now.state === "failed") {
    if (before?.teaching?.state !== now.state || !teachingShown) {
      const good = now.state === "done";
      toast(good ? [t("teach_done"), now.odd ? t("teach_odd", { n: now.odd }) : ""].join(" ") : problem(now.error), !good);
      call("POST", "/api/teach/cancel").catch(() => {});
      if (tab === "products") buildProducts();
    }
    return;
  }
  if (!teachingShown) {
    teachingShown = true;
    const box = openDialog(
      el("h2", { id: "teach-title" }), el("p", {}, t("teach_help")),
      el("img", { src: `/api/picture?${Date.now()}`, alt: t("camera"), id: "teach-view" }),
      el("div", { className: "meter" }, el("i", { id: "teach-bar" })), el("p", { id: "teach-count", "aria-live": "polite" }),
      el("div", { className: "row" },
        el("button", { className: "main", id: "teach-finish", onclick: act(() => call("POST", "/api/teach/finish")) }, t("finish")),
        el("button", { id: "teach-cancel", onclick: act(() => call("POST", "/api/teach/cancel")) }, t("cancel"))));
    $("teach-view").style.cssText = "width:100%;max-height:45vh;object-fit:contain;background:#000";
    box.onclose = () => { if (state.teaching?.state === "collecting") call("POST", "/api/teach/cancel").catch(() => {}); };
    call("GET", "/api/products").then((all) => {
      const title = $("teach-title");
      if (title) title.textContent = t("teach_title", { n: all.find((p) => p.id === now.product)?.name ?? "" });
    }).catch(() => {});
  }
  const working = now.state === "working";
  $("teach-bar").style.width = Math.min(100, (100 * now.count) / now.good) + "%";
  $("teach-count").textContent = working ? t("working") : t("passes", { n: now.count, m: now.need });
  $("teach-finish").disabled = working || now.count < now.need;
  $("teach-cancel").disabled = working;
}

// History ---------------------------------------------------------------------------------

async function buildHistory() {
  let filter = "";
  let oldest = null;
  const list = el("div", { className: "events" });
  const more = el("button", { onclick: act(() => load(false)) }, t("more"));
  const filters = el("div", { className: "row" });

  const drawFilters = () => filters.replaceChildren(...["", "wrong", "unsure", "ok"].map((v) =>
    el("button", { "aria-pressed": String(filter === v), onclick: act(async () => { filter = v; drawFilters(); await load(true); }) }, t(v || "all"))));

  const drawEvent = (event) => {
    const answers = el("div", { className: "row" });
    const drawAnswers = () => answers.replaceChildren(el("span", { className: "soft" }, t("really")),
      ...[["right", "right"], ["wrong", "wrong_one"]].map(([value, label]) => el("button", {
        "aria-pressed": String(event.review === value),
        onclick: act(async () => {
          const answer = event.review === value ? null : value;
          await call("POST", `/api/events/${event.id}/review`, { answer });
          event.review = answer;
          drawAnswers();
        }),
      }, t(label))));
    drawAnswers();
    return el("article", { className: `event ${event.verdict}` },
      event.picture && el("img", { src: `/api/events/${event.id}/picture`, alt: "", loading: "lazy", onerror: (e) => e.target.remove() }),
      el("div", {},
        el("strong", {}, t(event.verdict)), " ", el("span", { className: "soft" }, new Date(event.at * 1000).toLocaleString("en-GB")),
        el("p", {}, event.expected),
        el("p", { className: "detail" }, [reason(event.reason), event.detail].filter(Boolean).join(": ")), answers));
  };

  async function load(fresh) {
    const query = new URLSearchParams();
    if (filter) query.set("verdict", filter);
    if (!fresh && oldest) query.set("before", oldest);
    const events = await call("GET", `/api/events?${query}`);
    if (fresh) list.replaceChildren();
    list.append(...events.map(drawEvent));
    if (!list.children.length) list.append(el("p", { className: "soft" }, t("no_events")));
    oldest = events.at(-1)?.id ?? oldest;
    more.hidden = events.length < 50;
  }

  drawFilters();
  main.replaceChildren(el("div", { className: "stack" },
    el("div", { className: "row" }, filters, el("div", { className: "spacer" }),
      el("a", { className: "button", href: "/api/report.csv?days=1", download: "" }, t("report")),
      el("a", { className: "button", href: "/api/report.csv?days=30", download: "" }, t("report_month"))),
    list, more));
  await load(true).catch((error) => toast(problem(error.message), true));
}

// Settings --------------------------------------------------------------------------------

async function buildSettings() {
  const page = el("div", { className: "page stack" });
  main.replaceChildren(page);
  const settings = await call("GET", "/api/settings").catch(() => null);
  if (!settings) return;
  const put = (values) => call("PUT", "/api/settings", values).then(() => toast(t("saved")));
  const card = (title, help, ...children) => el("section", { className: "panel stack" }, el("h2", {}, title), help && el("p", { className: "soft" }, help), ...children);

  const source = el("input", { type: "text", value: settings.source, "aria-label": t("source"), autocomplete: "off", spellcheck: false });
  const length = el("input", { type: "number", min: 6, max: 4999, placeholder: "mm", "aria-label": t("size") });
  const days = el("input", { type: "number", min: 1, max: 3650, value: settings.keep_days, id: "days" });
  const space = el("input", { type: "number", min: 1, max: 2000, value: settings.keep_gb, id: "space" });
  const pin = el("input", { type: "password", inputMode: "numeric", maxLength: 12, pattern: "\\d{4,12}", "aria-label": t("pin"), autocomplete: "new-password" });
  const officeUrl = el("input", { type: "text", value: settings.office_url, id: "office-url", autocomplete: "off", spellcheck: false });
  const officeKey = el("input", { type: "password", id: "office-key", autocomplete: "off", placeholder: settings.office_url ? t("office_saved_key") : "" });
  const link = async (url, key) => { await call("PUT", "/api/office", { url, key }); toast(t("saved")); buildSettings(); };
  length.style.width = pin.style.width = "12rem";

  const markArea = act(async () => {
    const picture = await new Promise((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = () => reject(new Error("camera_lost"));
      setTimeout(() => reject(new Error("camera_lost")), 5000);
      image.src = `/api/picture?${Date.now()}`;
    });
    const marked = await markBox(t("area"), t("area_help"), picture, { start: settings.area });
    picture.src = "";
    if (!marked) return;
    settings.area = marked.box;
    await put({ area: marked.box });
  });

  page.append(
    card(t("camera"), t("source_help"), el("form", { className: "row", onsubmit: (e) => { e.preventDefault(); act(() => put({ source: source.value }))(); } },
      el("div", { className: "spacer" }, source), el("button", { className: "main" }, t("save")))),
    card(t("belt"), t("belt_help"), el("div", { className: "row" },
      el("button", { onclick: act(async () => { await call("POST", "/api/belt"); toast(t("belt_done")); }) }, t("belt_button")))),
    card(t("area"), t("area_help"), el("div", { className: "row" }, el("button", { onclick: markArea }, t("area_button")))),
    card(t("size"), t("size_help"), el("form", { className: "row", onsubmit: (e) => {
      e.preventDefault();
      act(async () => { await call("POST", "/api/calibrate", { mm: Number(length.value) }); toast(t("size_done")); })();
    } }, length, el("button", {}, t("save")), state.calibrated && el("span", { className: "pill" }, t("calibrated")))),
    card(t("alerts"), "", el("div", { className: "row" },
      el("label", { className: "row" }, el("input", { type: "checkbox", checked: settings.sound, onchange: (e) => act(() => put({ sound: e.target.checked }))() }), t("sound")),
      el("button", { onclick: act(async () => { if (!(await call("POST", "/api/alert/test")).ok) toast(t("sound_failed"), true); }) }, t("test")))),
    card(t("office"), t("office_help"), el("form", { className: "form", onsubmit: (e) => { e.preventDefault(); act(() => link(officeUrl.value, officeKey.value))(); } },
      el("label", { htmlFor: "office-url" }, t("office_url")), officeUrl, el("label", { htmlFor: "office-key" }, t("office_key")), officeKey, el("span"),
      el("div", { className: "row" }, el("button", {}, t("save")), settings.office_url && el("button", { type: "button", onclick: act(() => link("", "")) }, t("office_unlink"))))),
    card(t("storage"), "", el("form", { className: "form", onsubmit: (e) => { e.preventDefault(); act(() => put({ keep_days: Number(days.value), keep_gb: Number(space.value) }))(); } },
      el("label", { htmlFor: "days" }, t("keep_days")), days, el("label", { htmlFor: "space" }, t("keep_gb")), space, el("span"), el("button", {}, t("save")))),
    card(t("backup"), "", el("div", { className: "row" },
      el("button", { onclick: act(async () => { await call("GET", "/api/backup/allowed"); location.assign("/api/backup"); }) }, t("backup_make")),
      el("button", { onclick: act(async () => {
        const file = await chooseFile(".zip");
        if (!file || !(await ask(t("restore"), t("restore_q"), t("restore"), { danger: true }))) return;
        const form = new FormData();
        form.append("backup", file);
        await call("POST", "/api/restore", form);
        toast(t("restored"));
        buildSettings();
      }) }, t("restore")))),
    card(t("pin"), t("pin_help"), el("form", { className: "row", onsubmit: (e) => { e.preventDefault(); act(async () => { await call("PUT", "/api/pin", { pin: pin.value }); pin.value = ""; toast(t("saved")); })(); } },
      pin, el("button", {}, t("save")))),
  );
}

connect();
