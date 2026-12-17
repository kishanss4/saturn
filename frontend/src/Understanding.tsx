import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type Answer, type Changes, type Question, type ThemeReport, get, post } from "./api";
import { moodColor } from "./charts";
import { WaitingNote } from "./Status";
import { count, day, percent, plural } from "./format";

const SHOWN = 8;

/** What reviewers write about, as groups of sentences that say similar things. */
export function Themes({ id, noun, onPick }: { id: string; noun: string; onPick: (theme: number) => void }) {
  const [all, setAll] = useState(false);
  const { data, error } = useQuery({
    queryKey: ["themes", id],
    queryFn: () => get<ThemeReport>(`/subjects/${id}/themes`),
  });
  if (error) return <p role="alert">{error.message}</p>;
  if (!data) return null;
  const themes = all ? data.themes : data.themes.slice(0, SHOWN);
  const widest = Math.max(1, ...data.themes.map((theme) => theme.accounts));

  return (
    <div>
      <h2 className="heading">What people talk about</h2>
      <p className="mt-1 mb-5 max-w-[70ch] text-muted">
        Sentences that say similar things, grouped and named after the words their writers share.
        {data.sentences > 0 && ` ${percent(data.in_theme / data.sentences)} of all sentences belong to a theme.`} Copied
        and strongly flagged {noun}s are left out, so a campaign cannot create one.
      </p>
      {data.themes.length === 0 ? (
        <p className="text-muted">
          {data.checked_at
            ? `No theme stood out. That happens when there are too few ${noun}s, or when they share no subject.`
            : `Themes are found after the next collection.`}
        </p>
      ) : (
        <>
          <ol className="grid gap-x-12 gap-y-1 lg:grid-cols-2">
            {themes.map((theme) => {
              const { positive, negative, total } = theme.sentences;
              return (
                <li key={theme.id}>
                  <button className="row grid gap-1.5" onClick={() => onPick(theme.id)}>
                    <span className="flex items-baseline justify-between gap-4">
                      <span className="font-semibold">{theme.name}</span>
                      <span className="figures shrink-0 text-sm text-muted">{plural(theme.accounts, "writer")}</span>
                    </span>
                    <span
                      className="flex h-1.5 gap-0.5 overflow-hidden rounded-full"
                      style={{ width: `${Math.max(8, (theme.accounts / widest) * 100)}%` }}
                      aria-hidden
                    >
                      {[
                        [positive, moodColor.positive],
                        [total - positive - negative, moodColor.neutral],
                        [negative, moodColor.negative],
                      ].map(([value, color], i) =>
                        Number(value) > 0 ? (
                          <span key={i} style={{ flexGrow: Number(value), background: String(color) }} />
                        ) : null,
                      )}
                    </span>
                    <span className="sr-only">
                      {count(positive)} positive, {count(total - positive - negative)} mixed and {count(negative)}{" "}
                      negative sentences.
                    </span>
                    {theme.examples[0] && (
                      <span className="line-clamp-2 text-sm text-muted wrap-anywhere">“{theme.examples[0].text}”</span>
                    )}
                  </button>
                </li>
              );
            })}
          </ol>
          <p className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-muted">
            <span>Bars: share of each theme's sentences that read</span>
            {(["positive", "neutral", "negative"] as const).map((mood) => (
              <span key={mood} className="flex items-center gap-1.5">
                <span className="size-2.5 rounded-sm" style={{ background: moodColor[mood] }} />
                {mood === "neutral" ? "mixed" : mood}
              </span>
            ))}
            {data.themes.length > SHOWN && (
              <button className="link" onClick={() => setAll(!all)}>
                {all ? "Show fewer" : `Show all ${data.themes.length}`}
              </button>
            )}
          </p>
        </>
      )}
    </div>
  );
}

/** Days on which opinion, or the talk about a theme, moved to a new level. Dated, never explained. */
export function OpinionChanges({ id, noun }: { id: string; noun: string }) {
  const { data } = useQuery({ queryKey: ["changes", id], queryFn: () => get<Changes>(`/subjects/${id}/changes`) });
  if (!data) return null;
  const opinion = data.changes.filter((change) => change.theme == null);
  const talk = data.changes.filter((change) => change.theme != null);

  return (
    <div>
      <h2 className="heading">When opinion moved</h2>
      {!data.complete_periods && (
        <p className="mt-1 max-w-[70ch] text-sm text-muted">
          This source gives only some of each period's {noun}s, so only days covered in full are compared.
        </p>
      )}
      {data.changes.length === 0 ? (
        <p className="mt-2 text-muted">No lasting change was found in the days covered.</p>
      ) : (
        <ul className="mt-3 space-y-4">
          {opinion.map((change) => (
            <li key={change.day}>
              <p>
                <strong className="font-semibold">From {day(change.day)}</strong>, positive {noun}s went from{" "}
                {percent(change.before)} to {percent(change.after)}{" "}
                <span className="text-muted">
                  ({count(change.reviews_before)} {noun}s before, {count(change.reviews_after)} after)
                </span>
                .
              </p>
              {change.moves.length > 0 && (
                <p className="mt-1 text-muted">
                  At the same time:{" "}
                  {change.moves
                    .map((move) => `${move.theme!.name} came up in ${percent(move.before)}, then ${percent(move.after)}`)
                    .join("; ")}
                  .
                </p>
              )}
            </li>
          ))}
          {talk.map((change) => (
            <li key={`${change.theme!.id}-${change.day}`}>
              <strong className="font-semibold">From {day(change.day)}</strong>, “{change.theme!.name}” came up in{" "}
              {percent(change.after)} of {noun}s, where before it was {percent(change.before)}.
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-sm text-muted">
        A date says when, not why. Updates, sales and news all move opinion.
      </p>
    </div>
  );
}

/** A question answered with the sentences people wrote, never with generated text. */
export function Ask({ id, noun }: { id: string; noun: string }) {
  const [asked, setAsked] = useState<number | null>(null);
  const ask = useMutation({
    mutationFn: (text: string) => post<{ id: number }>(`/subjects/${id}/questions`, { text }),
    onSuccess: (question) => setAsked(question.id),
  });
  const question = useQuery({
    queryKey: ["question", asked],
    queryFn: () => get<Question>(`/questions/${asked}`),
    enabled: asked != null,
    refetchInterval: (query) => (query.state.data?.done ? false : 1000),
  });
  const waiting = ask.isPending || (asked != null && !question.data?.done);
  const result = question.data?.done ? question.data.result : null;

  return (
    <div>
      <h2 className="heading">Ask the {noun}s</h2>
      <p className="mt-1 max-w-[70ch] text-muted">
        You get the sentences that come closest to your question, each from a different writer. Nothing is made up or
        summarised.
      </p>
      <form
        className="mt-4 flex max-w-2xl gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const text = String(new FormData(e.currentTarget).get("question")).trim();
          if (text.length >= 3) ask.mutate(text);
        }}
      >
        <label className="sr-only" htmlFor="question">Your question</label>
        <input
          id="question" name="question" className="field min-w-0 flex-1 text-base" minLength={3} maxLength={300}
          placeholder="Does the battery last a day…" autoComplete="off" required
        />
        <button className="button" disabled={waiting}>{waiting ? "Reading…" : "Ask"}</button>
      </form>
      <WaitingNote waiting={waiting} />
      {ask.error && <p role="alert" className="mt-3">{ask.error.message}</p>}
      {question.data?.error && <p role="alert" className="mt-3">{question.data.error}</p>}
      <div aria-live="polite">{result && <AnswerView result={result} noun={noun} />}</div>
    </div>
  );
}

function AnswerView({ result, noun }: { result: Answer; noun: string }) {
  if (!result.covered) return <p className="mt-4 text-muted">{result.message ?? `No ${noun} talks about that.`}</p>;
  const { positive, mixed, negative } = result.sentiment;
  return (
    <div className="mt-5">
      <p>
        {plural(result.accounts, "writer")} wrote something close to this: {count(positive)} positive,{" "}
        {count(mixed)} mixed, {count(negative)} negative.
      </p>
      <ul className="mt-3 space-y-3">
        {result.matches.map((match) => (
          <li key={`${match.review_id}-${match.position}`} className="border-l-2 border-line pl-4">
            <p className="wrap-anywhere">“{match.text}”</p>
            <p className="figures mt-0.5 text-sm text-muted">
              {noun} #{match.review_id} · {percent(match.similarity)} similar
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
