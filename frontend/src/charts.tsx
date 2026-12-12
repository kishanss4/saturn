import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import type { Mood, Point, Surge, Unit } from "./api";
import { count, percent, shortDay } from "./format";

export function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Round axis maximum: 1, 2 or 5 times a power of ten. */
export function niceMax(value: number) {
  const power = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return [1, 2, 5, 10].map((step) => step * power).find((top) => top >= value && top >= 2) ?? value;
}

const LEFT = 44;
const RIGHT = 12;
const SHARE = { top: 10, height: 190 };
const VOLUME = { top: 240, height: 90 };
const BOTTOM = VOLUME.top + VOLUME.height;
const DAY = 86_400_000;

/** Share of positive reviews and review volume: two plots, one time axis. */
export function Trend({ points, unit, surges }: { points: Point[]; unit: Unit; surges: Surge[] }) {
  const [ref, width] = useWidth();
  const [active, setActive] = useState<number | null>(null);
  const [table, setTable] = useState(false);

  const times = points.map((p) => Date.parse(p.date));
  const step = { day: 1, week: 7, month: 30.4 }[unit] * DAY;
  const start = times[0] - step / 2;
  const span = times[times.length - 1] + step / 2 - start;
  const inner = Math.max(width - LEFT - RIGHT, 1);
  const x = (i: number) => LEFT + ((times[i] - start) / span) * inner;
  const maximum = niceMax(Math.max(...points.map((p) => p.count)));
  const shareY = (value: number) => SHARE.top + SHARE.height * (1 - value);
  const bar = Math.max(1, Math.min(24, (step / span) * inner - 2));

  // With few reviews a share swings wildly, so those points are left out of the line.
  const enough = points.map((p) => p.positive_share != null && p.count >= 5);
  const line = points
    .map((p, i) => (enough[i] ? `${i && enough[i - 1] ? "L" : "M"}${x(i)},${shareY(p.positive_share!)}` : ""))
    .join("");
  const surgesIn = (i: number) =>
    surges.filter(({ day }) => {
      const time = Date.parse(day);
      return time >= times[i] && time < (times[i + 1] ?? times[i] + step);
    });

  const labels = Math.max(2, Math.min(points.length, Math.floor(inner / 90)));
  const ticks = [
    ...new Set(Array.from({ length: labels }, (_, i) => Math.round((i * (points.length - 1)) / (labels - 1)))),
  ];

  function point(clientX: number, box: DOMRect) {
    const position = clientX - box.left;
    let best = 0;
    points.forEach((_, i) => {
      if (Math.abs(x(i) - position) < Math.abs(x(best) - position)) best = i;
    });
    setActive(best);
  }
  function onKey(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    setActive((i) => Math.max(0, Math.min(points.length - 1, (i ?? points.length) + move)));
  }

  const shown = active == null ? null : points[active];
  return (
    <div>
      <div ref={ref} className="relative">
        {width > 0 && (
          <svg
            width={width}
            height={BOTTOM + 24}
            tabIndex={0}
            role="img"
            aria-label={`Share of positive reviews and number of reviews per ${unit}. Use the arrow keys to read values, or open the table.`}
            onPointerMove={(e) => point(e.clientX, e.currentTarget.getBoundingClientRect())}
            onPointerLeave={() => setActive(null)}
            onBlur={() => setActive(null)}
            onKeyDown={onKey}
            className="block text-xs"
          >
            {[0, 0.5, 1].map((value) => (
              <g key={value}>
                <line x1={LEFT} x2={width - RIGHT} y1={shareY(value)} y2={shareY(value)} stroke="var(--line)" />
                <text x={LEFT - 8} y={shareY(value)} dy="0.32em" textAnchor="end" fill="var(--muted)">
                  {percent(value)}
                </text>
              </g>
            ))}
            {[0, maximum].map((value) => {
              const y = VOLUME.top + VOLUME.height * (1 - value / maximum);
              return (
                <g key={value}>
                  <line x1={LEFT} x2={width - RIGHT} y1={y} y2={y} stroke={value ? "var(--line)" : "var(--axis)"} />
                  <text x={LEFT - 8} y={y} dy="0.32em" textAnchor="end" fill="var(--muted)">
                    {count(value)}
                  </text>
                </g>
              );
            })}
            <text x={LEFT} y={VOLUME.top - 12} fill="var(--muted)">Reviews per {unit}</text>
            {points.map((p, i) => {
              const height = (p.count / maximum) * VOLUME.height;
              const r = Math.min(4, bar / 2, height);
              return (
                <path
                  key={p.date}
                  fill={surgesIn(i).length ? "var(--flag)" : "var(--axis)"}
                  d={`M${x(i) - bar / 2},${BOTTOM}v${r - height}q0,${-r} ${r},${-r}h${bar - 2 * r}q${r},0 ${r},${r}v${height - r}z`}
                />
              );
            })}
            {active != null && <line x1={x(active)} x2={x(active)} y1={SHARE.top} y2={BOTTOM} stroke="var(--axis)" />}
            <path d={line} fill="none" stroke="var(--positive)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {points.map((p, i) => {
              const alone = !enough[i - 1] && !enough[i + 1];
              return enough[i] && (alone || active === i) ? (
                <circle
                  key={p.date}
                  cx={x(i)}
                  cy={shareY(p.positive_share!)}
                  r={4}
                  fill="var(--positive)"
                  stroke="var(--surface)"
                  strokeWidth={2}
                />
              ) : null;
            })}
            {ticks.map((i, n) => (
              <text
                key={i}
                x={x(i)}
                y={BOTTOM + 18}
                fill="var(--muted)"
                textAnchor={n === 0 ? "start" : n === ticks.length - 1 ? "end" : "middle"}
              >
                {shortDay(points[i].date, unit)}
              </text>
            ))}
          </svg>
        )}
        {shown && active != null && (
          <div
            className="pointer-events-none absolute top-2 z-10 rounded bg-raised px-3 py-2 text-sm"
            style={x(active) > width / 2 ? { right: width - x(active) + 10 } : { left: x(active) + 10 }}
          >
            <p className="text-muted">
              {unit === "week" && "Week of "}
              {shortDay(shown.date, unit)}
            </p>
            <p><strong>{percent(shown.positive_share)}</strong> positive</p>
            <p><strong>{count(shown.count)}</strong> {shown.count === 1 ? "review" : "reviews"}</p>
            {shown.flagged > 0 && <p><strong>{count(shown.flagged)}</strong> strongly flagged</p>}
            {surgesIn(active).map((s) => (
              <p key={s.day} className="text-muted">{shortDay(s.day)}: unusual surge</p>
            ))}
          </div>
        )}
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm text-muted">
        {surges.length > 0 ? (
          <span className="flex items-center gap-2"><Swatch color="var(--flag)" />Contains a surge</span>
        ) : (
          <span />
        )}
        <button className="link" onClick={() => setTable(!table)}>{table ? "Hide table" : "Show as table"}</button>
      </div>
      {table && (
        <div className="mt-2 max-h-72 overflow-auto">
          <table className="w-full text-sm tabular-nums">
            <thead className="sticky top-0 bg-surface text-left text-muted">
              <tr>
                <th className="py-1 font-medium">Date</th>
                <th className="text-right font-medium">Positive</th>
                <th className="text-right font-medium">Reviews</th>
                <th className="text-right font-medium">Strongly flagged</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.date} className="border-t border-line">
                  <td className="py-1">{shortDay(p.date, unit)}</td>
                  <td className="text-right">{percent(p.positive_share)}</td>
                  <td className="text-right">{count(p.count)}</td>
                  <td className="text-right">{count(p.flagged)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export const Swatch = ({ color }: { color: string }) => (
  <span aria-hidden className="inline-block size-2.5 shrink-0 rounded-[3px]" style={{ background: color }} />
);

export const moodColor: Record<Mood, string> = {
  positive: "var(--positive)",
  neutral: "var(--neutral)",
  negative: "var(--negative)",
};

/** One whole split into parts. Each part filters the reviews below. */
export function MoodBar({ parts, onPick }: { parts: Partial<Record<Mood, number>>; onPick: (mood: Mood) => void }) {
  const moods = (["positive", "neutral", "negative"] as const).filter((mood) => parts[mood]);
  const total = moods.reduce((sum, mood) => sum + parts[mood]!, 0);
  return (
    <div>
      <div className="flex h-7 gap-0.5" aria-hidden>
        {moods.map((mood) => (
          <span key={mood} className="rounded" style={{ flexGrow: parts[mood], flexBasis: 0, background: moodColor[mood] }} />
        ))}
      </div>
      <ul className="mt-3 space-y-1">
        {moods.map((mood) => (
          <li key={mood}>
            <button
              onClick={() => onPick(mood)}
              className="row flex items-center gap-2"
            >
              <Swatch color={moodColor[mood]} />
              <span className="capitalize">{mood}</span>
              <span className="ml-auto tabular-nums">{percent(parts[mood]! / total)}</span>
              <span className="w-16 text-right text-sm text-muted tabular-nums">{count(parts[mood]!)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Ranked horizontal bars. Each row is a button. */
export function Bars({ rows, onPick }: {
  rows: { key: string; label: string; value: number }[];
  onPick: (key: string) => void;
}) {
  const top = Math.max(...rows.map((row) => row.value));
  return (
    <ul className="space-y-0.5">
      {rows.map((row) => (
        <li key={row.key}>
          <button
            onClick={() => onPick(row.key)}
            className="row grid grid-cols-[minmax(0,13rem)_1fr] items-center gap-3"
          >
            <span>{row.label}</span>
            <span className="flex items-center gap-2">
              <span
                className="h-3 rounded-r-[4px]"
                style={{ width: `${(row.value / top) * 80}%`, minWidth: 2, background: "var(--flag)" }}
              />
              <span className="text-sm tabular-nums">{count(row.value)}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
