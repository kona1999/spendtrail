import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Tag, AlertCircle, Sparkles, CheckCircle2 } from "lucide-react";
import {
  fetchTaxReport, fetchTaxTransactions, fetchTaxCategories,
  fetchTaxSuggestions, setTaxTag, taxReportExportUrl,
  TaxTransaction, TaxSuggestion,
} from "../lib/api";
import { usePlan } from "../hooks/usePlan";
import { fmtMoney } from "../lib/format";

const CURRENT_YEAR = new Date().getFullYear();
const YEARS = Array.from({ length: 4 }, (_, i) => CURRENT_YEAR - i);

export default function TaxTab() {
  const [year, setYear] = useState(CURRENT_YEAR);
  const { data: planInfo } = usePlan();
  const isPro = planInfo?.plan === "pro";
  const qc = useQueryClient();

  const { data: report } = useQuery({
    queryKey: ["tax-report", year],
    queryFn: () => fetchTaxReport(year),
  });

  const { data: transactions = [], isLoading: txLoading } = useQuery({
    queryKey: ["tax-transactions", year],
    queryFn: () => fetchTaxTransactions(year),
  });

  const { data: categories = [] } = useQuery({
    queryKey: ["tax-categories"],
    queryFn: fetchTaxCategories,
    staleTime: Infinity,
  });

  const { data: suggestions = [] } = useQuery({
    queryKey: ["tax-suggestions", year],
    queryFn: () => fetchTaxSuggestions(year),
  });

  const tagMutation = useMutation({
    mutationFn: ({
      id,
      taxDeductible,
      taxCategory,
    }: {
      id: string;
      taxDeductible: boolean;
      taxCategory: string | null;
    }) => setTaxTag(id, taxDeductible, taxCategory),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tax-report", year] });
      qc.invalidateQueries({ queryKey: ["tax-transactions", year] });
    },
  });

  function handleCategoryChange(tx: TaxTransaction, newCategory: string) {
    tagMutation.mutate({ id: tx.id, taxDeductible: true, taxCategory: newCategory || null });
  }

  return (
    <div className="space-y-6">

      {/* Header row */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h2 className="text-lg font-semibold">Tax-Deductible Expenses</h2>
          <p className="text-sm text-muted">
            Tag transactions as deductible to build your year-end report.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {/* Year picker */}
          <select
            value={year}
            onChange={(e) => setYear(Number(e.target.value))}
            className="text-sm"
          >
            {YEARS.map((y) => (
              <option key={y} value={y}>{y}</option>
            ))}
          </select>

          {/* Export */}
          {isPro ? (
            <a
              href={taxReportExportUrl(year)}
              download
              className="btn-primary inline-flex items-center gap-2 text-sm"
            >
              <FileSpreadsheet className="w-4 h-4" />
              Export Excel
            </a>
          ) : (
            <a
              href={`${import.meta.env.BASE_URL}pricing`}
              className="btn-ghost inline-flex items-center gap-2 text-sm opacity-60"
              title="Upgrade to Pro to export"
            >
              <FileSpreadsheet className="w-4 h-4" />
              Export (Pro)
            </a>
          )}
        </div>
      </div>

      {/* Summary cards */}
      {report && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="card-subtle rounded-xl p-4 col-span-2 sm:col-span-1">
            <p className="text-xs text-muted mb-1">Total Deductible</p>
            <p className="text-2xl font-bold text-accent">{fmtMoney(report.grand_total)}</p>
            <p className="text-xs text-muted mt-0.5">{year}</p>
          </div>
          {report.breakdown.slice(0, 3).map((b) => (
            <div key={b.tax_category} className="card-subtle rounded-xl p-4">
              <p className="text-xs text-muted mb-1 truncate">{b.label}</p>
              <p className="text-xl font-bold">{fmtMoney(b.total)}</p>
              <p className="text-xs text-muted mt-0.5">{b.count} transaction{b.count !== 1 ? "s" : ""}</p>
            </div>
          ))}
        </div>
      )}

      {/* AI Suggestions */}
      {suggestions.length > 0 && (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-accent" />
            <h3 className="text-sm font-semibold">AI Suggestions</h3>
            <span className="text-xs text-muted bg-panel px-2 py-0.5 rounded-full border border-border">
              {suggestions.length} potential deduction{suggestions.length !== 1 ? "s" : ""}
            </span>
          </div>
          <div className="rounded-xl border border-border overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-panel text-left text-muted text-xs uppercase tracking-wide">
                  <th className="px-4 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Description</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                  <th className="px-4 py-2.5">Suggested Category</th>
                  <th className="px-4 py-2.5 text-right">Confidence</th>
                  <th className="px-4 py-2.5 w-8"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {suggestions.map((s: TaxSuggestion) => (
                  <tr key={s.id} className="hover:bg-panel/50 transition-colors">
                    <td className="px-4 py-2.5 text-muted whitespace-nowrap">{s.date}</td>
                    <td className="px-4 py-2.5 max-w-[220px] truncate">{s.description}</td>
                    <td className="px-4 py-2.5 text-right font-medium">{fmtMoney(s.amount)}</td>
                    <td className="px-4 py-2.5 text-xs text-accent">
                      {categories.find((c) => c.id === s.suggested_category)?.label
                        ?? s.suggested_category}
                    </td>
                    <td className="px-4 py-2.5 text-right text-xs text-muted">
                      {Math.round(s.confidence * 100)}%
                    </td>
                    <td className="px-4 py-2.5">
                      <button
                        onClick={() =>
                          tagMutation.mutate({
                            id: s.id,
                            taxDeductible: true,
                            taxCategory: s.suggested_category,
                          })
                        }
                        className="text-accent hover:text-accent/70 transition-colors"
                        title="Accept suggestion"
                        disabled={tagMutation.isPending}
                      >
                        <CheckCircle2 className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted">
            Click <CheckCircle2 className="w-3 h-3 inline" /> to accept a suggestion and add it to your deductible transactions.
          </p>
        </div>
      )}

      {/* How-to hint when no tagged transactions yet */}
      {!txLoading && transactions.length === 0 && suggestions.length === 0 && (
        <div className="rounded-xl border border-border bg-panel/50 p-6 text-center text-muted">
          <Tag className="w-8 h-8 mx-auto mb-3 opacity-40" />
          <p className="font-medium mb-1">No deductible transactions tagged yet</p>
          <p className="text-sm">
            Go to the <a href={`${import.meta.env.BASE_URL}dashboard/transactions`} className="text-accent hover:underline">Transactions</a> tab,
            open any transaction, and mark it as tax-deductible.
          </p>
        </div>
      )}

      {/* Tagged transactions table */}
      {transactions.length > 0 && (
        <div className="rounded-xl border border-border overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border bg-panel text-left text-muted text-xs uppercase tracking-wide">
                <th className="px-4 py-2.5">Date</th>
                <th className="px-4 py-2.5">Description</th>
                <th className="px-4 py-2.5 text-right">Amount</th>
                <th className="px-4 py-2.5">Tax Category</th>
                <th className="px-4 py-2.5 w-8"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {transactions.map((tx) => (
                <tr key={tx.id} className="hover:bg-panel/50 transition-colors">
                  <td className="px-4 py-2.5 text-muted whitespace-nowrap">{tx.date}</td>
                  <td className="px-4 py-2.5 max-w-[240px] truncate">{tx.description}</td>
                  <td className="px-4 py-2.5 text-right font-medium">{fmtMoney(tx.amount)}</td>
                  <td className="px-4 py-2.5">
                    <select
                      value={tx.tax_category ?? ""}
                      onChange={(e) => handleCategoryChange(tx, e.target.value)}
                      className="text-xs py-1"
                      disabled={tagMutation.isPending}
                    >
                      <option value="">— unset —</option>
                      {categories.map((c) => (
                        <option key={c.id} value={c.id}>{c.label}</option>
                      ))}
                    </select>
                  </td>
                  <td className="px-4 py-2.5">
                    <button
                      onClick={() => tagMutation.mutate({ id: tx.id, taxDeductible: false, taxCategory: null })}
                      className="text-muted hover:text-danger transition-colors text-xs"
                      title="Remove tax tag"
                      disabled={tagMutation.isPending}
                    >
                      ✕
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Full breakdown table */}
      {report && report.breakdown.length > 3 && (
        <div>
          <h3 className="text-sm font-semibold mb-3">All Categories</h3>
          <div className="rounded-xl border border-border overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-panel text-left text-muted text-xs uppercase tracking-wide">
                  <th className="px-4 py-2.5">Category</th>
                  <th className="px-4 py-2.5 text-right">Transactions</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {report.breakdown.map((b) => (
                  <tr key={b.tax_category} className="hover:bg-panel/50">
                    <td className="px-4 py-2.5">{b.label}</td>
                    <td className="px-4 py-2.5 text-right text-muted">{b.count}</td>
                    <td className="px-4 py-2.5 text-right font-medium">{fmtMoney(b.total)}</td>
                  </tr>
                ))}
                <tr className="border-t-2 border-border bg-panel font-semibold">
                  <td className="px-4 py-2.5">Total</td>
                  <td className="px-4 py-2.5 text-right text-muted">
                    {report.breakdown.reduce((s, b) => s + b.count, 0)}
                  </td>
                  <td className="px-4 py-2.5 text-right text-accent">{fmtMoney(report.grand_total)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="flex items-start gap-2 text-xs text-muted border border-border rounded-lg p-3">
        <AlertCircle className="w-3.5 h-3.5 mt-0.5 shrink-0 text-amber-400" />
        <span>
          Tax rules vary by jurisdiction. SpendTrail helps you organise your records — consult a
          tax professional for filing advice.
        </span>
      </div>

    </div>
  );
}
