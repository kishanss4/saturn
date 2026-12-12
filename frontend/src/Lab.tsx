import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type Lab, type LabProduct, type LabResult, get } from "./api";
import { count, percent } from "./format";

const texts: [LabResult["text"], string, string][] = [
  ["copied", "Copied", "The same text from every account"],
  ["template", "Words swapped", "One script with synonyms"],
  ["reworded", "Reworded", "The same claims, written differently each time"],
];
const ways: [LabResult["timing"], LabResult["accounts"], string, string][] = [
  ["burst", "throwaway", "In 2 days", "new accounts"],
  ["burst", "aged", "In 2 days", "established accounts"],
  ["drip", "throwaway", "Spread out", "new accounts"],
  ["drip", "aged", "Spread out", "established accounts"],
];
const sizes = [0.01, 0.05, 0.2];
const average = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length;

export function LabPage() {
  const { data, error } = useQuery({ queryKey: ["lab"], queryFn: () => get<Lab>("/lab") });
  const [size, setSize] = useState(0.05);

  const all = data?.products.flatMap((product) => product.results) ?? [];
  const caught = (text: LabResult["text"]) =>
    average(all.filter((r) => r.text === text).map((r) => r.caught_strong));
  const harmed = Math.max(0, ...all.map((r) => r.collateral));

  return (
    <>
      <section className="wrap pt-8 pb-20">
        <h1 className="title max-w-3xl text-[clamp(2.25rem,5vw,3.75rem)]">We attack our own checks</h1>
        <p className="mt-5 max-w-[58ch] text-lg text-muted">
          We hide invented campaigns among real reviews and count how many get caught. This shows how the checks hold up
          against these attacks. It is not an accuracy figure for real fraud, where nobody knows the true answer.
        </p>
        {error && <p role="alert" className="mt-8">{error.message}</p>}
        {all.length > 0 && (
          <dl className="mt-14 grid gap-x-12 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
            {texts.map(([text, name, detail]) => (
              <div key={text} className="flex flex-col">
                <dt className="order-2 mt-2"><strong className="font-semibold">{name}</strong><span className="block text-muted">{detail}</span></dt>
                <dd className="title text-5xl">{percent(caught(text))}</dd>
              </div>
            ))}
            <div className="flex flex-col">
              <dt className="order-2 mt-2">
                <strong className="font-semibold">Honest reviews harmed</strong>
                <span className="block text-muted">Highest share in any test</span>
              </dt>
              <dd className="title text-5xl">{percent(harmed, harmed > 0 && harmed < 0.01 ? 2 : 0)}</dd>
            </div>
          </dl>
        )}
      </section>

      {all.length > 0 && (
        <section className="day">
          <div className="wrap">
            <div className="flex flex-wrap items-end justify-between gap-6">
              <div>
                <h2 className="heading">Planted reviews that were strongly flagged</h2>
                <p className="mt-1 text-muted">Fuller cells mean more of the campaign was caught.</p>
              </div>
              <fieldset className="flex flex-wrap items-center gap-2">
                <legend className="sr-only">Size of the campaign</legend>
                <span className="mr-1 text-muted" aria-hidden>Campaign size</span>
                {sizes.map((value) => (
                  <button
                    key={value}
                    aria-pressed={size === value}
                    onClick={() => setSize(value)}
                    className={`button-quiet figures ${size === value ? "!border-ink bg-raised font-semibold" : ""}`}
                  >
                    {percent(value)}
                  </button>
                ))}
              </fieldset>
            </div>
            <div className="mt-10 grid gap-x-16 gap-y-16 xl:grid-cols-2">
              {data!.products.map((product) => <Matrix key={product.name} product={product} size={size} />)}
            </div>
            <div className="mt-20 max-w-[68ch] space-y-3">
              <h2 className="heading">How to read this</h2>
              <p>
                The campaigns push against the product's current majority: fake complaints for a liked product, fake praise
                for a disliked one. We wrote both the checks and the attacks, so a real campaign may do better than these.
              </p>
              <p>
                Reworded campaigns are the known weak spot. When nothing is shared between reviews except the opinion, text
                alone cannot tell a campaign from a crowd.
              </p>
            </div>
          </div>
        </section>
      )}
    </>
  );
}

function Matrix({ product, size }: { product: LabProduct; size: number }) {
  const at = (text: string, timing: string, accounts: string) =>
    product.results.find((r) => r.text === text && r.timing === timing && r.accounts === accounts && r.size === size)!;
  const worst = product.results.filter((r) => r.size === size).sort((a, b) => a.caught_strong - b.caught_strong)[0];
  return (
    <section>
      <h3 className="text-lg font-semibold">{product.name}</h3>
      <p className="text-sm text-muted">
        {count(product.reviews)} real reviews over {product.days} days. Before any attack, {percent(product.background.strong, 1)}{" "}
        were strongly flagged.
      </p>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[34rem] table-fixed border-separate border-spacing-1 text-sm">
          <thead>
            <tr className="text-left align-bottom">
              <th className="w-32" />
              {ways.map(([timing, accounts, pace, who]) => (
                <th key={timing + accounts} className="px-1 pb-1 font-medium">
                  {pace}<span className="block font-normal text-muted">{who}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {texts.map(([text, name]) => (
              <tr key={text}>
                <th className="pr-2 text-left font-medium">{name}</th>
                {ways.map(([timing, accounts]) => {
                  const share = at(text, timing, accounts).caught_strong;
                  return (
                    <td key={timing + accounts} className="relative h-14 overflow-hidden rounded bg-line/60 p-0">
                      <span
                        aria-hidden
                        className="absolute inset-x-0 bottom-0 bg-flag"
                        style={{ height: `${share * 100}%` }}
                      />
                      <span className="figures absolute bottom-1.5 left-2 rounded-sm bg-raised px-1.5 font-semibold">
                        {percent(share)}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-sm text-muted">
        Hardest to see: {texts.find(([key]) => key === worst.text)![1].toLowerCase()},{" "}
        {ways.find(([t, a]) => t === worst.timing && a === worst.accounts)!.slice(2).join(", ").toLowerCase()}. It moved the
        score from {percent(worst.score_before, 1)} to {percent(worst.score_attacked, 1)}, and leaving out flagged reviews
        gives {percent(worst.score_defended, 1)}.
      </p>
    </section>
  );
}
