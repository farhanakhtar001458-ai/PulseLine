"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Badge, Card, EmptyState, ErrorNote, Input, Notice, PageHeader, Skeleton } from "@/components/ui";
import { FindCareTabs } from "@/components/FindCareTabs";
import { api, ApiError } from "@/lib/api";
import type { Catalog } from "@/lib/types";

/**
 * Specialities is a discovery surface over the same two sources the rest of Find Care uses:
 *  - catalog.specialities → how many directory facilities are tagged with each speciality
 *  - catalog.services     → the priced tests/procedures grouped by department
 * Nothing here is inferred: counts are the facility tags we hold, and every service links to
 * the estimator with that service pre-selected.
 */
export default function SpecialitiesPage() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    api<Catalog>("/costs/catalog", { auth: false })
      .then(setCatalog)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load the service catalogue"))
      .finally(() => setLoading(false));
  }, []);

  const specialities = useMemo(() => {
    const rows = [...(catalog?.specialities ?? [])].sort((a, b) => b.facilities - a.facilities);
    const needle = query.trim().toLowerCase();
    return needle ? rows.filter((row) => row.speciality.toLowerCase().includes(needle)) : rows;
  }, [catalog, query]);

  const departments = useMemo(() => {
    const groups = new Map<string, { key: string; name: string; category: string }[]>();
    for (const service of catalog?.services ?? []) {
      const department = service.department || service.category || "General";
      const list = groups.get(department) ?? [];
      if (!list.some((item) => item.key === service.key)) {
        list.push({ key: service.key, name: service.name, category: service.category });
      }
      groups.set(department, list);
    }
    const needle = query.trim().toLowerCase();
    return [...groups.entries()]
      .filter(([department]) => !needle || department.toLowerCase().includes(needle))
      .sort((a, b) => b[1].length - a[1].length)
      .slice(0, 8);
  }, [catalog, query]);

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Find care" }, { label: "Specialities" }]}
        eyebrow="Find care"
        title="Specialities and services"
        description="Browse what facilities are tagged for, then jump straight to a price estimate or a directory search. Facility counts are directory tags, not verified capability claims."
      />

      <FindCareTabs />

      <div className="mb-4 flex flex-col gap-2.5 sm:flex-row sm:items-center">
        <div className="w-full sm:max-w-sm">
          <label htmlFor="speciality-q" className="sr-only">Filter specialities</label>
          <Input
            id="speciality-q"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Filter — cardiology, orthopaedics, MRI…"
            autoComplete="off"
          />
        </div>
        <p className="text-[12px] text-muted">
          {catalog ? `${catalog.specialities?.length ?? 0} speciality tags · ${catalog.services.length} priced services` : "Loading catalogue…"}
        </p>
      </div>

      <ErrorNote message={error} />

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-24 w-full" />
          ))}
        </div>
      ) : (
        <>
          <section aria-labelledby="speciality-list">
            <h2 id="speciality-list" className="mb-2.5 font-display text-[17px] font-semibold text-ink">
              Specialities in the directory
            </h2>
            {specialities.length === 0 && !query.trim() ? (
              <Notice tone="neutral" title="No speciality tags in this deployment yet">
                Speciality tags come from the ingested national hospital directory, which is empty in this
                database. The department list below is built from the priced service catalogue and is unaffected.
              </Notice>
            ) : specialities.length === 0 ? (
              <EmptyState
                title="No speciality matched"
                body="Try a shorter term. Speciality tags come from the ingested national hospital directory; centres without tags are still searchable by name."
              />
            ) : (
              <ul className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {specialities.map((row) => (
                  <li key={row.speciality}>
                    <Card className="flex h-full flex-col p-3.5">
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-[13.5px] font-semibold leading-snug text-ink">{row.speciality}</p>
                        <Badge tone="neutral">{row.facilities.toLocaleString("en-IN")}</Badge>
                      </div>
                      <p className="mt-1 text-[11px] text-muted">directory facilities tagged</p>
                      <div className="mt-auto flex flex-wrap gap-1.5 pt-2.5">
                        <Link
                          href={`/app/directory?q=${encodeURIComponent(row.speciality)}`}
                          className="rounded-md border border-line px-2 py-1 text-[11.5px] font-medium text-ink hover:border-accent/40 hover:text-accent-deep focus-ring"
                        >
                          View centres
                        </Link>
                        <Link
                          href={`/app/estimator?q=${encodeURIComponent(row.speciality)}`}
                          className="rounded-md border border-line px-2 py-1 text-[11.5px] font-medium text-ink hover:border-accent/40 hover:text-accent-deep focus-ring"
                        >
                          Price a service
                        </Link>
                      </div>
                    </Card>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="department-list" className="mt-6">
            <h2 id="department-list" className="mb-2.5 font-display text-[17px] font-semibold text-ink">
              Services by department
            </h2>
            {departments.length === 0 ? (
              <EmptyState
                title="No department matched"
                body="Clear the filter to see every department with an attributable price record."
              />
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {departments.map(([department, services]) => (
                  <Card key={department} className="p-4">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-[13.5px] font-semibold text-ink">{department}</h3>
                      <span className="text-[11px] text-muted">{services.length} service{services.length === 1 ? "" : "s"}</span>
                    </div>
                    <ul className="mt-2 space-y-1">
                      {services.slice(0, 5).map((service) => (
                        <li key={service.key}>
                          <Link
                            href={`/app/estimator?service=${encodeURIComponent(service.key)}`}
                            className="flex items-center justify-between gap-2 rounded-md px-1.5 py-1 text-[12.5px] text-[#3f5459] hover:bg-canvas hover:text-ink focus-ring"
                          >
                            <span className="truncate">{service.name}</span>
                            <span className="shrink-0 text-[10.5px] text-muted">{service.category}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                    {services.length > 5 && (
                      <Link
                        href={`/app/estimator?q=${encodeURIComponent(department)}`}
                        className="mt-2 inline-flex text-[12px] font-semibold text-accent hover:text-accent-deep focus-ring"
                      >
                        All {services.length} services →
                      </Link>
                    )}
                  </Card>
                ))}
              </div>
            )}
          </section>
        </>
      )}

      <p className="mt-6 rounded-xl border border-line bg-surface px-3.5 py-3 text-[11.5px] leading-relaxed text-muted">
        A speciality tag means the source directory lists it. It is not a verified statement that a facility
        offers that service today, nor a quality ranking.
      </p>
    </div>
  );
}
