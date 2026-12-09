import React from "react";
import { ShieldCheck } from "lucide-react";
import type { MatchPair, PublicItem } from "../types";

interface MatchFeedProps {
  matches: MatchPair[];
  itemsById: Map<string, PublicItem>;
  onClaimItem: (foundItem: PublicItem) => void;
}

export const MatchFeed: React.FC<MatchFeedProps> = ({
  matches,
  itemsById,
  onClaimItem,
}) => {
  const sorted = [...matches].sort((a, b) => b.confidence_score - a.confidence_score);

  return (
    <section
      aria-labelledby="match-feed-heading"
      className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="match-feed-heading" className="text-base font-semibold text-slate-900">
            Potential Matches
          </h2>
          <p className="text-xs text-slate-600">
            Automatically matched by item details, campus location, and time.
          </p>
        </div>
        <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-800">
          {sorted.length} active pair{sorted.length === 1 ? "" : "s"}
        </span>
      </div>

      {sorted.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-xs text-slate-600">
          No potential matches found yet. Check back after new lost or found reports are submitted.
        </div>
      ) : (
        <div className="space-y-3">
          {sorted.map((match) => {
            const lost = itemsById.get(match.lost_item_id);
            const found = itemsById.get(match.found_item_id);
            if (!lost || !found) return null;

            const scoreClass =
              match.confidence_score >= 80
                ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                : match.confidence_score >= 60
                ? "border-indigo-300 bg-indigo-50 text-indigo-900"
                : "border-amber-300 bg-amber-50 text-amber-900";

            const isVerified =
              found.status === "verified" || found.status === "recovered";

            return (
              <article
                key={match.id}
                className="rounded-xl border border-slate-200 bg-slate-50/70 p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 text-sm font-semibold text-slate-900">
                    <span className="rounded-md bg-slate-200 px-2 py-0.5 text-[11px] font-bold uppercase text-slate-800">
                      Lost
                    </span>
                    <span>{lost.title}</span>
                    <span className="text-slate-600" aria-hidden="true">
                      &rarr;
                    </span>
                    <span className="rounded-md bg-emerald-100 px-2 py-0.5 text-[11px] font-bold uppercase text-emerald-900">
                      Found
                    </span>
                    <span>{found.title}</span>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-bold ${scoreClass}`}
                  >
                    {match.confidence_score}% Match
                  </span>
                </div>

                <p className="mt-2 text-xs leading-relaxed text-slate-700">
                  {match.reasoning}
                </p>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap gap-2 text-[11px] font-medium text-slate-700">
                    <span className="rounded-md border border-slate-300 bg-white px-2 py-0.5">
                      {match.zone_proximity_label}
                    </span>
                    <span
                      className={`rounded-md border px-2 py-0.5 font-semibold ${
                        match.causal_time_valid
                          ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                          : "border-rose-300 bg-rose-50 text-rose-900"
                      }`}
                    >
                      {match.causal_time_valid
                        ? "Timeline Verified"
                        : "Timeline Conflict"}
                    </span>
                  </div>

                  {isVerified ? (
                    <span className="inline-flex items-center gap-1 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-900">
                      <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      <span className="uppercase">{found.status}</span>
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onClaimItem(found)}
                      className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2"
                    >
                      Claim &amp; Verify
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
};
