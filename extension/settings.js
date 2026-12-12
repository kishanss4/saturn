export const DEFAULT_ADDRESS = "http://127.0.0.1:8000";

export async function loadSettings() {
  // `local`, not `sync`, so the token never leaves this computer.
  return chrome.storage.local.get({ address: DEFAULT_ADDRESS, token: "" });
}

// Pages may hold private details, so they are only ever sent to this computer.
export function localAddress(text) {
  const url = URL.canParse(text) ? new URL(text) : null;
  return url?.protocol === "http:" && ["127.0.0.1", "localhost"].includes(url.hostname) ? url.origin : null;
}
