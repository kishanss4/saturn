import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { type ReviewerProfile, get } from "./api";
import { count, plural } from "./format";
import { ReviewCard } from "./ReviewCard";

export function Reviewer() {
  const { hash } = useParams();
  const { data, error } = useQuery({
    queryKey: ["reviewer", hash],
    queryFn: () => get<ReviewerProfile>(`/reviewers/${hash}`),
  });
  if (error) return <p role="alert" className="wrap py-16">{error.message}</p>;
  if (!data) return <p className="wrap py-16 text-muted">Loading…</p>;
  const facts = [
    ["Reviews on the platform", data.platform_reviews == null ? "Unknown" : count(data.platform_reviews)],
    ["Read by Saturn", `${count(data.collected)} on ${plural(data.products, "product")}`],
    ["Strongly flagged", count(data.flagged)],
  ];
  return (
    <>
      <header className="wrap grid gap-x-16 gap-y-8 pt-8 pb-16 lg:grid-cols-2 lg:items-end">
        <div>
          <h1 className="title text-[clamp(2rem,4.5vw,3.25rem)]">Reviewer activity</h1>
          <p className="mt-4 max-w-[56ch] text-muted">
            What one account has posted, using only what the platform publishes with each review. Saturn keeps a one-way
            code in place of the account name and never tries to find out who the person is.
          </p>
        </div>
        <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-3">
          {facts.map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-muted">{label}</dt>
              <dd className="mt-1 text-xl font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
      </header>
      <section className="day">
        <ul className="wrap divide-y divide-line">
          {data.reviews.map((review) => (
            <li key={review.id} className="py-7 first:pt-0">
              <ReviewCard
                review={review}
                context={<Link className="link" to={`/products/${review.subject.id}`}>{review.subject.name}</Link>}
              />
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
