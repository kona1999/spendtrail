// SpendTrail Privacy Policy content (T012).
// Rendered both at the public /privacy route and inside the app's
// Privacy & Data tab.

export const PRIVACY_LAST_UPDATED = "June 1, 2026";
export const PRIVACY_CONTACT_EMAIL = "kona.manu123@gmail.com";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-lg font-semibold">{title}</h3>
      <div className="text-sm text-muted leading-relaxed space-y-2">{children}</div>
    </section>
  );
}

export default function PrivacyPolicy() {
  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h2 className="text-2xl font-bold">Privacy Policy</h2>
        <p className="text-xs text-muted mt-1">Last updated: {PRIVACY_LAST_UPDATED}</p>
      </div>

      <Section title="Who we are">
        <p>
          SpendTrail ("we", "us") is a personal-finance dashboard operated by{" "}
          SpendTrail, based in the United States. This policy explains
          what data we collect, why, and the rights you have over it. For any
          privacy question or request, contact us at{" "}
          <span className="text-text">{PRIVACY_CONTACT_EMAIL}</span>.
        </p>
      </Section>

      <Section title="What we collect">
        <ul className="list-disc pl-5 space-y-1">
          <li>
            <span className="text-text">Account data</span> — your email address
            and, optionally, name and mobile number. Authentication is handled by
            Supabase Auth.
          </li>
          <li>
            <span className="text-text">Financial data you provide</span> — bank
            statement PDFs you upload, and the transactions, balances, budgets,
            goals and subscriptions derived from or entered by you.
          </li>
          <li>
            <span className="text-text">AI conversations</span> — questions you
            send to the Ask AI feature and the token counts of each request (used
            for usage limits and cost control).
          </li>
        </ul>
      </Section>

      <Section title="How your data is protected">
        <ul className="list-disc pl-5 space-y-1">
          <li>
            Account and card numbers in your statements are{" "}
            <span className="text-text">masked at parse time</span> — only the
            last four digits are ever stored.
          </li>
          <li>
            Data is encrypted in transit (TLS) and at rest (provider disk
            encryption). Sensitive fields such as mobile numbers are additionally
            encrypted at the application layer.
          </li>
          <li>
            Each user's data is isolated by row-level security — one account can
            never read another's records.
          </li>
        </ul>
      </Section>

      <Section title="Who we share it with">
        <p>
          We do not sell your data. We share the minimum necessary with the
          infrastructure providers that run SpendTrail:
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li><span className="text-text">Supabase</span> — authentication.</li>
          <li><span className="text-text">Microsoft Azure</span> — database and encrypted file storage.</li>
          <li>
            <span className="text-text">Plaid</span> — if you use the bank
            connection feature, your bank login is handled entirely inside
            Plaid's interface. SpendTrail never sees your bank credentials.
            SpendTrail requests the <em>transactions</em> product only — the{" "}
            <em>auth</em> (payment initiation), <em>identity</em>,{" "}
            <em>investments</em>, and <em>liabilities</em> products are never
            requested. SpendTrail cannot initiate payments or transfers on your
            behalf.
          </li>
          <li>
            <span className="text-text">Anthropic</span> — your transaction
            history, category totals, and top merchants are sent to Anthropic's
            Claude API when you use Ask AI. Anthropic does not train on data
            sent through the API.
          </li>
          <li>
            <span className="text-text">Voyage AI</span> — individual
            transaction descriptions are sent to Voyage AI to generate
            embeddings for semantic search (the "Ask AI" feature). Voyage AI is
            Anthropic's recommended embeddings partner.
          </li>
        </ul>
        <p className="mt-2">
          Both Anthropic and Voyage AI are only contacted after you explicitly
          acknowledge the AI data-sharing disclosure the first time you use Ask
          AI. You can withdraw this consent at any time by contacting{" "}
          <span className="text-text">{PRIVACY_CONTACT_EMAIL}</span>.
        </p>
      </Section>

      <Section title="How long we keep it">
        <p>
          We retain your data for as long as your account is active. When you
          delete your account, all of it — database records, uploaded statements,
          and your login identity — is permanently erased, usually immediately and
          within 30 days at the latest.
        </p>
      </Section>

      <Section title="Your rights">
        <p>
          Under the GDPR and similar laws you have the right to access, correct,
          export, and delete your data, and to withdraw consent at any time.
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li>
            <span className="text-text">Access &amp; portability</span> — export
            your transactions and summaries to Excel/PDF from the Accounts screen.
          </li>
          <li>
            <span className="text-text">Erasure</span> — delete your entire
            account and all data from the Privacy &amp; Data screen at any time.
          </li>
          <li>
            For any other request, email {PRIVACY_CONTACT_EMAIL} and we will
            respond within 30 days.
          </li>
        </ul>
      </Section>

      <Section title="Changes to this policy">
        <p>
          We may update this policy as the product evolves. Material changes will
          be announced in-app. Continued use after an update constitutes
          acceptance of the revised policy.
        </p>
      </Section>
    </div>
  );
}
