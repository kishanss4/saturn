import { loadSettings } from "./settings.js";

const LIMIT = 8 * 1024 * 1024;
const button = document.getElementById("send");
const status = document.getElementById("status");

button.addEventListener("click", async () => {
  button.disabled = true;
  show("Sending. Keep this window open.");
  try {
    show(await send(), "good");
  } catch (error) {
    show(error.message, "bad");
  }
  button.disabled = false;
});

function show(text, kind = "") {
  status.textContent = text;
  status.className = kind;
}

async function send() {
  const { address, token } = await loadSettings();
  if (!token) throw new Error("Not sent. Open Settings and paste your SATURN token first.");

  const page = await readPage();
  const body = JSON.stringify(page);
  if (new Blob([body]).size > LIMIT) throw new Error("Not sent. This page is over 8 MB.");

  let response;
  try {
    response = await fetch(`${address}/api/captures`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Saturn-Token": token },
      body,
      credentials: "omit",
      redirect: "error",
      signal: AbortSignal.timeout(120_000),
    });
  } catch {
    throw new Error(`Not sent. SATURN did not answer at ${address}. Check that it is running.`);
  }

  const reply = await response.json().catch(() => ({}));
  if (response.status === 401 || response.status === 403) {
    throw new Error("Not sent. SATURN refused the token. Check it in Settings.");
  }
  if (!response.ok) {
    const reason = typeof reply.detail === "string" ? reply.detail : `Error ${response.status}.`;
    throw new Error(`SATURN could not use this page. ${reason}`);
  }
  return `Sent. SATURN read ${reply.found} reviews of ${reply.name}, ${reply.added} of them new.`;
}

async function readPage() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: copyPage });
    return result;
  } catch {
    throw new Error("Not sent. The browser does not let extensions read this page.");
  }
}

// Runs inside the page. Works on a copy, and leaves out code, pictures and anything typed into a form.
function copyPage() {
  const copy = document.documentElement.cloneNode(true);
  const unneeded = 'script:not([type*="json"]), style, svg, iframe, noscript, input, textarea, select';
  for (const element of copy.querySelectorAll(unneeded)) element.remove();
  return { url: location.href, html: copy.outerHTML };
}
