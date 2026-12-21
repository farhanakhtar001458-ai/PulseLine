"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import styles from "./estimator.module.css";

/* ------------------------------------------------------------------ types */

type Service = {
  key: string;
  name: string;
  category: string;
  body_part: string | null;
  protocol: string | null;
};

type Catalog = {
  categories: string[];
  services: Service[];
};

type DirectoryCity = { city: string; state: string | null };

type PriceProvider = {
  provider_name: string;
  price: number | null;
  source_url: string | null;
  verification_status?: string | null;
  last_verified_at?: string | null;
};

type EstimateResponse = {
  status: string;
  city: string;
  currency: string;
  estimate: { minimum: number; expected: number; maximum: number; method?: string } | null;
  confidence?: string | null;
  providers_compared?: number;
  providers?: PriceProvider[];
  available_provider_prices?: PriceProvider[];
  message?: string | null;
  insufficient_data_reason?: string | null;
};

type ModelledResponse = {
  status: string;
  summary: { minimum: number; expected: number; maximum: number; method?: string } | null;
  facilities?: { name: string; source_url?: string | null }[];
  benchmark?: { schedule_row?: { procedure_name?: string; source_url?: string | null } | null } | null;
  label_text?: string;
  message?: string | null;
};

type SourceRow = { name: string; url: string | null; price: number | null };

type ReadyResult = {
  kind: "published" | "modelled";
  minimum: number;
  expected: number;
  maximum: number;
  currency: string;
  confidence?: string | null;
  providersCompared?: number;
  method?: string | null;
  sources: SourceRow[];
  extraSources: number;
};

type Stage = "idle" | "fetching" | "ready" | "empty" | "error";

type Selection = {
  state: string;
  city: string;
  treatment: string;
  bodyPart: string;
  serviceKey: string;
};

/* ------------------------------------------------------------------ constants */

const TREATMENTS: { id: string; label: string }[] = [
  { id: "MRI", label: "MRI Scan" },
  { id: "CT", label: "CT Scan" },
  { id: "USG", label: "Ultrasound" },
  { id: "XRAY", label: "X-ray" },
  { id: "PATHOLOGY", label: "Lab / Blood Test" },
];

/**
 * The priced dataset is Bhopal-only today (see the notes on /costs/catalog), and the national
 * directory that carries state labels is imported separately. Until a city appears in that
 * directory we still know which state it belongs to, so the selector is not empty on a fresh
 * install. These are geography labels only — no price is inferred from them.
 */
const CITY_STATE_FALLBACK: Record<string, string> = {
  Bhopal: "Madhya Pradesh",
};

const MAX_SOURCES = 6;

/* ------------------------------------------------------------------ helpers */

const inr = (value: number, currency = "INR") =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: currency || "INR",
    maximumFractionDigits: 0,
  }).format(value);

function addLocation(map: Map<string, Set<string>>, state: string, city: string) {
  const key = state.trim();
  const value = city.trim();
  if (!key || !value) return;
  if (!map.has(key)) map.set(key, new Set());
  map.get(key)!.add(value);
}

function chipClass(stage: Stage) {
  if (stage === "fetching") return `${styles.chip} ${styles.chipBusy}`;
  if (stage === "ready") return `${styles.chip} ${styles.chipReady}`;
  if (stage === "empty") return `${styles.chip} ${styles.chipEmpty}`;
  if (stage === "error") return `${styles.chip} ${styles.chipError}`;
  return styles.chip;
}

function chipLabel(stage: Stage) {
  if (stage === "fetching") return "Fetching…";
  if (stage === "ready") return "API Ready";
  if (stage === "empty") return "No data";
  if (stage === "error") return "Error";
  return "Idle";
}

/* ------------------------------------------------------------------ component */

export default function MobileEstimatorPage() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [locations, setLocations] = useState<Map<string, Set<string>>>(new Map());
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [stage, setStage] = useState<Stage>("idle");
  const [result, setResult] = useState<ReadyResult | null>(null);
  const [emptyMessage, setEmptyMessage] = useState<string | null>(null);
  const [availablePrices, setAvailablePrices] = useState<SourceRow[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [stateName, setStateName] = useState("");
  const [cityName, setCityName] = useState("");
  const [treatment, setTreatment] = useState("MRI");
  const [bodyPart, setBodyPart] = useState("");
  const [serviceKey, setServiceKey] = useState("");

  const initialised = useRef(false);
  const requestId = useRef(0);

  /* ---------------------------------------------------------------- load */
  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [catalogData, directoryCities, pricedCities] = await Promise.all([
          api<Catalog>("/costs/catalog", { auth: false }),
          api<{ cities: DirectoryCity[] }>("/hospitals/search/cities?limit=1000", { auth: false }).catch(
            () => ({ cities: [] as DirectoryCity[] })
          ),
          // /costs/provider-records caps its page size at 100; the priced dataset is far smaller.
          api<{ results: { city: string | null }[] }>("/costs/provider-records?limit=100", {
            auth: false,
          }).catch(() => ({ results: [] as { city: string | null }[] })),
        ]);
        if (cancelled) return;

        const map = new Map<string, Set<string>>();
        const stateByCity = new Map<string, string>();
        directoryCities.cities.forEach((entry) => {
          if (!entry?.city) return;
          const state = (entry.state || CITY_STATE_FALLBACK[entry.city] || "").trim();
          if (!state) return;
          stateByCity.set(entry.city.trim().toLowerCase(), state);
          addLocation(map, state, entry.city);
        });
        pricedCities.results.forEach((entry) => {
          const city = (entry?.city || "").trim();
          if (!city) return;
          const state =
            stateByCity.get(city.toLowerCase()) || CITY_STATE_FALLBACK[city] || "";
          if (state) addLocation(map, state, city);
        });

        setCatalog(catalogData);
        setLocations(map);
      } catch (err) {
        if (cancelled) return;
        setLoadError(
          err instanceof ApiError ? err.message : "Could not reach the PulseLine price API."
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  /* ---------------------------------------------------------------- derived */
  const stateOptions = useMemo(() => Array.from(locations.keys()).sort(), [locations]);

  const cityOptions = useMemo(() => {
    if (!stateName) return [];
    return Array.from(locations.get(stateName) || []).sort();
  }, [locations, stateName]);

  const availableTreatments = useMemo(() => {
    if (!catalog) return [];
    const present = new Set(catalog.categories || []);
    const list = TREATMENTS.filter((item) => present.has(item.id));
    return list.length ? list : TREATMENTS;
  }, [catalog]);

  const servicesForCategory = useMemo(
    () => (catalog?.services || []).filter((service) => service.category === treatment),
    [catalog, treatment]
  );

  const bodyPartOptions = useMemo(() => {
    const parts: string[] = [];
    servicesForCategory.forEach((service) => {
      const part = service.body_part || "Other";
      if (!parts.includes(part)) parts.push(part);
    });
    return parts;
  }, [servicesForCategory]);

  const protocolOptions = useMemo(() => {
    if (!bodyPart) return [];
    return servicesForCategory.filter((service) => (service.body_part || "Other") === bodyPart);
  }, [servicesForCategory, bodyPart]);

  /* Keep the dependent selects valid whenever the data or a parent select changes. */
  useEffect(() => {
    if (!catalog || initialised.current) return;
    initialised.current = true;
    const preferredState =
      stateOptions.find((item) => item === "Madhya Pradesh") || stateOptions[0] || "";
    setStateName(preferredState);
    const cities = preferredState ? Array.from(locations.get(preferredState) || []).sort() : [];
    setCityName(cities[0] || "");
    const firstTreatment =
      availableTreatments.find((item) => item.id === "MRI")?.id || availableTreatments[0]?.id || "";
    setTreatment(firstTreatment);
    const firstService = (catalog.services || []).find((s) => s.category === firstTreatment);
    setBodyPart(firstService?.body_part || "");
    setServiceKey(firstService?.key || "");
  }, [catalog, stateOptions, locations, availableTreatments]);

  useEffect(() => {
    if (!initialised.current) return;
    const cities = stateName ? Array.from(locations.get(stateName) || []).sort() : [];
    setCityName((current) => (cities.includes(current) ? current : cities[0] || ""));
  }, [stateName, locations]);

  useEffect(() => {
    if (!initialised.current) return;
    const parts: string[] = [];
    servicesForCategory.forEach((service) => {
      const part = service.body_part || "Other";
      if (!parts.includes(part)) parts.push(part);
    });
    const nextBody = parts.includes(bodyPart) ? bodyPart : parts[0] || "";
    if (nextBody !== bodyPart) setBodyPart(nextBody);
    const nextService =
      servicesForCategory.find(
        (service) => (service.body_part || "Other") === nextBody && service.key === serviceKey
      ) || servicesForCategory.find((service) => (service.body_part || "Other") === nextBody);
    if (nextService && nextService.key !== serviceKey) setServiceKey(nextService.key);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [treatment, catalog]);

  useEffect(() => {
    if (!initialised.current) return;
    const stillValid = protocolOptions.some((service) => service.key === serviceKey);
    if (!stillValid) setServiceKey(protocolOptions[0]?.key || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bodyPart, protocolOptions]);

  const selectedService = useMemo(
    () => (catalog?.services || []).find((service) => service.key === serviceKey) || null,
    [catalog, serviceKey]
  );

  const treatmentLabel =
    availableTreatments.find((item) => item.id === treatment)?.label || "Treatment";

  /* ---------------------------------------------------------------- actions */
  const calculate = useCallback(async () => {
    if (!serviceKey || !cityName) return;
    const id = requestId.current + 1;
    requestId.current = id;
    setStage("fetching");
    setResult(null);
    setEmptyMessage(null);
    setAvailablePrices([]);
    setError(null);

    try {
      const response = await api<EstimateResponse>("/costs/estimate", {
        method: "POST",
        body: { service_key: serviceKey, city: cityName },
        auth: false,
      });
      if (requestId.current !== id) return;

      if (response.status === "ok" && response.estimate) {
        const providers = response.providers || [];
        setResult({
          kind: "published",
          minimum: response.estimate.minimum,
          expected: response.estimate.expected,
          maximum: response.estimate.maximum,
          currency: response.currency || "INR",
          confidence: response.confidence,
          providersCompared: response.providers_compared ?? providers.length,
          method: response.estimate.method,
          sources: providers.slice(0, MAX_SOURCES).map((provider) => ({
            name: provider.provider_name,
            url: provider.source_url,
            price: provider.price,
          })),
          extraSources: Math.max(0, providers.length - MAX_SOURCES),
        });
        setStage("ready");
        return;
      }

      /* No attributable price for this city: ask for the labelled modell estimate. It is
         reported as modelled, never as a provider quote. */
      const params = new URLSearchParams({ service_key: serviceKey, limit: String(MAX_SOURCES) });
      if (cityName) params.set("city", cityName);
      if (stateName) params.set("state", stateName);
      let modelled: ModelledResponse | null = null;
      try {
        modelled = await api<ModelledResponse>(`/costs/modelled?${params.toString()}`, {
          auth: false,
        });
      } catch {
        modelled = null;
      }
      if (requestId.current !== id) return;

      if (modelled?.summary) {
        const schedule = modelled.benchmark?.schedule_row;
        const sources: SourceRow[] = [];
        if (schedule?.source_url) {
          sources.push({
            name: schedule.procedure_name || selectedService?.name || "CGHS / PM-JAY schedule",
            url: schedule.source_url,
            price: null,
          });
        }
        (modelled.facilities || []).forEach((facility) => {
          if (facility.source_url && sources.length < MAX_SOURCES) {
            sources.push({ name: facility.name, url: facility.source_url, price: null });
          }
        });
        setResult({
          kind: "modelled",
          minimum: modelled.summary.minimum,
          expected: modelled.summary.expected,
          maximum: modelled.summary.maximum,
          currency: "INR",
          method: modelled.summary.method,
          sources,
          extraSources: 0,
        });
        setStage("ready");
        return;
      }

      const fallbackPrices = (response.available_provider_prices || []).slice(0, MAX_SOURCES);
      setAvailablePrices(
        fallbackPrices.map((provider) => ({
          name: provider.provider_name,
          url: provider.source_url,
          price: provider.price,
        }))
      );
      setEmptyMessage(
        response.message ||
          modelled?.message ||
          response.insufficient_data_reason ||
          `No attributable price for ${selectedService?.name || "this service"} in ${cityName} yet.`
      );
      setStage("empty");
    } catch (err) {
      if (requestId.current !== id) return;
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the price API. Check your connection and try again."
      );
      setStage("error");
    }
  }, [serviceKey, cityName, stateName, selectedService]);

  const reset = useCallback(() => {
    requestId.current += 1;
    setStage("idle");
    setResult(null);
    setEmptyMessage(null);
    setAvailablePrices([]);
    setError(null);
    if (!catalog) return;
    const preferredState = stateOptions.includes("Madhya Pradesh")
      ? "Madhya Pradesh"
      : stateOptions[0] || "";
    const cities = preferredState ? Array.from(locations.get(preferredState) || []).sort() : [];
    const firstTreatment =
      availableTreatments.find((item) => item.id === "MRI")?.id || availableTreatments[0]?.id || "";
    const firstService = (catalog.services || []).find((s) => s.category === firstTreatment);
    setStateName(preferredState);
    setCityName(cities[0] || "");
    setTreatment(firstTreatment);
    setBodyPart(firstService?.body_part || "");
    setServiceKey(firstService?.key || "");
  }, [catalog, stateOptions, locations, availableTreatments]);

  const busy = stage === "fetching";
  const canCalculate = Boolean(serviceKey && cityName) && !busy && !loading;

  /* ---------------------------------------------------------------- render */
  return (
    <main className={styles.page}>
      <div className={styles.orbs} aria-hidden="true">
        <span className={`${styles.orb} ${styles.orbOne}`} />
        <span className={`${styles.orb} ${styles.orbTwo}`} />
      </div>

      <div className={styles.shell}>
        <header className={styles.brand}>
          <span className={styles.brandId}>
            <span className={styles.brandMark} aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M3 12h3l2.2-5.5L11.5 17l2.6-6.4 1.5 3.4H21" />
              </svg>
            </span>
            <span className={styles.brandName}>PulseLine</span>
          </span>
          <Link href="/app" className={styles.backLink}>
            <span aria-hidden="true">←</span> Dashboard
          </Link>
        </header>

        <section className={`${styles.glass} ${styles.card}`} aria-labelledby="estimator-heading">
          <p className={styles.eyebrow}>Cost estimator</p>
          <h1 id="estimator-heading" className={styles.heading}>
            {stateName ? (
              <>
                What will this cost in <span className={styles.headingState}>{stateName}</span>?
              </>
            ) : (
              "What will this cost?"
            )}
          </h1>

          <div className={styles.grid2}>
            <div className={styles.fieldStack}>
              <label className={styles.label} htmlFor="state-select">
                State
              </label>
              <div className={styles.control}>
                <select
                  id="state-select"
                  className={styles.select}
                  value={stateName}
                  onChange={(event) => setStateName(event.target.value)}
                  disabled={loading || stateOptions.length === 0}
                >
                  {stateOptions.length === 0 && <option value="">No states in the API yet</option>}
                  {stateOptions.map((item) => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className={styles.fieldStack}>
              <label className={styles.label} htmlFor="city-select">
                City
              </label>
              <div className={styles.control}>
                <select
                  id="city-select"
                  className={styles.select}
                  value={cityName}
                  onChange={(event) => setCityName(event.target.value)}
                  disabled={loading || cityOptions.length === 0}
                >
                  {cityOptions.length === 0 && <option value="">No cities for this state</option>}
                  {cityOptions.map((item) => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          <div className={styles.inlineField}>
            <span className={styles.inlineIcon} aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                <path d="M3 12h3.5l1.8-4.2 3 9 2-5.4 1.4 3.4H21" />
              </svg>
            </span>
            <label className={styles.inlineLabel} htmlFor="treatment-select">
              Treatment type
            </label>
            <div className={`${styles.control} ${styles.inlineControl}`}>
              <select
                id="treatment-select"
                className={`${styles.select} ${styles.selectCompact}`}
                value={treatment}
                onChange={(event) => setTreatment(event.target.value)}
                disabled={loading || availableTreatments.length === 0}
              >
                {availableTreatments.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className={styles.inlineField}>
            <span className={styles.inlineIcon} aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="7.5" />
                <circle cx="12" cy="12" r="2.4" />
              </svg>
            </span>
            <label className={styles.inlineLabel} htmlFor="bodypart-select">
              Body part
            </label>
            <div className={`${styles.control} ${styles.inlineControl}`}>
              <select
                id="bodypart-select"
                className={`${styles.select} ${styles.selectCompact}`}
                value={bodyPart}
                onChange={(event) => setBodyPart(event.target.value)}
                disabled={loading || bodyPartOptions.length === 0}
              >
                {bodyPartOptions.length === 0 && <option value="">No body parts</option>}
                {bodyPartOptions.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className={styles.inlineField}>
            <span className={styles.inlineIcon} aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                <path d="M8 4h11v14.5A1.5 1.5 0 0 1 17.5 20H8z" />
                <path d="M8 4H5.5A1.5 1.5 0 0 0 4 5.5V20h4" />
                <path d="M11 9h5M11 13h5" />
              </svg>
            </span>
            <label className={styles.inlineLabel} htmlFor="service-select">
              Service type
            </label>
            <div className={`${styles.control} ${styles.inlineControl}`}>
              <select
                id="service-select"
                className={`${styles.select} ${styles.selectCompact}`}
                value={serviceKey}
                onChange={(event) => setServiceKey(event.target.value)}
                disabled={loading || protocolOptions.length === 0}
              >
                {protocolOptions.length === 0 && <option value="">No services</option>}
                {protocolOptions.map((service) => (
                  <option key={service.key} value={service.key}>
                    {service.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className={styles.actions}>
            <button
              type="button"
              className={styles.primary}
              onClick={() => void calculate()}
              disabled={!canCalculate}
            >
              {busy ? "Calculating…" : "Calculate"}
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M4 12h15M13 6l6 6-6 6" />
              </svg>
            </button>
            <button type="button" className={styles.secondary} onClick={reset} disabled={busy}>
              Reset
            </button>
          </div>

          {loadError && (
            <p className={styles.errorNote} role="status">
              {loadError}
            </p>
          )}
        </section>

        <section
          className={`${styles.glass} ${styles.resultCard}`}
          aria-labelledby="result-heading"
          aria-live="polite"
          aria-busy={busy}
        >
          <div className={styles.resultHead}>
            <h2 id="result-heading" className={styles.resultTitle}>
              Result
            </h2>
            <span className={chipClass(stage)}>
              <span className={styles.chipDot} aria-hidden="true" />
              {chipLabel(stage)}
            </span>
          </div>

          {(stage === "idle" || stage === "fetching") && (
            <p className={styles.srOnly}>
              {stage === "fetching" ? "Fetching the estimate from PulseLine" : "No estimate yet"}
            </p>
          )}

          {(stage === "idle" || stage === "fetching") && (
            <div className={styles.skeleton} aria-hidden="true">
              <div className={`${styles.skelBar} ${styles.skelBarWide}`} />
              <div className={styles.skelBar} />
              <div className={`${styles.skelBar} ${styles.skelBarShort}`} />
              <div className={styles.skelBar} />
            </div>
          )}

          {stage === "ready" && result && (
            <>
              <dl className={styles.selection}>
                <div className={styles.selectionRow}>
                  <dt className={styles.selectionLabel}>Location</dt>
                  <dd className={styles.selectionValue}>
                    {[cityName, stateName].filter(Boolean).join(", ")}
                  </dd>
                </div>
                <div className={styles.selectionRow}>
                  <dt className={styles.selectionLabel}>Treatment</dt>
                  <dd className={styles.selectionValue}>{treatmentLabel}</dd>
                </div>
                <div className={styles.selectionRow}>
                  <dt className={styles.selectionLabel}>Body part</dt>
                  <dd className={styles.selectionValue}>{bodyPart || "—"}</dd>
                </div>
                <div className={styles.selectionRow}>
                  <dt className={styles.selectionLabel}>Service</dt>
                  <dd className={styles.selectionValue}>{selectedService?.name || "—"}</dd>
                </div>
              </dl>

              <div className={styles.note}>
                <div className={styles.noteHead}>
                  <span className={styles.endpoint}>
                    {result.kind === "published"
                      ? "POST /api/v1/costs/estimate"
                      : "GET /api/v1/costs/modelled"}
                  </span>
                  <span
                    className={
                      result.kind === "published"
                        ? styles.noteBadge
                        : `${styles.noteBadge} ${styles.noteBadgeModelled}`
                    }
                  >
                    {result.kind === "published" ? "published prices" : "modelled estimate"}
                  </span>
                </div>

                <dl className={styles.range}>
                  <div className={styles.rangeItem}>
                    <dt className={styles.rangeLabel}>Minimum</dt>
                    <dd className={styles.rangeValue}>{inr(result.minimum, result.currency)}</dd>
                  </div>
                  <div className={styles.rangeItem}>
                    <dt className={styles.rangeLabel}>Expected</dt>
                    <dd className={styles.rangeValue}>{inr(result.expected, result.currency)}</dd>
                  </div>
                  <div className={styles.rangeItem}>
                    <dt className={styles.rangeLabel}>Maximum</dt>
                    <dd className={styles.rangeValue}>{inr(result.maximum, result.currency)}</dd>
                  </div>
                </dl>

                <p className={styles.meta}>
                  {result.kind === "published"
                    ? `${result.providersCompared ?? result.sources.length} providers compared${
                        result.confidence ? ` · confidence ${result.confidence}` : ""
                      }`
                    : "CGHS/PM-JAY schedule × city tier × facility type — not a provider quote"}
                </p>

                {result.sources.length > 0 && (
                  <p className={styles.sourcesLabel}>Sources</p>
                )}

                {result.sources.length > 0 && (
                  <ul className={styles.sources}>
                    {result.sources.map((source, index) => (
                      <li key={`${source.name}-${index}`} className={styles.sourceItem}>
                        <span className={styles.sourceName}>
                          {source.url ? (
                            <a
                              className={styles.sourceLink}
                              href={source.url}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {source.name}
                            </a>
                          ) : (
                            source.name
                          )}
                        </span>
                        {source.price != null && (
                          <span className={styles.sourcePrice}>{inr(source.price, result.currency)}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {result.extraSources > 0 && (
                  <p className={styles.meta}>+{result.extraSources} more provider records in the API response.</p>
                )}
              </div>
            </>
          )}

          {stage === "empty" && (
            <div className={styles.note}>
              <p className={styles.emptyNote}>{emptyMessage}</p>
              {availablePrices.length > 0 && (
                <ul className={styles.sources}>
                  {availablePrices.map((source, index) => (
                    <li key={`${source.name}-${index}`} className={styles.sourceItem}>
                      <span className={styles.sourceName}>
                        {source.url ? (
                          <a
                            className={styles.sourceLink}
                            href={source.url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {source.name}
                          </a>
                        ) : (
                          source.name
                        )}
                      </span>
                      {source.price != null && (
                        <span className={styles.sourcePrice}>{inr(source.price)}</span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              <p className={styles.meta}>
                Prices shown individually are real records; PulseLine does not turn them into a range
                without enough providers.
              </p>
            </div>
          )}

          {stage === "error" && (
            <div className={styles.note}>
              <p className={styles.errorNote}>{error}</p>
              <button
                type="button"
                className={`${styles.secondary} ${styles.retry}`}
                onClick={() => void calculate()}
                disabled={!canCalculate}
              >
                Try again
              </button>
            </div>
          )}
        </section>

        <p className={styles.footerNote}>
          Preview UI shows no placeholder prices. Every amount is fetched from the live PulseLine API,
          which loads real provider records in production; when a city has no attributable price the
          estimator says so instead of guessing.
        </p>
      </div>
    </main>
  );
}
