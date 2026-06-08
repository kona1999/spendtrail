import { useMemo, useRef, useState } from "react";
import { Cloud, FileText, Trash2, UploadCloud } from "lucide-react";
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
    const name = file.name.toLowerCase();
    if (!name.endsWith(".pdf") && !name.endsWith(".csv")) {
      ingest.reset();
      window.alert("Only PDF or CSV files are supported. For Apple Card, export a CSV from the Wallet app.");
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
    <div className="-mx-6 -my-6">
      <section className="px-6 py-5 border-b border-border">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">Import pipeline</div>
            <h2 className="mt-1 text-xl font-semibold">Upload a bank statement</h2>
            <div className="metric-rail mt-2">
              <span><strong>{totals.statements}</strong> statements</span>
              <span aria-hidden>·</span>
              <span><strong>{totals.tx.toLocaleString()}</strong> transactions</span>
              <span aria-hidden>·</span>
              <span><strong>{totals.banks}</strong> banks</span>
              <span aria-hidden>·</span>
              <span className="status-chip"><Cloud className="h-3.5 w-3.5" aria-hidden /> synced</span>
            </div>
          </div>
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            disabled={ingest.isPending}
            className="btn-primary"
          >
            <UploadCloud className="h-4 w-4" aria-hidden />
            {ingest.isPending ? "Processing..." : "Select PDF"}
          </button>
        </div>
      </section>

      <section className="workspace-surface">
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
          className={`min-h-[260px] rounded-lg border border-dashed px-8 py-12 text-center cursor-pointer transition-colors ${
            dragging
              ? "border-accent bg-accent/10"
              : "border-border bg-bg/60 hover:border-accent"
          }`}
        >
          <FileText className="mx-auto mb-4 h-10 w-10 text-muted" strokeWidth={1.5} aria-hidden />
          <div className="text-lg font-semibold">
            {ingest.isPending ? (
              <span>Processing statement...</span>
            ) : (
              <span>Drop a PDF or Apple Card CSV here</span>
            )}
          </div>
          <div className="mt-1 text-sm text-muted">or use the upload action above</div>
          {!ingest.isPending && (
            <label
              htmlFor="pdf-upload"
              className="btn-ghost mt-5 cursor-pointer"
              onClick={(e) => e.stopPropagation()}
            >
              <UploadCloud className="h-4 w-4" aria-hidden />
              Select PDF
            </label>
          )}
          <div className="text-xs text-muted mt-5">
            Amex · BofA · Chase · Discover · Citi · Zolve · HDFC · ICICI · SBI
          </div>
          <input
            ref={inputRef}
            id="pdf-upload"
            type="file"
            accept="application/pdf,.pdf,.csv,text/csv"
            className="hidden"
            onChange={onPick}
          />
        </div>

        {pendingDup && (
          <div
            className="mt-4 rounded-lg p-3 text-sm"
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
            className="mt-4 rounded-lg p-3 text-sm"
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
          <div className="mt-4 text-danger text-sm">
            Upload failed: {(ingest.error as Error).message}
          </div>
        )}
      </section>

      <section className="px-6 py-5">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h3 className="font-semibold">Imported statements</h3>
            <p className="mt-1 text-sm text-muted">Processed files stay listed here for audit and cleanup.</p>
          </div>
        </div>
        {q.isLoading ? (
          <div className="text-muted mt-4">Loading...</div>
        ) : q.error ? (
          <div className="text-danger mt-4">
            Failed to load: {(q.error as Error).message}
          </div>
        ) : uploads.length === 0 ? (
          <div className="text-muted text-center py-10">
            No statements yet. Upload a PDF above to get started.
          </div>
        ) : (
          <div className="mt-4 border-t border-border">
            {uploads.map((u: UploadEntry) => (
              <div
                key={u.id}
                className="data-row"
              >
                <div className="min-w-0 flex items-center gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent">
                    <FileText className="h-5 w-5" strokeWidth={1.75} aria-hidden />
                  </div>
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
                    {u.use_azure ? " · synced" : ""}
                  </div>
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
                  <Trash2 className="h-3.5 w-3.5" aria-hidden />
                  {del.isPending && del.variables === u.id
                    ? "Deleting..."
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
