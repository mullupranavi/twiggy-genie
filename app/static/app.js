"use strict";
// Everything on screen is built with textContent, never innerHTML, so text from
// a restaurant or the AI can never turn into code.

const $ = (id) => document.getElementById(id);
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = { veg: "Vegetarian", jain: "Jain", eggetarian: "Vegetarian + egg", nonveg: "Everything" };
const ALLERGENS = { dairy: "Dairy", gluten: "Gluten", soy: "Soy", peanut: "Peanut", tree_nut: "Tree nuts", egg: "Egg", shellfish: "Shellfish" };
const STAGES = { PLACED: "Placed", ACCEPTED: "Accepted", PREPARING: "Preparing", OUT_FOR_DELIVERY: "Out for delivery", DELIVERED: "Delivered" };
const TOOLS = { search_restaurants: "Search", get_menu: "Menu", add_to_cart: "Cart", view_cart: "Cart", preview_order: "Preview", place_order: "Order", track_order: "Track", cancel_order: "Cancel" };
// Home page cards: what the user says -> dish used for the photo.
const ALL_EXAMPLES = {
  "Something spicy under 300 in 30 minutes": "Kadai Paneer",
  "Two masala dosas": "Masala Dosa",
  "A dessert, no nuts": "Gulab Jamun",
  "Jain food for dinner": "Idli Sambar",
  "Veg biryani for two": "Veg Dum Biryani",
  "Something tangy with rice": "Lemon Rice",
  "Street food under 150": "Pav Bhaji",
  "Something sweet and cold": "Rasmalai",
  "A light breakfast": "Rava Upma",
  "Noodles tonight": "Veg Hakka Noodles",
  "A rich paneer curry": "Paneer Butter Masala",
  "Something healthy and light": "Sprouts Chaat",
};
// 8 random cards on every page load.
const EXAMPLES = Object.fromEntries(Object.entries(ALL_EXAMPLES).sort(() => Math.random() - 0.5).slice(0, 8));
// Time of day suggestions, using the clock of the person's own device.
function mealNow(hour = new Date().getHours()) {
  if (hour >= 5 && hour < 11) return { title: "Good morning. Breakfast ideas", ideas: { "Idli for breakfast": "Idli Sambar", "A crispy masala dosa": "Masala Dosa", "Hot rava upma": "Rava Upma" } };
  if (hour >= 11 && hour < 16) return { title: "Lunch time ideas", ideas: { "Veg biryani for lunch": "Veg Dum Biryani", "Lemon rice for lunch": "Lemon Rice", "A rich paneer curry": "Paneer Butter Masala" } };
  if (hour >= 16 && hour < 19) return { title: "Evening snack ideas", ideas: { "Pav bhaji this evening": "Pav Bhaji", "A sprouts chaat": "Sprouts Chaat", "Something sweet with my snack": "Gulab Jamun" } };
  if (hour >= 19 && hour < 23) return { title: "Dinner ideas", ideas: { "Paneer curry for dinner": "Kadai Paneer", "Noodles for dinner": "Veg Hakka Noodles", "A light khichdi dinner": "Millet Khichdi" } };
  return { title: "Late night ideas", ideas: { "Something light right now": "Rava Upma", "Noodles right now": "Veg Hakka Noodles", "Something sweet right now": "Rasmalai" } };
}
// One-tap buttons: label -> message sent to Genie.
const QUICK = { "Breakfast": "Something for breakfast", "Lunch": "A filling lunch", "Snacks": "Evening snacks", "Dinner": "Something for dinner", "Under ₹150": "Food under 150", "In 30 minutes": "Food that arrives in 30 minutes", "Spicy": "Something spicy", "Sweets": "Something sweet" };

let token = localStorage.getItem("twiggy_token");
let profile = null, cart = { items: [], total: 0 }, order = null, tracking = null, wall = null, preview = null, again = false, busy = false, joining = true;

/* ---------- helpers ---------- */

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node) node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c != null && c !== false));
  return node;
}

async function api(path, method = "GET", body) {
  const res = await fetch("/api" + path, {
    method,
    headers: { ...(token && { Authorization: "Bearer " + token }), ...(body && { "Content-Type": "application/json" }) },
    body: body && JSON.stringify(body),
  });
  if (res.status === 204) return null;
  if (res.ok) return res.headers.get("content-type").includes("event-stream") ? res : res.json();
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && token) { signOut(); }
  const detail = Array.isArray(data.detail) ? data.detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". ") : null;
  throw new Error(data.message || detail || "The server did not answer. Try again.");
}

// Read a stream of "data: {...}" lines and hand each one to the callback.
async function readEvents(res, onEvent) {
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop();
    for (const p of parts) if (p.startsWith("data: ")) onEvent(JSON.parse(p.slice(6)));
  }
}

const rupees = (n) => "₹" + n.toLocaleString("en-IN");

/* ---------- sign up, log in, profile ---------- */

function profileFields(p = {}) {
  const pick = (name, options, value) => el("select", { name }, ...Object.entries(options).map(([v, t]) => el("option", { value: v, textContent: t, selected: v === value })));
  const known = Object.keys(ALLERGENS);
  const other = (p.allergens || []).filter((a) => !known.includes(a)).join(", ");
  return el("div", { className: "fields" },
    el("label", {}, "Name", el("input", { name: "name", value: p.name || "", autocomplete: "name" })),
    el("div", { className: "pair" },
      el("label", {}, "City", pick("city", Object.fromEntries(CITIES.map((c) => [c, c])), p.city)),
      el("label", {}, "I eat", pick("diet", DIETS, p.diet || "veg"))),
    el("label", {}, "Delivery address", el("input", { name: "address", value: p.address || "", autocomplete: "street-address" })),
    el("fieldset", {}, el("legend", { textContent: "Never give me" }),
      el("div", { className: "ticks" }, ...Object.entries(ALLERGENS).map(([v, t]) =>
        el("label", {}, el("input", { type: "checkbox", name: "allergens", value: v, checked: (p.allergens || []).includes(v) }), t)))),
    el("div", { className: "pair" },
      el("label", {}, "Other allergy", el("input", { name: "other", value: other })),
      el("label", {}, "Usual budget (₹)", el("input", { name: "budget", type: "number", min: 1, value: p.budget || "" }))));
}

function readProfile(form) {
  const f = new FormData(form);
  return {
    name: f.get("name"), city: f.get("city"), diet: f.get("diet"), address: f.get("address"),
    allergens: [...f.getAll("allergens"), ...f.get("other").split(",").map((x) => x.trim()).filter(Boolean)],
    budget: f.get("budget") ? Number(f.get("budget")) : null,
  };
}

function showDoor() {
  $("app").hidden = true;
  $("door").hidden = false;
  $("profile-fields").replaceChildren(joining ? profileFields() : "");
  $("auth-title").textContent = joining ? "Create your account" : "Log in";
  $("auth-go").textContent = joining ? "Create account" : "Log in";
  $("auth-switch").textContent = joining ? "I already have an account" : "Create an account instead";
  $("auth").password.autocomplete = joining ? "new-password" : "current-password";
  $("auth-error").textContent = "";
}

function signOut() {
  token = null;
  localStorage.removeItem("twiggy_token");
  tracking?.abort();
  order = wall = preview = null;
  joining = false;
  showDoor();
}

$("auth-switch").onclick = () => { joining = !joining; showDoor(); };
$("auth").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target, login = { email: form.email.value, password: form.password.value };
  $("auth-go").disabled = true;
  try {
    const out = joining ? await api("/auth/signup", "POST", { ...login, ...readProfile(form) }) : await api("/auth/login", "POST", login);
    token = out.token;
    localStorage.setItem("twiggy_token", token);
    form.reset();
    await openApp();
  } catch (err) { $("auth-error").textContent = err.message; }
  $("auth-go").disabled = false;
};

/* ---------- the stage: sentence, wall, bill ---------- */

const NAMES = { dairy: "dairy", gluten: "gluten", soy: "soy", peanut: "peanuts", tree_nut: "tree nuts", egg: "eggs", shellfish: "shellfish" };

// One tappable word. Tapping starts a message, so the user only finishes it.
function word(text, starter, extra = "") {
  return el("button", { type: "button", className: "word " + extra, textContent: text, title: "Change this", onclick: () => {
    $("message").value = starter;
    $("message").focus();
  } });
}

// "Something spicy under ₹300, here in 30 minutes, with no peanuts."
function sentence(u) {
  const out = [];
  const spice = u.min_spice >= 4 ? "spicy" : u.min_spice >= 3 ? "a little spicy" : u.max_spice <= 2 ? "mild" : null;
  const diet = ["jain", "veg", "eggetarian"].find((d) => (u.diet || []).includes(d));
  const kind = [spice && word(spice, "Make it "), diet && word({ jain: "Jain", veg: "vegetarian", eggetarian: "vegetarian or egg" }[diet], "I eat ")].filter(Boolean);
  const dish = u.query || (u.cuisine && u.cuisine + " food");
  if (dish) out.push(word(dish[0].toUpperCase() + dish.slice(1), "Instead, I want "), ...(kind.length ? [", "] : []));
  else out.push("Something ");
  kind.forEach((k, i) => out.push(...(i ? [" and "] : []), k));
  if (u.max_price) out.push(" under ", word(rupees(u.max_price), "Change the limit to under ₹"));
  if (u.restaurant) out.push(", from ", word(u.restaurant, "A different restaurant: "));
  if (u.max_eta_minutes) out.push(", here in ", word(`${u.max_eta_minutes} minutes`, "It should arrive within "));
  (u.avoid_allergens || []).forEach((a, i) => out.push(i ? ", " : ", with ", word("no " + (NAMES[a] || a), "Also avoid ", "never")));
  return [...out, "."];
}

// "Masala Dosa (Large)" -> /static/dishes/masala-dosa.jpg
function photo(name) {
  const file = name.split(" (")[0].toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return el("img", { src: `/static/dishes/${file}.jpg`, alt: "", onerror: (e) => e.target.remove() });
}

function dishTile(d) {
  const picked = cart.items.some((i) => i.dish_id === d.id);
  return el("button", { type: "button", className: "tile" + (picked ? " picked" : ""), onclick: () => send(`Add ${d.name} from ${d.place}`) },
    photo(d.name),
    el("span", { className: "mark " + d.veg_type, title: d.veg_type }),
    el("strong", { textContent: d.name }),
    el("span", { className: "muted", textContent: `${["No spice", "Mild", "Mild", "Medium", "Spicy", "Very spicy"][d.spice]}, ${d.minutes} min` }),
    el("span", { className: "muted place", textContent: d.place }),
    el("span", { className: "price", textContent: picked ? `${rupees(d.price)}, in cart` : rupees(d.price) }));
}

function drawStage() {
  if (!wall) {
    $("stage-main").replaceChildren(
      el("h1", { className: "say", textContent: profile.name ? `What do you feel like eating, ${profile.name.split(" ")[0]}?` : "What do you feel like eating?" }),
      el("p", { className: "muted", textContent: "Say it your way. Genie checks every dish against your diet and allergies." }),
      el("div", { className: "quick" }, ...Object.entries(QUICK).map(([label, text]) => el("button", { type: "button", textContent: label, onclick: () => send(text) }))),
      el("h2", { className: "ideas-title", textContent: mealNow().title }),
      el("div", { className: "ideas" }, ...Object.entries(mealNow().ideas).map(([t, dish]) => el("button", { type: "button", className: "tile", onclick: () => send(t) }, photo(dish), t))),
      el("h2", { className: "ideas-title", textContent: "More ideas for you" }),
      el("div", { className: "ideas" }, ...Object.entries(EXAMPLES).map(([t, dish]) => el("button", { type: "button", className: "tile", onclick: () => send(t) }, photo(dish), t))));
    return;
  }
  const safe = wall.safe, out = wall.ruled_out;
  $("stage-main").replaceChildren(
    el("h1", { className: "say" }, ...sentence(wall.understood)),
    el("p", { className: "muted", textContent: "This is what Genie understood. Tap a word to change it." }),
    safe.length || out.length ? el("div", { className: "wall" },
      ...safe.map(dishTile),
      ...out.map((d) => el("div", { className: "tile out" }, photo(d.name), el("strong", { textContent: d.name }), el("span", { className: "why", textContent: d.reason }))))
      : el("p", { className: "none", textContent: "Nothing matches this yet. Tap a word above to loosen it." }));
}

function drawBill() {
  const parts = [], full = cart.items.length > 0;
  if (full) {
    parts.push(el("section", { className: "bill" },
      el("div", {},
        el("p", { className: "from", textContent: cart.restaurant_name + (preview ? `, about ${preview.cart.eta_minutes} minutes` : "") }),
        el("ul", {}, ...cart.items.map((i) => el("li", { textContent: `${i.quantity} × ${i.name}, ${rupees(i.line_total)}` }))),
        preview && el("p", { className: "from", textContent: "To: " + preview.delivery_address }),
        ...(preview ? preview.warnings : []).map((w) => el("p", { className: "warn", textContent: w.replace("the user's", "your").replaceAll("Rs ", "₹") }))),
      el("div", { className: "pay" },
        el("strong", { className: "sum", textContent: rupees(cart.total) }),
        (preview || again) && el("button", { type: "button", disabled: busy, textContent: again ? "Yes, I am sure" : "Yes, order it", onclick: () => send("yes") }))));
  } else if (order) {
    const reached = Object.keys(order.timeline), cancelled = order.status === "CANCELLED";
    parts.push(el("section", { className: "track" },
      el("div", { className: "row" },
        el("strong", { textContent: cancelled ? "Order cancelled" : STAGES[order.status] }),
        el("span", { className: "muted", textContent: `${order.order_id}, ${order.restaurant_name}, ${rupees(order.total)}` }),
        order.can_cancel && el("button", { type: "button", textContent: "Cancel order", onclick: cancelOrder })),
      !cancelled && el("ol", {}, ...Object.entries(STAGES).map(([s, label]) => el("li", { className: reached.includes(s) ? "on" : "", textContent: label })))));
  }
  $("bill").replaceChildren(...parts);
}

function drawSide() { drawStage(); drawBill(); }

async function cancelOrder() {
  try { order = await api(`/orders/${order.order_id}/cancel`, "POST"); } catch (e) { alert(e.message); }
  drawBill();
}

// The server pushes every status change here.
async function track(o) {
  order = o;
  drawSide();
  tracking?.abort();
  if (["DELIVERED", "CANCELLED"].includes(o.status)) return;
  const mine = (tracking = new AbortController());
  try {
    const res = await fetch(`/api/orders/${o.order_id}/events`, { headers: { Authorization: "Bearer " + token }, signal: mine.signal });
    let first = true;
    await readEvents(res, (e) => {
      const changed = order.status !== e.order.status;
      order = e.order;
      drawSide();
      if (changed && !first) addGenie().text.textContent = `Order update: ${(STAGES[order.status] || "Cancelled").toLowerCase()}.`;
      first = false;
      scrollDown();
    });
  } catch (e) {
    if (e.name !== "AbortError") setTimeout(() => tracking === mine && track(order), 4000);
  }
}

/* ---------- chat ---------- */

const scrollDown = () => { $("log").scrollTop = $("log").scrollHeight; };

function addGenie() {
  const trace = el("div", { className: "trace" }), text = el("div", { className: "text" }), ask = el("div", { className: "asks" }), meta = el("div", { className: "meta" });
  const box = el("div", { className: "genie" }, trace, text, ask, meta);
  $("log").append(box);
  return { box, trace, text, ask, meta };
}

function addMe(text) { $("log").append(el("div", { className: "me", textContent: text })); }

function traceLine(e) {
  const args = Object.entries(e.args).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`).join("\n") || "no inputs";
  return el("details", { className: e.ok ? "" : "blocked" },
    el("summary", {}, el("b", { textContent: (e.ok ? TOOLS[e.name] : /ALLERGEN|DIET/.test(e.summary) ? "Blocked by safety rules" : "Refused") + ": " }), e.summary.replace(/^.*?[A-Z_]{4,}: /, "").replaceAll("the user's", "your")),
    el("pre", { textContent: `${e.name}\n${args}` }));
}

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  busy = true;
  $("send").disabled = true;
  preview = null; // an old "yes" button no longer counts
  again = false;
  drawBill();
  addMe(text);
  $("message").value = "";
  const g = addGenie();
  g.meta.textContent = "Genie is thinking…";
  scrollDown();
  try {
    await readEvents(await api("/chat", "POST", { message: text }), (e) => {
      if (e.type === "text") g.text.textContent = (g.text.textContent + e.text).trimStart();
      if (e.type === "tool") g.trace.append(traceLine(e));
      if (e.type === "cart") { cart = e.cart; drawSide(); }
      if (e.type === "wall") { wall = e.wall; drawStage(); $("stage-main").scrollTop = 0; }
      if (e.type === "preview") { preview = e.preview; cart = preview.cart; drawSide(); g.ask.textContent = `Total ${rupees(cart.total)}. Check the order, then say yes.`; }
      if (e.type === "confirm_again") { again = true; drawBill(); }
      if (e.type === "order") track(e.order);
      if (e.type === "error") g.text.append(el("p", { className: "error", textContent: e.message }));
      if (e.type === "done") g.meta.textContent = `${e.tool_calls} tool call${e.tool_calls === 1 ? "" : "s"}, ${e.seconds} s`;
      scrollDown();
    });
  } catch (err) {
    g.meta.textContent = "";
    g.text.append(el("p", { className: "error", textContent: err.message }));
  }
  if (g.meta.textContent.endsWith("…")) g.meta.textContent = "The reply was cut off. Try again.";
  busy = false;
  drawBill();
  $("send").disabled = false;
  $("message").focus();
}

$("composer").onsubmit = (e) => { e.preventDefault(); send($("message").value); };
$("message").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(e.target.value); } };

/* ---------- top buttons ---------- */

function drawRules() {
  const a = profile.allergens.map((x) => (ALLERGENS[x] || x).toLowerCase());
  $("rules").textContent = [profile.city, DIETS[profile.diet], a.length ? "never " + a.join(", ") : null, profile.budget ? "usual budget " + rupees(profile.budget) : null].filter(Boolean).join(" · ");
}

function openDialog(...nodes) {
  $("dialog").replaceChildren(...nodes);
  $("dialog").showModal();
}
const closeButton = () => el("button", { type: "button", textContent: "Close", onclick: () => $("dialog").close() });

$("open-profile").onclick = () => {
  const error = el("p", { className: "error", role: "alert" });
  openDialog(el("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        profile = await api("/profile", "PUT", readProfile(e.target));
        drawRules();
        $("dialog").close();
      } catch (err) { error.textContent = err.message; }
    },
  }, el("h2", { textContent: "Your profile" }), profileFields(profile), error,
    el("div", { className: "row" }, el("button", { className: "primary", textContent: "Save profile" }), closeButton())));
};

$("open-connect").onclick = () => {
  const area = el("div", { className: "stack" });
  const make = el("button", {
    className: "primary", type: "button", textContent: "Create a token", onclick: async () => {
      try {
        const c = await api("/connect", "POST");
        area.replaceChildren(el("p", { textContent: "MCP address" }), el("code", { textContent: c.url }),
          el("p", { textContent: "Header" }), el("code", { textContent: "Authorization: Bearer " + c.token }),
          el("p", { className: "muted", textContent: "Shown once. Anyone with this token can order as you, so keep it secret." }));
        make.remove();
      } catch (err) { area.textContent = err.message; }
    },
  });
  openDialog(el("div", { className: "stack" }, el("h2", { textContent: "Order from another AI app" }),
    el("p", { textContent: "Cursor, MCP Inspector and other MCP apps can use your Twiggy account. The same safety rules apply there." }),
    area, el("div", { className: "row" }, make, closeButton())));
};

$("new-chat").onclick = async () => { if (!busy) { await api("/chat", "DELETE"); $("log").replaceChildren(); wall = preview = null; again = false; drawSide(); } };
$("logout").onclick = async () => { await api("/auth/logout", "POST").catch(() => {}); if (token) signOut(); };

/* ---------- browse restaurants ---------- */

async function showRestaurants() {
  try {
    const out = await api("/restaurants?limit=20");
    openDialog(el("div", { className: "stack" }, el("h2", { textContent: `Restaurants in ${profile.city}` }),
      el("div", { className: "list" }, ...out.restaurants.map((r) => el("button", { type: "button", onclick: () => showMenu(r.id) },
        el("strong", { textContent: r.name }),
        el("span", { className: "muted", textContent: `${r.cuisine}, rated ${r.rating}${r.is_open ? "" : ", closed now"}` })))),
      closeButton()));
  } catch (err) { openDialog(el("p", { className: "error", textContent: err.message }), closeButton()); }
}

async function showMenu(id) {
  const status = el("p", { role: "status" });
  const change = async (body) => {
    cart = await api("/cart", "POST", body);
    preview = null; // the cart changed, so an old preview no longer counts
    again = false;
    drawSide();
  };
  const add = async (d) => {
    try {
      await change({ dish_id: d.id });
      status.textContent = `${d.name} added. Cart total ${rupees(cart.total)}.`;
    } catch (err) { status.textContent = err.message; }
  };
  const empty = async () => {
    try {
      for (const i of [...cart.items]) await change({ dish_id: i.dish_id, quantity: 0, mode: "set" });
      status.textContent = "Cart is empty now.";
    } catch (err) { status.textContent = err.message; }
  };
  try {
    const m = await api(`/restaurants/${id}/menu`);
    openDialog(el("div", { className: "stack" }, el("h2", { textContent: m.restaurant.name }),
      el("div", { className: "list" }, ...m.dishes.map((d) => el("button", { type: "button", disabled: !d.allowed, onclick: () => add(d) },
        el("strong", { textContent: d.name }),
        el("span", { className: "muted", textContent: `${rupees(d.price)}, ${d.allowed ? "tap to add" : "not safe for your profile"}` })))),
      status,
      el("div", { className: "row" },
        el("button", { type: "button", className: "primary", textContent: "Checkout", onclick: () => {
          if (!cart.items.length) { status.textContent = "Add a dish first."; return; }
          $("dialog").close();
          send("Show me the order preview");
        } }),
        el("button", { type: "button", textContent: "Empty cart", onclick: empty }),
        el("button", { type: "button", textContent: "Back", onclick: showRestaurants }),
        closeButton())));
  } catch (err) { openDialog(el("p", { className: "error", textContent: err.message }), closeButton()); }
}

$("new-chat").after(el("button", { type: "button", textContent: "Restaurants", onclick: showRestaurants }));

/* ---------- voice ordering: speech in and out ---------- */

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Recognition) {
  let listening = false;
  const mic = el("button", { type: "button", className: "mic", textContent: "🎤 Speak" });
  const hear = new Recognition();
  hear.lang = "en-IN";
  const reset = () => { listening = false; mic.textContent = "🎤 Speak"; };
  hear.onend = reset;
  hear.onerror = (e) => {
    reset();
    $("message").placeholder = e.error === "not-allowed" ? "Allow the microphone to speak" : "Did not catch that. Try again";
  };
  hear.onresult = async (e) => {
    const said = e.results[0][0].transcript;
    if (busy) { $("message").value = said; return; }
    await send(said);
    // Read the reply aloud, including the total that needs a yes.
    const last = [...document.querySelectorAll("#log .genie")].at(-1);
    const reply = last && [".text", ".asks"].map((c) => last.querySelector(c).textContent).join(" ").trim();
    if (reply) speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(reply.replaceAll("₹", "rupees ")), { lang: "en-IN" }));
  };
  mic.onclick = () => {
    speechSynthesis.cancel(); // do not let Genie's own voice be heard as an order
    if (listening) return hear.stop();
    listening = true;
    mic.textContent = "Listening…";
    hear.start();
  };
  $("send").before(mic);
}

/* ---------- start ---------- */

async function openApp() {
  profile = await api("/profile");
  let chat, orders;
  [cart, chat, orders] = await Promise.all([api("/cart"), api("/chat"), api("/orders")]);
  $("door").hidden = true;
  $("app").hidden = false;
  drawRules();
  wall = chat.wall;
  preview = chat.preview;
  drawSide();
  $("log").replaceChildren();
  for (const m of chat.messages) m.role === "user" ? addMe(m.content) : (addGenie().text.textContent = m.content.replace(/\n*Preview: [^\n]*Waiting for yes\.$/, ""));
  scrollDown();
  if (orders[0] && !["DELIVERED", "CANCELLED"].includes(orders[0].status)) track(orders[0]);
  $("message").focus();
}

if (token) openApp().catch(() => { if (token) showDoor(); }); else showDoor();
