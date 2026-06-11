// SpendTrail Privacy Policy content (T012).
// Rendered both at the public /privacy route and inside the app's
// Privacy & Data tab.

export const PRIVACY_LAST_UPDATED = "June 10, 2026";
export const PRIVACY_CONTACT_EMAIL = "kvm1806@icloud.com";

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
          <li>
            <span className="text-text">Microsoft Azure</span> — database and
            encrypted file storage. All data is stored in the{" "}
            <span className="text-text">East US</span> region.
          </li>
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
            an Anthropic company.
          </li>
          <li>
            <span className="text-text">Zerion</span> — if you connect a crypto
            wallet, only your <em>public</em> wallet address is sent to Zerion to
            look up your token balances. No private keys are ever requested or
            stored.
          </li>
          <li>
            <span className="text-text">Your chosen crypto exchange</span> — if
            you connect an exchange, the API key you provide is used{" "}
            <span className="text-text">read-only</span> to fetch balances. We
            ask you to create a read-only key, and SpendTrail never places
            trades or initiates withdrawals.
          </li>
          <li>
            <span className="text-text">Sentry</span> — anonymized error stack
            traces are sent to Sentry so we can diagnose and fix crashes. We
            scrub financial values (amounts, balances, descriptions, card
            numbers) from logs and error reports before they leave our servers.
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
          Transaction data is retained for{" "}
          <span className="text-text">24 months from its upload date</span>, after
          which it is automatically purged. We keep account, budget, goal and
          account-balance data for as long as your account is active.
        </p>
        <p>
          When you delete your account, all of it — database records, uploaded
          statements, and your login identity — is permanently erased, usually
          immediately and within 30 days at the latest.
        </p>
      </Section>

      <Section title="Your rights">
        <p>
          Under the GDPR and similar laws you have the right to access, correct,
          export, and delete your data, and to withdraw consent at any time.
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li>
            <span className="text-text">Access &amp; portability</span> — download
            everything we hold about you as a machine-readable ZIP from the
            Privacy &amp; Data screen, or export transactions and summaries to
            Excel/PDF from the Accounts screen.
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
