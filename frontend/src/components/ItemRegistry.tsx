import React, { useState } from "react";
import { Lock, Search, ShieldCheck } from "lucide-react";
import type { ItemType, PublicItem } from "../types";

type FilterMode = "all" | ItemType;

interface ItemRegistryProps {
  items: PublicItem[];
  matchingItemId: string | null;
  onRunMatcher: (itemId: string) => void;
  onClaimItem: (item: PublicItem) => void;
}

export const ItemRegistry: React.FC<ItemRegistryProps> = ({
  items,
  matchingItemId,
  onRunMatcher,
  onClaimItem,
}) => {
  const [filter, setFilter] = useState<FilterMode>("all");

  const filtered = items.filter((item) =>
    filter === "all" ? true : item.type === filter
  );

  return (
    <section aria-labelledby="registry-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="registry-heading" className="text-base font-semibold text-slate-900">
            Campus Lost &amp; Found Registry
          </h2>
          <p className="text-xs text-slate-600">
            Personal details are hidden and found photos stay blurred until ownership is verified.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Filter items by report type"
          className="inline-flex rounded-xl border border-slate-300 bg-white p-1 text-xs font-semibold"
        >
          {(["all", "lost", "found"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              role="tab"
              aria-selected={filter === mode}
              onClick={() => setFilter(mode)}
              className={`rounded-lg px-3 py-1.5 capitalize transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 ${
                filter === mode
                  ? "bg-slate-900 text-white"
                  : "text-slate-700 hover:text-slate-900"
              }`}
            >
              {mode}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-xs text-slate-600">
          No items match this filter yet.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {filtered.map((item) => {
            const isFound = item.report_type === "FOUND" || item.type === "found";
            const isVerified =
              item.status === "verified" || item.status === "recovered";
            const shouldBlur = isFound && !isVerified;
            const isMatching = matchingItemId === item.id;

            return (
              <article
                key={item.id}
                className="flex flex-col justify-between overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm"
              >
                <div>
                  {item.image_data_url && (
                    <div className="relative h-44 w-full overflow-hidden bg-slate-100">
                      <img
                        src={item.image_data_url}
                        alt={
                          shouldBlur
                            ? `Blurred photo of ${item.title} awaiting ownership verification`
                            : item.title
                        }
                        className={`${
                          shouldBlur ? "blurred-photo" : "unblurred-photo"
                        } h-full w-full object-cover transition duration-500`}
                      />
                      {shouldBlur ? (
                        <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-900/45 p-4 text-center">
                          <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-950/90 px-3 py-1 text-xs font-semibold text-amber-200">
                            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Photo Blurred Until Verified</span>
                          </span>
                          <span className="mt-1.5 rounded bg-slate-950/75 px-2 py-0.5 text-[11px] font-medium text-white">
                            Verify ownership to unlock photo
                          </span>
                        </div>
                      ) : isFound ? (
                        <div className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-emerald-800/95 px-2.5 py-1 text-[11px] font-semibold text-white">
                          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Verified &amp; Unlocked</span>
                        </div>
                      ) : null}
                    </div>
                  )}

                  <div className="space-y-2.5 p-4">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded-md px-2 py-0.5 text-[11px] font-bold uppercase ring-1 ${
                          isFound
                            ? "bg-emerald-50 text-emerald-900 ring-emerald-300"
                            : "bg-slate-100 text-slate-800 ring-slate-300"
                        }`}
                      >
                        {item.report_type ?? item.type.toUpperCase()}
                      </span>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-800 ring-1 ring-slate-300">
                        {item.extraction.item_category}
                      </span>
                    </div>

                    <h3 className="text-sm font-semibold text-slate-900">
                      {item.title}
                    </h3>
                    <p className="text-xs leading-relaxed text-slate-700">
                      {item.extraction.redacted_public_summary}
                    </p>

                    <div className="flex flex-wrap gap-1.5">
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-800">
                        Brand: {item.extraction.brand_or_model}
                      </span>
                      {item.extraction.primary_colors.map((color) => (
                        <span
                          key={color}
                          className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-800"
                        >
                          {color}
                        </span>
                      ))}
                    </div>

                    <div className="flex flex-wrap gap-3 text-[11px] font-medium text-slate-600">
                      <span>{item.zone}</span>
                      <span>
                        {new Date(item.timestamp).toLocaleString([], {
                          month: "short",
                          day: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </span>
                      {isFound && <span>Protected by ownership check</span>}
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-2.5">
                  <button
                    type="button"
                    disabled={isMatching}
                    onClick={() => onRunMatcher(item.id)}
                    className="inline-flex items-center gap-1.5 rounded text-xs font-semibold text-indigo-800 hover:text-indigo-950 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-700"
                  >
                    <Search className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{isMatching ? "Checking..." : "Check for Matches"}</span>
                  </button>

                  {isFound &&
                    (isVerified ? (
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-900">
                        <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                        <span className="uppercase">{item.status}</span>
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onClaimItem(item)}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2"
                      >
                        Claim Item
                      </button>
                    ))}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
};
