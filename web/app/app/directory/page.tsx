"use client";

import { FormEvent, useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  DataNote,
  EmptyState,
  ErrorNote,
  Input,
  PageHeader,
  Select,
  Skeleton,
  cx,
} from "@/components/ui";
import { FindCareTabs } from "@/components/FindCareTabs";
import { api, ApiError } from "@/lib/api";
import type { DirectoryCities, DirectoryHospital, DirectorySearch, DirectoryStates } from "@/lib/types";

const PAGE_SIZE = 20;

function place(hospital: DirectoryHospital) {
  return [hospital.city, hospital.state, hospital.pincode].filter(Boolean).join(", ");
}

function HospitalCard({ hospital }: { hospital: DirectoryHospital }) {
  const specialties = hospital.specialties.slice(0, 4);
  return (
    <Card as="article" className="flex flex-col p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-[14.5px] font-semibold leading-snug text-ink">{hospital.name}</h3>
          <p className="mt-1 text-[11.5px] text-muted">
            {[hospital.care_type, hospital.hospital_category, hospital.ownership]
              .filter(Boolean)
              .join(" · ") || "Hospital directory listing"}
          </p>
        </div>
        <div className="flex flex-wrap justify-end gap-1.5">
          <Badge tone="neutral" dot>Unverified listing</Badge>
          {hospital.accreditation && <Badge tone="accent">{hospital.accreditation}</Badge>}
        </div>
      </div>

      <p className="mt-3 text-[12px] leading-relaxed text-muted">
        {hospital.address || place(hospital) || "Address not published in the source."}
      </p>

      <div className="mt-3 flex flex-wrap gap-1.5 text-[11.5px]">
        {place(hospital) && (
          <span className="rounded-full border border-line px-2 py-0.5 text-muted">{place(hospital)}</span>
        )}
        {hospital.beds !== null && (
          <span className="rounded-full border border-line px-2 py-0.5 text-muted">
            {hospital.beds} beds (source)
          </span>
        )}
        {hospital.phone && (
          <a href={`tel:${hospital.phone.replace(/\s/g, "")}`}
             className="rounded-full border border-line px-2 py-0.5 text-accent">
            {hospital.phone}
          </a>
        )}
      </div>

      {specialties.length > 0 && (
        <p className="mt-3 text-[11.5px] leading-relaxed text-muted">
          Specialties: {specialties.join(", ")}
          {hospital.specialties.length > specialties.length ? "…" : ""}
        </p>
      )}

      <div className="mt-auto flex flex-wrap items-center gap-3 border-t border-line/70 pt-3.5 text-[12px]">
        <a href={hospital.directions_url} target="_blank" rel="noreferrer"
           className="inline-flex min-h-[40px] items-center rounded-lg bg-accent px-3.5 font-medium text-white hover:bg-accent-deep focus-ring">
          Directions
        </a>
        <a href={hospital.source_url} target="_blank" rel="noreferrer"
           className="text-accent underline-offset-2 hover:underline">
          Source record
        </a>
        <span className="text-[11px] text-muted">{hospital.source_name}</span>
      </div>
    </Card>
  );
}

export default function DirectoryPage() {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [city, setCity] = useState("");
  const [stateName, setStateName] = useState("");
  const [page, setPage] = useState(0);
  const [data, setData] = useState<DirectorySearch | null>(null);
  const [cityData, setCityData] = useState<DirectoryCities | null>(null);
  const [stateData, setStateData] = useState<DirectoryStates | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const requestedState = params.get("state");
    const requestedCity = params.get("city");
    const requestedQuery = params.get("q");
    if (requestedState) setStateName(requestedState);
    if (requestedCity) setCity(requestedCity);
    if (requestedQuery) {
      setQ(requestedQuery);
      setTerm(requestedQuery);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setTerm(q.trim());
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [q]);

  useEffect(() => {
    api<DirectoryCities>("/hospitals/search/cities?limit=1000", { auth: false })
      .then(setCityData)
      .catch(() => setCityData(null));
    api<DirectoryStates>("/hospitals/search/states", { auth: false })
      .then(setStateData)
      .catch(() => setStateData(null));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE),
      offset: String(page * PAGE_SIZE),
    });
    if (term) params.set("q", term);
    if (city) params.set("city", city);
    if (stateName) params.set("state", stateName);
    api<DirectorySearch>(`/hospitals/search?${params.toString()}`, { auth: false })
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load the hospital directory");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [term, city, stateName, page]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setTerm(q.trim());
    setPage(0);
  }

  function chooseCity(next: string) {
    setCity(next === city ? "" : next);
    setPage(0);
  }

  function chooseState(next: string) {
    setStateName(next);
    setCity("");
    setPage(0);
    const url = new URL(window.location.href);
    if (next) url.searchParams.set("state", next);
    else url.searchParams.delete("state");
    window.history.replaceState(window.history.state, "", url.toString());
  }

  const start = data && data.total > 0 ? data.offset + 1 : 0;
  const end = data ? data.offset + data.count : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Find care" }, { label: "National directory" }]}
        eyebrow="Find care"
        title="National hospital directory"
        description={
          cityData
            ? `${cityData.total_hospitals.toLocaleString("en-IN")} directory listings across ${cityData.total_cities.toLocaleString("en-IN")} cities and districts, ingested from the AIKosh/NIHFW national hospital directory.`
            : "Search the ingested national hospital directory by hospital name, city, district, state or pincode."
        }
      />

      <FindCareTabs />

      <Card className="p-5">
        <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row">
          <label htmlFor="directory-q" className="sr-only">Search the hospital directory</label>
          <Input
            id="directory-q"
            type="search"
            value={q}
            onChange={(event) => setQ(event.target.value)}
            placeholder="Hospital name, city, district, state or pincode — e.g. Bhopal or 462001"
            className="h-11 flex-1"
            autoComplete="off"
          />
          <Button type="submit" className="h-11 sm:w-auto">Search</Button>
        </form>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="directory-state" className="text-[11px] font-medium uppercase tracking-[0.08em] text-muted">
              State / UT
            </label>
            <Select
              id="directory-state"
              value={stateName}
              onChange={(event) => chooseState(event.target.value)}
              className="mt-1.5 h-10 w-full"
            >
              <option value="">Every state</option>
              {(stateData?.states || []).map((item) => (
                <option key={item.state} value={item.state}>
                  {item.state} · {item.hospitals.toLocaleString("en-IN")} listings
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label htmlFor="directory-city" className="text-[11px] font-medium uppercase tracking-[0.08em] text-muted">
              City / district
            </label>
            <Select
              id="directory-city"
              value={city}
              onChange={(event) => chooseCity(event.target.value)}
              className="mt-1.5 h-10 w-full"
            >
              <option value="">Every city</option>
              {(cityData?.cities || [])
                .filter((item) => !stateName || (item.state || "").toLowerCase() === stateName.toLowerCase())
                .map((item) => (
                  <option key={`${item.city}-${item.state}`} value={item.city ?? ""}>
                    {item.city} · {item.hospitals.toLocaleString("en-IN")} listings
                  </option>
                ))}
            </Select>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[11px] font-medium uppercase tracking-[0.08em] text-muted">
            Cities
          </span>
          <button
            type="button"
            onClick={() => chooseCity("")}
            className={cx(
              "inline-flex min-h-[32px] items-center rounded-full border px-3 py-1 text-[11.5px] transition-colors",
              city ? "border-line text-muted hover:text-ink" : "border-accent/25 bg-accent-soft text-accent-deep"
            )}
          >
            All cities
          </button>
          {cityData && cityData.cities.length > 12 && (
            <span className="text-[11px] text-muted">+{(cityData.cities.length - 12).toLocaleString("en-IN")} more in the city menu</span>
          )}
          {(cityData?.cities || []).slice(0, 12).map((item) => (
            <button
              key={`${item.city}-${item.state}`}
              type="button"
              onClick={() => chooseCity(item.city)}
              className={cx(
                "inline-flex min-h-[32px] items-center rounded-full border px-3 py-1 text-[11.5px] transition-colors",
                city.toLowerCase() === item.city.toLowerCase()
                  ? "border-accent/25 bg-accent-soft text-accent-deep"
                  : "border-line text-muted hover:text-ink"
              )}
              title={`${item.hospitals} directory listings`}
            >
              {item.city}
            </button>
          ))}
        </div>

        <ErrorNote message={error} />
        <div className="mt-4">
          <DataNote>
            {data?.note ||
              "Directory rows are reproduced from the cited source. A listing is not a price quote, quality ranking or availability check."}
          </DataNote>
        </div>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[12px] text-muted">
          {loading
            ? "Searching…"
            : data
            ? data.total === 0
              ? "No directory listings matched."
              : `Showing ${start.toLocaleString("en-IN")}–${end.toLocaleString("en-IN")} of ${data.total.toLocaleString("en-IN")}`
            : "No results"}
          {city ? ` in ${city}` : stateName ? ` in ${stateName}` : ""}
          {term ? ` for “${term}”` : ""}
        </p>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" disabled={page === 0 || loading}
                  onClick={() => setPage((value) => Math.max(0, value - 1))}>
            Previous
          </Button>
          <Button variant="secondary" size="sm" disabled={!data?.has_more || loading}
                  onClick={() => setPage((value) => value + 1)}>
            Next
          </Button>
        </div>
      </div>

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2">
          {[0, 1, 2, 3].map((index) => (
            <Card key={index} className="p-5">
              <Skeleton className="h-5 w-48" />
              <Skeleton className="mt-3 h-3 w-full" />
              <Skeleton className="mt-2 h-3 w-2/3" />
            </Card>
          ))}
        </div>
      ) : data && data.results.length > 0 ? (
        <div className="grid gap-4 md:grid-cols-2">
          {data.results.map((hospital) => <HospitalCard key={hospital.id} hospital={hospital} />)}
        </div>
      ) : (
        <EmptyState
          title="Nothing matched"
          body="Try a shorter city or hospital name, or clear the city chip. If every search is empty, the national directory ingestion has not been run against this database yet — the table exists, but it holds no rows."
        />
      )}

      <Card className="p-4 sm:p-5">
        <h3 className="text-[13.5px] font-semibold text-ink">What this directory is — and is not</h3>
        <p className="mt-2 max-w-3xl text-[12px] leading-relaxed text-muted">
          These rows come from the AIKosh/NIHFW National Hospital Directory, as published. PulseLine
          has not verified that each facility is currently operating, that its contact details are
          current, or that it offers a particular service. Coordinates can be misplaced in the
          source and are kept as published rather than silently corrected. Price comparison remains
          limited to Bhopal providers with attributable published prices.
        </p>
      </Card>
    </div>
  );
}
