import { loadSettings, localAddress } from "./settings.js";

const address = document.getElementById("address");
const token = document.getElementById("token");
const status = document.getElementById("status");

({ address: address.value, token: token.value } = await loadSettings());

document.getElementById("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const origin = localAddress(address.value);
  if (!origin) return show("Not saved. The address must be http://127.0.0.1 or http://localhost, with its port.", "bad");
  // Already granted for the default address, so this asks only when the address is changed.
  if (!(await chrome.permissions.request({ origins: [`${origin}/*`] }))) {
    return show("Not saved. The browser needs your permission to reach that address.", "bad");
  }
  await chrome.storage.local.set({ address: origin, token: token.value.trim() });
  address.value = origin;
  show("Saved.", "good");
});

function show(text, kind) {
  status.textContent = text;
  status.className = kind;
}
