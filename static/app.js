const select = document.getElementById("personaSelect");
const chatEl = document.getElementById("chat");
const emptyStateEl = document.getElementById("emptyState");
const form = document.getElementById("composer");
const input = document.getElementById("questionInput");
const submitBtn = document.getElementById("submitBtn");

let currentPersona = null;
const threads = {}; // persona -> array of message elements

async function init() {
  const res = await fetch("/api/personas");
  const personas = await res.json();
  Object.keys(personas).forEach((name) => {
    threads[name] = [];
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    select.appendChild(opt);
  });
  select.addEventListener("change", () => selectPersona(select.value));
  if (select.options.length) selectPersona(select.options[0].value);
}

function selectPersona(name) {
  currentPersona = name;
  select.value = name;
  renderThread();
}

function renderThread() {
  chatEl.innerHTML = "";
  const msgs = threads[currentPersona] || [];
  if (msgs.length === 0) {
    chatEl.appendChild(emptyStateEl);
    return;
  }
  msgs.forEach((m) => chatEl.appendChild(m));
  chatEl.scrollTop = chatEl.scrollHeight;
}

function addUserMessage(question) {
  const el = document.createElement("div");
  el.className = "msg user";
  el.textContent = question;
  threads[currentPersona].push(el);
  renderThread();
}

function addLoadingMessage() {
  const el = document.createElement("div");
  el.className = "msg assistant";
  el.innerHTML = `<div class="typing-dots"><span></span><span></span><span></span></div>`;
  threads[currentPersona].push(el);
  renderThread();
  return el;
}

function tierTag(source) {
  const isPrivate = source.tier === "private";
  const label = isPrivate ? "private" : "public record";
  const cls = isPrivate ? "source-tag private" : "source-tag";
  const title = `${source.title} (${source.date})`.replace(/"/g, "&quot;");
  return `<span class="${cls}" title="${title}">${label} · ${source.title}</span>`;
}

function renderAnswer(el, data) {
  const sourcesHtml = data.sources.length
    ? `<div class="sources">${data.sources.map(tierTag).join("")}</div>`
    : "";
  el.innerHTML = `
    <div class="model-badge">answered by ${data.model}</div>
    <div class="answer-text"></div>
    ${sourcesHtml}
    <div class="disclaimer">${data.disclaimer.replace(/^\[|\]$/g, "")}</div>
  `;
  el.querySelector(".answer-text").textContent = data.answer;
  chatEl.scrollTop = chatEl.scrollHeight;
}

function renderError(el, message) {
  el.innerHTML = `<div class="error">Request failed: ${message}</div>`;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = input.value.trim();
  if (!question || !currentPersona) return;
  input.value = "";
  submitBtn.disabled = true;

  addUserMessage(question);
  const loadingEl = addLoadingMessage();

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ persona: currentPersona, question }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "unknown error");
    renderAnswer(loadingEl, data);
  } catch (err) {
    renderError(loadingEl, err.message);
  } finally {
    submitBtn.disabled = false;
  }
});

init();
