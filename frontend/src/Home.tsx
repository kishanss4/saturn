import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { type Found, type Run, type SubjectSummary, get, post } from "./api";
import { percent, plural } from "./format";
import { Ring, type RingPoint } from "./Ring";

const looksLikeProduct = (text: string) => /^https?:\/\//i.test(text) || /^\d+$/.test(text);

/** Plain rings for a first visit, before there are any reviews to draw. */
function emptyRings(): RingPoint[] {
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  return Array.from({ length: 9000 }, (_, i) => {
    const band = random() < 0.62 ? 0.35 + random() * 0.62 : -0.95 + random() * 0.85;
    return [i, i, band, "clear"];
  });
}

export function Home() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [limit, setLimit] = useState(1000);
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: () => get<SubjectSummary[]>("/subjects") });
  const latest = subjects.data?.[0];
  const ring = useQuery({
    queryKey: ["ring", String(latest?.id)],
    queryFn: () => get<RingPoint[]>(`/subjects/${latest!.id}/ring`),
    enabled: latest != null,
  });
  const plain = useMemo(emptyRings, []);
  const real = ring.data && ring.data.length > 50 ? ring.data : null;

  const search = useMutation({ mutationFn: (q: string) => get<Found[]>(`/search?q=${encodeURIComponent(q)}`) });
  const start = useMutation({
    mutationFn: (query: string) => post<Run>("/analyses", { query, limit }),
    onSuccess: (run) => navigate(`/products/${run.subject_id}`),
  });
  const error = start.error ?? search.error ?? subjects.error;

  function submit(event: FormEvent) {
    event.preventDefault();
    const query = text.trim();
    start.reset();
    search.reset();
    if (looksLikeProduct(query)) start.mutate(query);
    else search.mutate(query);
  }

  return (
    <>
      <section className="relative overflow-hidden">
        <Ring
          points={real ?? plain}
          drift
          label={real ? `The latest ${latest!.name} reviews, drawn as Saturn's rings` : "Saturn and its rings"}
          className="pointer-events-none absolute! top-0 left-[70%] h-full w-[86rem] -translate-x-1/2 opacity-35 md:left-[92%] lg:opacity-100 2xl:left-[84%]"
        />
        <div className="wrap relative grid min-h-[calc(100svh-4.5rem)] content-center pt-4 pb-28">
          <div className="max-w-xl">
            <h1 className="title text-[clamp(2.5rem,6vw,4.25rem)]">See which reviews deserve your trust</h1>
            <p className="mt-5 max-w-[46ch] text-lg text-muted">
              Pick a Steam game. Saturn reads its latest reviews, shows how players feel, and points out the ones that
              look copied, promotional or coordinated.
            </p>
            <form onSubmit={submit} className="mt-8 flex flex-wrap gap-2">
              <input
                className="field min-w-60 flex-1"
                aria-label="Game name or Steam store link"
                placeholder="Game name or Steam store link"
                value={text}
                onChange={(e) => setText(e.target.value)}
                minLength={2}
                maxLength={500}
              />
              <select
                className="field"
                aria-label="How many reviews to read"
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value))}
              >
                {[200, 1000, 3000, 5000].map((n) => (
                  <option key={n} value={n}>Latest {n.toLocaleString("en")}</option>
                ))}
              </select>
              <button className="button" disabled={!text.trim() || search.isPending || start.isPending}>
                {looksLikeProduct(text.trim()) ? "Read reviews" : "Find game"}
              </button>
            </form>
            {error && <p role="alert" className="mt-4">{error.message}</p>}
            {search.data && search.data.length > 0 && (
              <ul className="mt-3 max-h-80 overflow-auto rounded-md bg-raised py-1">
                {search.data.map((item) => (
                  <li key={item.external_id}>
                    <button
                      disabled={start.isPending}
                      onClick={() => start.mutate(item.url)}
                      className="flex w-full items-center gap-4 px-3 py-2 text-left hover:bg-line disabled:opacity-50"
                    >
                      {item.image_url && <img src={item.image_url} alt="" className="h-9 w-24 rounded-sm object-cover" />}
                      {item.name}
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {search.data?.length === 0 && (
              <p className="mt-4 text-muted">No games match that name. Try a shorter name, or paste the store link.</p>
            )}
          </div>
        </div>
      </section>

      {subjects.data && subjects.data.length > 0 && (
        <section className="day">
          <div className="wrap">
            <h2 className="heading">Read so far</h2>
            <ul className="mt-6 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
              {subjects.data.map((subject) => (
                <li key={subject.id}>
                  <Link to={`/products/${subject.id}`} className="group block">
                    {subject.image_url && (
                      <img src={subject.image_url} alt="" className="aspect-[460/215] w-full rounded-md object-cover" />
                    )}
                    <span className="mt-3 flex items-baseline justify-between gap-4">
                      <span className="font-semibold group-hover:underline">{subject.name}</span>
                      <span className="figures font-semibold">{percent(subject.positive_share)}</span>
                    </span>
                    <span className="flex justify-between gap-4 text-sm text-muted">
                      <span>{plural(subject.reviews ?? 0, "review")}</span>
                      <span>recommend it</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}
    </>
  );
}
