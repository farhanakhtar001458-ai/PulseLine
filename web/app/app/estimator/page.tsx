"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Badge,
  Button,
  Card,
  ConfidenceMeter,
  DataNote,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  LinkButton,
  PageHeader,
  Select,
  Skeleton,
  Stat,
  cx,
  dateShort,
  money,
} from "@/components/ui";
import CostIntelligencePanel from "@/components/CostIntelligencePanel";
import { api, ApiError } from "@/lib/api";
import styles from "./estimatorGlass.module.css";
import type { Catalog, Estimate, ModelledEstimate, ProviderPrice } from "@/lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  MRI: "MRI",
  CT: "CT scan",
  USG: "Ultrasound",
  XRAY: "X-ray",
  PATHOLOGY: "Blood & urine",
  CARDIAC: "Cardiac",
  PROCEDURE: "Procedures",
  OPD: "OPD & registration",
  WARD: "Ward & ICU (per day)",
  PETCT: "PET-CT",
};

function verificationBadge(provider: ProviderPrice) {
  if (provider.source_type === "official_website") {
    return provider.price_nature === "published_estimated_price" ? (
      <Badge tone="gold">Own estimate</Badge>
    ) : provider.discounted_price ? (
      <Badge tone="accent">Own discounted list</Badge>
    ) : (
      <Badge tone="accent">Own price list</Badge>
    );
  }
  if (provider.source_type === "third_party_directory") return <Badge tone="gold">Directory listing</Badge>;
  if (provider.source_type === "provider_quotation") return <Badge tone="accent">Authorised quotation</Badge>;
  return <Badge tone="neutral">{provider.source_type.replaceAll("_", " ")}</Badge>;
}

// No all-India option: every cost answer is tied to a city or a state/UT the user picked.
type Scope = "bhopal" | "city" | "state";

const SCOPES: { id: Scope; label: string; hint: string }[] = [
  { id: "bhopal", label: "Bhopal", hint: "Verified provider price lists (Bhopal only)" },
  { id: "city", label: "City", hint: "Pick any of the 700+ directory cities — modelled cost + directions" },
  { id: "state", label: "State / UT", hint: "State-wide modelled cost + every listed facility" },
];

function ModelledCost({ data }: { data: ModelledEstimate }) {
  const [copied, setCopied] = useState(false);
  const place = data.city || data.state || "All India";
  const summary = data.summary;
  const rows = data.facilities;

  async function copy() {
    const summaryLine = summary
      ? `${data.service?.name || "Test"} — ${place} modelled cost ${money(summary.minimum)}–${money(summary.maximum)} (expected ${money(summary.expected)}). Model estimate from CGHS/PM-JAY, not a published price.`
      : `${data.service?.name || "Test"} — no CGHS/PM-JAY schedule row found for ${place}.`;
    try {
      await navigator.clipboard.writeText(summaryLine);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
      <Card id="result" className={`${styles.glassCard} scroll-mt-24 p-4 sm:p-6`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
              Calculated cost · {place}
            </p>
            <h2 className="mt-1 font-display text-2xl tracking-[-0.01em]">
              {data.service?.name || "Selected protocol"}
            </h2>
            <p className="mt-1 text-[12px] text-muted">
              {data.service
                ? `${data.service.category} · ${data.service.body_part} · protocol ${data.service.protocol.replaceAll("_", " ")}`
                : "Protocol not resolved"}
              {data.city_tier ? ` · CGHS tier ${data.city_tier.tier} (×${data.city_tier.factor})` : ""}
            </p>
          </div>
          <Badge tone="gold" dot>Modelled estimate</Badge>
        </div>

        {summary ? (
          <>
            <div className="mt-5 grid grid-cols-3 gap-3">
              {[
                ["Minimum", summary.minimum],
                ["Expected", summary.expected],
                ["Maximum", summary.maximum],
              ].map(([label, value], index) => (
                <div
                  key={String(label)}
                  className={cx(
                    "rounded-lg border p-3",
                    index === 1 ? "border-accent/30 bg-accent-soft" : "border-line bg-canvas/60"
                  )}
                >
                  <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">{label}</p>
                  <p className={cx("tabular mt-1.5 text-xl font-semibold", index === 1 ? "text-accent-deep" : "text-ink")}>
                    {money(Number(value))}
                  </p>
                </div>
              ))}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <Stat label="Facilities used" value={summary.facilities_used} />
              <Stat label="Listed here" value={data.facilities_total.toLocaleString("en-IN")} />
              <Stat label="Speciality match" value={data.facilities_matched.toLocaleString("en-IN")} />
              <Stat label="City tier" value={data.city_tier?.tier || "—"} />
              <Stat label="Model" value="Schedule × tier × type" />
            </div>

            <div className="mt-4 rounded-xl border border-line p-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">How this is calculated</p>
              <p className="mt-1.5 text-[12px] leading-relaxed text-muted">
                {"schedule_row" in (data.benchmark || {}) && (data.benchmark as { schedule_row?: { code: string; procedure_name: string; amount: number; unit: string | null; source_name: string; source_url: string } }).schedule_row
                  ? (() => {
                      const row = (data.benchmark as { schedule_row: { code: string; procedure_name: string; amount: number; unit: string | null; source_name: string; source_url: string } }).schedule_row;
                      return (
                        <>
                          {row.procedure_name} ({row.code}) {money(row.amount)}
                          {row.unit ? ` ${row.unit}` : ""} — {row.source_name.split("(")[0].trim()} ·{" "}
                          <a href={row.source_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                            source
                          </a>
                          . {data.city_tier?.basis}. {summary.method.replaceAll("_", " ")}. Model output, not a provider&apos;s published price.
                        </>
                      );
                    })()
                  : "Government schedule × city tier × facility type. Model output, not a provider's published price."}
              </p>
            </div>
          </>
        ) : (
          <div className="mt-5 rounded-xl border border-line bg-canvas/60 p-4">
            <p className="text-[12.5px] font-semibold text-ink">No CGHS/PM-JAY row for this protocol</p>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">
              {data.message || "PulseLine will not borrow a different procedure's rate."}
            </p>
          </div>
        )}

        {rows.length > 0 && (
          <div className="mt-5 overflow-hidden rounded-lg border border-line">
            <table className="w-full min-w-[640px] text-left text-[12.5px]">
              <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Facility</th>
                  <th className="px-3 py-2.5 font-medium">Calculated</th>
                  <th className="px-3 py-2.5 font-medium">Range</th>
                  <th className="px-3 py-2.5 font-medium">Reach it</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((facility) => (
                  <tr key={facility.id} className="align-top">
                    <td className="px-3 py-3">
                      <p className="font-medium text-ink">{facility.name}</p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        {[facility.city, facility.state].filter(Boolean).join(", ") || "Location not published"}
                        {facility.accreditation ? ` · ${facility.accreditation}` : ""}
                      </p>
                      {facility.phone && (
                        <a href={`tel:${facility.phone.replace(/\s/g, "")}`} className="text-[11px] text-accent hover:underline">
                          {facility.phone}
                        </a>
                      )}
                    </td>
                    <td className="tabular px-3 py-3 font-medium">{money(facility.modelled_amount)}</td>
                    <td className="tabular px-3 py-3 text-muted">
                      {money(facility.modelled_min)}–{money(facility.modelled_max)}
                      <span className="mt-0.5 block text-[10px] leading-snug text-muted/80">{facility.modelled_basis}</span>
                    </td>
                    <td className="px-3 py-3">
                      <div className="flex flex-col gap-1">
                        <a href={facility.directions_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                          directions
                        </a>
                        <a href={facility.source_url} target="_blank" rel="noreferrer" className="text-[11px] text-muted hover:underline">
                          source record
                        </a>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <LinkButton
            href={
              data.state
                ? `/app/directory?state=${encodeURIComponent(data.state)}`
                : "/app/directory"
            }
            variant="secondary"
            className="h-9 text-[12.5px]"
          >
            Browse the full directory
          </LinkButton>
          <LinkButton href="/app/rates" variant="secondary" className="h-9 text-[12.5px]">
            Government schedule
          </LinkButton>
          <Button variant="secondary" className="h-9 text-[12.5px]" onClick={copy}>
            {copied ? "Copied" : "Copy summary"}
          </Button>
        </div>

        <p className="mt-3 text-[11px] leading-relaxed text-muted">{data.label_text} · {data.directory_note}</p>
      </Card>

      <div className="space-y-5">
        <Card className={`${styles.frostCard} p-4 sm:p-5`}>
          <h3 className="text-[13px] font-medium text-ink">Facilities in {place}</h3>
          <div className="mt-3 grid grid-cols-2 gap-2.5">
            <Stat label="Directory listings" value={data.facilities_total.toLocaleString("en-IN")} />
            <Stat label="Shown here" value={rows.length} />
            <Stat label="Speciality match" value={data.facilities_matched.toLocaleString("en-IN")} />
            <Stat label="City tier" value={data.city_tier?.tier || "—"} />
          </div>
          <p className="mt-3 text-[11.5px] leading-relaxed text-muted">
            Every row comes from the AIKosh/NIHFW national directory and keeps its own source and
            Google Maps directions. None of these facilities published a price list, so the amount
            next to each is a model estimate.
          </p>
        </Card>

        <Card className={`${styles.frostCard} p-4 sm:p-5`}>
          <h3 className="text-[13px] font-medium text-ink">Want a real number?</h3>
          <ul className="mt-2 space-y-2 text-[12px] leading-relaxed text-muted">
            <li>Call the facility with the protocol name and ask for a written estimate.</li>
            <li>Ask whether contrast, reporting and films are included.</li>
            <li>Government CGHS/PM-JAY rates apply where the facility is empanelled.</li>
          </ul>
        </Card>
      </div>
    </div>
  );
}

export default function EstimatorPage() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [category, setCategory] = useState("MRI");
  const [bodyPart, setBodyPart] = useState("Brain");
  const [serviceKey, setServiceKey] = useState("mri_brain_plain");
  const city = "Bhopal";
  const [scope, setScope] = useState<Scope>("bhopal");
  const [stateName, setStateName] = useState("");
  const [cityName, setCityName] = useState("");
  const [serviceQuery, setServiceQuery] = useState("");
  const [cities, setCities] = useState<{ city: string; state: string | null; hospitals: number }[]>([]);
  const [locality, setLocality] = useState("");
  const [result, setResult] = useState<Estimate | null>(null);
  const [modelled, setModelled] = useState<ModelledEstimate | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api<Catalog>("/costs/catalog", { auth: false })
      .then(setCatalog)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Catalogue unavailable"));
    api<{ cities: { city: string; state: string | null; hospitals: number }[] }>(
      "/hospitals/search/cities?limit=1000",
      { auth: false }
    )
      .then((data) => setCities(data.cities || []))
      .catch(() => setCities([]));
  }, []);

  const stateOptions = useMemo(() => catalog?.states || [], [catalog]);

  const defaultState = useCallback(
    () => stateOptions.find((item) => item.state === "Madhya Pradesh")?.state || stateOptions[0]?.state || "",
    [stateOptions]
  );

  useEffect(() => {
    if (!catalog) return;
    setStateName((current) => current || defaultState());
    const params = new URLSearchParams(window.location.search);
    const searchTerm = params.get("q");
    if (searchTerm) setServiceQuery(searchTerm);
    const prefill = params.get("service");
    if (!prefill) {
      if (params.get("mode") === "modelled") {
        window.setTimeout(() => {
          document.getElementById("modelled")?.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 350);
      }
      return;
    }
    const service = catalog.services.find((item) => item.key === prefill);
    if (!service) return;
    const requestedScope = params.get("scope");
    const requestedState = params.get("state") || "";
    const requestedCity = params.get("city") || "";
    setCategory(service.category);
    setBodyPart(service.body_part || "Other");
    setServiceKey(service.key);
    if (requestedScope === "city" && requestedCity) {
      setScope("city");
      setCityName(requestedCity);
      if (requestedState) setStateName(requestedState);
      void runModelled(service.key, "city", requestedState, requestedCity);
    } else if (requestedScope === "state" && requestedState) {
      setScope("state");
      setStateName(requestedState);
      void runModelled(service.key, "state", requestedState, "");
    } else {
      void runEstimate(service.key, service.category);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalog]);

  const services = useMemo(
    () => (catalog?.services || []).filter((service) => service.category === category),
    [catalog, category]
  );

  // Guided path: category -> body part -> exact protocol (plain vs contrast are separate services,
  // never merged into one price).
  const bodyParts = useMemo(() => {
    const seen: string[] = [];
    services.forEach((service) => {
      const part = service.body_part || "Other";
      if (!seen.includes(part)) seen.push(part);
    });
    return seen;
  }, [services]);

  const protocols = useMemo(
    () => services.filter((service) => (service.body_part || "Other") === bodyPart),
    [services, bodyPart]
  );

  // Search reaches every one of the 81 protocols, not just the selected category.
  const protocolOptions = useMemo(() => {
    const query = serviceQuery.trim().toLowerCase();
    if (!query) return protocols;
    return (catalog?.services || []).filter((service) =>
      `${service.name} ${service.category} ${service.body_part} ${service.protocol}`
        .toLowerCase()
        .includes(query)
    );
  }, [serviceQuery, protocols, catalog]);

  function pickService(key: string) {
    setServiceKey(key);
    const service = catalog?.services.find((item) => item.key === key);
    if (service) {
      setCategory(service.category);
      setBodyPart(service.body_part || "Other");
    }
    setResult(null);
    setModelled(null);
  }

  function syncUrl(key: string, nextScope: Scope, nextState: string, nextCity = "") {
    const url = new URL(window.location.href);
    url.searchParams.set("service", key);
    if (nextScope === "bhopal") {
      url.searchParams.delete("scope");
      url.searchParams.delete("state");
      url.searchParams.delete("city");
    } else {
      url.searchParams.set("scope", nextScope);
      if (nextScope === "state" && nextState) url.searchParams.set("state", nextState);
      else url.searchParams.delete("state");
      if (nextScope === "city" && nextCity) url.searchParams.set("city", nextCity);
      else url.searchParams.delete("city");
    }
    window.history.replaceState({}, "", url.toString());
  }

  function scrollToResult() {
    window.setTimeout(() => {
      document.getElementById("estimate-result")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 80);
  }

  async function runEstimate(key = serviceKey, cat = category) {
    setLoading(true);
    setError(null);
    setModelled(null);
    try {
      const payload: Record<string, unknown> = { service_key: key, city };
      if (cat === "PROCEDURE") payload.hospital_category = "private";
      if (locality) payload.locality = locality;
      const data = await api<Estimate>("/costs/estimate", { method: "POST", body: payload, auth: false });
      setResult(data);
      syncUrl(key, "bhopal", "");
      scrollToResult();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not calculate an estimate");
    } finally {
      setLoading(false);
    }
  }

  /** Outside Bhopal there are no provider price lists, so the calculator works from the
      government schedule × city tier × facility type and labels every number as modelled. */
  async function runModelled(
    key = serviceKey,
    nextScope: Scope = scope,
    nextState = stateName,
    nextCity = cityName
  ) {
    setLoading(true);
    setError(null);
    setResult(null);
    const params = new URLSearchParams({ service_key: key, limit: "20" });
    if (nextScope === "city" && nextCity.trim()) {
      params.set("city", nextCity.trim());
      if (nextState) params.set("state", nextState);
    } else if (nextScope === "state" && nextState) {
      params.set("state", nextState);
    }
    try {
      const data = await api<ModelledEstimate>(`/costs/modelled?${params.toString()}`, { auth: false });
      setModelled(data);
      syncUrl(key, nextScope, nextState, nextCity);
      scrollToResult();
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setError(
          "The city / state calculator is not live on this API deployment yet. " +
            "Bhopal estimates keep working — retry in a minute."
        );
      } else {
        setError(err instanceof ApiError ? err.message : "Could not calculate a modelled cost");
      }
    } finally {
      setLoading(false);
    }
  }

  function calculate() {
    if (scope === "bhopal") void runEstimate();
    else void runModelled();
  }

  const shownProviders =
    result?.status === "ok" ? result.providers : result?.available_provider_prices || result?.providers || [];

  return (
    <div className={styles.page}>
      <div className={styles.aurora} aria-hidden="true" />
      <div className={`${styles.content} space-y-6`}>
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Cost intelligence" }, { label: "Cost estimator" }]}
        eyebrow="Cost intelligence"
        title={
          scope === "bhopal"
            ? "What will this cost in Bhopal?"
            : scope === "city"
            ? `What will this cost in ${cityName || "your city"}?`
            : `What will this cost in ${stateName || "your state"}?`
        }
        description={
          scope === "bhopal"
            ? "Published provider price lists for Bhopal — each figure keeps its provider, protocol and collection date."
            : "No provider in this location publishes a price list, so PulseLine models a range from the government schedule × city tier × facility type and labels every amount as an estimate."
        }
        actions={
          <>
            <div className="inline-flex overflow-hidden rounded-lg border border-line bg-surface" role="group" aria-label="Estimate scope">
              {SCOPES.map((item) => (
                <button
                  key={`header-${item.id}`}
                  type="button"
                  title={item.hint}
                  aria-pressed={scope === item.id}
                  onClick={() => {
                    setScope(item.id);
                    setResult(null);
                    setModelled(null);
                    if (item.id === "state" && !stateName) setStateName(defaultState());
                  }}
                  className={cx(
                    "h-9 px-3 text-[12px] font-semibold transition-colors focus-ring",
                    scope === item.id ? "bg-accent text-white" : "text-muted hover:bg-canvas hover:text-ink"
                  )}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <LinkButton href="/app/rates" variant="secondary" size="sm" className="h-9">Reference rates</LinkButton>
          </>
        }
      />

      <nav aria-label="How the estimate is built" className={`${styles.stepRail} mb-4 px-3 py-2.5`}>
        <ol className="scroll-soft flex items-center gap-1 overflow-x-auto text-[11.5px]">
          {[
            { label: "Service", href: "#service" },
            { label: "Protocol", href: "#service" },
            { label: "Location", href: "#location" },
            { label: "Evidence", href: "#modelled" },
            { label: "Range", href: "#result" },
            { label: "Providers", href: "#result" },
            { label: "Directions", href: "#result" },
          ].map((step, index) => (
            <li key={step.label} className="flex shrink-0 items-center gap-1">
              {index > 0 && <span aria-hidden className="text-line">›</span>}
              <a href={step.href} className="flex items-center gap-1.5 rounded-md px-1.5 py-1 text-muted hover:bg-canvas hover:text-accent-deep focus-ring">
                <span className="flex h-4 w-4 items-center justify-center rounded-full bg-mint-soft text-[9.5px] font-bold text-accent-deep">
                  {index + 1}
                </span>
                {step.label}
              </a>
            </li>
          ))}
        </ol>
      </nav>

      <Card id="service" className={`${styles.glassCard} scroll-mt-24 p-4 sm:p-5`}>
        <div className={`${styles.rail} flex flex-wrap gap-1.5`}>
          {(catalog?.categories || Object.keys(CATEGORY_LABELS)).map((cat) => (
            <button
              key={cat}
              onClick={() => {
                setCategory(cat);
                const first = catalog?.services.find((service) => service.category === cat);
                if (first) {
                  setBodyPart(first.body_part || "Other");
                  setServiceKey(first.key);
                }
                setResult(null);
                setModelled(null);
              }}
              className={cx(
                "inline-flex h-11 items-center rounded-xl border px-4 text-[13px] font-semibold transition-colors",
                category === cat
                  ? "border-accent bg-accent text-white"
                  : "border-line bg-surface text-muted hover:border-ink/20 hover:text-ink"
              )}
            >
              {CATEGORY_LABELS[cat] || cat}
            </button>
          ))}
        </div>

        {bodyParts.length > 1 && (
          <div className="mt-4">
            <p className="mb-1.5 text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Body part</p>
            <div className={`${styles.rail} flex flex-wrap gap-1.5`}>
              {bodyParts.map((part) => (
                <button
                  key={part}
                  onClick={() => {
                    setBodyPart(part);
                    const first = services.find((service) => (service.body_part || "Other") === part);
                    if (first) setServiceKey(first.key);
                    setResult(null);
                    setModelled(null);
                  }}
                  className={cx(
                    "inline-flex h-10 items-center rounded-full border px-4 text-[12.5px] font-medium transition-colors",
                    bodyPart === part
                      ? "border-accent/40 bg-accent-soft text-accent-deep"
                      : "border-line bg-surface text-muted hover:text-ink"
                  )}
                >
                  {part}
                </button>
              ))}
            </div>
          </div>
        )}

        <div id="location" className="mt-4 scroll-mt-24">
          <p className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-muted">
            Protocol &amp; location ·{" "}
            {scope === "bhopal"
              ? "Bhopal — verified price lists"
              : scope === "city"
              ? "any city or district — modelled"
              : "any state / UT — modelled"}
          </p>
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-[1.6fr_1fr_auto] md:items-end">
          <Field label="Protocol / exact test" htmlFor="service-select">
            <Input
              value={serviceQuery}
              onChange={(event) => setServiceQuery(event.target.value)}
              placeholder={`Search all ${catalog?.services?.length || ""} tests — MRI, CT, delivery, dialysis…`.replace("  ", " ")}
              className="mb-2 h-9 text-[12.5px]"
              aria-label="Search all protocols"
            />
            <Select id="service-select" value={serviceKey} onChange={(event) => pickService(event.target.value)}>
              {protocolOptions.length === 0 && <option value="">No protocol matches “{serviceQuery}”</option>}
              {protocolOptions.map((service) => (
                <option key={service.key} value={service.key}>
                  {service.name}
                  {service.contrast ? " · contrast" : ""}
                  {service.protocol && service.protocol !== "routine" ? ` · ${service.protocol.replaceAll("_", " ")}` : ""}
                </option>
              ))}
            </Select>
          </Field>
          {scope === "bhopal" ? (
            <Field label="Locality (optional)" htmlFor="locality">
              <Select id="locality" value={locality} onChange={(event) => setLocality(event.target.value)}>
                <option value="">Anywhere in Bhopal</option>
                {(catalog?.locations || []).map((location) => (
                  <option key={location} value={location}>{location}</option>
                ))}
              </Select>
            </Field>
          ) : scope === "city" ? (
            <Field label="City / district" htmlFor="city">
              <Input
                id="city"
                list="city-options"
                value={cityName}
                placeholder="Type any city — e.g. Indore, Patna, Kochi"
                onChange={(event) => setCityName(event.target.value)}
                autoComplete="off"
                className="h-11"
              />
              <datalist id="city-options">
                {cities.map((item) => (
                  <option key={`${item.city}-${item.state}`} value={item.city ?? ""}>
                    {item.city} · {item.state}
                  </option>
                ))}
              </datalist>
            </Field>
          ) : scope === "state" ? (
            <Field label="State / UT" htmlFor="state">
              <Select
                id="state"
                value={stateName}
                onChange={(event) => {
                  setStateName(event.target.value);
                  setModelled(null);
                }}
              >
                {stateOptions.length === 0 && <option value="">Directory counts unavailable</option>}
                {stateOptions.map((item) => (
                  <option key={item.state} value={item.state}>
                    {item.state} · {item.hospitals.toLocaleString("en-IN")} listings
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          <Button onClick={calculate} disabled={loading} className="h-12 md:min-w-[150px]">
            {loading ? "Calculating…" : "Calculate"}
          </Button>
        </div>

        <div className="mt-4 flex flex-col gap-2 rounded-xl border border-line bg-canvas/60 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent">
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
                <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Z" />
                <circle cx="12" cy="10" r="2.3" />
              </svg>
            </span>
            <div>
              {scope === "bhopal" ? (
                <>
                  <p className="text-[12px] font-semibold text-ink">Bhopal, Madhya Pradesh</p>
                  <p className="text-[11px] text-muted">
                    Only city with verified, attributable provider price records.
                  </p>
                </>
              ) : (
                <>
                  <p className="text-[12px] font-semibold text-ink">
                    {scope === "city" ? cityName || "Type a city name" : stateName || "Select a state"}
                  </p>
                  <p className="text-[11px] text-muted">
                    CGHS/PM-JAY schedule × city tier × facility type · labelled model estimate.
                  </p>
                </>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 sm:justify-end">
            {scope === "bhopal" ? (
              <Badge tone="accent" dot>Verified provider prices</Badge>
            ) : (
              <Badge tone="gold" dot>Modelled estimate</Badge>
            )}
            <LinkButton
              href={scope === "state" && stateName ? `/app/directory?state=${encodeURIComponent(stateName)}` : "/app/directory"}
              variant="secondary"
              size="sm"
              className="border-line bg-surface"
            >
              {scope === "state" && stateName ? `Directory · ${stateName}` : "All-India directory"}
            </LinkButton>
          </div>
        </div>

        <div className={`${styles.rail} mt-4 flex flex-wrap items-center gap-2`}>
          {protocols.slice(0, 6).map((service) => (
            <button
              key={service.key}
              onClick={() => {
                setServiceKey(service.key);
                if (scope === "bhopal") void runEstimate(service.key, category);
                else void runModelled(service.key, scope, stateName, cityName);
              }}
              className={cx(
                "inline-flex h-9 items-center rounded-full border px-3.5 text-[12px] font-medium transition-colors",
                serviceKey === service.key
                  ? "border-accent/30 bg-accent-soft text-accent-deep"
                  : "border-line text-muted hover:text-ink"
              )}
            >
              {service.name}
            </button>
          ))}
        </div>

        <ErrorNote message={error} />
      </Card>

      {!result && !modelled && !loading && (
        <Card className={`${styles.glassCard} overflow-hidden`}>
          <div className="grid gap-5 p-6 sm:grid-cols-[1fr_auto] sm:items-center">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.14em] text-accent">Ready when you are</p>
              <h2 className="mt-1.5 font-display text-[22px] font-semibold tracking-[-0.02em] text-ink">
                Choose a protocol, then tap Calculate
              </h2>
              <p className="mt-2 max-w-xl text-[13px] leading-relaxed text-muted">
                PulseLine will show the range, every provider price it used, the source link and the exact
                number of official versus directory records. Nothing is estimated from a guess.
              </p>
            </div>
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-accent-soft text-accent">
              <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.6">
                <path d="M4 19V9m5 10V5m5 14v-7m5 7V8" strokeLinecap="round" />
              </svg>
            </div>
          </div>
        </Card>
      )}

      {loading && !result && !modelled && (
        <Card className={`${styles.frostCard} p-6`}>
          <Skeleton className="h-10 w-64" />
          <Skeleton className="mt-4 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-2/3" />
          <Skeleton className="mt-6 h-40 w-full" />
        </Card>
      )}

      <Card id="modelled" className={`${styles.glassCard} scroll-mt-24 p-4 sm:p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-2xl">
            <h2 className="font-display text-[15.5px] font-semibold text-ink">Modelled estimates, clearly separated</h2>
            <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
              Published provider prices (Bhopal) and government reference rates are evidence. Anything outside that
              evidence is a <span className="font-semibold text-gold">modelled estimate</span> — computed from the
              CGHS/PM-JAY schedule, the city tier and the facility type. The two are never blended into one unlabelled
              number.
            </p>
          </div>
          <LinkButton href="/app/rates" variant="secondary" size="sm" className="h-9">See reference rates</LinkButton>
        </div>
        <dl className="mt-3 grid gap-2 sm:grid-cols-3">
          {[
            ["Published provider price", "A centre's own price list, dated and linked. Only Bhopal has these today."],
            ["Government reference rate", "CGHS/PM-JAY schedule — a benchmark, not what you will be billed."],
            ["Modelled estimate", "Schedule × city tier × facility type, with the band and basis shown."],
          ].map(([term, description]) => (
            <div key={term} className="rounded-lg border border-line bg-canvas px-3 py-2.5">
              <dt className="text-[12px] font-semibold text-ink">{term}</dt>
              <dd className="mt-0.5 text-[11.5px] leading-relaxed text-muted">{description}</dd>
            </div>
          ))}
        </dl>
      </Card>

      {modelled && !loading && <ModelledCost data={modelled} />}

      {result && result.status === "ok" && result.estimate && (
        <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <Card id="result" className={`${styles.glassCard} scroll-mt-24 p-4 sm:p-6`}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                  {result.service?.category} · {result.service?.body_part}
                </p>
                <h2 className="mt-1 font-display text-[22px] font-semibold tracking-[-0.015em] text-ink">{result.service?.name}</h2>
                <p className="mt-1 text-[12px] text-muted">
                  protocol: {result.service?.protocol.replaceAll("_", " ")} · contrast:{" "}
                  {result.service?.contrast ? "yes" : "no"}
                </p>
              </div>
              <ConfidenceMeter level={result.confidence_level} label={result.confidence || ""} />
            </div>

            <div className="mt-6 grid grid-cols-3 gap-3">
              {[
                ["Minimum", result.estimate.minimum],
                ["Expected (median)", result.estimate.expected],
                ["Maximum", result.estimate.maximum],
              ].map(([label, value], index) => (
                <div
                  key={String(label)}
                  className={cx(
                    "rounded-lg border p-3",
                    index === 1 ? "border-accent/30 bg-accent-soft" : "border-line bg-canvas/60"
                  )}
                >
                  <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">{label}</p>
                  <p className={cx("tabular mt-1.5 text-xl font-semibold",
                    index === 1 ? "text-accent-deep" : "text-ink")}>
                    {money(Number(value))}
                  </p>
                </div>
              ))}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <Stat label="Providers compared" value={result.providers_compared ?? shownProviders.length} />
              <Stat label="Official" value={result.official_price_count ?? 0} />
              <Stat label="Directory" value={result.third_party_price_count ?? 0} />
              <Stat label="Last updated" value={dateShort(result.last_updated)} />
            </div>

            {result.city_scope && (
              <p className="mt-3 text-[11.5px] leading-relaxed text-muted">
                City-scoped to <span className="font-medium text-ink">{result.city_scope.requested}</span>
                {" — "}
                {result.city_scope.matched_providers} provider
                {result.city_scope.matched_providers === 1 ? "" : "s"} matched
                {result.city_scope.excluded_other_cities > 0 &&
                  `, ${result.city_scope.excluded_other_cities} price${result.city_scope.excluded_other_cities === 1 ? "" : "s"} in other cities excluded`}
                . Prices are never pooled across cities.
              </p>
            )}

            <div className="mt-5 space-y-2 rounded-xl border border-line p-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">Confidence basis</p>
              <ul className="space-y-1.5">
                {(result.confidence_basis || []).map((basis) => (
                  <li key={basis} className="flex gap-2 text-[12px] leading-relaxed text-muted">
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-accent" />
                    {basis}
                  </li>
                ))}
              </ul>
            </div>

            {(result.comparability_warnings || []).length > 0 && (
              <div className="mt-3 space-y-1.5">
                {result.comparability_warnings!.map((warning) => (
                  <DataNote key={warning} tone="warn">{warning}</DataNote>
                ))}
              </div>
            )}

            <p className="mt-4 text-[11.5px] leading-relaxed text-muted">{result.disclaimer}</p>

            <div className="mt-4 flex flex-wrap gap-2">
              <LinkButton href={`/app/compare?service=${result.service?.key}`} variant="secondary" className="h-9 text-[12.5px]">
                Compare these providers
              </LinkButton>
              <Button
                variant="secondary"
                className="h-9 text-[12.5px]"
                onClick={async () => {
                  const summary = `${result.service?.name} in Bhopal: ${money(result.estimate!.minimum)}–${money(
                    result.estimate!.maximum
                  )} (expected ${money(result.estimate!.expected)}). ${result.providers_compared} providers, confidence ${result.confidence}. Checked ${dateShort(result.last_updated)}.`;
                  try {
                    await navigator.clipboard.writeText(summary);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1800);
                  } catch {
                    setCopied(false);
                  }
                }}
              >
                {copied ? "Copied" : "Copy summary"}
              </Button>
            </div>
          </Card>

          <div className="space-y-5">
            <Card className={`${styles.frostCard} p-4 sm:p-5`}>
              <h3 className="text-[13.5px] font-semibold text-ink">Where these numbers come from</h3>
              <div className="mt-3 space-y-2">
                {[...new Map((result.providers || []).map((p) => [p.source_url, p])).values()].map((provider) => (
                  <div key={provider.source_url} className="rounded-lg border border-line bg-canvas/50 p-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-[12px] font-medium text-ink">
                        {provider.source_type === "official_website" ? provider.provider_name : "Third-party directory"}
                      </p>
                      <Badge tone={provider.source_type === "official_website" ? "accent" : "gold"}>
                        {provider.source_type === "official_website" ? "Official" : "Directory"}
                      </Badge>
                    </div>
                    <a href={provider.source_url} target="_blank" rel="noreferrer"
                       className="mt-1 block truncate text-[11px] text-accent hover:underline">
                      {provider.source_url}
                    </a>
                    <p className="mt-1 text-[10.5px] text-muted">collected {dateShort(provider.last_verified_at)}</p>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-muted">
                Dataset {catalog?.dataset_version || "live"} ·
                refreshed {dateShort(result.last_updated)} · every price retains its source.
              </p>
            </Card>

            <Card className={`${styles.frostCard} p-4 sm:p-5`}>
              <h3 className="text-[13.5px] font-semibold text-ink">Before you book</h3>
              <ul className="mt-2 space-y-2 text-[12px] leading-relaxed text-muted">
                <li>Ask whether contrast, reporting and films are included.</li>
                <li>Confirm the machine and protocol (plain vs contrast changes the price).</li>
                <li>A doctor&apos;s prescription is generally needed for CT and MRI.</li>
              </ul>
            </Card>
          </div>
        </div>
      )}

      {result?.status === "ok" && result.service?.key && (
        <CostIntelligencePanel serviceKey={result.service.key} city={city} />
      )}

      {result && result.status !== "ok" && (
        <Card id="result" className={`${styles.glassCard} scroll-mt-24 p-4 sm:p-6`}>
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gold-soft text-gold">
              !
            </span>
            <div>
              <h2 className="font-display text-xl tracking-[-0.01em]">
                {result.status === "insufficient_verified_data"
                  ? "Not enough attributable prices for a range"
                  : result.status === "no_price_data"
                  ? "Price not publicly available"
                  : "We could not match that request"}
              </h2>
              <p className="mt-2 max-w-2xl text-[13px] leading-relaxed text-muted">
                {result.insufficient_data_reason ||
                  result.message ||
                  "PulseLine will not invent a minimum, maximum or confidence level."}
              </p>
            </div>
          </div>

          {shownProviders.length > 0 && (
            <div className="mt-5 overflow-hidden rounded-lg border border-line">
              <table className="w-full text-left text-[12.5px]">
                <thead className="bg-canvas text-[11px] uppercase tracking-[0.06em] text-muted">
                  <tr>
                    <th className="px-3 py-2 font-medium">Provider</th>
                    <th className="px-3 py-2 font-medium">Published</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                    <th className="px-3 py-2 font-medium">Verified</th>
                    <th className="px-3 py-2 font-medium">Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {shownProviders.map((provider) => (
                    <tr key={provider.record_id}>
                      <td className="px-3 py-2.5">
                        <p className="font-medium text-ink">{provider.provider_name}</p>
                        <p className="text-[11px] text-muted">{provider.locality || "Bhopal"}</p>
                      </td>
                      <td className="tabular px-3 py-2.5 font-medium">{money(provider.price)}</td>
                      <td className="px-3 py-2.5">{verificationBadge(provider)}</td>
                      <td className="px-3 py-2.5 text-muted">{dateShort(provider.last_verified_at)}</td>
                      <td className="px-3 py-2.5">
                        <a href={provider.source_url} target="_blank" rel="noreferrer"
                           className="text-accent hover:underline">open</a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <LinkButton href="/app/finder" variant="secondary" className="h-9 text-[12.5px]">
              Find centres and call them
            </LinkButton>
            <LinkButton href="/app/assistant" variant="secondary" className="h-9 text-[12.5px]">
              Ask the assistant
            </LinkButton>
          </div>
        </Card>
      )}

      {result?.status === "ok" && shownProviders.length > 0 && (
        <Card className={`${styles.glassCard} overflow-hidden`}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
            <h3 className="font-display text-lg tracking-[-0.01em]">Provider-by-provider</h3>
            <div className="flex items-center gap-2">
              <Badge tone="accent">{result.official_price_count} official</Badge>
              <Badge tone="gold">{result.third_party_price_count} directory</Badge>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-[12.5px]">
              <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                <tr>
                  <th className="px-5 py-2.5 font-medium">Provider</th>
                  <th className="px-4 py-2.5 font-medium">Effective price</th>
                  <th className="px-4 py-2.5 font-medium">Standard</th>
                  <th className="px-4 py-2.5 font-medium">Price type</th>
                  <th className="px-4 py-2.5 font-medium">Last verified</th>
                  <th className="px-4 py-2.5 font-medium">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {shownProviders.map((provider) => (
                  <tr key={provider.record_id} className="align-top">
                    <td className="px-5 py-3">
                      <p className="font-medium text-ink">{provider.provider_name}</p>
                      <p className="text-[11px] text-muted">
                        {provider.address || provider.locality || "Bhopal"}
                        {provider.geo_precision === "approx_locality_centroid" ? " · approx. location" : ""}
                      </p>
                      {provider.phone && <p className="text-[11px] text-muted">{provider.phone}</p>}
                    </td>
                    <td className="tabular px-4 py-3 font-medium">{money(provider.price)}</td>
                    <td className="tabular px-4 py-3 text-muted">
                      {money(provider.standard_price)}
                      {provider.discounted_price ? (
                        <span className="ml-1 text-[10.5px] text-gold">was</span>
                      ) : null}
                    </td>
                    <td className="px-4 py-3">{verificationBadge(provider)}</td>
                    <td className="px-4 py-3 text-muted">{dateShort(provider.last_verified_at)}</td>
                    <td className="px-4 py-3">
                      <a href={provider.source_url} target="_blank" rel="noreferrer"
                         className="text-accent hover:underline">open source</a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="border-t border-line px-5 py-3">
            <p className="text-[11px] leading-relaxed text-muted">
              Only one current price per provider is shown. Where a provider publishes a discounted list
              price, the discounted amount is used and the standard price is retained alongside it.
            </p>
          </div>
        </Card>
      )}

      {!catalog && !loading && error && (
        <EmptyState
          title="Catalogue could not load"
          body="The pricing service did not respond. Check that the API is running and retry."
          action={<Button type="button" onClick={() => window.location.reload()}>Retry</Button>}
        />
      )}

      <Card className={`${styles.frostCard} p-4`}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-[12.5px] font-semibold text-ink">Need the complete imported dataset?</p>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
              Government reference rates and provider price records are kept separate from this estimate and retain their own source labels.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <LinkButton href="/app/rates" variant="secondary" size="sm">Reference rates</LinkButton>
            <LinkButton href="/app/provider-prices" variant="secondary" size="sm">Provider records</LinkButton>
            <LinkButton href="/app/directory" variant="secondary" size="sm">Directory</LinkButton>
          </div>
        </div>
      </Card>
      </div>
    </div>
  );
}
