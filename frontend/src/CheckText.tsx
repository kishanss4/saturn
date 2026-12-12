import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type Check, get, post } from "./api";
import { Swatch, moodColor } from "./charts";
import { percent } from "./format";
import { Evidence, TierBadge } from "./ReviewCard";

export function CheckText() {
  const [text, setText] = useState("");
  const start = useMutation({ mutationFn: () => post<{ id: number }>("/checks", { text }) });
  const id = start.data?.id;
  const check = useQuery({
    queryKey: ["check", id],
    queryFn: () => get<Check>(`/checks/${id}`),
    enabled: id != null,
    refetchInterval: (query) => (query.state.data?.done ? false : 600),
  });
  const result = check.data?.result;
  const problem = start.error?.message ?? check.error?.message ?? check.data?.error;
  const waiting = start.isPending || (id != null && !check.data?.done && !problem);
  return (
    <>
      <section className="wrap grid gap-x-16 gap-y-8 pt-8 pb-16 lg:grid-cols-2">
        <header>
          <h1 className="title text-[clamp(2rem,4.5vw,3.25rem)]">Check one review</h1>
          <p className="mt-4 max-w-[52ch] text-muted">
            Paste a review from anywhere. This reads the text only. Copied text, surges and account history can only be
            checked across a whole product.
          </p>
        </header>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            start.mutate();
          }}
        >
          <textarea
            className="field h-52 w-full"
            aria-label="Review text"
            placeholder="Paste the review here"
            maxLength={10_000}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button className="button" disabled={!text.trim() || waiting}>{waiting ? "Checking…" : "Check review"}</button>
          {problem && <p role="alert">{problem}</p>}
        </form>
      </section>
      {result && (
        <section className="day" aria-live="polite">
          <div className="wrap space-y-5">
            <p className="flex flex-wrap items-center gap-x-8 gap-y-2 text-xl font-semibold">
              <TierBadge tier={result.tier} />
              <span className="flex items-center gap-2">
                <Swatch color={moodColor[result.sentiment.label]} />
                Reads {result.sentiment.label}, {percent(result.sentiment.confidence)} confidence
              </span>
            </p>
            {result.signals.length > 0 ? <Evidence signals={result.signals} /> : <p>Nothing unusual in the text.</p>}
            {result.ai_skip_reason && <p className="text-muted">Not checked for AI text: {result.ai_skip_reason}</p>}
          </div>
        </section>
      )}
    </>
  );
}
