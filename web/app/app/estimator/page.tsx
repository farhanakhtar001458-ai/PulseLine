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
  LinkButton,
  SectionHeading,
  Select,
  Skeleton,
  Stat,
  cx,
  dateShort,
  money,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { Catalog, CostBenchmark, Estimate, ProviderPrice } from "@/lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  MRI: "MRI",
  CT: "CT scan",
  USG: "Ultrasound",
  XRAY: "X-ray",
  PATHOLOGY: "Blood & urine",
  CARDIAC: "Cardiac",
  PROCEDURE: "Procedures",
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

type Scope = "bhopal" | "state" | "national";

const SCOPES: { id: Scope; label: string; hint: string }[] = [
  { id: "bhopal", label: "Bhopal", hint: "Verified provider price lists (74 records, Bhopal only)" },
  { id: "state", label: "State / UT", hint: "CGHS/PM-JAY government benchmark + directory count for your state" },
  { id: "national", label: "All India", hint: "National CGHS/PM-JAY benchmark + all-India directory count" },
];

function GovernmentBenchmark({ data }: { data: CostBenchmark }) {
  const [copied, setCopied] = useState(false);
  const bench = data.national_benchmark;
  const rows = bench.rows;
  const place = data.scope === "state" && data.state ? data.state : "All India";
  const lowest = rows.length ? Math.min(...rows.map((row) => Number(row.amount))) : null;

  async function copy() {
    const summary = rows.length
      ? `${data.service?.name || "Test"} — ${place} government benchmark (CGHS/PM-JAY): ${rows
          .map((row) => `${money(Number(row.amount))} ${row.source_name.split("(")[0].trim()}`)
          .join(" · ")}. Not a hospital quote. Checked via PulseLine.`
      : `${data.service?.name || "Test"} — no CGHS/PM-JAY schedule row found for ${place}. PulseLine will not guess a government rate.`;
    try {
      await navigator.clipboard.writeText(summary);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Card id="estimate-result" className="scroll-mt-24 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
            Government reference rate · {place}
          </p>
          <h2 className="mt-1 font-display text-2xl tracking-[-0.01em]">
            {data.service?.name || "Selected protocol"}
          </h2>
          <p className="mt-1 text-[12px] text-muted">
            {data.service
              ? `${data.service.category} · ${data.service.body_part} · protocol ${data.service.protocol.replaceAll("_", " ")}`
              : "Protocol not resolved"}
          </p>
        </div>
        <Badge tone="gold" dot>
          {bench.match_quality === "exact" ? "Exact schedule row" : bench.match_quality === "related" ? "Closest schedule row" : "No schedule row"}
        </Badge>
      </div>

      {rows.length > 0 ? (
        <>
          <div className="mt-5 overflow-hidden rounded-lg border border-line">
            <table className="w-full min-w-[560px] text-left text-[12.5px]">
              <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Published schedule row</th>
                  <th className="px-3 py-2.5 font-medium">Rate</th>
                  <th className="px-3 py-2.5 font-medium">Scheme</th>
                  <th className="px-3 py-2.5 font-medium">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((row) => (
                  <tr key={`${row.source_name}-${row.code}`} className="align-top">
                    <td className="px-3 py-3">
                      <p className="font-medium text-ink">{row.procedure_name}</p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        code {row.code}
                        {row.unit ? ` · ${row.unit}` : ""}
                        {row.ward ? ` · ${row.ward.replaceAll("_", " ")} ward` : ""}
                        {row.city_tier ? ` · tier ${row.city_tier}` : ""}
                      </p>
                    </td>
                    <td className="tabular px-3 py-3 font-medium">
                      {money(Number(row.amount))}
                      {Number(row.base_amount) !== Number(row.amount) ? (
                        <span className="mt-0.5 block text-[10.5px] font-normal text-muted">
                          base {money(Number(row.base_amount))}
                        </span>
                      ) : null}
                    </td>
                    <td className="px-3 py-3 text-muted">{row.source_name.split("(")[0].trim()}</td>
                    <td className="px-3 py-3">
                      <a href={row.source_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                        open schedule
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
            <span>
              {rows.length} published {rows.length === 1 ? "row" : "rows"}
              {lowest !== null ? ` · lowest ${money(lowest)}` : ""}
            </span>
            <span aria-hidden>·</span>
            <span>Government benchmark, not a quote from a hospital</span>
          </div>
        </>
      ) : (
        <div className="mt-5 rounded-xl border border-line bg-canvas/60 p-4">
          <p className="text-[12.5px] font-semibold text-ink">No CGHS/PM-JAY row for this exact protocol</p>
          <p className="mt-1 text-[12px] leading-relaxed text-muted">
            {bench.message ||
              "PulseLine will not guess a government rate for a different procedure. Use the directory below to contact a facility directly."}
          </p>
        </div>
      )}

      <div className="mt-4 space-y-2 rounded-xl border border-line p-3.5">
        <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">Read this before comparing</p>
        <p className="text-[12px] leading-relaxed text-muted">{bench.note}</p>
        <p className="text-[12px] leading-relaxed text-muted">{data.verified_provider_prices.note}</p>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <LinkButton
          href={data.scope === "state" && data.state ? `/app/directory?state=${encodeURIComponent(data.state)}` : "/app/directory"}
          variant="secondary"
          className="h-9 text-[12.5px]"
        >
          {data.scope === "state" && data.state ? `Facilities in ${data.state}` : "All-India directory"}
        </LinkButton>
        <LinkButton href="/app/rates" variant="secondary" className="h-9 text-[12.5px]">
          Full reference-rate table
        </LinkButton>
        <Button variant="secondary" className="h-9 text-[12.5px]" onClick={copy}>
          {copied ? "Copied" : "Copy summary"}
        </Button>
      </div>
    </Card>
  );
}

function BenchmarkDirectoryPanel({ data }: { data: CostBenchmark }) {
  const dir = data.directory;
  const place = dir.state || "India";
  return (
    <Card className="p-5">
      <h3 className="text-[13px] font-medium text-ink">Facilities listed in {place}</h3>
      <div className="mt-3 grid grid-cols-2 gap-2.5">
        <Stat label="Directory listings" value={dir.hospitals.toLocaleString("en-IN")} />
        <Stat
          label={dir.speciality_hint ? `Matching ${dir.speciality_hint}` : "Speciality match"}
          value={dir.speciality_hospitals === null ? "—" : dir.speciality_hospitals.toLocaleString("en-IN")}
        />
      </div>
      <div className="mt-3 space-y-2">
        {dir.samples.length === 0 && (
          <p className="text-[11.5px] leading-relaxed text-muted">
            No directory rows loaded for this selection yet.
          </p>
        )}
        {dir.samples.map((sample) => (
          <div key={sample.id} className="rounded-lg border border-line bg-canvas/50 p-2.5">
            <p className="text-[12px] font-medium text-ink">{sample.name}</p>
            <p className="mt-0.5 text-[11px] text-muted">
              {[sample.city, sample.state].filter(Boolean).join(", ") || "Location not published"}
              {sample.accreditation ? ` · ${sample.accreditation}` : ""}
            </p>
            <div className="mt-1 flex items-center gap-3 text-[11px]">
              {sample.phone && (
                <a href={`tel:${sample.phone.replace(/\s/g, "")}`} className="text-accent hover:underline">
                  {sample.phone}
                </a>
              )}
              <a href={sample.source_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                source record
              </a>
            </div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-[11px] leading-relaxed text-muted">{dir.note}</p>
    </Card>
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
  const [locality, setLocality] = useState("");
  const [result, setResult] = useState<Estimate | null>(null);
  const [benchmark, setBenchmark] = useState<CostBenchmark | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api<Catalog>("/costs/catalog", { auth: false })
      .then(setCatalog)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Catalogue unavailable"));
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
    const prefill = params.get("service");
    if (!prefill) return;
    const service = catalog.services.find((item) => item.key === prefill);
    if (!service) return;
    const requestedScope = params.get("scope");
    const requestedState = params.get("state") || "";
    setCategory(service.category);
    setBodyPart(service.body_part || "Other");
    setServiceKey(service.key);
    if (requestedScope === "national" || (requestedScope === "state" && requestedState)) {
      const nextScope: Scope = requestedScope === "state" ? "state" : "national";
      setScope(nextScope);
      if (requestedState) setStateName(requestedState);
      void runBenchmark(service.key, nextScope, requestedState);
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

  function syncUrl(key: string, nextScope: Scope, nextState: string) {
    const url = new URL(window.location.href);
    url.searchParams.set("service", key);
    if (nextScope === "bhopal") {
      url.searchParams.delete("scope");
      url.searchParams.delete("state");
    } else {
      url.searchParams.set("scope", nextScope);
      if (nextScope === "state" && nextState) url.searchParams.set("state", nextState);
      else url.searchParams.delete("state");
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
    setBenchmark(null);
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

  /** Outside Bhopal there are no attributable provider prices: show the labelled
      government benchmark plus directory counts for the chosen state instead. */
  async function runBenchmark(key = serviceKey, nextScope: Scope = scope, nextState = stateName) {
    setLoading(true);
    setError(null);
    setResult(null);
    const params = new URLSearchParams({ service_key: key, limit: "3" });
    if (nextScope === "state" && nextState) {
      params.set("scope", "state");
      params.set("state", nextState);
    } else {
      params.set("scope", "national");
    }
    try {
      const data = await api<CostBenchmark>(`/costs/benchmark?${params.toString()}`, { auth: false });
      setBenchmark(data);
      syncUrl(key, nextScope, nextState);
      scrollToResult();
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setError(
          "The state / all-India benchmark service is not live on this API deployment yet. " +
            "Bhopal estimates keep working — retry in a minute."
        );
      } else {
        setError(err instanceof ApiError ? err.message : "Could not load the government benchmark");
      }
    } finally {
      setLoading(false);
    }
  }

  function calculate() {
    if (scope === "bhopal") void runEstimate();
    else void runBenchmark();
  }

  const shownProviders =
    result?.status === "ok" ? result.providers : result?.available_provider_prices || result?.providers || [];

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Cost estimator"
        title={
          scope === "bhopal"
            ? "What will this cost in Bhopal?"
            : scope === "state"
            ? `What will this cost in ${stateName || "your state"}?`
            : "What will this cost across India?"
        }
        description={
          scope === "bhopal"
            ? "Pick the exact test and protocol. The range uses attributable provider prices only; government reference rates and every imported price record are available separately. PulseLine never merges plain, contrast or screening scans into one number."
            : "Verified provider price lists exist for Bhopal only, so PulseLine will not invent a local price. For any other state it shows the closest CGHS/PM-JAY government benchmark (clearly labelled, with its source) plus how many directory facilities are listed there."
        }
      />

      <Card className="p-5">
        <div className="flex flex-wrap gap-1.5">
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
                setBenchmark(null);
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
            <div className="flex flex-wrap gap-1.5">
              {bodyParts.map((part) => (
                <button
                  key={part}
                  onClick={() => {
                    setBodyPart(part);
                    const first = services.find((service) => (service.body_part || "Other") === part);
                    if (first) setServiceKey(first.key);
                    setResult(null);
                    setBenchmark(null);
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

        <div className="mt-5 space-y-2">
          <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted">Location</p>
          <div className="flex flex-wrap gap-1.5">
            {SCOPES.map((item) => (
              <button
                key={item.id}
                type="button"
                title={item.hint}
                onClick={() => {
                  setScope(item.id);
                  setResult(null);
                  setBenchmark(null);
                  if (item.id === "state" && !stateName) setStateName(defaultState());
                }}
                className={cx(
                  "inline-flex h-11 items-center gap-1.5 rounded-xl border px-4 text-[13px] font-semibold transition-colors",
                  scope === item.id
                    ? "border-accent bg-accent text-white"
                    : "border-line bg-surface text-muted hover:border-ink/20 hover:text-ink"
                )}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-[1.6fr_1fr_auto] md:items-end">
          <Field label="Protocol / exact test" htmlFor="service">
            <Select id="service" value={serviceKey} onChange={(event) => setServiceKey(event.target.value)}>
              {protocols.map((service) => (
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
          ) : scope === "state" ? (
            <Field label="State / UT" htmlFor="state">
              <Select
                id="state"
                value={stateName}
                onChange={(event) => {
                  setStateName(event.target.value);
                  setBenchmark(null);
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
          ) : (
            <Field label="Coverage" htmlFor="coverage">
              <div id="coverage" className="flex h-11 items-center rounded-lg border border-line bg-canvas/60 px-3 text-[12.5px] text-muted">
                All states &amp; UTs · national benchmark
              </div>
            </Field>
          )}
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
                    {scope === "state" ? stateName || "Select a state" : "All states & UTs"}
                  </p>
                  <p className="text-[11px] text-muted">
                    CGHS/PM-JAY government benchmark · no provider price extrapolation.
                  </p>
                </>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 sm:justify-end">
            {scope === "bhopal" ? (
              <Badge tone="accent" dot>Bhopal verified prices</Badge>
            ) : (
              <Badge tone="gold" dot>Government benchmark only</Badge>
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

        <div className="mt-4 flex flex-wrap items-center gap-2">
          {protocols.slice(0, 6).map((service) => (
            <button
              key={service.key}
              onClick={() => {
                setServiceKey(service.key);
                if (scope === "bhopal") void runEstimate(service.key, category);
                else void runBenchmark(service.key, scope, stateName);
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

      {!result && !benchmark && !loading && (
        <Card className="overflow-hidden">
          <div className="grid gap-5 p-6 sm:grid-cols-[1fr_auto] sm:items-center">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.14em] text-accent">Ready when you are</p>
              <h2 className="mt-1.5 font-display text-[22px] font-bold tracking-[-0.03em] text-ink">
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

      {loading && !result && !benchmark && (
        <Card className="p-6">
          <Skeleton className="h-10 w-64" />
          <Skeleton className="mt-4 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-2/3" />
          <Skeleton className="mt-6 h-40 w-full" />
        </Card>
      )}

      {benchmark && !loading && (
        <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <GovernmentBenchmark data={benchmark} />
          <div className="space-y-5">
            <BenchmarkDirectoryPanel data={benchmark} />
            <Card className="p-5">
              <h3 className="text-[13px] font-medium text-ink">What this is not</h3>
              <ul className="mt-2 space-y-2 text-[12px] leading-relaxed text-muted">
                <li>A CGHS/PM-JAY rate is what the scheme reimburses or pays for a package — not what a private hospital will charge you.</li>
                <li>PulseLine has no attributable provider price lists outside Bhopal, so it does not show a state or city range.</li>
                <li>Directory listings are unverified: confirm the facility is operating, offers the test and has the machine.</li>
              </ul>
            </Card>
          </div>
        </div>
      )}

      {result && result.status === "ok" && result.estimate && (
        <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <Card id="estimate-result" className="scroll-mt-24 p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                  {result.service?.category} · {result.service?.body_part}
                </p>
                <h2 className="mt-1 font-display text-2xl tracking-[-0.01em]">{result.service?.name}</h2>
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
            <Card className="p-5">
              <h3 className="text-[13px] font-medium text-ink">Where these numbers come from</h3>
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
                Dataset {result.requested && typeof result.requested === "object" ? "bhopal-2026-12-20" : ""} ·
                refreshed {dateShort(result.last_updated)} · every price retains its source.
              </p>
            </Card>

            <Card className="p-5">
              <h3 className="text-[13px] font-medium text-ink">Before you book</h3>
              <ul className="mt-2 space-y-2 text-[12px] leading-relaxed text-muted">
                <li>Ask whether contrast, reporting and films are included.</li>
                <li>Confirm the machine and protocol (plain vs contrast changes the price).</li>
                <li>A doctor&apos;s prescription is generally needed for CT and MRI.</li>
              </ul>
            </Card>
          </div>
        </div>
      )}

      {result && result.status !== "ok" && (
        <Card id="estimate-result" className="scroll-mt-24 p-6">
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
        <Card className="overflow-hidden">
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

      {!catalog && !loading && (
        <EmptyState
          title="Catalogue could not load"
          body="The pricing service did not respond. Check that the API is running and retry."
          action={<Button onClick={() => window.location.reload()}>Retry</Button>}
        />
      )}

      <Card className="p-4">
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
  );
}
