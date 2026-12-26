"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  DataNote,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Stat,
  cx,
  dateShort,
  money,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Analytics } from "@/lib/types";

type PricingRow = {
  id: string;
  provider: string;
  service_name: string;
  published_name: string;
  category: string;
  standard_price: number;
  discounted_price: number | null;
  effective_price: number | null;
  source_url: string;
  source_type: string;
  verification_status: string;
  confidence: string;
  last_verified_at: string;
  notes: string | null;
};

type SourceRow = {
  id: string;
  publisher: string;
  title: string;
  url: string;
  source_type: string;
  retrieved_at: string;
  price_records: number;
};

type AuditRow = {
  id: string;
  actor_id: string | null;
  action: string;
  entity: string | null;
  entity_id: string | null;
  created_at: string;
};

type FeedbackRow = {
  id: string;
  kind: string;
  message: string;
  rating: number | null;
  status: string;
  created_at: string;
};

type ModelInfo = {
  current: { status: string; version?: string; sample_count?: number; note: string; metrics?: Record<string, unknown> };
  versions: { version: string; algorithm: string; status: string; sample_count: number; metrics: Record<string, unknown>; trained_at: string | null }[];
};

const TABS = [
  { key: "overview", label: "Overview" },
  { key: "queue", label: "Verification queue" },
  { key: "pricing", label: "Pricing dataset" },
  { key: "sources", label: "Sources" },
  { key: "models", label: "Models" },
  { key: "ai", label: "AI monitor" },
  { key: "feedback", label: "Feedback" },
  { key: "audit", label: "Audit log" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export default function AdminPage() {
  const { user, loading: authLoading } = useAuth();
  const [tab, setTab] = useState<TabKey>("overview");
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [queue, setQueue] = useState<PricingRow[]>([]);
  const [pricing, setPricing] = useState<PricingRow[]>([]);
  const [sources, setSources] = useState<SourceRow[]>([]);
  const [models, setModels] = useState<ModelInfo | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [feedback, setFeedback] = useState<FeedbackRow[]>([]);
  const [ai, setAi] = useState<Record<string, unknown> | null>(null);
  const [pipeline, setPipeline] = useState<{
    ocr?: { status: string; engine: string | null; detail: string };
    embeddings?: { status: string; provider: string; dimensions: number; detail: string };
    vector_store?: { status: string; backend: string; detail: string };
    gemini?: { configured: boolean; framework?: string; model?: string };
  } | null>(null);
  const [catalog, setCatalog] = useState<{ categories: string[]; services: { key: string; name: string; category: string }[] } | null>(null);
  const [providerList, setProviderList] = useState<{ slug: string; name: string }[]>([]);
  const [editing, setEditing] = useState<{ id: string; price: string } | null>(null);
  const [draft, setDraft] = useState({
    provider_slug: "",
    service_key: "",
    service_name_raw: "",
    standard_price: "",
    source_url: "",
    source_type: "official_website",
    verification_status: "provider_published_indicative",
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadTab = useCallback(async (key: TabKey) => {
    setLoading(true);
    setError(null);
    try {
      if (key === "overview") setAnalytics(await api<Analytics>("/admin/analytics"));
      if (key === "queue") setQueue((await api<{ records: PricingRow[] }>("/admin/pricing/queue")).records);
      if (key === "pricing") {
        const [records, providers, services] = await Promise.all([
          api<{ records: PricingRow[] }>("/admin/pricing?limit=60"),
          api<{ providers: { slug: string; name: string }[] }>("/admin/providers"),
          api<{ categories: string[]; services: { key: string; name: string; category: string }[] }>("/costs/catalog", { auth: false }),
        ]);
        setPricing(records.records);
        setProviderList(providers.providers);
        setCatalog(services);
        setDraft((prev) => ({
          ...prev,
          provider_slug: prev.provider_slug || providers.providers[0]?.slug || "",
          service_key: prev.service_key || services.services[0]?.key || "",
        }));
      }
      if (key === "sources") setSources((await api<{ sources: SourceRow[] }>("/admin/sources")).sources);
      if (key === "models") setModels(await api<ModelInfo>("/admin/models"));
      if (key === "audit") setAudit((await api<{ logs: AuditRow[] }>("/admin/audit-logs?limit=60")).logs);
      if (key === "feedback") setFeedback((await api<{ feedback: FeedbackRow[] }>("/admin/feedback")).feedback);
      if (key === "ai") {
        setAi(await api<Record<string, unknown>>("/admin/ai-monitor"));
        const health = await api<{ checks: Record<string, never> }>("/health", { auth: false });
        setPipeline(health.checks as unknown as typeof pipeline);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load this view");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user?.role === "admin") void loadTab(tab);
    else if (!authLoading) setLoading(false);
  }, [tab, user, authLoading, loadTab]);

  async function act(id: string, action: string) {
    setNotice(null);
    try {
      await api(`/admin/pricing/${id}/verify`, { method: "POST", body: { action, comment: "Web admin action" } });
      setNotice(`Record ${action === "verify" ? "verified" : action === "reject" ? "rejected" : "expired"}.`);
      await loadTab(tab);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  async function addPrice() {
    setNotice(null);
    setError(null);
    const service = catalog?.services.find((entry) => entry.key === draft.service_key);
    try {
      await api("/admin/pricing", {
        method: "POST",
        body: {
          ...draft,
          service_name_raw: draft.service_name_raw || service?.name || "Unnamed service",
          standard_price: Number(draft.standard_price),
          last_verified_at: new Date().toISOString().slice(0, 10),
        },
      });
      setDraft((prev) => ({ ...prev, standard_price: "", source_url: "", service_name_raw: "" }));
      setNotice("Price record added. It enters estimates only once its status supports it.");
      await loadTab("pricing");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the record");
    }
  }

  async function savePrice(id: string, price: string) {
    setError(null);
    try {
      await api(`/admin/pricing/${id}`, { method: "PUT", body: { standard_price: Number(price) } });
      setEditing(null);
      setNotice("Price updated and audit-logged.");
      await loadTab("pricing");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the record");
    }
  }

  async function trainModel() {
    setNotice(null);
    try {
      const result = await api<{ result: { status: string; samples: number } }>("/admin/models/train", { method: "POST" });
      setNotice(`Training finished: status ${result.result.status} on ${result.result.samples} records.`);
      await loadTab("models");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Training failed");
    }
  }

  async function resolveFeedback(id: string) {
    try {
      await api(`/admin/feedback/${id}/resolve`, { method: "POST" });
      await loadTab("feedback");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not resolve");
    }
  }

  if (!authLoading && user?.role !== "admin") {
    return (
      <div>
        <PageHeader
          breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Admin" }]}
          eyebrow="Administration"
          title="Administrator access required"
          description="This area manages pricing records, verification and model governance. It is restricted to accounts with the administrator role."
        />
        <Card className="p-4 sm:p-6">
          <EmptyState
            title={`Signed in as ${user?.role ?? "a patient"}`}
            body="You do not have permission to open the governance console. Everything else in PulseLine stays available — estimates, the directory, the assistant and your own care plan."
            action={
              <a
                href="/app"
                className="inline-flex h-10 items-center rounded-lg bg-accent px-4 text-[13px] font-semibold text-white hover:bg-accent-deep focus-ring"
              >
                Back to PulseLine
              </a>
            }
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Admin" }, { label: "Governance" }]}
        eyebrow="Administration"
        title="Data, verification and model governance"
        description="Every change here is audited. A price only becomes usable in estimates once its verification status supports it."
      />

      <div role="tablist" aria-label="Admin sections" className="mb-4 flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1">
        {TABS.map((entry) => (
          <button
            key={entry.key}
            role="tab"
            aria-selected={tab === entry.key}
            onClick={() => setTab(entry.key)}
            className={cx(
              "shrink-0 rounded-lg px-3 py-1.5 text-[12.5px] font-medium transition-colors focus-ring",
              tab === entry.key ? "bg-accent-soft text-accent-deep" : "text-muted hover:bg-canvas hover:text-ink"
            )}
          >
            {entry.label}
          </button>
        ))}
      </div>

      <ErrorNote message={error} />
      {notice && (
        <p role="status" className="rounded-lg border border-accent/20 bg-accent-soft px-3 py-2 text-[12px] text-accent-deep">{notice}</p>
      )}

      {loading ? (
        <div className="grid gap-4 md:grid-cols-3">
          {[0, 1, 2].map((index) => <Skeleton key={index} className="h-28" />)}
        </div>
      ) : (
        <>
          {tab === "overview" && analytics && (
            <div className="space-y-5">
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <Stat label="Providers" value={analytics.providers.total}
                      sub={`${analytics.providers.with_published_price} with a published price`} />
                <Stat label="Price records" value={analytics.pricing_records.total}
                      sub={`${Math.round(analytics.pricing_records.official_share * 100)}% from official sources`} tone="accent" />
                <Stat label="Catalogue coverage" value={`${analytics.catalog_coverage.coverage_percent}%`}
                      sub={`${analytics.catalog_coverage.services_without_price} service${analytics.catalog_coverage.services_without_price === 1 ? "" : "s"} without a price yet`} />
                <Stat label="Registered users" value={analytics.users.total}
                      sub={`${analytics.users.patients} patient${analytics.users.patients === 1 ? "" : "s"} · ${analytics.users.admins} admin${analytics.users.admins === 1 ? "" : "s"}`} />
              </div>

              <div className="grid gap-5 lg:grid-cols-2">
                <Card className="overflow-hidden">
                  <div className="border-b border-line px-5 py-3">
                    <h3 className="text-[13.5px] font-semibold text-ink">Prices by category</h3>
                  </div>
                  <div className="overflow-x-auto">
                  <table className="w-full min-w-[520px] text-left text-[12.5px]">
                    <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                      <tr>
                        <th className="px-5 py-2 font-medium">Category</th>
                        <th className="px-3 py-2 font-medium">Records</th>
                        <th className="px-3 py-2 font-medium">Min</th>
                        <th className="px-3 py-2 font-medium">Median</th>
                        <th className="px-3 py-2 font-medium">Max</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {analytics.categories.map((category) => (
                        <tr key={category.category}>
                          <td className="px-5 py-2">{category.category}</td>
                          <td className="tabular px-3 py-2">{category.records}</td>
                          <td className="tabular px-3 py-2">{money(category.min)}</td>
                          <td className="tabular px-3 py-2">{money(category.median)}</td>
                          <td className="tabular px-3 py-2">{money(category.max)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  </div>
                </Card>

                <Card className="p-4 sm:p-5">
                  <h3 className="text-[13.5px] font-semibold text-ink">Verification mix</h3>
                  <ul className="mt-3 space-y-2">
                    {Object.entries(analytics.pricing_records.by_verification_status).map(([status, count]) => (
                      <li key={status} className="flex items-center justify-between text-[12px]">
                        <span className="text-muted">{status.replaceAll("_", " ")}</span>
                        <span className="tabular font-medium">{count}</span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-4">
                    <DataNote>{analytics.note}</DataNote>
                  </div>
                </Card>
              </div>
            </div>
          )}

          {tab === "queue" && (
            <Card className="overflow-hidden">
              <div className="flex items-center justify-between border-b border-line px-5 py-3">
                <h3 className="text-[13.5px] font-semibold text-ink">Records awaiting verification</h3>
                <Badge tone="gold">{queue.length}</Badge>
              </div>
              <ul className="divide-y divide-line">
                {queue.map((row) => (
                  <li key={row.id} className="flex flex-wrap items-start justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="text-[13px] font-medium">{row.provider} · {row.service_name}</p>
                      <p className="text-[11px] text-muted">
                        published as “{row.published_name}” · {money(row.effective_price)} ·{" "}
                        {row.verification_status.replaceAll("_", " ")} · verified {dateShort(row.last_verified_at)}
                      </p>
                      <a href={row.source_url} target="_blank" rel="noreferrer"
                         className="mt-1 block truncate text-[11px] text-accent hover:underline">
                        {row.source_url}
                      </a>
                    </div>
                    <div className="flex gap-1.5">
                      <Button size="sm" onClick={() => act(row.id, "verify")}>Verify</Button>
                      <Button size="sm" variant="secondary" onClick={() => act(row.id, "reject")}>Reject</Button>
                      <Button size="sm" variant="ghost" onClick={() => act(row.id, "expire")}>Expire</Button>
                    </div>
                  </li>
                ))}
                {queue.length === 0 && <li className="p-6"><EmptyState title="Queue is clear" body="No records need review." /></li>}
              </ul>
            </Card>
          )}

          {tab === "pricing" && (
            <div className="space-y-4">
            <Card className="p-4 sm:p-5">
              <h3 className="text-[13.5px] font-semibold text-ink">Add a researched price</h3>
              <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
                A source URL is mandatory. New rows start unverified and are excluded from estimates until
                someone verifies them — no single person can publish a number straight to patients.
              </p>
              <div className="mt-3 grid gap-2.5 md:grid-cols-3">
                <Field label="Provider" htmlFor="ap-provider">
                  <Select id="ap-provider" value={draft.provider_slug}
                          onChange={(event) => setDraft((prev) => ({ ...prev, provider_slug: event.target.value }))}>
                    {providerList.map((provider) => (
                      <option key={provider.slug} value={provider.slug}>{provider.name}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Service" htmlFor="ap-service">
                  <Select id="ap-service" value={draft.service_key}
                          onChange={(event) => setDraft((prev) => ({ ...prev, service_key: event.target.value }))}>
                    {(catalog?.services || []).map((service) => (
                      <option key={service.key} value={service.key}>{service.category} · {service.name}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Price as published (₹)" htmlFor="ap-price">
                  <Input id="ap-price" inputMode="numeric" value={draft.standard_price}
                         onChange={(event) => setDraft((prev) => ({ ...prev, standard_price: event.target.value }))} />
                </Field>
                <Field label="Label on the source" htmlFor="ap-raw">
                  <Input id="ap-raw" value={draft.service_name_raw} placeholder="e.g. MRI BRAIN PLAIN"
                         onChange={(event) => setDraft((prev) => ({ ...prev, service_name_raw: event.target.value }))} />
                </Field>
                <Field label="Source URL" htmlFor="ap-url">
                  <Input id="ap-url" value={draft.source_url} placeholder="https://…"
                         onChange={(event) => setDraft((prev) => ({ ...prev, source_url: event.target.value }))} />
                </Field>
                <Field label="Source type" htmlFor="ap-type">
                  <Select id="ap-type" value={draft.source_type}
                          onChange={(event) => setDraft((prev) => ({ ...prev, source_type: event.target.value }))}>
                    <option value="official_website">Official website</option>
                    <option value="third_party_directory">Third-party directory</option>
                    <option value="government_rate_list">Government rate list</option>
                    <option value="provider_quotation">Provider quotation</option>
                    <option value="manual_entry">Manual entry</option>
                  </Select>
                </Field>
              </div>
              <div className="mt-3">
                <Button onClick={addPrice}
                        disabled={!draft.provider_slug || !draft.service_key || !draft.standard_price || !draft.source_url.startsWith("http")}>
                  Add record
                </Button>
              </div>
            </Card>

            <Card className="overflow-hidden">
              <div className="border-b border-line px-5 py-3">
                <h3 className="text-[13.5px] font-semibold text-ink">Pricing records (most recent {pricing.length})</h3>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-[12.5px]">
                  <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                    <tr>
                      <th className="px-5 py-2 font-medium">Provider</th>
                      <th className="px-3 py-2 font-medium">Service</th>
                      <th className="px-3 py-2 font-medium">Price</th>
                      <th className="px-3 py-2 font-medium">Status</th>
                      <th className="px-3 py-2 font-medium">Verified</th>
                      <th className="px-3 py-2 font-medium">Update</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {pricing.map((row) => (
                      <tr key={row.id}>
                        <td className="px-5 py-2">{row.provider}</td>
                        <td className="px-3 py-2">
                          {row.service_name}
                          <span className="block text-[10.5px] text-muted">{row.published_name}</span>
                        </td>
                        <td className="tabular px-3 py-2">{money(row.effective_price)}</td>
                        <td className="px-3 py-2">
                          <Badge tone={row.verification_status.startsWith("verified") || row.verification_status === "admin_verified" ? "accent" : "gold"}>
                            {row.verification_status.replaceAll("_", " ")}
                          </Badge>
                        </td>
                        <td className="px-3 py-2 text-muted">{dateShort(row.last_verified_at)}</td>
                        <td className="px-3 py-2">
                          {editing?.id === row.id ? (
                            <span className="flex items-center gap-1">
                              <input
                                value={editing.price}
                                onChange={(event) => setEditing({ id: row.id, price: event.target.value })}
                                className="h-7 w-20 rounded border border-line px-1.5 text-[11.5px] tabular"
                                inputMode="numeric"
                                aria-label="New price"
                              />
                              <button onClick={() => savePrice(row.id, editing.price)}
                                      className="text-[11px] font-medium text-accent">Save</button>
                              <button onClick={() => setEditing(null)} className="text-[11px] text-muted">Cancel</button>
                            </span>
                          ) : (
                            <button onClick={() => setEditing({ id: row.id, price: String(row.standard_price) })}
                                    className="text-[11px] text-accent hover:underline">Edit</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
            </div>
          )}

          {tab === "sources" && (
            <div className="grid gap-3 md:grid-cols-2">
              {sources.map((source) => (
                <Card key={source.id} className="p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-[12.5px] font-medium">{source.publisher}</p>
                      <p className="text-[11px] text-muted">{source.title}</p>
                    </div>
                    <Badge tone={source.source_type === "official_website" ? "accent" : "gold"}>
                      {source.source_type.replaceAll("_", " ")}
                    </Badge>
                  </div>
                  <a href={source.url} target="_blank" rel="noreferrer"
                     className="mt-2 block truncate text-[11px] text-accent hover:underline">{source.url}</a>
                  <p className="mt-1 text-[10.5px] text-muted">
                    retrieved {dateShort(source.retrieved_at)} · {source.price_records} linked price records
                  </p>
                </Card>
              ))}
            </div>
          )}

          {tab === "models" && models && (
            <div className="space-y-4">
              <Card className="p-4 sm:p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 className="text-[13.5px] font-semibold text-ink">Cost model status</h3>
                    <p className="mt-1 text-[12px] leading-relaxed text-muted">{models.current.note}</p>
                  </div>
                  <Button onClick={trainModel}>Retrain now</Button>
                </div>
                <div className="mt-4 grid gap-3 sm:grid-cols-3">
                  <Stat label="Status" value={models.current.status.replaceAll("_", " ")} />
                  <Stat label="Samples" value={models.current.sample_count ?? 0} />
                  <Stat label="Version" value={models.current.version ?? "—"} />
                </div>
                {models.current.metrics && Object.keys(models.current.metrics).length > 0 && (
                  <pre className="mt-4 overflow-x-auto rounded-lg border border-line bg-canvas p-3 text-[11px] text-muted">
                    {JSON.stringify(models.current.metrics, null, 2)}
                  </pre>
                )}
                <p className="mt-3 text-[11px] leading-relaxed text-muted">
                  A model is only used for predictions when its status is <span className="font-medium">trained</span>.
                  Below 300 attributable records the pipeline reports insufficient data and the statistical pricing
                  engine remains authoritative.
                </p>
              </Card>

              {models.versions.map((version) => (
                <Card key={version.version} className="p-4">
                  <div className="flex items-center justify-between">
                    <p className="text-[12.5px] font-medium">{version.algorithm} · v{version.version}</p>
                    <Badge tone={version.status === "trained" ? "accent" : "gold"}>{version.status}</Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-muted">
                    {version.sample_count} samples · trained {dateShort(version.trained_at)}
                  </p>
                </Card>
              ))}
            </div>
          )}

          {tab === "ai" && ai && (
            <div className="space-y-4">
            {pipeline && (
              <div className="grid gap-3 md:grid-cols-3">
                <Card className="p-4">
                  <div className="flex items-center justify-between">
                    <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">OCR engine</p>
                    <Badge tone={pipeline.ocr?.engine ? "accent" : "gold"}>
                      {pipeline.ocr?.engine ? "active" : "off"}
                    </Badge>
                  </div>
                  <p className="mt-1.5 text-[12.5px] font-medium">
                    {pipeline.ocr?.engine?.replaceAll("_", " ") || "none"}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-muted">{pipeline.ocr?.detail}</p>
                </Card>
                <Card className="p-4">
                  <div className="flex items-center justify-between">
                    <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">Embeddings</p>
                    <Badge tone={pipeline.embeddings?.provider?.startsWith("gemini") ? "accent" : "gold"}>
                      {pipeline.embeddings?.dimensions ?? 768} dims
                    </Badge>
                  </div>
                  <p className="mt-1.5 text-[12.5px] font-medium">
                    {pipeline.embeddings?.provider?.replaceAll(":", " · ") || "unknown"}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-muted">{pipeline.embeddings?.detail}</p>
                </Card>
                <Card className="p-4">
                  <div className="flex items-center justify-between">
                    <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">Vector store</p>
                    <Badge tone={pipeline.vector_store?.backend === "pgvector" ? "accent" : "gold"}>
                      {pipeline.vector_store?.backend === "pgvector" ? "pgvector" : "fallback"}
                    </Badge>
                  </div>
                  <p className="mt-1.5 text-[12.5px] font-medium">
                    {pipeline.vector_store?.backend?.replaceAll("_", " ") || "unknown"}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-muted">{pipeline.vector_store?.detail}</p>
                </Card>
              </div>
            )}
            <div className="grid gap-4 md:grid-cols-2">
              <Card className="p-4 sm:p-5">
                <h3 className="text-[13.5px] font-semibold text-ink">Assistant engines</h3>
                <ul className="mt-3 space-y-2 text-[12px]">
                  {Object.entries((ai.by_engine as Record<string, number>) || {}).map(([engine, count]) => (
                    <li key={engine} className="flex justify-between">
                      <span className="text-muted">{engine}</span>
                      <span className="tabular font-medium">{count}</span>
                    </li>
                  ))}
                </ul>
              </Card>
              <Card className="p-4 sm:p-5">
                <h3 className="text-[13.5px] font-semibold text-ink">Safety flags</h3>
                <ul className="mt-3 space-y-2 text-[12px]">
                  {Object.entries((ai.safety_flags as Record<string, number>) || {}).map(([flag, count]) => (
                    <li key={flag} className="flex justify-between">
                      <span className="text-muted">{flag.replaceAll("_", " ")}</span>
                      <span className="tabular font-medium">{count}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-4"><DataNote>{String(ai.note || "")}</DataNote></div>
              </Card>
            </div>
            </div>
          )}

          {tab === "feedback" && (
            <Card className="overflow-hidden">
              <ul className="divide-y divide-line">
                {feedback.map((row) => (
                  <li key={row.id} className="flex items-start justify-between gap-3 px-5 py-3">
                    <div>
                      <p className="text-[12.5px]">{row.message}</p>
                      <p className="mt-0.5 text-[10.5px] text-muted">
                        {row.kind} · rating {row.rating ?? "—"} · {dateShort(row.created_at)} · {row.status}
                      </p>
                    </div>
                    {row.status === "open" && (
                      <Button size="sm" variant="secondary" onClick={() => resolveFeedback(row.id)}>Resolve</Button>
                    )}
                  </li>
                ))}
                {feedback.length === 0 && <li className="p-6"><EmptyState title="No feedback yet" body="Assistant and provider feedback will appear here." /></li>}
              </ul>
            </Card>
          )}

          {tab === "audit" && (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[620px] text-left text-[12px]">
                  <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                    <tr>
                      <th className="px-5 py-2 font-medium">When</th>
                      <th className="px-3 py-2 font-medium">Action</th>
                      <th className="px-3 py-2 font-medium">Entity</th>
                      <th className="px-3 py-2 font-medium">Actor</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {audit.map((row) => (
                      <tr key={row.id}>
                        <td className="px-5 py-2 text-muted">{dateShort(row.created_at)}</td>
                        <td className="px-3 py-2 font-medium">{row.action}</td>
                        <td className="px-3 py-2 text-muted">{row.entity || "—"}</td>
                        <td className="px-3 py-2 text-muted">{row.actor_id ? `${row.actor_id.slice(0, 8)}…` : "system"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
