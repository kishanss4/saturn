import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import type { Review, Signal, Tier } from "./api";
import { Swatch, moodColor } from "./charts";
import { count, day, signalName } from "./format";

export const tierNames: Record<Tier, string> = {
  strong: "Strong signals",
  some: "Some signals",
  clear: "No concerns",
};

/** Filled, outlined, or a plain dot: readable without relying on colour. */
export function TierBadge({ tier }: { tier: Tier }) {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>
        {tier === "clear" ? (
          <circle cx="7" cy="7" r="2.5" fill="var(--axis)" />
        ) : (
          <circle
            cx="7" cy="7" r="5" stroke="var(--flag)" strokeWidth="2"
            fill={tier === "strong" ? "var(--flag)" : "none"}
          />
        )}
      </svg>
      {tierNames[tier]}
    </span>
  );
}

export function Evidence({ signals }: { signals: Signal[] }) {
  return (
    <ul className="max-w-[72ch] space-y-1.5 border-l-2 border-flag pl-4 text-[0.9375rem]">
      {[...signals].sort((a, b) => b.weight - a.weight).map((signal) => (
        <li key={signal.code}>
          <strong className="font-semibold">{signalName(signal.code)}.</strong>{" "}
          <span className="text-muted">{signal.detail}</span>
        </li>
      ))}
    </ul>
  );
}

const LONG = 480;

function ratingText({ rating, meta }: Review) {
  if (meta.rating_given != null && meta.rating_best != null) return `Rated ${meta.rating_given} of ${meta.rating_best}`;
  return rating! > 0.5 ? "Recommended" : "Not recommended";
}

export function ReviewCard({ review, context, onCluster }: {
  review: Review;
  context?: ReactNode;
  onCluster?: (cluster: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const { trust, sentiment, text } = review;
  const long = text.length > LONG;
  const minutes = review.meta.minutes_at_review;
  return (
    <article>
      <header className="flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted">
        {context}
        {review.rating != null && (
          <span className="font-semibold text-ink">{ratingText(review)}</span>
        )}
        {sentiment && (
          <span className="flex items-center gap-2">
            <Swatch color={moodColor[sentiment.label]} />
            Text reads {sentiment.label}
          </span>
        )}
        {review.written_at && <time dateTime={review.written_at}>{day(review.written_at)}</time>}
        {typeof minutes === "number" && (
          <span>{minutes < 60 ? `${minutes} min` : `${count(Math.round(minutes / 60))} h`} played</span>
        )}
        {trust && <TierBadge tier={trust.tier} />}
      </header>
      <p dir="auto" className="mt-2 max-w-[68ch] text-[1.0625rem] leading-relaxed whitespace-pre-line wrap-anywhere">
        {long && !open ? `${text.slice(0, LONG).trimEnd()}…` : text}
      </p>
      {long && (
        <button className="link mt-1 text-sm" onClick={() => setOpen(!open)}>{open ? "Show less" : "Show all"}</button>
      )}
      {trust && trust.signals.length > 0 && <div className="mt-3"><Evidence signals={trust.signals} /></div>}
      <footer className="mt-3 flex gap-5 text-sm">
        {review.reviewer && <Link className="link" to={`/reviewers/${review.reviewer}`}>Reviewer activity</Link>}
        {trust?.cluster != null && onCluster && (
          <button className="link" onClick={() => onCluster(trust.cluster!)}>See matching reviews</button>
        )}
      </footer>
    </article>
  );
}
