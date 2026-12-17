export type Tier = "clear" | "some" | "strong";
export type Mood = "positive" | "neutral" | "negative";
export type Unit = "day" | "week" | "month";

export interface Signal { code: string; family: string; weight: number; detail: string }
export interface Run {
  id: number; subject_id: number; status: "queued" | "running" | "done" | "failed"; stage: string;
  requested: number; fetched: number; added: number; done: number; total: number; error: string | null;
  note: string | null;
}
export interface SubjectSummary {
  id: number; source: string; source_label: string; kind: "reviews" | "complaints"; name: string; url: string | null;
  image_url: string | null; platform_totals: { positive?: number; negative?: number };
  reviews?: number; positive_share?: number | null;
}
export interface Point {
  date: string; count: number; positive_share: number | null; sentiment: number | null; flagged: number;
}
export interface Surge {
  day: string; count: number; usual: number; direction: "positive" | "negative" | "mixed";
  positive_share: number | null;
}
export interface Cluster { number: number; reviews: number[]; authors: number | null; hours: number | null; sample: string }
export interface SubjectDetail extends SubjectSummary {
  run: Run | null;
  overview: {
    total: number; first: string | null; last: string | null;
    positive_share: number | null; mean_sentiment: number | null;
    trusted: { total: number; positive_share: number | null; mean_sentiment: number | null };
    sentiment: Partial<Record<Mood, number>>; tiers: Partial<Record<Tier, number>>;
    languages: { language: string; count: number }[];
    trend: { unit: Unit; points: Point[] };
  };
  trust: { clusters?: Cluster[]; surges?: Surge[]; signals?: Record<string, number>; ai_checked?: number };
}
export interface Review {
  id: number; text: string; rating: number | null; language: string | null; written_at: string | null;
  reviewer: string | null; meta: Record<string, number | boolean | string | string[] | null>;
  sentiment: { label: Mood; score: number; confidence: number } | null;
  trust: { risk: number; tier: Tier; signals: Signal[]; cluster: number | null; ai_checked: boolean } | null;
}
export interface ReviewPage { total: number; page: number; size: number; items: Review[] }
export interface Found {
  source: string; source_label: string; external_id: string; name: string; url: string; image_url: string | null;
}
export interface ReviewerProfile {
  reviewer: string; platform_reviews: number | null; collected: number; products: number; flagged: number;
  reviews: (Review & { subject: { id: number; name: string } })[];
}
export interface CheckResult {
  sentiment: { label: Mood; score: number; confidence: number };
  risk: number; tier: Tier; signals: Signal[]; ai_checked: boolean; ai_skip_reason: string | null;
}
export interface LabResult {
  text: "copied" | "template" | "reworded"; timing: "burst" | "drip"; accounts: "throwaway" | "aged"; size: number;
  planted: number; caught_some: number; caught_strong: number; collateral: number;
  score_before: number; score_attacked: number; score_defended: number;
}
export interface LabProduct {
  name: string; reviews: number; days: number; background: { some: number; strong: number }; results: LabResult[];
}
export interface Lab { version: string; products: LabProduct[] }
export interface HazardGroup {
  category: string; level: "official" | "repeated" | "single"; review_ids: number[];
  independent: number; counted: "accounts" | "reports"; span_days: number;
  record_ids: string[]; possible_record_ids: string[];
  sentences: { review_id: number; sentence: string; score: number }[];
}
export interface OfficialRecord {
  authority: string; record_id: string; published: string; title: string; summary: string;
  url: string; match: "exact" | "possible"; component: string | null;
}
export interface Series {
  component: string; months: { month: string; count: number }[]; undated: number;
  recalls: { record_id: string; published: string; complaints_before: number }[];
}
export interface SafetyReport {
  kind: "physical" | "software" | "media"; checked_at: string | null; unread: number;
  hazards: HazardGroup[]; records: OfficialRecord[]; records_error: string | null; series: Series[];
}
export interface Theme {
  id: number; name: string; words: string[]; accounts: number; reviews: number; sentiment: number | null;
  sentences: { positive: number; negative: number; total: number };
  examples: { review_id: number; position: number; text: string }[];
}
export interface ThemeReport { checked_at: string | null; sentences: number; in_theme: number; themes: Theme[] }
export interface Change {
  theme: { id: number; name: string } | null; since: string; last_before: string; day: string; until: string;
  before: number; after: number; reviews_before: number; reviews_after: number; p: number;
  moves: { theme: { id: number; name: string } | null; before: number; after: number }[];
}
export interface Changes { checked_at: string | null; complete_periods: boolean; changes: Change[] }
export interface Answer {
  covered: boolean; accounts: number; message?: string;
  sentiment: { positive: number; mixed: number; negative: number };
  matches: {
    review_id: number; position: number; text: string; language: string | null; sentiment: number | null;
    similarity: number;
  }[];
}
export interface Question {
  id: number; subject_id: number; text: string; done: boolean; result: Answer | null; error: string | null;
}
export interface Health { ok: boolean; owner_required: boolean; worker_online: boolean }
export interface Upload { name: string; found: number; added: number; subject_id: number }
export interface Check { id: number; done: boolean; result: CheckResult | null; error: string | null }

const OWNER_KEY = "saturn-owner-key";
/** The owner's key on the public site, kept in this browser only. */
export const ownerKey = {
  get: () => localStorage.getItem(OWNER_KEY) ?? "",
  set: (key: string) => (key ? localStorage.setItem(OWNER_KEY, key) : localStorage.removeItem(OWNER_KEY)),
};

const UNREACHABLE = "Can't reach the Saturn server. Check that it is running.";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const key = ownerKey.get();
    const headers = new Headers(init?.headers);
    if (key) headers.set("X-Saturn-Owner", key);
    response = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new Error(UNREACHABLE);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : null;
    if (!detail && [502, 504].includes(response.status)) throw new Error(UNREACHABLE);
    throw new Error(detail ?? `The server could not handle that (error ${response.status}).`);
  }
  return response.json();
}

export const get = <T,>(path: string) => request<T>(path);
export const post = <T,>(path: string, body: unknown) =>
  request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
