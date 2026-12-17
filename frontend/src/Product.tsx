import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { type Review, type ReviewPage, type Run, type SubjectDetail, type Tier, get, post } from "./api";
import { Bars, MoodBar, Trend } from "./charts";
import { count, day, percent, plural, signalName } from "./format";
import { ReviewCard, TierBadge, tierNames } from "./ReviewCard";
import { Ring, type RingPoint } from "./Ring";
import { Safety } from "./Safety";
import { WaitingNote } from "./Status";
import { Ask, OpinionChanges, Themes } from "./Understanding";

const stages: Record<string, string> = {
  queued: "Waiting for the analysis machine",
  collecting: "Collecting reviews",
  sentiment: "Reading how each one feels",
  "ai text": "Checking for AI text",
  trust: "Comparing reviews and accounts",
  safety: "Looking for reports of harm",
  themes: "Finding what people talk about",
};
const tiers: Tier[] = ["strong", "some", "clear"];
const isActive = (run: Run | null | undefined) => run?.status === "queued" || run?.status === "running";

/** The run, kept up to date by the server while it is active. */
function useLiveRun(run: Run | null | undefined, onEnd: () => void) {
  const [live, setLive] = useState<Run | null>(null);
  const end = useRef(onEnd);
  useEffect(() => { end.current = onEnd; });
  const id = run && isActive(run) ? run.id : null;
  useEffect(() => {
    if (id == null) return;
    const events = new EventSource(`/api/runs/${id}/events`);
    events.onmessage = (event) => {
      const next: Run = JSON.parse(event.data);
      setLive(next);
      if (!isActive(next)) {
        events.close();
        end.current();
      }
    };
    return () => events.close();
  }, [id]);
  return live && live.id === run?.id ? live : run;
}

export function Product() {
  const { id } = useParams();
  const client = useQueryClient();
  const list = useRef<HTMLElement>(null);
  const [filters, setFilters] = useSearchParams();
  const [selected, setSelected] = useState<number | null>(null);
  const product = useQuery({ queryKey: ["product", id], queryFn: () => get<SubjectDetail>(`/subjects/${id}`) });
  const ring = useQuery({ queryKey: ["ring", id], queryFn: () => get<RingPoint[]>(`/subjects/${id}/ring`) });
  const refresh = () => {
    for (const key of ["product", "ring", "reviews", "safety", "themes", "changes"]) client.invalidateQueries({ queryKey: [key, id] });
  };
  const run = useLiveRun(product.data?.run, refresh);
  const rerun = useMutation({
    mutationFn: () => post<Run>("/analyses", { query: product.data!.url, limit: run?.requested ?? 1000 }),
    onSuccess: refresh,
  });

  if (product.error) return <p role="alert" className="wrap py-16">{product.error.message}</p>;
  if (!product.data) return <p className="wrap py-16 text-muted">Loading…</p>;
  const { name, url, source, kind, overview, trust, platform_totals: totals, source_label: platform } = product.data;
  const complaints = kind === "complaints";
  const noun = complaints ? "complaint" : "review";
  const rated = overview.positive_share != null;
  const sent = source === "capture" || source === "file"; // only the user can send these again
  const ready = overview.total > 0 && Object.keys(overview.tiers).length > 0;
  const points = ring.data ?? [];

  const pick = (filter: string, value: string) => {
    setFilters({ [filter]: value }, { preventScrollReset: true });
    list.current?.scrollIntoView({ behavior: "smooth" });
  };
  const signals = Object.entries(trust.signals ?? {}).sort((a, b) => b[1] - a[1]);

  return (
    <>
      <section className="relative">
        <div className="wrap relative z-10 flex flex-wrap items-start justify-between gap-x-10 gap-y-6 pt-4 lg:pointer-events-none lg:absolute lg:inset-x-0 lg:top-0 lg:*:pointer-events-auto">
          <header className="max-w-md">
            <h1 className="title text-[clamp(2rem,4.5vw,3.25rem)]">{name}</h1>
            {ready && overview.first && overview.last && (
              <p className="mt-3 text-muted">
                {plural(overview.total, noun)}, {day(overview.first)} to {day(overview.last)}
              </p>
            )}
            <p className="mt-1 flex flex-wrap gap-x-5">
              {url && <a className="link" href={url} target="_blank" rel="noreferrer">Open on {platform}</a>}
              {!isActive(run) && !sent && (
                <button className="link" disabled={rerun.isPending} onClick={() => rerun.mutate()}>Get new {noun}s</button>
              )}
            </p>
            {run?.note && <p className="mt-3 max-w-[40ch] text-sm text-muted">{run.note}</p>}
            {rerun.error && <p role="alert" className="mt-3">{rerun.error.message}</p>}
            {run?.status === "failed" && <p role="alert" className="mt-3">The last collection stopped. {run.error}</p>}
            {run && isActive(run) && ready && <div className="mt-5"><Progress run={run} /></div>}
            <WaitingNote waiting={run?.status === "queued"} />
          </header>
          {ready && (
            <div className="w-60">
              <h2 className="font-semibold">Can you trust them?</h2>
              <ul className="mt-2">
                {tiers.map((tier) => (
                  <li key={tier}>
                    <button onClick={() => pick("tier", tier)} className="row flex items-center justify-between">
                      <TierBadge tier={tier} />
                      <span className="figures">{count(overview.tiers[tier] ?? 0)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {ready && points.length > 0 && (
          <>
            <Ring
              points={points}
              value={rated ? percent(overview.positive_share) : count(overview.total)}
              caption={!rated ? `${noun}s` : source === "steam" ? "recommend it" : "rate it well"}
              selected={selected}
              onSelect={setSelected}
              label={`${plural(points.length, "review")} drawn as rings around a planet. Use the arrow keys to move between reviews and Enter to read one. The full list is further down the page.`}
              className="h-[26rem] w-full sm:h-[34rem] lg:h-[46rem]"
            />
            <div className="wrap relative z-10 grid gap-6 pb-12">
              {selected != null && <Selected id={selected} onClose={() => setSelected(null)} />}
              <RingKey noun={noun} />
            </div>
          </>
        )}
        {!ready && run && isActive(run) && (
          <div className="wrap grid min-h-[24rem] content-center lg:min-h-[34rem]">
            <div className="max-w-xl lg:mt-24"><Progress run={run} /></div>
          </div>
        )}
        {!ready && !isActive(run) && <div className="min-h-[24rem]" />}
      </section>

      {ready && (
        <div className="day">
          <div className="wrap space-y-20">
            <section className="grid gap-x-16 gap-y-10 lg:grid-cols-2">
              {complaints ? (
                <p className="text-[clamp(1.5rem,2.6vw,2rem)] leading-snug font-medium tracking-tight text-pretty lg:col-span-2">
                  Owners filed these with the US road safety agency, which does not verify each one. Everyone here reports
                  a problem, so there is no score.
                </p>
              ) : (
                <>
                  <Verdict overview={overview} totals={totals} platform={platform} />
                  <div>
                    <h2 className="heading mb-4">How the text reads</h2>
                    <MoodBar parts={overview.sentiment} onPick={(mood) => pick("sentiment", mood)} />
                  </div>
                </>
              )}
            </section>

            <section><Safety id={id!} noun={noun} onRead={(hazard) => pick("hazard", hazard)} /></section>

            <section><Themes id={id!} noun={noun} onPick={(theme) => pick("theme", String(theme))} /></section>

            {rated && overview.trend.points.length > 1 && (
              <section>
                <h2 className="heading">How opinion has moved</h2>
                <p className="mt-1 mb-5 text-muted">
                  Share of positive reviews by {overview.trend.unit}. The line skips any {overview.trend.unit} with fewer
                  than 5 reviews.
                </p>
                <Trend points={overview.trend.points} unit={overview.trend.unit} surges={trust.surges ?? []} />
              </section>
            )}

            <section className="grid gap-x-16 gap-y-12 lg:grid-cols-2">
              <OpinionChanges id={id!} noun={noun} />
              <Ask id={id!} noun={noun} />
            </section>

            <section className="grid gap-x-16 gap-y-12 lg:grid-cols-2">
              <div>
                <h2 className="heading">What was noticed</h2>
                <p className="mt-1 mb-4 text-muted">
                  {complaints ? "Complaints" : "Reviews"} showing each signal. A signal is a reason to look closer, not proof.
                </p>
                {signals.length > 0 ? (
                  <Bars
                    rows={signals.map(([code, value]) => ({ key: code, label: signalName(code), value }))}
                    onPick={(code) => pick("signal", code)}
                  />
                ) : (
                  <p>Nothing unusual in these reviews.</p>
                )}
                <p className="mt-4 max-w-[60ch] text-sm text-muted">
                  {count(trust.ai_checked ?? 0)} of {count(overview.total)} {noun}s could be checked for AI text. The rest
                  were too short or not in English.
                </p>
              </div>
              <div className="space-y-10">
                <Clusters trust={trust} noun={noun} onPick={(number) => pick("cluster", String(number))} />
                <Surges trust={trust} noun={noun} />
              </div>
            </section>

            <section ref={list} className="scroll-mt-6">
              <Explorer id={id!} noun={noun} filters={filters} setFilters={setFilters} />
            </section>
          </div>
        </div>
      )}
    </>
  );
}

type Trust = SubjectDetail["trust"];

function RingKey({ noun }: { noun: string }) {
  return (
    <div className="grid items-center gap-x-12 gap-y-3 text-sm text-muted md:grid-cols-[1.2fr_1fr_auto]">
      <p className="text-ink">Each particle is one {noun}, placed by date around the planet. Drag to turn, select one to read it.</p>
      <div>
        <div
          className="h-1.5 rounded-full"
          style={{ background: "linear-gradient(90deg in oklab, var(--negative), var(--neutral), var(--positive))" }}
        />
        <p className="mt-1 flex justify-between"><span>Near: negative</span><span>Far: positive</span></p>
      </div>
      <p className="flex items-center gap-2">
        <svg width="14" height="18" viewBox="0 0 14 18" aria-hidden>
          <path d="M7 5v13" stroke="var(--flag)" strokeOpacity=".6" />
          <circle cx="7" cy="5" r="4" fill="var(--flag)" />
        </svg>
        Raised and gold: strongly flagged
      </p>
    </div>
  );
}

function Selected({ id, onClose }: { id: number; onClose: () => void }) {
  const { data, error } = useQuery({
    queryKey: ["review", id],
    queryFn: () => get<Review>(`/reviews/${id}`),
    placeholderData: keepPreviousData,
  });
  return (
    <aside
      aria-label="Selected review"
      aria-live="polite"
      className="max-h-80 overflow-auto rounded-md bg-raised p-5 lg:absolute lg:right-12 lg:bottom-32 lg:w-[30rem]"
    >
      <button className="link float-right ml-4 text-sm" onClick={onClose}>Close</button>
      {error && <p role="alert">{error.message}</p>}
      {data && <ReviewCard key={data.id} review={data} />}
    </aside>
  );
}

function Verdict({ overview, totals, platform }: {
  overview: SubjectDetail["overview"];
  totals: SubjectDetail["platform_totals"];
  platform: string;
}) {
  const strong = overview.tiers.strong ?? 0;
  const rated = overview.positive_share != null;
  const all = (totals.positive ?? 0) + (totals.negative ?? 0);
  return (
    <div>
      <p className="text-[clamp(1.5rem,2.6vw,2rem)] leading-snug font-medium tracking-tight text-pretty">
        {strong > 0 && !rated
          ? `${plural(strong, "review")} ${strong === 1 ? "is" : "are"} strongly flagged.`
          : strong > 0
          ? `Leave out the ${plural(strong, "strongly flagged review")}, and the score goes from ${percent(overview.positive_share, 1)} to ${percent(overview.trusted.positive_share, 1)}.`
          : rated ? "No review was strongly flagged, so the score stands as it is." : "No review was strongly flagged."}
      </p>
      {all > 0 && (
        <p className="mt-4 text-muted">
          {platform} shows {percent(totals.positive! / all, 1)} across all {count(all)} reviews ever posted.
        </p>
      )}
    </div>
  );
}

function Clusters({ trust, noun, onPick }: { trust: Trust; noun: string; onPick: (number: number) => void }) {
  const clusters = trust.clusters ?? [];
  return (
    <div>
      <h2 className="heading">Nearly the same text</h2>
      {clusters.length === 0 && <p className="mt-2 text-muted">No near-identical {noun}s from different people.</p>}
      <ul className="mt-3 space-y-1">
        {clusters.slice(0, 5).map(({ number, reviews, authors, hours, sample }) => (
          <li key={number}>
            <button className="row" onClick={() => onPick(number)}>
              <span className="font-semibold">
                {authors == null ? plural(reviews.length, noun) : plural(authors, "account")}
                {hours != null && hours < 48 && `, within ${plural(Math.max(1, Math.round(hours)), "hour")}`}
              </span>
              <span className="line-clamp-2 text-muted wrap-anywhere">{sample}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Surges({ trust, noun }: { trust: Trust; noun: string }) {
  const surges = trust.surges ?? [];
  return (
    <div>
      <h2 className="heading">Unusual surges</h2>
      {surges.length === 0 ? (
        <p className="mt-2 text-muted">No day stood out.</p>
      ) : (
        <>
          <ul className="mt-3 space-y-1.5">
            {surges.slice(-5).reverse().map((surge) => (
              <li key={surge.day}>
                <strong className="font-semibold">{day(surge.day)}.</strong> {count(surge.count)} {noun}s, usually{" "}
                {count(surge.usual)}.{" "}
                {surge.direction === "mixed" ? "The mix of opinions was normal." : `Unusually ${surge.direction}.`}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-muted">Sales, updates and news also cause surges.</p>
        </>
      )}
    </div>
  );
}

function Progress({ run }: { run: Run }) {
  const share = run.total ? run.done / run.total : 0;
  return (
    <div role="status">
      <p className="flex justify-between gap-4">
        <span className="font-semibold">{stages[run.stage] ?? run.stage}</span>
        {run.total > 0 && <span className="figures text-muted">{count(run.done)} of {count(run.total)}</span>}
      </p>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-line">
        <div
          className="h-full rounded-full bg-ink transition-[width] duration-500"
          style={{ width: `${share * 100}%` }}
        />
      </div>
    </div>
  );
}

function Explorer({ id, noun, filters, setFilters }: {
  id: string;
  noun: string;
  filters: URLSearchParams;
  setFilters: ReturnType<typeof useSearchParams>[1];
}) {
  const { data, error, isPlaceholderData } = useQuery({
    queryKey: ["reviews", id, filters.toString()],
    queryFn: () => get<ReviewPage>(`/subjects/${id}/reviews?${filters}`),
    placeholderData: keepPreviousData,
  });
  const value = (name: string) => filters.get(name) ?? "";
  const change = (name: string, next: string) => {
    const copy = new URLSearchParams(filters);
    if (next) copy.set(name, next);
    else copy.delete(name);
    if (name !== "page") copy.delete("page");
    setFilters(copy, { replace: true, preventScrollReset: true });
  };
  const page = Number(value("page") || 1);
  const pages = data ? Math.ceil(data.total / data.size) : 1;
  const picker = (name: string, label: string, options: [string, string][]) => (
    <label className="grid gap-1 text-sm text-muted">
      {label}
      <select className="field text-base" value={value(name)} onChange={(e) => change(name, e.target.value)}>
        {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
    </label>
  );

  return (
    <div className="grid gap-x-16 gap-y-8 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <div className="space-y-4 self-start lg:sticky lg:top-8">
        <div>
          <h2 className="heading">Read the {noun}s</h2>
          {data && <p className="figures mt-1 text-muted">{plural(data.total, "match", "matches")}</p>}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            change("q", String(new FormData(e.currentTarget).get("q")).trim());
          }}
        >
          <label className="grid gap-1 text-sm text-muted">
            Words in the review
            <input
              key={value("q")} name="q" type="search" className="field w-full text-base" maxLength={100}
              defaultValue={value("q")}
            />
          </label>
        </form>
        {picker("sentiment", "Text reads", [
          ["", "Any way"], ["positive", "Positive"], ["neutral", "Neutral"], ["negative", "Negative"],
        ])}
        {picker("tier", "Trust", [["", "Any level"], ...tiers.map((tier): [string, string] => [tier, tierNames[tier]])])}
        {picker("sort", "Order", [["", "Newest first"], ["risk", "Most signals first"]])}
        {(value("signal") || value("cluster") || value("hazard") || value("theme")) && (
          <p className="text-sm">
            Only showing{" "}
            {value("hazard")
              ? "reports of harm"
              : value("theme")
              ? "one theme"
              : value("signal") ? signalName(value("signal")).toLowerCase() : "matching text"}.{" "}
            <button className="link" onClick={() => setFilters({}, { replace: true, preventScrollReset: true })}>
              Show all
            </button>
          </p>
        )}
      </div>
      <div>
        {error && <p role="alert">{error.message}</p>}
        <ul className={`divide-y divide-line ${isPlaceholderData ? "opacity-60" : ""}`}>
          {data?.items.map((review) => (
            <li key={review.id} className="py-7 first:pt-0">
              <ReviewCard
                review={review}
                onCluster={(number) => setFilters({ cluster: String(number) }, { preventScrollReset: true })}
              />
            </li>
          ))}
        </ul>
        {data?.total === 0 && <p className="text-muted">No {noun}s match these filters.</p>}
        {pages > 1 && (
          <nav aria-label="Review pages" className="mt-4 flex items-center justify-between">
            <button className="button-quiet" disabled={page <= 1} onClick={() => change("page", String(page - 1))}>
              Previous
            </button>
            <span className="figures text-muted">Page {page} of {pages}</span>
            <button className="button-quiet" disabled={page >= pages} onClick={() => change("page", String(page + 1))}>
              Next
            </button>
          </nav>
        )}
      </div>
    </div>
  );
}
