"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Badge,
  Button,
  Card,
  DataNote,
  ErrorNote,
  Field,
  LinkButton,
  PageHeader,
  Select,
  Skeleton,
  cx,
  dateShort,
  money,
} from "@/components/ui";
import { FindCareTabs } from "@/components/FindCareTabs";
import { api, ApiError } from "@/lib/api";
import type { Catalog, ProviderPrice } from "@/lib/types";

type ComparisonRow = {
  id: string;
  name: string;
  address: string | null;
  locality: string | null;
  phone: string | null;
  distance_km: number | null;
  price: { type: string; label: string; price: number | null; standard_price?: number };
  verification_status: string | null;
  source_url: string | null;
  last_verified_at: string | null;
  notes: string | null;
  why_this_provider: string;
  directions_url: string;
};

type ComparisonResponse = {
  service: { key: string; name: string; protocol: string; contrast: boolean };
  providers: ComparisonRow[];
  legend: Record<string, string>;
  guidance: string;
};

export default function ComparePage() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [serviceKey, setServiceKey] = useState("mri_brain_plain");
  const [available, setAvailable] = useState<ProviderPrice[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [locality, setLocality] = useState("MP Nagar");
  const [result, setResult] = useState<ComparisonResponse | null>(null);
  const [loadingProviders, setLoadingProviders] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Catalog>("/costs/catalog", { auth: false }).then(setCatalog).catch(() => setCatalog(null));
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("service");
    if (fromUrl) setServiceKey(fromUrl);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoadingProviders(true);
    setResult(null);
    api<{ providers: ProviderPrice[] }>(`/costs/providers?service_key=${encodeURIComponent(serviceKey)}`, {
      auth: false,
    })
      .then((data) => {
        if (cancelled) return;
        setAvailable(data.providers);
        const params = new URLSearchParams(window.location.search);
        const preferred = params.get("provider");
        const initial = preferred && data.providers.some((p) => p.provider_id === preferred)
          ? [preferred, ...data.providers.filter((p) => p.provider_id !== preferred).map((p) => p.provider_id).slice(0, 2)]
          : data.providers.slice(0, 3).map((p) => p.provider_id);
        setSelected(initial.slice(0, 4));
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load providers"))
      .finally(() => !cancelled && setLoadingProviders(false));
    return () => {
      cancelled = true;
    };
  }, [serviceKey]);

  const serviceOptions = useMemo(
    () => (catalog?.services || []).filter((service) => service.category !== "PROCEDURE"),
    [catalog]
  );

  function toggle(id: string) {
    setSelected((current) => {
      if (current.includes(id)) return current.filter((item) => item !== id);
      if (current.length >= 4) return current;
      return [...current, id];
    });
  }

  async function compare() {
    setLoading(true);
    setError(null);
    try {
      const data = await api<ComparisonResponse>("/comparison/hospitals", {
        method: "POST",
        body: { provider_ids: selected, service_key: serviceKey, locality },
        auth: false,
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not build the comparison");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Find care" }, { label: "Compare providers" }]}
        eyebrow="Find care"
        title="Compare up to four providers"
        description="Official price, discounted list, provider estimate and third-party listing are shown separately. PulseLine does not rank providers by price — cheaper never means better care."
        actions={
          <LinkButton href="/app/finder" variant="secondary" size="sm" className="h-9">
            Find facilities
          </LinkButton>
        }
      />

      <FindCareTabs />

      <Card className="p-4 sm:p-5">
        <div className="grid gap-4 md:grid-cols-[1.5fr_1fr_auto] md:items-end">
          <Field label="Service" htmlFor="service">
            <Select id="service" value={serviceKey} onChange={(event) => setServiceKey(event.target.value)}>
              {serviceOptions.length === 0 && (
                <option value={serviceKey}>Loading services…</option>
              )}
              {serviceOptions.map((service) => (
                <option key={service.key} value={service.key}>{service.name}</option>
              ))}
            </Select>
          </Field>
          <Field label="From locality" htmlFor="locality">
            <Select id="locality" value={locality} onChange={(event) => setLocality(event.target.value)}>
              {(catalog?.locations?.length
                ? catalog.locations
                : ["MP Nagar", "TT Nagar", "Arera Colony", "New Market", "Kolar Road", "Ayodhya Nagar"]
              ).map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </Select>
          </Field>
          <Button type="button" onClick={compare} disabled={selected.length < 2 || loading}>
            {loading ? "Comparing…" : `Compare ${selected.length || ""}`}
          </Button>
        </div>

        <div className="mt-4">
          <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">
            Providers with a price on record
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {loadingProviders && <Skeleton className="h-8 w-64" />}
            {available.map((provider) => {
              const active = selected.includes(provider.provider_id);
              return (
                <button
                  key={provider.provider_id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => toggle(provider.provider_id)}
                  className={cx(
                    "min-h-[40px] rounded-lg border px-3 py-1.5 text-left text-[12px] transition-colors focus-ring",
                    active
                      ? "border-accent bg-accent-soft text-accent-deep"
                      : "border-line bg-surface text-muted hover:border-ink/20 hover:text-ink"
                  )}
                >
                  <span className="font-medium">{provider.provider_name}</span>
                  <span className="tabular ml-2">{money(provider.price)}</span>
                </button>
              );
            })}
          </div>
          <p className="mt-2 text-[11px] text-muted">
            {selected.length}/4 selected. Providers without a published price are still shown in the result as
            &ldquo;unavailable&rdquo; so the gap stays visible.
          </p>
        </div>
        <ErrorNote message={error} />
      </Card>

      {result && (
        <>
          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
              <div>
                <h2 className="font-display text-[17px] font-semibold tracking-[-0.01em] text-ink">{result.service.name}</h2>
                <p className="text-[11.5px] text-muted">
                  protocol {result.service.protocol.replaceAll("_", " ")} · contrast {result.service.contrast ? "yes" : "no"}
                </p>
              </div>
              <Badge tone="neutral">Origin: {locality} (approx.)</Badge>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[780px] text-left text-[12.5px]">
                <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">Provider</th>
                    <th className="px-4 py-2.5 font-medium">Price</th>
                    <th className="px-4 py-2.5 font-medium">Price type</th>
                    <th className="px-4 py-2.5 font-medium">Distance</th>
                    <th className="px-4 py-2.5 font-medium">Verified</th>
                    <th className="px-4 py-2.5 font-medium">Why it matches</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {result.providers.map((row) => (
                    <tr key={row.id} className="align-top">
                      <td className="px-5 py-3">
                        <p className="font-medium text-ink">{row.name}</p>
                        <p className="text-[11px] text-muted">{row.address || row.locality || "Bhopal"}</p>
                        {row.phone && <p className="text-[11px] text-muted">{row.phone}</p>}
                      </td>
                      <td className="tabular px-4 py-3 font-medium">
                        {row.price.price ? money(row.price.price) : "—"}
                      </td>
                      <td className="px-4 py-3">
                        <Badge
                          tone={
                            row.price.type === "third_party"
                              ? "gold"
                              : row.price.type === "unavailable"
                              ? "neutral"
                              : "accent"
                          }
                        >
                          {row.price.label}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-muted">
                        {row.distance_km !== null ? `≈ ${row.distance_km} km` : "—"}
                      </td>
                      <td className="px-4 py-3 text-muted">{dateShort(row.last_verified_at)}</td>
                      <td className="max-w-[260px] px-4 py-3 text-[11.5px] leading-relaxed text-muted">
                        {row.why_this_provider}
                        {row.source_url && (
                          <a href={row.source_url} target="_blank" rel="noreferrer"
                             className="mt-1 block text-accent hover:underline">verify source</a>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid gap-4 md:grid-cols-2">
            <Card className="p-4 sm:p-5">
              <h3 className="text-[13.5px] font-semibold text-ink">What each label means</h3>
              <ul className="mt-2 space-y-1.5 text-[12px] text-muted">
                {Object.entries(result.legend).map(([key, value]) => (
                  <li key={key} className="flex gap-2">
                    <span className="mt-0.5 w-[112px] shrink-0 font-medium text-ink">{key.replaceAll("_", " ")}</span>
                    <span>{value}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="p-4 sm:p-5">
              <h3 className="text-[13.5px] font-semibold text-ink">How to decide</h3>
              <p className="mt-2 text-[12px] leading-relaxed text-muted">{result.guidance}</p>
              <div className="mt-3">
                <DataNote tone="warn">
                  A cheaper directory price is unverified. Call the centre and ask what the quoted amount
                  includes before choosing.
                </DataNote>
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
