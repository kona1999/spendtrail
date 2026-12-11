import { DEMO, DEMO_REPO_URL } from "./mode";

/** Thin strip shown on every page of the static demo build. */
export default function DemoBanner() {
  if (!DEMO) return null;
  return (
    <div className="w-full bg-accent/10 border-b border-accent/30 text-xs sm:text-sm text-text px-4 py-2 text-center">
      <span className="font-semibold">Live demo</span> with made-up sample data. Changes reset when you
      refresh, and PDF upload, bank linking, and Ask AI need the full backend.{" "}
      <a href={DEMO_REPO_URL} target="_blank" rel="noreferrer" className="text-accent underline whitespace-nowrap">
        View the code →
      </a>
    </div>
  );
}
