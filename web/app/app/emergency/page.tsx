"use client";

import { useEffect, useState } from "react";
import { Badge, Card, DataNote, Field, PageHeader, Select, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import type { Provider } from "@/lib/types";

type Guidance = {
  numbers: { label: string; number: string; note: string }[];
  steps: string[];
  limits: string[];
};

export default function EmergencyPage() {
  const [guidance, setGuidance] = useState<Guidance | null>(null);
  const [facilities, setFacilities] = useState<Provider[]>([]);
  const [locality, setLocality] = useState("Saket Nagar");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    api<Guidance>("/emergency/guidance", { auth: false })
      .then(setGuidance)
      .catch(() => {
        setGuidance(null);
        setLoadError("Could not load emergency guidance from the server. Call 108 or 112 directly if urgent.");
      });
  }, []);

  useEffect(() => {
    setLoading(true);
    api<{ facilities: Provider[] }>(`/emergency/nearby?locality=${encodeURIComponent(locality)}`, { auth: false })
      .then((data) => {
        setFacilities(data.facilities);
        setLoadError(null);
      })
      .catch(() => {
        setFacilities([]);
        setLoadError("Could not load nearby emergency facilities. Call 108 or 112 directly.");
      })
      .finally(() => setLoading(false));
  }, [locality]);

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Support" }, { label: "Emergency" }]}
        eyebrow="Support"
        title="If this is an emergency, call first"
        description="PulseLine has no live bed, ICU or ambulance feed. It will never tell you a hospital has a free bed."
      />

      <div className="grid gap-3 sm:grid-cols-3">
        {(guidance?.numbers || [
          { label: "Ambulance", number: "108", note: "Free emergency ambulance in Madhya Pradesh" },
          { label: "Emergency helpline", number: "112", note: "Police, fire and medical response" },
          { label: "Tele-MANAS", number: "14416", note: "Government mental health support" },
        ]).map((item) => (
          <a key={item.number} href={`tel:${item.number}`}
             className="rounded-xl border border-alert/30 bg-alert-soft p-4 transition-colors hover:bg-[#f9dfe2] focus-ring">
            <p className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-alert">{item.label}</p>
            <p className="tabular mt-1 font-display text-[30px] font-semibold leading-none text-alert">{item.number}</p>
            <p className="mt-1 text-[11px] leading-relaxed text-[#881337]">{item.note}</p>
          </a>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-[1fr_1.2fr]">
        <Card className="p-4 sm:p-5">
          <h2 className="text-[13.5px] font-semibold text-ink">What to do right now</h2>
          <ol className="mt-3 space-y-2.5">
            {(guidance?.steps || []).map((step, index) => (
              <li key={step} className="flex gap-2.5 text-[12.5px] leading-relaxed text-muted">
                <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent text-[10px] font-semibold text-white">
                  {index + 1}
                </span>
                {step}
              </li>
            ))}
          </ol>
          <div className="mt-4">
            <DataNote tone="warn">
              Bed and ICU availability is not available in this release. Call the facility or 108 to confirm
              before travelling.
            </DataNote>
          </div>
        </Card>

        <Card className="p-4 sm:p-5">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <h2 className="text-[13.5px] font-semibold text-ink">Emergency-capable facilities on record</h2>
            <div className="w-[170px]">
              <Field label="From" htmlFor="locality">
                <Select id="locality" value={locality} onChange={(event) => setLocality(event.target.value)}>
                  {["Saket Nagar", "Fatehgarh", "MP Nagar", "TT Nagar", "Arera Colony", "Bairagarh"].map((name) => (
                    <option key={name} value={name}>{name}</option>
                  ))}
                </Select>
              </Field>
            </div>
          </div>

          {loadError && (
            <p role="alert" className="mt-3 rounded-xl border border-alert/25 bg-alert-soft px-3.5 py-2.5 text-[12.5px] text-alert">
              {loadError}
            </p>
          )}

          {loading ? (
            <div className="mt-4 space-y-2">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          ) : (
            <ul className="mt-3 divide-y divide-line">
              {facilities.map((facility) => (
                <li key={facility.id} className="flex items-start justify-between gap-3 py-3">
                  <div>
                    <p className="text-[13px] font-semibold text-ink">{facility.name}</p>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
                      {facility.address || `${facility.locality || "India"} · address not verified`}
                      {facility.distance_km !== null ? ` · ≈ ${facility.distance_km} km` : ""}
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      <Badge tone="neutral" dot>Unverified directory entry</Badge>
                      {facility.phone && (
                        <a
                          href={`tel:${facility.phone.replace(/[^+\d]/g, "")}`}
                          className="inline-flex min-h-[28px] items-center rounded-full border border-accent/30 bg-accent-soft px-2.5 text-[11px] font-semibold text-accent-deep hover:bg-mint-soft focus-ring"
                        >
                          Call {facility.phone}
                        </a>
                      )}
                    </div>
                  </div>
                  <a href={facility.directions_url} target="_blank" rel="noreferrer"
                     className="inline-flex min-h-[44px] shrink-0 items-center rounded-lg border border-line px-3 text-[11.5px] text-accent hover:bg-canvas focus-ring">
                    Directions
                  </a>
                </li>
              ))}
              {facilities.length === 0 && (
                <li className="py-4 text-[12px] text-muted">
                  No facility with a recorded emergency capability near this locality. Call 108.
                </li>
              )}
            </ul>
          )}

          <div className="mt-4 space-y-2">
            {(guidance?.limits || []).map((limit) => (
              <p key={limit} className="text-[11px] leading-relaxed text-muted">{limit}</p>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
