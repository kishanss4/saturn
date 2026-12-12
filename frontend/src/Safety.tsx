import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, useState } from "react";
import { type HazardGroup, type SafetyReport, type Series, get } from "./api";
import { niceMax, useWidth } from "./charts";
import { count, day, plural, sentenceCase, shortDay } from "./format";

const hazardNames: Record<string, string> = {
  fire: "Fire or burns",
  shock: "Electric shock",
  injury: "Injury",
  choking: "Choking",
  poisoning: "Poisoning or illness",
  crash: "Crash or loss of control",
  seizure: "Seizures",
};
const levelNames = {
  official: "Recalled for this kind of harm",
  repeated: "Reported more than once",
  single: "Not yet repeated",
};

export function Safety({ id, noun, onRead }: { id: string; noun: string; onRead: (hazard: string) => void }) {
  const { data, error } = useQuery({
    queryKey: ["safety", id],
    queryFn: () => get<SafetyReport>(`/subjects/${id}/safety`),
  });
  if (error) return <p role="alert">{error.message}</p>;
  if (!data) return <p className="text-muted">Loading safety reports…</p>;
  const { hazards, records, series } = data;
  const games = data.kind !== "physical";

  return (
    <div className="space-y-16">
      <div>
        <h2 className="heading">Reports of harm</h2>
        <p className="mt-1 max-w-[68ch] text-muted">
          {data.checked_at == null
            ? `These ${noun}s have not been checked for safety yet. Getting new ones will check them.`
            : games
              ? "For games and films, Saturn only looks for reports of seizures."
              : "Sentences that seem to describe harm or danger. Read them before you judge: in our test the check found about half of such reports, and one in five that it picked was wrong."}
        </p>
        {data.checked_at != null && hazards.length === 0 && (
          <p className="mt-4 max-w-[68ch]">None found. The check misses some, so this does not mean the product is safe.</p>
        )}
        {hazards.length > 0 && (
          <ul className="mt-6 divide-y divide-line border-y border-line">
            {hazards.map((group) => (
              <Hazard key={group.category} group={group} noun={noun} onRead={() => onRead(group.category)} />
            ))}
          </ul>
        )}
        {data.unread > 0 && (
          <p className="mt-4 text-sm text-muted">
            {plural(data.unread, noun)} not in English could not be checked.
          </p>
        )}
      </div>
      {series.length > 0 && <Timelines series={series} />}
      {(records.length > 0 || data.records_error) && <Recalls report={data} />}
    </div>
  );
}

function LevelMark({ level }: { level: HazardGroup["level"] }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-muted">
      <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>
        {level === "single" ? (
          <circle cx="7" cy="7" r="2.5" fill="var(--axis)" />
        ) : (
          <path
            d="M7 1.8 12.6 12H1.4Z" stroke="var(--negative)" strokeWidth="1.6" strokeLinejoin="round"
            fill={level === "official" ? "var(--negative)" : "none"}
          />
        )}
      </svg>
      {levelNames[level]}
    </span>
  );
}

function Hazard({ group, noun, onRead }: { group: HazardGroup; noun: string; onRead: () => void }) {
  const total = group.review_ids.length;
  const recalls = group.record_ids.length;
  const voices = group.counted === "accounts" ? "account" : "report";
  return (
    <li className="grid gap-x-12 gap-y-4 py-7 lg:grid-cols-[19rem_minmax(0,1fr)]">
      <div>
        <h3 className="text-lg leading-snug font-semibold">{hazardNames[group.category] ?? group.category}</h3>
        <p className="mt-1"><LevelMark level={group.level} /></p>
        <p className="mt-3 text-sm text-muted">
          {plural(total, noun)}
          {group.independent > 1 && group.independent !== total && `, from ${plural(group.independent, `separate ${voices}`)}`}
          {group.span_days > 0 && `, over ${duration(group.span_days)}`}.
          {recalls > 0 && ` ${plural(recalls, "recall")} ${recalls === 1 ? "names" : "name"} the same kind of harm, not always the same fault.`}
          {group.possible_record_ids.length > 0 && " A recall with a similar product name may be related."}
        </p>
        <button className="link mt-2 text-sm" onClick={onRead}>
          {total === 1 ? `Read the ${noun}` : `Read all ${count(total)}`}
        </button>
      </div>
      <ul className="space-y-3">
        {group.sentences.slice(0, 3).map(({ review_id, sentence }) => (
          <li key={review_id}>
            <blockquote dir="auto" className="max-w-[72ch] leading-relaxed wrap-anywhere">“{shorten(sentence)}”</blockquote>
          </li>
        ))}
      </ul>
    </li>
  );
}

const shorten = (text: string) => (text.length > 260 ? `${text.slice(0, 260).trimEnd()}…` : text);
const duration = (days: number) =>
  days < 60 ? plural(days, "day") : days < 730 ? plural(Math.round(days / 30.4), "month") : `${Math.round(days / 365)} years`;

function Recalls({ report }: { report: SafetyReport }) {
  const [all, setAll] = useState(false);
  const { records, records_error: error } = report;
  const possible = records.some((record) => record.match === "possible");
  return (
    <div>
      <h2 className="heading">Official recalls</h2>
      {error && <p className="mt-2 max-w-[68ch]">{error}</p>}
      {possible && (
        <p className="mt-1 max-w-[68ch] text-muted">
          These were matched by name only. Compare the model number before you act.
        </p>
      )}
      <ul className="mt-5 divide-y divide-line border-y border-line">
        {records.slice(0, all ? undefined : 4).map((record) => (
          <li key={record.record_id} className="grid gap-x-12 gap-y-1 py-4 lg:grid-cols-[19rem_minmax(0,1fr)]">
            <p>
              <span className="font-semibold">{day(record.published)}</span>
              <span className="block text-sm text-muted">
                {record.authority} {record.record_id}
              </span>
            </p>
            <div>
              <p className="font-semibold">{record.component ? sentenceCase(record.title) : record.title}</p>
              <p className="mt-1 max-w-[72ch] text-muted">{record.summary}</p>
              <a className="link mt-1 inline-block text-sm" href={record.url} target="_blank" rel="noreferrer">
                Open the official notice
              </a>
            </div>
          </li>
        ))}
      </ul>
      {records.length > 4 && (
        <button className="button-quiet mt-4" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${records.length} recalls`}
        </button>
      )}
    </div>
  );
}

const total = (series: Series) => series.months.reduce((sum, month) => sum + month.count, 0);
const time = (month: string) => Date.parse(`${month.slice(0, 7)}-01`);

function Timelines({ series }: { series: Series[] }) {
  const [active, setActive] = useState<string | null>(null);
  const [table, setTable] = useState(false);
  const ranked = [...series].sort((a, b) => total(b) - total(a));
  // Every row shares one time axis, so recalls line up down the page.
  const starts = series.map((s) => time(s.months[0].month));
  const ends = series.map((s) => time(s.months[s.months.length - 1].month));
  const first = new Date(Math.min(...starts));
  const last = new Date(Math.max(...ends));
  const months: string[] = [];
  for (const at = first; at <= last; at.setUTCMonth(at.getUTCMonth() + 1)) months.push(at.toISOString().slice(0, 7));

  return (
    <div>
      <h2 className="heading">Complaints and recalls, part by part</h2>
      <p className="mt-1 max-w-[68ch] text-muted">
        Complaints per month about each recalled part of the vehicle. A recall can be about a different fault in the same
        part. Each row has its own scale.
      </p>
      <p className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-sm text-muted">
        <span className="flex items-center gap-2">
          <span aria-hidden className="inline-block h-3 w-1.5 rounded-t-sm" style={{ background: "var(--negative)" }} />
          Complaints in a month
        </span>
        <span className="flex items-center gap-2">
          <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden>
            <path d="M6 6v8" stroke="var(--ink)" />
            <path d="M6 0l4 4-4 4-4-4z" fill="var(--ink)" />
          </svg>
          Recall
        </span>
      </p>
      <ul className="mt-4">
        {ranked.map((item, i) => (
          <TimelineRow
            key={item.component} series={item} months={months} active={active} onActive={setActive}
            axis={i === ranked.length - 1}
          />
        ))}
      </ul>
      <button className="link mt-3 text-sm" onClick={() => setTable(!table)}>{table ? "Hide table" : "Show as table"}</button>
      {table && (
        <div className="mt-2 overflow-x-auto">
          <table className="figures w-full min-w-[32rem] text-sm">
            <thead className="text-left text-muted">
              <tr>
                <th className="py-1 font-medium">Part</th>
                <th className="font-medium">Recall</th>
                <th className="font-medium">Date</th>
                <th className="text-right font-medium">Complaints before it</th>
                <th className="text-right font-medium">Complaints in all</th>
              </tr>
            </thead>
            <tbody>
              {ranked.flatMap((item) =>
                item.recalls.map((recall) => (
                  <tr key={item.component + recall.record_id} className="border-t border-line">
                    <td className="py-1">{sentenceCase(item.component)}</td>
                    <td>{recall.record_id}</td>
                    <td>{day(recall.published)}</td>
                    <td className="text-right">{count(recall.complaints_before)}</td>
                    <td className="text-right">{count(total(item))}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const TOP = 16;
const PLOT = 44;
const LEFT = 30;

function TimelineRow({ series, months, active, onActive, axis }: {
  series: Series; months: string[]; active: string | null; onActive: (month: string | null) => void; axis: boolean;
}) {
  const [ref, width] = useWidth();
  const [here, setHere] = useState(false);
  const counts = new Map(series.months.map((month) => [month.month, month.count]));
  const maximum = niceMax(Math.max(...counts.values()));
  const step = Math.max(width - LEFT - 4, 1) / months.length;
  const x = (month: string) => LEFT + (months.indexOf(month) + 0.5) * step;
  const bar = Math.max(1.5, Math.min(14, step - 2));
  const base = TOP + PLOT;
  const recalls = series.recalls.map((recall) => ({ ...recall, month: recall.published.slice(0, 7) }));
  const years = months.filter((month) => month.endsWith("-01"));

  function onKey(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    const at = active ? months.indexOf(active) + move : months.length - 1;
    onActive(months[Math.max(0, Math.min(months.length - 1, at))]);
  }
  const leave = () => { setHere(false); onActive(null); };
  const inMonth = recalls.filter((recall) => recall.month === active);

  return (
    <li className="grid gap-x-8 border-t border-line pt-3 md:grid-cols-[13rem_minmax(0,1fr)]">
      <p className="leading-snug">
        <span className="font-semibold">{sentenceCase(series.component)}</span>
        <span className="block text-sm text-muted">
          {plural(total(series), "complaint")}, {plural(recalls.length, "recall")}
        </span>
      </p>
      <div ref={ref} className="relative">
        {width > 0 && (
          <svg
            width={width} height={base + (axis ? 24 : 6)} className="block text-xs" tabIndex={0} role="img"
            aria-label={`${sentenceCase(series.component)}: ${total(series)} complaints. Recalls on ${recalls.map((r) => day(r.published)).join(", ")}. Use the arrow keys to read each month, or open the table.`}
            onPointerMove={(event) => {
              const inside = event.clientX - event.currentTarget.getBoundingClientRect().left - LEFT;
              setHere(true);
              onActive(months[Math.max(0, Math.min(months.length - 1, Math.floor(inside / step)))]);
            }}
            onPointerLeave={leave} onFocus={() => setHere(true)} onBlur={leave} onKeyDown={onKey}
          >
            <line x1={LEFT} x2={width} y1={base} y2={base} stroke="var(--axis)" />
            <text x={LEFT - 6} y={TOP} dy="0.32em" textAnchor="end" fill="var(--muted)">{count(maximum)}</text>
            {active && <line x1={x(active)} x2={x(active)} y1={4} y2={base} stroke="var(--axis)" />}
            {months.map((month) => {
              const height = ((counts.get(month) ?? 0) / maximum) * PLOT;
              const r = Math.min(3, bar / 2, height);
              return height > 0 ? (
                <path
                  key={month} fill="var(--negative)"
                  d={`M${x(month) - bar / 2},${base}v${r - height}q0,${-r} ${r},${-r}h${bar - 2 * r}q${r},0 ${r},${r}v${height - r}z`}
                />
              ) : null;
            })}
            {recalls.map((recall) => (
              <g key={recall.record_id}>
                <line x1={x(recall.month)} x2={x(recall.month)} y1={8} y2={base} stroke="var(--ink)" />
                <path
                  d={`M${x(recall.month)},1l5,5-5,5-5,-5z`} fill="var(--ink)" stroke="var(--surface)" strokeWidth={1}
                />
              </g>
            ))}
            {axis && years.map((month) => (
              <text key={month} x={x(month)} y={base + 18} textAnchor="middle" fill="var(--muted)">{month.slice(0, 4)}</text>
            ))}
          </svg>
        )}
        {here && active && (
          <div
            className="pointer-events-none absolute top-0 z-10 w-max max-w-72 rounded bg-raised px-3 py-2 text-sm shadow-sm"
            style={x(active) > width / 2 ? { right: width - x(active) + 10 } : { left: x(active) + 10 }}
          >
            <p className="text-muted">{shortDay(`${active}-01`, "month")}</p>
            <p><strong>{count(counts.get(active) ?? 0)}</strong> {counts.get(active) === 1 ? "complaint" : "complaints"}</p>
            {inMonth.map((recall) => (
              <p key={recall.record_id}>
                <strong>Recall {recall.record_id}</strong>, after {plural(recall.complaints_before, "complaint")}
              </p>
            ))}
          </div>
        )}
      </div>
    </li>
  );
}
