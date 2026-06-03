import { useMemo, useRef, useState } from "react";
import KpiCard from "../components/KpiCard";
import { IngestResult, UploadEntry } from "../lib/api";
import { useDeleteUpload, useIngestPdf, useUploads } from "../hooks/useUploads";

const BANK_LABEL: Record<string, string> = {
  amex: "American Express",
  bofa: "Bank of America",
  bofa_cc: "Bank of America (Credit Card)",
  chase: "Chase",
  discover: "Discover",
  citi: "Citi",
  zolve: "Zolve",
  hdfc: "HDFC Bank",
  icici: "ICICI Bank",
  sbi: "State Bank of India",
};

function bankLabel(key: string): string {
  return BANK_LABEL[key] ?? key.toUpperCase();
}

function fmtUploadedAt(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

type PendingDup = { file: File; result: IngestResult };

export default function UploadTab() {
  const q = useUploads();
  const ingest = useIngestPdf();
  const del = useDeleteUpload();
  const inputRef = useRef<HTMLInputElement>(null);

  const [dragging, setDragging] = useState(false);
  const [lastResult, setLastResult] = useState<IngestResult | null>(null);
  const [pendingDup, setPendingDup] = useState<PendingDup | null>(null);

  const uploads = q.data ?? [];
  const totals = useMemo(() => {
    const tx = uploads.reduce((s, u) => s + (u.transaction_count ?? 0), 0);
    const banks = new Set(uploads.map((u) => u.bank)).size;
    return { statements: uploads.length, tx, banks };
  }, [uploads]);

  async function handleFile(file: File, overwrite = false) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      ingest.reset();
      // Surface a client-side message via lastResult-less error path.
      window.alert("Only PDF files are supported.");
      return;
    }
    setLastResult(null);
    const result = await ingest.mutateAsync({ file, overwrite });
    if (result.duplicate && !overwrite) {
      setPendingDup({ file, result });
    } else {
      setPendingDup(null);
      setLastResult(result);
    }
  }

  function onPick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) void handleFile(file);
    e.target.value = ""; // allow re-selecting the same file
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void handleFile(file);
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-3">
        <KpiCard label="Statements" value={String(totals.statements)} />
        <KpiCard label="Transactions" value={totals.tx.toLocaleString()} />
        <KpiCard label="Banks" value={String(totals.banks)} />
      </div>

      <section className="panel space-y-3">
        <div className="font-medium">Upload a bank statement</div>
        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`rounded-xl border-2 border-dashed p-10 text-center cursor-pointer transition-colors ${
            dragging
              ? "border-accent bg-accent/10"
              : "border-border hover:border-accent"
          }`}
        >
          <div className="text-3xl mb-2">📄</div>
          <div className="text-sm">
            {ingest.isPending ? (
              <span className="text-muted">Processing…</span>
            ) : (
              <span className="text-muted">Drop a PDF here or</span>
            )}
          </div>
          {!ingest.isPending && (
            <label
              htmlFor="pdf-upload"
              className="btn-primary mt-2 inline-block cursor-pointer"
              onClick={(e) => e.stopPropagation()}
            >
              Select PDF
            </label>
          )}
          <div className="text-xs text-muted mt-2">
            Amex · BofA · Chase · Discover · Citi · Zolve · HDFC · ICICI · SBI
          </div>
          <input
            ref={inputRef}
            id="pdf-upload"
            type="file"
            accept="application/pdf,.pdf"
            className="hidden"
            onChange={onPick}
          />
        </div>

        {pendingDup && (
          <div
            className="rounded-lg p-3 text-sm"
            style={{
              background: "rgba(243,156,18,0.10)",
              border: "1px solid rgba(243,156,18,0.40)",
            }}
          >
            <div className="text-[#f39c12] font-medium">
              Already imported: {bankLabel(pendingDup.result.bank)} ·{" "}
              {pendingDup.result.statement_month}
            </div>
            <div className="text-muted mt-1">
              A statement for this bank and month already exists. Replace it?
            </div>
            <div className="flex gap-2 mt-2">
              <button
                className="btn-primary text-xs"
                disabled={ingest.isPending}
                onClick={() => void handleFile(pendingDup.file, true)}
              >
                {ingest.isPending ? "Replacing…" : "Replace"}
              </button>
              <button
                className="btn-ghost text-xs"
                onClick={() => setPendingDup(null)}
              >
                Keep existing
              </button>
            </div>
          </div>
        )}

        {lastResult && !lastResult.duplicate && (
          <div
            className="rounded-lg p-3 text-sm"
            style={{
              background: "rgba(46,204,113,0.10)",
              border: "1px solid rgba(46,204,113,0.40)",
            }}
          >
            <span className="text-success font-medium">Imported</span>{" "}
            <span className="text-text">
              {bankLabel(lastResult.bank)} · {lastResult.statement_month} ·{" "}
              {lastResult.transactions_count} transactions
            </span>
          </div>
        )}

        {ingest.isError && (
          <div className="text-danger text-sm">
            Upload failed: {(ingest.error as Error).message}
          </div>
        )}
      </section>

      <section className="panel space-y-3">
        <div className="font-medium">Imported statements</div>
        {q.isLoading ? (
          <div className="text-muted">Loading…</div>
        ) : q.error ? (
          <div className="text-danger">
            Failed to load: {(q.error as Error).message}
          </div>
        ) : uploads.length === 0 ? (
          <div className="text-muted text-center py-8">
            No statements yet. Upload a PDF above to get started.
          </div>
        ) : (
          <div className="divide-y divide-border">
            {uploads.map((u: UploadEntry) => (
              <div
                key={u.id}
                className="flex items-center justify-between gap-3 py-3"
              >
                <div className="min-w-0">
                  <div className="font-medium truncate">
                    {bankLabel(u.bank)}{" "}
                    <span className="text-muted font-normal">
                      · {u.statement_month}
                    </span>
                  </div>
                  <div className="text-xs text-muted">
                    {u.transaction_count} transactions · added{" "}
                    {fmtUploadedAt(u.uploaded_at)}
                    {u.use_azure ? " · ☁️ synced" : ""}
                  </div>
                </div>
                <button
                  onClick={() => {
                    if (
                      confirm(
                        `Delete the ${bankLabel(u.bank)} statement for ${u.statement_month}? This removes its transactions.`,
                      )
                    ) {
                      del.mutate(u.id);
                    }
                  }}
                  disabled={del.isPending && del.variables === u.id}
                  className="btn-ghost text-xs text-danger whitespace-nowrap"
                >
                  {del.isPending && del.variables === u.id
                    ? "Deleting…"
                    : "Delete"}
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
