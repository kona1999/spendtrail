import { TrendingUp } from "lucide-react";

/**
 * SpendTrail brand lockup: a finance trend-line glyph in a gradient badge plus
 * the wordmark. `lg` is used on the login screen, `md` in the app header.
 */
export default function Brand({ size = "md", className = "" }: { size?: "md" | "lg"; className?: string }) {
  const lg = size === "lg";
  return (
    <div className={`inline-flex items-center gap-2.5 ${className}`}>
      <span
        className={`grid place-items-center text-white shadow-sm bg-gradient-to-br from-emerald-400 to-blue-500 ${
          lg ? "w-10 h-10 rounded-xl" : "w-8 h-8 rounded-lg"
        }`}
        aria-hidden
      >
        <TrendingUp className={lg ? "w-6 h-6" : "w-5 h-5"} strokeWidth={2.75} />
      </span>
      <span className={`font-extrabold tracking-tight ${lg ? "text-2xl" : "text-xl"}`}>
        Spend<span className="text-accent">Trail</span>
      </span>
    </div>
  );
}
