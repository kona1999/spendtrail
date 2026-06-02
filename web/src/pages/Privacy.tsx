import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import Brand from "../components/Brand";
import PrivacyPolicy from "../content/PrivacyPolicy";

export default function Privacy() {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-border px-6 py-3 flex items-center justify-between">
        <Brand />
        <Link to="/login" className="btn-ghost text-sm inline-flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" aria-hidden />
          Back
        </Link>
      </header>
      <main className="flex-1 p-6 sm:p-10 flex justify-center">
        <PrivacyPolicy />
      </main>
    </div>
  );
}
