// Tela de chat: manda a pergunta para /api/chat e mostra a resposta,
// as ferramentas que o agente consultou e o custo.

const TOOL_LABELS = {
  search_documents: "documentos",
  search_products: "produtos",
  low_stock: "estoque baixo",
  top_sellers: "mais vendidos",
  slow_movers: "produtos parados",
  sales_summary: "resumo de vendas",
};

const $ = (s) => document.querySelector(s);
const messages = $("#messages");
const form = $("#form");
const input = $("#input");
const send = $("#send");
let sessionId = null;
let busy = false;

// Markdown mínimo e seguro: escapa o HTML ANTES de formatar.
// Nunca jogue texto do modelo direto no innerHTML sem escapar.
function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
function inline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
}
function renderMarkdown(text) {
  const lines = escapeHtml(text).split("\n");
  let html = "", list = null, para = [];
  const flushPara = () => { if (para.length) { html += `<p>${inline(para.join("<br>"))}</p>`; para = []; } };
  const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
  let table = null; // linhas de uma tabela Markdown em andamento
  const flushTable = () => {
    if (!table) return;
    const rows = table
      .filter((r) => !/^\|?\s*:?-{2,}/.test(r)) // descarta a linha |---|---|
      .map((r) => r.replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim())));
    const [head, ...body] = rows;
    html += `<div class="table"><table><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead>`
      + `<tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    table = null;
  };
  for (const raw of lines) {
    const line = raw.trimEnd();
    if (/^\s*\|.*\|\s*$/.test(line)) {
      flushPara(); closeList();
      (table ||= []).push(line.trim());
      continue;
    }
    flushTable();
    const ul = line.match(/^\s*[-*]\s+(.*)/);
    const ol = line.match(/^\s*\d+[.)]\s+(.*)/);
    const h = line.match(/^#{1,4}\s+(.*)/);
    if (ul || ol) {
      flushPara();
      const kind = ul ? "ul" : "ol";
      if (list !== kind) { closeList(); html += `<${kind}>`; list = kind; }
      html += `<li>${inline((ul || ol)[1])}</li>`;
    } else if (h) {
      flushPara(); closeList(); html += `<p class="h">${inline(h[1])}</p>`;
    } else if (!line.trim()) {
      flushPara(); // linha em branco não fecha a lista: "1." e "2." separados por espaço continuam juntos
    } else {
      closeList(); para.push(line);
    }
  }
  flushTable(); flushPara(); closeList();
  return html;
}

function scrollDown() {
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

function addUser(text) {
  $("#empty")?.remove();
  const el = document.createElement("div");
  el.className = "msg user";
  el.textContent = text;
  messages.append(el);
}

function addPending() {
  const el = document.createElement("div");
  el.className = "msg bot";
  el.innerHTML = `<div class="thinking"><span class="dots"><i></i><i></i><i></i></span> Consultando a loja…</div>`;
  messages.append(el);
  scrollDown();
  return el;
}

function fillAnswer(el, data) {
  const used = [...new Set(data.tool_calls.map((c) => c.name))];
  const tools = used.length
    ? `<div class="tools" aria-label="Fontes consultadas">${used
        .map((n) => {
          const failed = data.tool_calls.some((c) => c.name === n && c.is_error);
          return `<span class="tool${failed ? " error" : ""}">${escapeHtml(TOOL_LABELS[n] || n)}</span>`;
        })
        .join("")}</div>`
    : "";
  const cost = data.cost_usd.toLocaleString("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  const steps = data.steps === 1 ? "1 passo" : `${data.steps} passos`;
  el.innerHTML = `${tools}<div class="answer">${renderMarkdown(data.answer || "(sem resposta)")}</div>
    <div class="meta">${steps} · US$ ${cost}${data.stopped_early ? " · parou antes: " + escapeHtml(data.stopped_early) : ""}</div>`;
}

function fillError(el, message) {
  el.classList.add("error");
  el.innerHTML = `<div class="answer"><p>${escapeHtml(message)}</p></div>`;
}

async function ask(text) {
  if (busy || !text.trim()) return;
  busy = true;
  send.disabled = true;
  addUser(text);
  const pending = addPending();
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, session_id: sessionId }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Algo deu errado.");
    sessionId = data.session_id;
    fillAnswer(pending, data);
  } catch (err) {
    fillError(pending, err.message === "Failed to fetch" ? "Sem conexão com o servidor." : err.message);
  } finally {
    busy = false;
    send.disabled = false;
    scrollDown();
    if (matchMedia("(min-width: 1024px)").matches) input.focus(); // no celular, não abre o teclado sozinho
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value;
  input.value = "";
  autosize();
  ask(text);
});

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
});

function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}
input.addEventListener("input", autosize);

document.querySelectorAll(".suggestions button").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));

$("#reset").addEventListener("click", async () => {
  if (sessionId) fetch("/api/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: sessionId }) });
  location.reload();
});

if (matchMedia("(min-width: 1024px)").matches) input.focus();
// "Como funciona" aberto só no desktop; no celular fica recolhido para não empurrar o chat.
if (matchMedia("(min-width: 960px)").matches) $("#about").open = true;
