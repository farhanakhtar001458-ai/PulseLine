"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Badge,
  Button,
  Card,
  DataNote,
  EmptyState,
  ErrorNote,
  Field,
  PageHeader,
  Select,
  Skeleton,
  Textarea,
  cx,
  dateShort,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";

type ReportRow = { id: string; filename: string; status: string; created_at: string; ocr_engine: string | null };
type Value = {
  test: string;
  value: number;
  unit: string;
  reference_low: number | null;
  reference_high: number | null;
  flag: string;
};
type ReportDetail = {
  report: ReportRow;
  file_available?: boolean;
  message?: string | null;
  processing?: boolean;
  poll_after_seconds?: number | null;
  next_step?: string | null;
  extraction: {
    values: Value[];
    text_excerpt: string | null;
    engine: string | null;
    summary_en: string | null;
    summary_hi: string | null;
    flags: Record<string, unknown> | null;
  } | null;
};

const MAX_REPORT_BYTES = 10 * 1024 * 1024;
// The upload answers as soon as the bytes are stored; the OCR result arrives by polling.
const POLL_INTERVAL_MS = 2500;
const POLL_MAX_ATTEMPTS = 48;
const READING_COPY = "Report saved. Reading the printed values now — a photo can take 10–40 seconds.";
const MISSING_FILE_COPY =
  "The server restarted and removed its local copy of this file. The database entry is still here, but the original must be uploaded again. You can remove this old entry below.";

const flagTone: Record<string, "accent" | "alert" | "neutral"> = {
  within_range: "accent",
  above_range: "alert",
  below_range: "alert",
  unknown: "neutral",
};

export default function ReportsPage() {
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [language, setLanguage] = useState("en");
  const [summaryLang, setSummaryLang] = useState<"en" | "hi">("en");
  const [manualText, setManualText] = useState("");
  // "reading" = the upload returned and we are waiting for the OCR result by polling.
  const [reading, setReading] = useState(false);
  const selectedRef = useRef<string | null>(null);
  const readingRef = useRef(false);

  const loadReports = useCallback(async (openLatest = true) => {
    setListError(null);
    try {
      const data = await api<{ reports: ReportRow[] }>("/reports");
      setReports(data.reports);
      if (openLatest && data.reports[0]) await openReport(data.reports[0].id);
    } catch (err) {
      setListError(err instanceof ApiError ? err.message : "Could not load your reports.");
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void loadReports();
  }, [loadReports]);

  async function openReport(id: string) {
    selectedRef.current = id;
    try {
      const data = await api<ReportDetail>(`/reports/${id}`);
      if (selectedRef.current === id) setDetail(data);
    } catch (err) {
      setListError(err instanceof ApiError ? err.message : "Could not open the report");
    }
  }

  /**
   * The upload no longer waits for the OCR engine, so the values arrive later. Poll the report
   * until it settles; a 502 while the backend restarts is retried instead of being reported as
   * a failed upload, because the file is already stored on the server.
   */
  async function waitForReading(reportId: string) {
    if (readingRef.current) return;
    readingRef.current = true;
    setReading(true);
    setNotice(READING_COPY);
    try {
      for (let attempt = 0; attempt < POLL_MAX_ATTEMPTS; attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS));
        let data: ReportDetail;
        try {
          data = await api<ReportDetail>(`/reports/${reportId}`);
        } catch (err) {
          const retryable = err instanceof ApiError
            ? err.code === "backend_unavailable" || err.code === "network_error"
            : true;
          if (retryable) continue;
          setError(err instanceof ApiError ? err.message : "Could not read the report status.");
          return;
        }
        if (selectedRef.current === reportId) setDetail(data);
        if (data.processing) continue;

        await loadReports(false);
        if (data.report.status === "processed") {
          setNotice("Report processed. Verify every extracted value against the original file.");
        } else if (data.report.status === "needs_manual_text") {
          setNotice(data.message || "The document could not be read automatically. Enter the printed values below.");
        } else if (data.report.status === "file_missing") {
          setError(data.message || "The stored file is no longer available. Please upload it again.");
        }
        return;
      }
      setNotice(
        "This scan is taking longer than usual. Your file is saved — reopen the report in a few minutes, or type the printed values below."
      );
    } finally {
      readingRef.current = false;
      setReading(false);
    }
  }

  async function upload(file: File) {
    setError(null);
    setNotice(null);
    if (file.size > MAX_REPORT_BYTES) {
      setError("That file is larger than 10 MB. Please choose a smaller PDF, JPG or PNG.");
      return;
    }
    setUploading(true);
    const form = new FormData();
    form.append("file", file);
    let reportId: string | undefined;
    try {
      const result = await api<{
        report: ReportRow;
        status: string;
        message?: string;
        report_id?: string;
      }>(`/reports/upload?language=${language}`, { method: "POST", body: form });
      reportId = result.report?.id || result.report_id;
      if (!reportId) throw new ApiError(0, { code: "no_report_id", message: "Upload failed" });
      selectedRef.current = reportId;
      await loadReports(false);
    } catch (err) {
      const unavailable = err instanceof ApiError && err.code === "backend_unavailable";
      setError(
        unavailable
          ? "The upload did not confirm. The server was waking up — your reports are being refreshed in case the file was saved."
          : err instanceof ApiError
          ? err.message
          : "Upload failed"
      );
      // The row is committed before OCR starts, so a lost response can still leave a saved file.
      // Refreshing is the honest way to show it instead of asking for the same file twice.
      if (unavailable) await loadReports(false);
      return;
    } finally {
      setUploading(false);
    }
    if (reportId) await waitForReading(reportId);
  }

  async function submitManual() {
    if (!detail) return;
    setError(null);
    try {
      await api(`/reports/${detail.report.id}/extract-text`, {
        method: "POST",
        body: { text: manualText, language: summaryLang },
      });
      setManualText("");
      await openReport(detail.report.id);
      await loadReports(false);
      setNotice("Values captured from your typed report. Always compare with the original.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not read those values");
    }
  }

  async function reread() {
    if (!detail || reading) return;
    const reportId = detail.report.id;
    setError(null);
    setNotice(null);
    try {
      const result = await api<{ status?: string; message?: string }>(
        `/reports/${reportId}/process`,
        { method: "POST" }
      );
      if (result.status === "processing") await waitForReading(reportId);
      else await openReport(reportId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not read that file again");
    }
  }

  function missingFileDetail(message: string) {
    setError(MISSING_FILE_COPY);
    setDetail((previous) => previous
      ? { ...previous, file_available: false, message }
      : previous);
  }

  async function regenerateSummary() {
    if (!detail) return;
    setError(null);
    try {
      const result = await api<{ status?: string; message?: string }>(
        `/reports/${detail.report.id}/summarize`,
        { method: "POST", body: { language: summaryLang } }
      );
      if (result.status === "file_missing") {
        setError(result.message || "The stored file is no longer available. Please upload it again.");
      }
      await openReport(detail.report.id);
      if (result.status === "processing") await waitForReading(detail.report.id);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Could not regenerate the summary";
      if (/stored file is missing/i.test(message)) missingFileDetail(message);
      else setError(message);
    }
  }

  async function removeReport(id: string) {
    setError(null);
    try {
      await api(`/reports/${id}`, { method: "DELETE" });
      if (detail?.report.id === id) setDetail(null);
      await loadReports();
      setNotice("Old report entry removed. Upload the file again if you still need it.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not remove the report entry");
    }
  }

  async function download() {
    if (!detail) return;
    try {
      const token = await api<{ token: string }>(`/reports/${detail.report.id}/download-token`);
      window.open(
        `/api/v1/reports/${detail.report.id}/download?token=${token.token}`,
        "_blank",
        "noopener,noreferrer"
      );
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Download link failed";
      if (/stored file is missing|no longer available/i.test(message)) missingFileDetail(message);
      else setError(message);
    }
  }

  const values = detail?.extraction?.values || [];
  const summary = summaryLang === "hi" ? detail?.extraction?.summary_hi : detail?.extraction?.summary_en;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "My health" }, { label: "Medical reports" }]}
        eyebrow="My health"
        title="Medical reports"
        description="Values are extracted with their printed units and reference ranges. Nothing here is a diagnosis, and OCR can misread digits — always check against the original."
      />

      <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
        <div className="space-y-4">
          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Upload a report</h2>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
              PDF with a text layer works best. JPG/PNG need an OCR engine on the server; if one is not
              configured you can type the printed values instead.
            </p>
            <div className="mt-3 space-y-3">
              <Field label="Report language" htmlFor="lang">
                <Select id="lang" value={language} onChange={(event) => setLanguage(event.target.value)}>
                  <option value="en">English explanation</option>
                  <option value="hi">हिंदी व्याख्या</option>
                </Select>
              </Field>
              <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-line bg-canvas/50 px-4 py-6 text-center transition-colors hover:border-accent/40">
                <span className="text-[12.5px] font-medium text-ink">
                  {uploading
                    ? "Saving your file…"
                    : reading
                    ? "Reading… scans can take up to a minute"
                    : "Choose a PDF, JPG or PNG"}
                </span>
                <span className="mt-1 text-[11px] text-muted">Private storage · maximum 10 MB</span>
                <input
                  type="file"
                  accept="application/pdf,image/jpeg,image/png"
                  className="sr-only"
                  disabled={uploading || reading}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) void upload(file);
                    event.target.value = "";
                  }}
                />
              </label>
            </div>
            <ErrorNote message={error} />
            {notice && <p className="mt-3 rounded-lg border border-accent/20 bg-accent-soft px-3 py-2 text-[11.5px] leading-relaxed text-accent-deep">{notice}</p>}
          </Card>

          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Your reports</h2>
            {listError && (
              <div className="mt-3 space-y-2">
                <ErrorNote message={listError} />
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setLoading(true);
                    void loadReports();
                  }}
                >
                  Retry
                </Button>
              </div>
            )}
            {loading ? (
              <div className="mt-3 space-y-2">
                <Skeleton className="h-10" />
                <Skeleton className="h-10" />
              </div>
            ) : reports.length === 0 && !listError ? (
              <p className="mt-2 text-[12px] leading-relaxed text-muted">No reports uploaded yet.</p>
            ) : reports.length === 0 ? null : (
              <ul className="mt-2 divide-y divide-line">
                {reports.map((report) => (
                  <li key={report.id} className="flex items-center gap-1">
                    <button
                      onClick={() => openReport(report.id)}
                      className={cx(
                        "flex min-w-0 flex-1 items-center justify-between gap-2 py-2.5 text-left",
                        detail?.report.id === report.id && "text-accent-deep"
                      )}
                    >
                      <div className="min-w-0">
                        <p className="truncate text-[12.5px] font-medium">{report.filename}</p>
                        <p className="text-[11px] text-muted">{dateShort(report.created_at)} · {report.status.replaceAll("_", " ")}</p>
                      </div>
                      <span className="text-[11px] text-muted">open</span>
                    </button>
                    <button
                      onClick={() => {
                        if (window.confirm("Remove this report entry? The stored file is deleted with it.")) {
                          void removeReport(report.id);
                        }
                      }}
                      aria-label={`Remove ${report.filename}`}
                      className="shrink-0 rounded px-2 py-1 text-[11px] text-muted transition-colors hover:text-alert"
                    >
                      remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          {detail ? (
            <>
              <Card className="p-4 sm:p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="font-display text-[17px] font-semibold tracking-[-0.01em] text-ink">{detail.report.filename}</h2>
                    <p className="mt-0.5 text-[11.5px] text-muted">
                      {detail.report.status.replaceAll("_", " ")} ·{" "}
                      {detail.extraction?.engine
                        ? `engine ${detail.extraction.engine}`
                        : "not read automatically"}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="flex rounded-md border border-line p-0.5">
                      {(["en", "hi"] as const).map((code) => (
                        <button key={code} onClick={() => setSummaryLang(code)}
                                className={cx("rounded px-2 py-1 text-[11px]",
                                  summaryLang === code ? "bg-accent text-white" : "text-muted")}>
                          {code === "en" ? "EN" : "हिं"}
                        </button>
                      ))}
                    </div>
                    <Button size="sm" variant="secondary" onClick={download}
                            disabled={detail.file_available === false}>Original</Button>
                  </div>
                </div>

                {detail.file_available === false && (
                  <div className="mt-4 rounded-lg border border-alert/25 bg-alert-soft p-3">
                    <p className="text-[12px] font-medium text-alert">Original file is no longer stored</p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-alert">
                      {detail.message || "The server restarted and removed its local copy. The database entry is still here, but the file must be uploaded again."}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button size="sm" variant="secondary" onClick={() => removeReport(detail.report.id)}>
                        Remove this entry
                      </Button>
                    </div>
                  </div>
                )}

                {detail.processing && (
                  <p className="mt-4 rounded-lg border border-accent/20 bg-accent-soft px-3 py-2 text-[11.5px] leading-relaxed text-accent-deep">
                    {detail.next_step || "Reading this report now. The status updates by itself."}
                  </p>
                )}

                {summary ? (
                  <p className="mt-4 whitespace-pre-wrap rounded-lg border border-line bg-canvas/60 p-3 text-[12.5px] leading-relaxed text-ink">
                    {summary}
                  </p>
                ) : (
                  <div className="mt-4">
                    <Button size="sm" variant="secondary" onClick={regenerateSummary}>
                      Generate {summaryLang === "hi" ? "Hindi" : "English"} summary
                    </Button>
                  </div>
                )}

                {(detail.report.status === "needs_manual_text" || detail.report.status === "file_missing") && (
                  <div className="mt-4 rounded-lg border border-gold/30 bg-gold-soft/60 p-3">
                    <p className="text-[12px] font-medium text-[#8a4b05]">Type the printed values</p>
                    {detail.report.status === "needs_manual_text" && detail.message && (
                      <p className="mt-1 text-[11px] leading-relaxed text-[#8a4b05]">{detail.message}</p>
                    )}
                    <p className="mt-1 text-[11px] leading-relaxed text-[#8a4b05]">
                      One line per test, e.g. <span className="font-mono">Hemoglobin 13.4 g/dL 13.0 - 17.0</span>
                    </p>
                    <Textarea value={manualText} onChange={(event) => setManualText(event.target.value)}
                              className="mt-2 bg-white" placeholder="HbA1c 7.2 % 4.0 - 5.6" />
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button size="sm" onClick={submitManual} disabled={manualText.trim().length < 3}>
                        Read these values
                      </Button>
                      <Button size="sm" variant="secondary" onClick={reread} disabled={reading}>
                        {reading ? "Reading…" : "Read the file again"}
                      </Button>
                    </div>
                  </div>
                )}
              </Card>

              <Card className="overflow-hidden">
                <div className="flex items-center justify-between border-b border-line px-5 py-3">
                  <h3 className="text-[13.5px] font-semibold text-ink">Extracted values</h3>
                  <Badge tone="neutral">{values.length} values</Badge>
                </div>
                {values.length === 0 ? (
                  <div className="p-5">
                    <EmptyState title="No structured values found"
                                body="The text may be formatted unusually. Compare with the original report and type the key values manually." />
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[520px] text-left text-[12.5px]">
                      <thead className="bg-canvas text-[10.5px] uppercase tracking-[0.07em] text-muted">
                        <tr>
                          <th className="px-5 py-2 font-medium">Test</th>
                          <th className="px-3 py-2 font-medium">Value</th>
                          <th className="px-3 py-2 font-medium">Reference</th>
                          <th className="px-3 py-2 font-medium">Flag</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {values.map((value) => (
                          <tr key={`${value.test}-${value.value}`}>
                            <td className="px-5 py-2.5">{value.test}</td>
                            <td className="tabular px-3 py-2.5 font-medium">
                              {value.value} {value.unit}
                            </td>
                            <td className="tabular px-3 py-2.5 text-muted">
                              {value.reference_low !== null && value.reference_high !== null
                                ? `${value.reference_low} – ${value.reference_high}`
                                : "not printed"}
                            </td>
                            <td className="px-3 py-2.5">
                              <Badge tone={flagTone[value.flag] || "neutral"}>{value.flag.replaceAll("_", " ")}</Badge>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <div className="border-t border-line px-5 py-3">
                  <DataNote tone="warn">
                    OCR uncertainty: compare these values with the original document before acting on them. A
                    value outside the reference range is not a diagnosis.
                  </DataNote>
                </div>
              </Card>
            </>
          ) : (
            <>
            <Card className="p-4 sm:p-6">
              <EmptyState
                title="Select or upload a report"
                body="PulseLine will extract test names, values, units and printed reference ranges, then explain them in simple language."
              />
            </Card>
            <Card className="p-4 sm:p-5">
              <h2 className="text-[13.5px] font-semibold text-ink">What happens to a report</h2>
              <ul className="mt-2.5 space-y-2 text-[12px] leading-relaxed text-muted">
                <li className="flex gap-2">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-accent" />
                  The file is stored against your account — never shared with a provider, directory or research partner
                  unless you grant that consent in your profile.
                </li>
                <li className="flex gap-2">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-accent" />
                  Text is extracted with OCR and compared to the reference range printed on the same document. If OCR is
                  unavailable you can type the printed values.
                </li>
                <li className="flex gap-2">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-accent" />
                  Flags (low / normal / high) describe the printed range only. They are not a diagnosis, a severity
                  score or a treatment decision — check the original and ask a clinician.
                </li>
              </ul>
            </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
