"use client";

import { FormEvent, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Input, LinkButton, PageHeader, Skeleton } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

type Rate = {
  id: string;
  source_name: string;
  source_url: string;
  code: string | null;
  procedure_name: string;
  category: string;
  specialty: string | null;
  base_amount: number | null;
  amount: number | null;
  currency: string;
  unit: string | null;
  city_tier: string | null;
  accreditation: string | null;
  ward: string | null;
  tier_multiplier: number | null;
  accreditation_multiplier: number | null;
  ward_multiplier: number | null;
  multiplier_policy: string | null;
  source_amounts: Record<string, unknown> | null;
  inclusions: string | null;
  notes: string | null;
  is_indicative: boolean;
};

type RateResponse = {
  results: Rate[];
  count: number;
  total: number;
  total_records: number;
  limit: number;
  offset: number;
  has_more: boolean;
  categories: { category: string; records: number }[];
  note: string;
};

const PAGE_SIZE = 30;
const money = (value: number | null) =>
  value === null || value === undefined
    ? "Not listed"
    : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(value);

export default function ReferenceRatesPage() {
  const [query, setQuery] = useState("");
  const [term, setTerm] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(0);
  const [data, setData] = useState<RateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setTerm(query.trim());
      setPage(0);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (term) params.set("q", term);
    if (category) params.set("category", category);
    api<RateResponse>(`/costs/reference-rates?${params.toString()}`, { auth: false })
      .then((result) => { if (!cancelled) setData(result); })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load the reference-rate catalogue.");
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [term, category, page]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setTerm(query.trim());
    setPage(0);
  }

  const start = data && data.total ? data.offset + 1 : 0;
  const end = data ? data.offset + data.count : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Cost intelligence" }, { label: "Medical reference rates" }]}
        eyebrow="Government schedule"
        title="CGHS & PM-JAY reference rates"
        description="The complete imported medical-rate catalogue. These are reference and package rates from a government schedule — not hospital quotations, and not what a private centre will bill you."
        actions={
          <LinkButton href="/app/provider-prices" variant="secondary" size="sm" className="h-9">
            Provider prices instead
          </LinkButton>
        }
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <Card className="p-3.5 sm:p-4">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Imported rate records</p>
          <p className="tabular mt-1 font-display text-[22px] font-semibold text-ink">{data ? data.total_records.toLocaleString("en-IN") : "—"}</p>
        </Card>
        <Card className="p-3.5 sm:p-4">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Rate categories</p>
          <p className="tabular mt-1 font-display text-[22px] font-semibold text-ink">{data?.categories.length ?? "—"}</p>
        </Card>
        <Card className="p-3.5 sm:p-4">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Current page</p>
          <p className="tabular mt-1 font-display text-[22px] font-semibold text-ink">{data ? `${start.toLocaleString("en-IN")}–${end.toLocaleString("en-IN")}` : "—"}</p>
        </Card>
      </div>

      <Card className="p-3.5 sm:p-4">
        <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row">
          <Input
            aria-label="Search reference rates"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search procedure, code, specialty or source"
            className="h-11 flex-1"
          />
          <select
            value={category}
            onChange={(event) => { setCategory(event.target.value); setPage(0); }}
            className="h-11 rounded-lg border border-line bg-surface px-3 text-sm text-ink"
            aria-label="Filter by category"
          >
            <option value="">All categories</option>
            {(data?.categories || []).map((item) => (
              <option key={item.category} value={item.category}>
                {item.category} ({item.records.toLocaleString("en-IN")})
              </option>
            ))}
          </select>
          <Button type="submit" className="h-11">Search</Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {(data?.categories || []).map((item) => (
            <button
              key={item.category}
              type="button"
              onClick={() => { setCategory(category === item.category ? "" : item.category); setPage(0); }}
              className={`rounded-full border px-2.5 py-1 text-[11px] ${category === item.category ? "border-accent bg-accent-soft text-accent-deep" : "border-line text-muted"}`}
            >
              {item.category} · {item.records.toLocaleString("en-IN")}
            </button>
          ))}
        </div>
        <p className="mt-3 text-[11.5px] leading-relaxed text-muted">
          {data?.note || "Government reference rates are not confirmed prices from a particular hospital."}
        </p>
        <ErrorNote message={error} />
      </Card>

      <div className="flex items-center justify-between gap-3">
        <p className="text-[12px] text-muted">
          {loading ? "Loading records…" : data ? `Showing ${start.toLocaleString("en-IN")}–${end.toLocaleString("en-IN")} of ${data.total.toLocaleString("en-IN")}` : "No data"}
        </p>
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" disabled={page === 0 || loading} onClick={() => setPage((p) => Math.max(0, p - 1))}>Previous</Button>
          <Button size="sm" variant="secondary" disabled={!data?.has_more || loading} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      </div>

      {loading ? (
        <div className="space-y-3">{[0, 1, 2].map((i) => <Card key={i} className="p-4"><Skeleton className="h-5 w-2/3" /><Skeleton className="mt-3 h-4 w-1/3" /></Card>)}</div>
      ) : data?.results.length ? (
        <div className="space-y-3">
          {data.results.map((rate) => (
            <Card key={rate.id} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-[13.5px] font-semibold text-ink">{rate.procedure_name}</h3>
                    {rate.code && <Badge tone="neutral">{rate.code}</Badge>}
                    <Badge tone="info">{rate.category}</Badge>
                  </div>
                  <p className="mt-1 text-[11.5px] text-muted">{[rate.specialty, rate.unit, rate.ward && `Ward: ${rate.ward}`, rate.city_tier && `Tier: ${rate.city_tier}`].filter(Boolean).join(" · ")}</p>
                </div>
                <div className="text-right">
                  <p className="tabular font-display text-[19px] font-semibold text-ink">{money(rate.amount)}</p>
                  <p className="text-[10.5px] text-muted">Reference amount</p>
                </div>
              </div>
              <div className="mt-3 grid gap-2 rounded-lg bg-canvas p-3 text-[11.5px] sm:grid-cols-2">
                <p><span className="text-muted">Base amount:</span> {money(rate.base_amount)}</p>
                <p><span className="text-muted">Accreditation:</span> {rate.accreditation || "Not specified"}</p>
                <p><span className="text-muted">Multiplier policy:</span> {rate.multiplier_policy || "Not specified"}</p>
                <p><span className="text-muted">Rate nature:</span> {rate.is_indicative ? "Indicative/reference" : "Source-listed"}</p>
              </div>
              {rate.inclusions && <p className="mt-2 text-[11.5px] text-muted">Inclusions: {rate.inclusions}</p>}
              {rate.notes && <p className="mt-2 text-[11.5px] leading-relaxed text-muted">{rate.notes}</p>}
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                <p className="text-[10.5px] text-muted">{rate.source_name}</p>
                <a href={rate.source_url} target="_blank" rel="noreferrer" className="text-[11.5px] text-accent hover:underline">Open source record ↗</a>
              </div>
            </Card>
          ))}
        </div>
      ) : (
        <Card className="p-5"><p className="text-sm text-muted">No matching reference-rate records.</p></Card>
      )}
    </div>
  );
}
