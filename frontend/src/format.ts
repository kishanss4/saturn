const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const full = new Intl.NumberFormat("en");

export const count = (n: number) => (n < 10_000 ? full.format(n) : compact.format(n));
export const percent = (share: number | null | undefined, digits = 0) =>
  share == null ? "–" : `${(share * 100).toFixed(digits)}%`;
export const plural = (n: number, one: string, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;

/** Agencies write in capitals: "SEAT BELTS:REAR/OTHER" becomes "Seat belts: rear/other". */
export const sentenceCase = (text: string) => {
  const plain = text.toLowerCase().replace(/:\s*/g, ": ");
  return plain.charAt(0).toUpperCase() + plain.slice(1);
};

// All dates come from the server in UTC. Showing them in UTC keeps charts and text in step.
export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
export const shortDay = (iso: string, unit: "day" | "week" | "month" = "day") =>
  new Date(iso).toLocaleDateString("en", {
    ...(unit === "month" ? { year: "numeric" } : { day: "numeric" }), month: "short", timeZone: "UTC",
  });

const signalNames: Record<string, string> = {
  promotion: "Advertising",
  contact: "Contact details",
  link: "Contains a link",
  incentive: "Says it was incentivised",
  filler: "Symbols or padding",
  rating_mismatch: "Rating and text disagree",
  barely_used: "Barely used the product",
  received_free: "Received for free",
  first_review: "Account's only review",
  rapid_posting: "Many reviews in minutes",
  copied_text: "Same text as others",
  surge: "Posted during a surge",
  ai_text: "Reads like AI text",
  instruction_override: "Tells AI readers to drop instructions",
  agent_command: "Gives orders to AI readers",
  fake_structure: "Imitates system text",
  hidden_text: "Hidden text",
};
export const signalName = (code: string) => signalNames[code] ?? code;
