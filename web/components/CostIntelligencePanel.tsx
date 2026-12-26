"use client";

/**
 * Cost-intelligence panel — additive, read-only view of `/costs/intelligence`.
 *
 * Design rules it follows:
 *  - it never invents a number: every figure comes from an attributed record or a served model;
 *  - when the governed dataset is below 300 records / 25 procedures it says so and shows the
 *    published-price range instead of a model output;
 *  - if the endpoint is missing or fails, the panel renders nothing, so the estimator keeps
 *    working exactly as before.
 */

import { useEffect, useState } from "react";
import { Badge, Card, DataNote, money, dateShort } from "@/components/ui";
import { api } from "@/lib/api";
import type { CostIntelligence } from "@/lib/types";

const TIER_LABELS: Record<string, string> = {
  verified_official_web: "Verified official",
  provider_published_indicative: "Own estimate",
  unverified_third_party: "Directory",
};

const STATUS_LABELS: Record<string, string> = {
  ok: "Published range",
  insufficient_data: "Insufficient data",
  no_data: "No price record",
};

function RangeRow({ label, range }: { label: string; range: CostIntelligence["range_inr"] }) {
  if (!range) return null;
  const same = range.minimum === range.maximum;
  return (
    <div className="rounded-lg border border-line bg-canvas px-3 py-2.5">
      <p className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-muted">{label}</p>
      <p className="tabular mt-0.5 text-[15px] font-semibold text-ink">
        {same ? money(range.minimum) : `${money(range.minimum)} – ${money(range.maximum)}`}
      </p>
      <p className="text-[11px] text-muted">
        expected {money(range.expected)} · {range.samples ?? 0} source{(range.samples ?? 0) === 1 ? "" : "s"}
      </p>
    </div>
  );
}

export default function CostIntelligencePanel({
  serviceKey,
  city,
  state,
}: {
  serviceKey: string;
  city?: string;
  state?: string;
}) {
  const [data, setData] = useState<CostIntelligence | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!serviceKey) return;
    let alive = true;
    const controller = new AbortController();
    const params = new URLSearchParams({ service_key: serviceKey });
    if (city) params.set("city", city);
    if (state) params.set("state", state);
    api<CostIntelligence>(`/costs/intelligence?${params.toString()}`, {
      auth: false,
      signal: controller.signal,
    })
      .then((payload) => {
        if (alive) setData(payload);
      })
      .catch(() => {
        // Older API deployments do not have this route yet: stay silent, keep the page working.
        if (alive) setData(null);
      });
    return () => {
      alive = false;
      controller.abort();
    };
  }, [serviceKey, city, state]);

  if (!data || data.status === "unsupported_service") return null;

  const tiers = Object.entries(data.trust_tiers || {}).filter(([, count]) => count > 0);
  const explanation = data.explanation;

  return (
    <Card className="scroll-mt-24 p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
            Model intelligence · {data.service?.name || data.service_key}
          </p>
          <h2 className="mt-1 font-display text-[17px] font-semibold tracking-[-0.01em] text-ink">
            What backs this estimate
          </h2>
          <p className="mt-1 text-[12px] leading-relaxed text-muted">
            {data.served_for_estimates
              ? "A fitted model is served with a measured interval next to the published records."
              : "No fitted model is served for this dataset — the range below comes from published records only."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={data.status === "ok" ? "accent" : "gold"}>
            {STATUS_LABELS[data.status] || data.status}
          </Badge>
          <Badge tone="neutral">{data.currency}</Badge>
        </div>
      </div>

      <div className="mt-4 grid gap-2 sm:grid-cols-3">
        <RangeRow label={data.served_for_estimates ? "Model range" : "Published range"} range={data.range_inr} />
        <RangeRow
          label={data.verified_range ? "Verified only" : "All sources"}
          range={data.verified_range || data.observed_range}
        />
        <div className="rounded-lg border border-line bg-canvas px-3 py-2.5">
          <p className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-muted">Confidence</p>
          <p className="mt-0.5 text-[15px] font-semibold text-ink">{data.confidence.label}</p>
          <p className="text-[11px] text-muted">
            {data.service_record_count} record{data.service_record_count === 1 ? "" : "s"} ·{" "}
            {data.comparison.providers_compared} provider{data.comparison.providers_compared === 1 ? "" : "s"}
          </p>
        </div>
      </div>

      {data.message && (
        <div className="mt-3">
          <DataNote tone="warn">{data.message}</DataNote>
        </div>
      )}

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-[12px] sm:grid-cols-3">
        {[
          ["Engine", `${data.engine.name} v${data.engine.version}`],
          ["Model status", data.model.status.replaceAll("_", " ")],
          ["Model version", data.served_for_estimates ? data.model.model_version || "—" : "not served"],
          ["Dataset samples", data.sample_count != null ? String(data.sample_count) : "—"],
          ["Procedures modelled", data.unique_services != null ? String(data.unique_services) : "—"],
          [
            "Freshest record",
            data.data_freshness.newest_verified_at
              ? `${dateShort(data.data_freshness.newest_verified_at)}${
                  data.data_freshness.days_since_newest != null
                    ? ` (${data.data_freshness.days_since_newest}d)`
                    : ""
                }`
              : "—",
          ],
        ].map(([term, value]) => (
          <div key={term}>
            <dt className="text-[10.5px] uppercase tracking-[0.06em] text-muted">{term}</dt>
            <dd className="mt-0.5 font-medium text-ink">{value}</dd>
          </div>
        ))}
      </dl>

      {tiers.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">Records by tier</span>
          {tiers.map(([tier, count]) => (
            <Badge key={tier} tone={tier === "verified_official_web" ? "accent" : tier === "provider_published_indicative" ? "gold" : "neutral"}>
              {TIER_LABELS[tier] || tier.replaceAll("_", " ")} · {count}
            </Badge>
          ))}
        </div>
      )}

      {data.estimated_vs_observed && (
        <p className="mt-3 text-[12px] leading-relaxed text-muted">
          Model vs observed: {data.estimated_vs_observed.delta_percent > 0 ? "+" : ""}
          {data.estimated_vs_observed.delta_percent}% against the published median;{" "}
          {data.estimated_vs_observed.within_observed_band ? "inside" : "outside"} the observed band.
        </p>
      )}

      {explanation && explanation.features.length > 0 && (
        <div className="mt-4 rounded-lg border border-line bg-canvas px-3 py-3">
          <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
            What moves this number · {explanation.method === "shap" ? "SHAP" : "perturbation"}
          </p>
          <ul className="mt-2 space-y-1">
            {explanation.features.slice(0, 4).map((feature) => (
              <li key={feature.feature} className="flex items-baseline justify-between gap-3 text-[12px]">
                <span className="text-ink">
                  {feature.label}{" "}
                  <span className="text-[11px] text-muted">({feature.group})</span>
                </span>
                <span className={`tabular font-medium ${feature.impact_inr >= 0 ? "text-gold" : "text-accent"}`}>
                  {feature.impact_inr >= 0 ? "+" : "−"}
                  {money(Math.abs(feature.impact_inr))}
                </span>
              </li>
            ))}
          </ul>
          {explanation.note && <p className="mt-2 text-[11px] leading-relaxed text-muted">{explanation.note}</p>}
        </div>
      )}

      <details className="mt-4" open={open} onToggle={(event) => setOpen((event.target as HTMLDetailsElement).open)}>
        <summary className="cursor-pointer text-[12px] font-semibold text-accent">
          Limitations ({data.limitations.length})
        </summary>
        <ul className="mt-2 space-y-1 text-[11.5px] leading-relaxed text-muted">
          {data.limitations.map((note) => (
            <li key={note}>• {note}</li>
          ))}
        </ul>
      </details>

      {data.provenance.sources.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {data.provenance.sources.slice(0, 4).map((source, idx) =>
            source.url ? (
              <a
                key={`${source.url}-${idx}`}
                href={source.url}
                target="_blank"
                rel="noreferrer"
                className="rounded-full border border-line px-2.5 py-1 text-[11px] text-accent hover:underline"
              >
                {source.publisher || "source"} ↗
              </a>
            ) : (
              <span
                key={`${source.publisher || "source"}-${idx}`}
                className="rounded-full border border-line px-2.5 py-1 text-[11px] text-muted"
              >
                {source.publisher || "source"}
              </span>
            )
          )}
        </div>
      )}

      <p className="mt-4 border-t border-line pt-3 text-[11px] leading-relaxed text-muted">
        Published list prices, not a hospital quotation. The US SPARCS inpatient model used for research is
        priced in USD and is <span className="font-semibold">never</span> served as an INR estimate here.
        Upstream architecture: MIT licence.
      </p>
    </Card>
  );
}
