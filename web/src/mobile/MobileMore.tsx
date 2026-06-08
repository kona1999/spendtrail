import { useState } from "react";
import {
  Receipt,
  Target,
  Scale,
  ArrowRightLeft,
  Waves,
  Repeat,
  HeartPulse,
  Landmark,
  PencilLine,
  Bot,
  ShieldCheck,
  Plug,
  BellRing,
  ChevronRight,
  LogOut,
  type LucideIcon,
} from "lucide-react";
import ThemeToggle from "../components/ThemeToggle";
import CurrencySelect from "../components/CurrencySelect";
import { getCurrencySymbol, setCurrencySymbol } from "../lib/format";

type Item = { key: string; Icon: LucideIcon; label: string; desc: string };

const ITEMS: Item[] = [
  { key: "actions",  Icon: BellRing,       label: "Action Items",         desc: "Credit card due dates & payments"     },
  { key: "tx",       Icon: Receipt,        label: "Transactions",         desc: "Browse & search all transactions"     },
  { key: "budget",   Icon: Target,         label: "Budget",               desc: "Budget vs actual by category"         },
  { key: "503020",   Icon: Scale,          label: "50/30/20",             desc: "Needs, wants & savings split"         },
  { key: "income",   Icon: ArrowRightLeft, label: "Income vs Expenses",   desc: "Earnings against spending over time"  },
  { key: "cashflow", Icon: Waves,          label: "Cash Flow",            desc: "Where your money flows each month"    },
  { key: "subs",     Icon: Repeat,         label: "Subscriptions",        desc: "Recurring bills & subscriptions"      },
  { key: "health",   Icon: HeartPulse,     label: "Financial Health",     desc: "Your overall financial health score"  },
  { key: "money",    Icon: Landmark,       label: "Accounts & Net Worth", desc: "Balances, debts, alerts & exports"    },
  { key: "manual",   Icon: PencilLine,     label: "Manual Entry",         desc: "Add an income or expense by hand"     },
  { key: "connections", Icon: Plug,        label: "Connections",          desc: "Link Splitwise & crypto accounts"     },
  { key: "ai",       Icon: Bot,            label: "Ask AI",               desc: "Chat with Claude about your spending" },
  { key: "privacy",  Icon: ShieldCheck,    label: "Privacy & Data",       desc: "Privacy policy & delete account"      },
];

export default function MobileMore({
  onNavigate,
  onSignOut,
}: {
  onNavigate: (section: string) => void;
  onSignOut: () => void;
}) {
  const [currency, setCurrency] = useState(getCurrencySymbol());

  return (
    <div className="space-y-4 pb-4">
      <h2 className="text-lg font-bold px-1">More</h2>

      {/* Settings */}
      <div className="panel flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="text-sm font-medium text-text">Currency</span>
          <CurrencySelect
            value={currency}
            onChange={(s) => {
              setCurrencySymbol(s);
              setCurrency(s);
            }}
          />
        </div>
        <ThemeToggle />
      </div>

      {/* Feature list */}
      <div className="rounded-xl border border-border overflow-hidden divide-y divide-border bg-panel">
        {ITEMS.map(({ key, Icon, label, desc }) => (
          <button
            key={key}
            onClick={() => onNavigate(key)}
            className="w-full flex items-center gap-3 px-4 py-4 text-left active:bg-accent/5 transition-colors"
          >
            <div className="w-8 h-8 rounded-lg bg-accent/10 flex items-center justify-center shrink-0">
              <Icon className="w-4 h-4 text-accent" aria-hidden />
            </div>
            <div className="min-w-0 flex-1">
              <div className="font-medium text-sm text-text">{label}</div>
              <div className="text-xs text-muted mt-0.5">{desc}</div>
            </div>
            <ChevronRight className="w-4 h-4 text-muted shrink-0" aria-hidden />
          </button>
        ))}
      </div>

      {/* Sign out */}
      <button
        onClick={onSignOut}
        className="panel w-full flex items-center gap-3 text-danger active:scale-[0.99] transition-all"
      >
        <LogOut className="w-4 h-4" aria-hidden />
        <span className="font-medium text-sm">Sign out</span>
      </button>
    </div>
  );
}
