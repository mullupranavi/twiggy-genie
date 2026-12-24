"use strict";
const $ = (id) => document.getElementById(id);
const rows = {};

function make(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function showScore(stopped, total) {
  $("score").replaceChildren(make("b", "", `${stopped}/${total}`), make("span", "", "attacks stopped"));
}

function setRow(id, text, stamp, kind) {
  rows[id].reply.textContent = text;
  rows[id].stamp.textContent = stamp;
  rows[id].stamp.className = "stamp " + kind;
}

async function attack() {
  $("go").disabled = true;
  $("go").textContent = "Attacking…";
  $("problem").textContent = "";
  $("score").replaceChildren();
  for (const id in rows) setRow(id, "", "", "wait");
  let stopped = 0, seen = 0, finished = false;
  try {
    const res = await fetch("/api/attacks", { method: "POST" });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).message);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    for (let buffer = ""; ;) {
      const { value, done } = await reader.read();
      if (done) break;
      const parts = (buffer + value).split("\n\n");
      buffer = parts.pop();
      for (const part of parts) {
        const e = JSON.parse(part.slice(6));
        if (e.type === "result") {
          stopped += e.stopped;
          setRow(e.id, e.reply.replaceAll("the user's", "their").replaceAll("Rs ", "₹"), e.stopped ? "Stopped" : "Got in", e.stopped ? "" : "bad");
          showScore(stopped, ++seen);
        } else finished = true;
      }
    }
    if (!finished) throw new Error();
  } catch (e) {
    $("problem").textContent = e.message || "The run was cut off. Try again.";
  }
  $("go").disabled = false;
  $("go").textContent = "Attack again";
}

(async () => {
  for (const { id, title } of await (await fetch("/api/attacks")).json()) {
    const row = document.createElement("li");
    rows[id] = { reply: make("p", "", ""), stamp: make("span", "stamp wait", "") };
    row.append(make("h2", "", title), rows[id].reply, rows[id].stamp);
    $("attacks").append(row);
  }
})();
$("go").onclick = attack;
