import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { type Found, type Run, type SubjectSummary, type Upload, get, ownerKey, post } from "./api";
import { count, percent, plural } from "./format";
import { Ring, type RingPoint } from "./Ring";
import { useHealth } from "./Status";

const looksLikeProduct = (text: string) => /^https?:\/\//i.test(text) || /^\d+$/.test(text);

const toBase64 = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("The browser could not read that file."));
    reader.readAsDataURL(file);
  });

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
  const health = useHealth();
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
  const upload = useMutation({
    mutationFn: async (file: File) => post<Upload>("/files", { name: file.name, content: await toBase64(file) }),
    onSuccess: (sent) => navigate(`/products/${sent.subject_id}`),
  });
  const error = start.error ?? search.error ?? upload.error ?? subjects.error;

  function submit(event: FormEvent) {
    event.preventDefault();
    const query = text.trim();
    start.reset();
    search.reset();
    upload.reset();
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
              Paste a link to a page of reviews, or search for a game or a car. Saturn reads what people wrote, points out
              reviews that look copied or coordinated, and finds reports of harm.
            </p>
            <form onSubmit={submit} className="mt-8 flex flex-wrap gap-2">
              <input
                className="field min-w-60 flex-1"
                aria-label="Link to reviews, or the name of a game or car"
                placeholder="Link, game or car"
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
                {looksLikeProduct(text.trim()) ? "Read reviews" : "Find"}
              </button>
            </form>
            <p className="mt-3 text-sm text-muted">
              Have reviews already?{" "}
              <label className="link cursor-pointer focus-within:outline-2 focus-within:outline-offset-3">
                {upload.isPending ? "Reading the file…" : "Open a CSV or JSON file"}
                <input
                  type="file"
                  accept=".csv,.tsv,.json,.jsonl,.ndjson,.txt"
                  className="sr-only"
                  disabled={upload.isPending}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = ""; // so the same file can be chosen again after a mistake
                    if (file) upload.mutate(file);
                  }}
                />
              </label>
            </p>
            {health.data?.owner_required && !ownerKey.get() && (
              <p className="mt-4 max-w-[52ch] text-sm text-muted">
                This is the public site, so new analyses are started by its owner. Explore the products below, or run
                SATURN on your own computer to analyse anything.
              </p>
            )}
            {error && <p role="alert" className="mt-4">{error.message}</p>}
            {search.data && search.data.length > 0 && (
              <ul className="mt-3 max-h-80 overflow-auto rounded-md bg-raised py-1">
                {search.data.map((item) => (
                  <li key={item.source + item.external_id}>
                    <button
                      disabled={start.isPending}
                      onClick={() => start.mutate(item.url)}
                      className="flex w-full items-center gap-4 px-3 py-2 text-left hover:bg-line disabled:opacity-50"
                    >
                      {item.image_url && <img src={item.image_url} alt="" className="h-9 w-24 rounded-sm object-cover" />}
                      <span>
                        {item.name}
                        <span className="block text-sm text-muted">{item.source_label}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {search.data?.length === 0 && (
              <p className="mt-4 text-muted">No game or car matches. Try a shorter name, or a car as "2022 Tesla Model 3". For anything else, paste a link.</p>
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
                    {subject.image_url ? (
                      <img src={subject.image_url} alt="" className="aspect-[460/215] w-full rounded-md object-cover" />
                    ) : (
                      <span aria-hidden className="night title flex aspect-[460/215] items-end rounded-md p-4 text-2xl">
                        {subject.name}
                      </span>
                    )}
                    <span className="mt-3 flex items-baseline justify-between gap-4">
                      <span className="font-semibold group-hover:underline">{subject.name}</span>
                      <span className="figures font-semibold">
                        {subject.positive_share == null ? count(subject.reviews ?? 0) : percent(subject.positive_share)}
                      </span>
                    </span>
                    <span className="flex justify-between gap-4 text-sm text-muted">
                      <span>
                        {subject.source_label}
                        {subject.positive_share != null && `, ${plural(subject.reviews ?? 0, "review")}`}
                      </span>
                      <span>
                        {subject.positive_share == null ? subject.kind : subject.source === "steam" ? "recommend it" : "rate it well"}
                      </span>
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
