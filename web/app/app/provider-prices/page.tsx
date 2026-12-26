"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Input, LinkButton, PageHeader, Skeleton } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

type ProviderRate = {
  id: string;
  service_name_raw: string;
  service_category: string;
  standard_price: number;
  discounted_price: number | null;
  currency: string;
  price_nature: string;
  source_type: string;
  verification_status: string;
  confidence: string;
  source_url: string;
  collected_at: string;
  last_verified_at: string;
  valid_until: string | null;
  notes: string | null;
  provider_name: string;
  city: string;
  locality: string | null;
  address: string | null;
  phone: string | null;
  canonical_service_name: string;
  service_key: string;
};

type ResponseData = {
  results: ProviderRate[];
  count: number;
  total: number;
  total_records: number;
  offset: number;
  has_more: boolean;
  categories: { category: string; records: number }[];
  note: string;
};

const PAGE_SIZE = 30;
const money = (amount: number | null) => amount === null
  ? "Not listed"
  : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(amount);

export default function ProviderPricesPage() {
  const [query, setQuery] = useState("");
  const [term, setTerm] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(0);
  const [data, setData] = useState<ResponseData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => { setTerm(query.trim()); setPage(0); }, 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (term) params.set("q", term);
    if (category) params.set("category", category);
    api<ResponseData>(`/costs/provider-records?${params.toString()}`, { auth: false })
      .then((result) => { if (!cancelled) setData(result); })
      .catch((err) => { if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load provider prices."); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [term, category, page]);

  const start = data?.total ? data.offset + 1 : 0;
  const end = data ? data.offset + data.count : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Cost intelligence" }, { label: "Provider prices" }]}
        eyebrow="Published evidence"
        title="Provider price records"
        description="Every imported provider-attributed price, with its source and verification label kept visible. Directory-listed prices are unverified — they are labelled as such, never presented as a quote."
        actions={
          <LinkButton href="/app/rates" variant="secondary" size="sm" className="h-9">
            Reference rates
          </LinkButton>
        }
      />
      <div className="grid gap-3 sm:grid-cols-3">
        <Card className="p-3.5 sm:p-4">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Price records</p>
          <p className="tabular mt-1 font-display text-[22px] font-semibold text-ink">{data ? data.total_records.toLocaleString("en-IN") : "—"}</p>
        </Card>
        <Card className="p-3.5 sm:p-4">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Categories</p>
          <p className="tabular mt-1 font-display text-[22px] font-semibold text-ink">{data?.categories.length ?? "—"}</p>
        </Card>
        <Card className="p-3.5 sm:p-4">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Visible now</p>
          <p className="tabular mt-1 font-display text-[22px] font-semibold text-ink">{data ? `${start}–${end}` : "—"}</p>
        </Card>
      </div>
      <Card className="p-3.5 sm:p-4">
        <div className="flex flex-col gap-3 sm:flex-row">
          <Input aria-label="Search provider or medical service" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search provider or medical service" className="h-11 flex-1" />
          <select value={category} onChange={(event) => { setCategory(event.target.value); setPage(0); }} className="h-11 rounded-lg border border-line bg-surface px-3 text-sm text-ink" aria-label="Filter price category">
            <option value="">All categories</option>
            {(data?.categories || []).map((item) => <option key={item.category} value={item.category}>{item.category} ({item.records})</option>)}
          </select>
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {(data?.categories || []).map((item) => (
            <button
              key={item.category}
              type="button"
              aria-pressed={category === item.category}
              onClick={() => { setCategory(category === item.category ? "" : item.category); setPage(0); }}
              className={`rounded-full border px-2.5 py-1 text-[11px] focus-ring ${category === item.category ? "border-accent bg-accent-soft text-accent-deep" : "border-line text-muted"}`}
            >
              {item.category} · {item.records}
            </button>
          ))}
        </div>
        <p className="mt-3 text-[11.5px] leading-relaxed text-muted">{data?.note || "Source and verification labels are retained per record."}</p>
        <ErrorNote message={error} />
      </Card>
      <div className="flex items-center justify-between gap-3">
        <p className="text-[12px] text-muted">{loading ? "Loading records…" : data ? `Showing ${start}–${end} of ${data.total.toLocaleString("en-IN")}` : "No data"}</p>
        <div className="flex gap-2">
          <Button type="button" size="sm" variant="secondary" disabled={page === 0 || loading} onClick={() => setPage((p) => Math.max(0, p - 1))}>Previous</Button>
          <Button type="button" size="sm" variant="secondary" disabled={!data?.has_more || loading} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      </div>
      {loading ? (
        <div className="space-y-3">{[0, 1, 2].map((i) => <Card key={i} className="p-4"><Skeleton className="h-5 w-2/3" /><Skeleton className="mt-3 h-4 w-1/3" /></Card>)}</div>
      ) : data?.results.length ? (
        <div className="space-y-3">
          {data.results.map((item) => (
            <Card key={item.id} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <h3 className="text-[13.5px] font-semibold text-ink">{item.canonical_service_name || item.service_name_raw}</h3>
                  <p className="mt-1 text-[11.5px] text-muted">{item.provider_name} · {[item.locality, item.city].filter(Boolean).join(", ")}</p>
                  <p className="mt-1 text-[11px] text-muted">{item.address || "Address not listed"}{item.phone ? ` · ${item.phone}` : ""}</p>
                </div>
                <div className="text-right">
                  <p className="tabular font-display text-[19px] font-semibold text-ink">{money(item.discounted_price ?? item.standard_price)}</p>
                  {item.discounted_price !== null && <p className="text-[10.5px] text-muted line-through">{money(item.standard_price)}</p>}
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <Badge tone="neutral">{item.service_category}</Badge>
                <Badge tone={(item.verification_status.startsWith("verified") || item.verification_status === "admin_verified" || item.verification_status === "provider_published_indicative") ? "accent" : "gold"}>{item.verification_status.replace(/_/g, " ")}</Badge>
                <Badge tone="neutral">{item.source_type.replace(/_/g, " ")}</Badge>
              </div>
              {item.notes && <p className="mt-3 text-[11.5px] leading-relaxed text-muted">{item.notes}</p>}
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                <p className="text-[10.5px] text-muted">Last verified: {item.last_verified_at || "Not recorded"} · Nature: {item.price_nature.replace(/_/g, " ")}</p>
                <a href={item.source_url} target="_blank" rel="noreferrer" className="text-[11.5px] text-accent hover:underline">Open source ↗</a>
              </div>
            </Card>
          ))}
        </div>
      ) : <Card className="p-5"><p className="text-sm text-muted">No provider price records match this filter.</p></Card>}
    </div>
  );
}
