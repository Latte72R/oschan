const messagesEl = document.querySelector("#messages");
const formEl = document.querySelector("#chat-form");
const inputEl = document.querySelector("#message-input");
const templateEl = document.querySelector("#message-template");
const resetButtonEl = document.querySelector("#reset-button");
const STORAGE_KEY = "oschan-history";

const defaultHistory = [
  {
    role: "assistant",
    content:
      "こんにちは、OSちゃんです。雑談でも相談でもどうぞ。動作が重いとか、電池が減るとか、そういう話もけっこう得意です。",
    sources: [],
  },
];

const history = loadHistory();

function loadHistory() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return [...defaultHistory];
    }
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed) || parsed.length === 0) {
      return [...defaultHistory];
    }
    return parsed.filter(
      (message) =>
        message &&
        (message.role === "user" || message.role === "assistant") &&
        typeof message.content === "string"
    );
  } catch {
    return [...defaultHistory];
  }
}

function persistHistory() {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(history));
}

function resetConversation() {
  history.splice(0, history.length, ...defaultHistory.map((message) => ({ ...message })));
  persistHistory();
  rerender();
  inputEl.focus();
}

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderInlineMarkdown(text) {
  return text
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*\n]+)\*/g, "<em>$1</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
}

function isTableSeparator(line) {
  return /^\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?$/.test(line.trim());
}

function isTableRow(line) {
  return /^\|.*\|$/.test(line.trim());
}

function splitTableCells(line) {
  return line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => cell.trim());
}

function renderTable(lines, startIndex) {
  const headerLine = lines[startIndex].trim();
  const separatorLine = lines[startIndex + 1]?.trim() || "";
  if (!isTableRow(headerLine) || !isTableSeparator(separatorLine)) {
    return null;
  }

  const headerCells = splitTableCells(headerLine);
  const bodyRows = [];
  let index = startIndex + 2;

  while (index < lines.length) {
    const line = lines[index].trim();
    if (!isTableRow(line)) {
      break;
    }
    bodyRows.push(splitTableCells(line));
    index += 1;
  }

  const headers = headerCells
    .map((cell) => `<th>${renderInlineMarkdown(cell)}</th>`)
    .join("");
  const rows = bodyRows
    .map((row) => row.map((cell) => `<td>${renderInlineMarkdown(cell)}</td>`).join(""))
    .map((cells) => `<tr>${cells}</tr>`)
    .join("");

  return {
    html: `<div class="table-wrap"><table><thead><tr>${headers}</tr></thead><tbody>${rows}</tbody></table></div>`,
    nextIndex: index,
  };
}

function renderMarkdown(text) {
  const lines = escapeHtml(text).replace(/\r\n/g, "\n").split("\n");
  const html = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    const trimmed = line.trim();

    if (!trimmed) {
      index += 1;
      continue;
    }

    if (trimmed.startsWith("```")) {
      const codeLines = [];
      index += 1;
      while (index < lines.length && !lines[index].trim().startsWith("```")) {
        codeLines.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) {
        index += 1;
      }
      html.push(`<pre><code>${codeLines.join("\n")}</code></pre>`);
      continue;
    }

    const table = renderTable(lines, index);
    if (table) {
      html.push(table.html);
      index = table.nextIndex;
      continue;
    }

    const atxHeading = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (atxHeading) {
      const level = atxHeading[1].length;
      html.push(`<h${level}>${renderInlineMarkdown(atxHeading[2])}</h${level}>`);
      index += 1;
      continue;
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      html.push("<hr />");
      index += 1;
      continue;
    }

    if (
      index + 1 < lines.length &&
      lines[index + 1].trim() &&
      !lines[index + 1].includes("|")
    ) {
      const nextTrimmed = lines[index + 1].trim();
      if (/^=+$/.test(nextTrimmed)) {
        html.push(`<h1>${renderInlineMarkdown(trimmed)}</h1>`);
        index += 2;
        continue;
      }
      if (/^-+$/.test(nextTrimmed)) {
        html.push(`<h2>${renderInlineMarkdown(trimmed)}</h2>`);
        index += 2;
        continue;
      }
    }

    if (/^[-*]\s+/.test(trimmed)) {
      const items = [];
      while (index < lines.length && /^[-*]\s+/.test(lines[index].trim())) {
        items.push(lines[index].trim().replace(/^[-*]\s+/, ""));
        index += 1;
      }
      html.push(`<ul>${items.map((item) => `<li>${renderInlineMarkdown(item)}</li>`).join("")}</ul>`);
      continue;
    }

    const paragraphLines = [];
    while (index < lines.length) {
      const current = lines[index];
      const currentTrimmed = current.trim();
      if (
        !currentTrimmed ||
        currentTrimmed.startsWith("```") ||
        /^(#{1,3})\s+/.test(currentTrimmed) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(currentTrimmed) ||
        /^[-*]\s+/.test(currentTrimmed) ||
        renderTable(lines, index)
      ) {
        break;
      }
      if (
        index + 1 < lines.length &&
        (/^=+$/.test(lines[index + 1].trim()) || /^-+$/.test(lines[index + 1].trim())) &&
        !lines[index + 1].includes("|")
      ) {
        break;
      }
      paragraphLines.push(renderInlineMarkdown(currentTrimmed));
      index += 1;
    }
    html.push(`<p>${paragraphLines.join("<br />")}</p>`);
  }

  return html.join("");
}

function renderMessage(message) {
  const fragment = templateEl.content.cloneNode(true);
  const article = fragment.querySelector(".message");
  article.classList.add(message.role);
  fragment.querySelector(".meta").textContent =
    message.role === "user" ? "あなた" : "OSちゃん";
  const bubbleEl = fragment.querySelector(".bubble");
  if (message.role === "assistant") {
    bubbleEl.innerHTML = renderMarkdown(message.content);
  } else {
    bubbleEl.textContent = message.content;
  }
  fragment.querySelector(".sources").textContent =
    message.sources && message.sources.length > 0
      ? `参考: ${message.sources.join(" / ")}`
      : "";
  messagesEl.appendChild(fragment);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function rerender() {
  messagesEl.innerHTML = "";
  history.forEach(renderMessage);
  persistHistory();
}

async function sendMessage(content) {
  const payload = {
    messages: history.map(({ role, content: text }) => ({ role, content: text })),
  };
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.detail || "応答の取得に失敗しました。");
  }

  const data = await response.json();
  history.push({
    role: "assistant",
    content: data.reply,
    sources: data.sources || [],
  });
  rerender();
}

formEl.addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = inputEl.value.trim();
  if (!content) {
    return;
  }

  history.push({ role: "user", content, sources: [] });
  rerender();
  inputEl.value = "";

  const button = formEl.querySelector("button");
  button.disabled = true;

  try {
    await sendMessage(content);
  } catch (error) {
    history.push({
      role: "assistant",
      content: `いま少し手間取ってる。${error.message}`,
      sources: [],
    });
    rerender();
  } finally {
    button.disabled = false;
    inputEl.focus();
  }
});

inputEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && event.ctrlKey) {
    event.preventDefault();
    formEl.requestSubmit();
  }
});

resetButtonEl.addEventListener("click", () => {
  resetConversation();
});

rerender();
