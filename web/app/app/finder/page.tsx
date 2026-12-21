"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Badge,
  Card,
  DataNote,
  EmptyState,
  ErrorNote,
  Field,
  PageHeader,
  Select,
  Skeleton,
  cx,
} from "@/components/ui";
import { FindCareTabs } from "@/components/FindCareTabs";
import { api, ApiError } from "@/lib/api";
import type { Catalog, Provider } from "@/lib/types";

type Nearby = {
  origin: { lat: number | null; lon: number | null; source: string; precision: string };
  radius_km: number;
  results: Provider[];
  note: string;
};

const statusTone: Record<string, "accent" | "gold" | "alert" | "neutral"> = {
  active_priced: "accent",
  active_priced_thirdparty: "gold",
  research_target_no_public_price: "neutral",
  research_target_no_verified_source: "neutral",
  emergency_directory_unverified: "neutral",
};

const statusLabel: Record<string, string> = {
  active_priced: "Published prices on own site",
  active_priced_thirdparty: "Prices via directory only",
  research_target_no_public_price: "No published price table",
  research_target_no_verified_source: "Directory entry — not yet verified",
  emergency_directory_unverified: "Emergency entry — unverified",
};

export default function FinderPage() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [locality, setLocality] = useState("MP Nagar");
  const [radius, setRadius] = useState("10");
  const [type, setType] = useState("");
  const [serviceKey, setServiceKey] = useState("");
  const [data, setData] = useState<Nearby | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Catalog>("/costs/catalog", { auth: false }).then(setCatalog).catch(() => setCatalog(null));
  }, []);

  const localities = useMemo(() => ["MP Nagar", "TT Nagar", "New Market", "Arera Colony", "Shivaji Nagar",
    "Ayodhya Nagar", "Narela Shankri", "Indrapuri", "Kolar Road", "BHEL", "Saket Nagar", "Fatehgarh",
    "Bairagarh", "Misrod"], []);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (locality) params.set("locality", locality);
      params.set("radius_km", radius);
      if (serviceKey) params.set("service_key", serviceKey);
      if (type) params.set("provider_type", type);
      const result = await api<Nearby>(`/hospitals/nearby?${params.toString()}`, { auth: false });
      setData(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load facilities");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [locality, radius, type, serviceKey]);

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Find care" }, { label: "Nearby facilities" }]}
        eyebrow="Find care"
        title="Facilities near a Bhopal locality"
        description="Distances use approximate locality centroids until each facility is surveyed. Listing status tells you whether we hold published prices, a directory entry, or nothing yet."
        actions={
          <a
            href="tel:108"
            className="inline-flex h-10 items-center gap-1.5 rounded-lg border border-alert/25 bg-alert-soft px-3 text-[12.5px] font-semibold text-alert focus-ring"
          >
            Emergency · 108
          </a>
        }
      />

      <FindCareTabs />

      <Card className="p-5">
        <div className="grid gap-4 md:grid-cols-4">
          <Field label="Your locality" htmlFor="locality">
            <Select id="locality" value={locality} onChange={(event) => setLocality(event.target.value)}>
              {localities.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </Select>
          </Field>
          <Field label="Within" htmlFor="radius">
            <Select id="radius" value={radius} onChange={(event) => setRadius(event.target.value)}>
              {["5", "10", "15", "25"].map((value) => (
                <option key={value} value={value}>{value} km</option>
              ))}
            </Select>
          </Field>
          <Field label="Facility type" htmlFor="type">
            <Select id="type" value={type} onChange={(event) => setType(event.target.value)}>
              <option value="">All types</option>
              <option value="diagnostic_centre">Diagnostic centre</option>
              <option value="hospital">Hospital</option>
              <option value="pathology_lab">Pathology lab</option>
            </Select>
          </Field>
          <Field label="Offers this test" htmlFor="service">
            <Select id="service" value={serviceKey} onChange={(event) => setServiceKey(event.target.value)}>
              <option value="">Any service</option>
              {(catalog?.services || []).filter((service) => ["MRI", "CT", "USG"].includes(service.category))
                .slice(0, 24).map((service) => (
                  <option key={service.key} value={service.key}>{service.name}</option>
                ))}
            </Select>
          </Field>
        </div>
        <ErrorNote message={error} />
        <div className="mt-4">
          <DataNote>
            {data?.note ||
              "Approximate distances only. Directions open Google Maps in a new tab; no live availability is claimed."}
          </DataNote>
        </div>
      </Card>

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12.5px] text-muted" role="status">
          {loading
            ? "Finding facilities…"
            : data
            ? `${data.results.length} ${data.results.length === 1 ? "facility" : "facilities"} within ${data.radius_km} km of ${locality}`
            : "No results"}
        </p>
        <p className="text-[11.5px] text-muted">Sorted by distance · directory status shown on every card</p>
      </div>

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2">
          {[0, 1, 2, 3].map((index) => (
            <Card key={index} className="p-5">
              <Skeleton className="h-5 w-40" />
              <Skeleton className="mt-3 h-3 w-full" />
              <Skeleton className="mt-2 h-3 w-2/3" />
            </Card>
          ))}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {(data?.results || []).map((provider) => (
            <Card key={provider.id} className="flex flex-col p-4 sm:p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="text-[14.5px] font-semibold leading-snug text-ink">{provider.name}</h3>
                  <p className="mt-0.5 text-[11.5px] text-muted">
                    {provider.provider_type.replaceAll("_", " ")} · {provider.locality || "Bhopal"}
                    {provider.branch ? ` · ${provider.branch}` : ""}
                  </p>
                </div>
                <Badge tone={statusTone[provider.listing_status] || "neutral"}>
                  {statusLabel[provider.listing_status] || provider.listing_status.replaceAll("_", " ")}
                </Badge>
              </div>

              <p className="mt-3 text-[12px] leading-relaxed text-muted">
                {provider.address || provider.notes || "Address not verified — confirm with the facility before travelling."}
              </p>

              <div className="mt-3 flex flex-wrap items-center gap-2 text-[11.5px]">
                {provider.distance_km !== null && (
                  <span className="rounded-full border border-line px-2 py-0.5 text-muted">
                    ≈ {provider.distance_km} km
                    {provider.geo_precision === "approx_locality_centroid" ? " (locality)" : ""}
                  </span>
                )}
                {provider.phone && (
                  <a href={`tel:${provider.phone.replace(/\s/g, "")}`}
                     className="rounded-full border border-line px-2 py-0.5 text-accent">
                    {provider.phone}
                  </a>
                )}
                {serviceKey && (
                  <span className={cx(
                    "rounded-full border px-2 py-0.5",
                    provider.has_price_for_requested_service
                      ? "border-accent/25 bg-accent-soft text-accent-deep"
                      : "border-line text-muted"
                  )}>
                    {provider.has_price_for_requested_service ? "Price on record" : "No price on record"}
                  </span>
                )}
              </div>

              <div className="mt-auto flex items-center gap-3 border-t border-line/70 pt-3.5">
                <a href={provider.directions_url} target="_blank" rel="noreferrer"
                   className="inline-flex h-11 items-center rounded-lg bg-accent px-3.5 text-[12px] font-semibold text-white hover:bg-accent-deep focus-ring">
                  Directions
                </a>
                <a href={`/app/compare?service=${serviceKey || "mri_brain_plain"}&provider=${provider.id}`}
                   className="inline-flex min-h-[44px] items-center text-[12px] text-accent underline-offset-2 hover:underline focus-ring">
                  Compare prices
                </a>
              </div>
            </Card>
          ))}
          {!loading && data?.results.length === 0 && (
            <div className="md:col-span-2">
              <EmptyState
                title="No facilities matched these filters"
                body="Try a wider radius, a different locality, or clear the service filter. PulseLine does not pad an empty result with unverified entries."
              />
            </div>
          )}
        </div>
      )}

      <Card className="p-4 sm:p-5">
        <h3 className="text-[13.5px] font-semibold text-ink">Why some entries look sparse</h3>
        <p className="mt-2 max-w-3xl text-[12px] leading-relaxed text-muted">
          PulseLine only shows a price when the provider (or a directory listing it) actually published one.
          Facilities without a verified price or address appear as directory entries with their status shown,
          rather than being filled in with invented details. Doctor profiles remain empty until verified data
          is onboarded.
        </p>
      </Card>
    </div>
  );
}
