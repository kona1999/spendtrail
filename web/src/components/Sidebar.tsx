import { NavLink } from "react-router-dom";
import {
  LayoutDashboard, Upload, Receipt, PencilLine,
  BarChart3, Target, Trophy, Bot,
  ArrowRightLeft, Scale, Waves, Repeat,
  HeartPulse, Landmark, ShieldCheck, FileText, Plug, BellRing,
  type LucideIcon,
} from "lucide-react";
import Brand from "./Brand";

type NavItem = { to: string; Icon: LucideIcon; label: string };

const SECTIONS: { heading?: string; items: NavItem[] }[] = [
  {
    items: [
      { to: "/dashboard",              Icon: LayoutDashboard, label: "Dashboard"          },
    ],
  },
  {
    heading: "Manage",
    items: [
      { to: "/dashboard/upload",       Icon: Upload,          label: "Upload Statement"   },
      { to: "/dashboard/transactions", Icon: Receipt,         label: "Transactions"       },
      { to: "/dashboard/manual",       Icon: PencilLine,      label: "Manual Entry"       },
      { to: "/dashboard/connections",  Icon: Plug,            label: "Connections"        },
      { to: "/dashboard/actions",     Icon: BellRing,        label: "Action Items"       },
    ],
  },
  {
    heading: "Analyse",
    items: [
      { to: "/dashboard/overview",     Icon: BarChart3,       label: "Overview"           },
      { to: "/dashboard/budget",       Icon: Target,          label: "Budget"             },
      { to: "/dashboard/goals",        Icon: Trophy,          label: "Goals"              },
      { to: "/dashboard/ai",           Icon: Bot,             label: "Ask AI"             },
    ],
  },
  {
    heading: "Reports",
    items: [
      { to: "/dashboard/income",       Icon: ArrowRightLeft,  label: "Income vs Expenses" },
      { to: "/dashboard/503020",       Icon: Scale,           label: "50 / 30 / 20"       },
      { to: "/dashboard/cashflow",     Icon: Waves,           label: "Cash Flow"          },
      { to: "/dashboard/subs",         Icon: Repeat,          label: "Subscriptions"      },
      { to: "/dashboard/health",       Icon: HeartPulse,      label: "Health Score"       },
      { to: "/dashboard/money",        Icon: Landmark,        label: "Accounts"           },
      { to: "/dashboard/tax",          Icon: FileText,        label: "Tax Report"         },
    ],
  },
  {
    heading: "Account",
    items: [
      { to: "/dashboard/privacy-data", Icon: ShieldCheck,     label: "Privacy & Data"     },
    ],
  },
];

export default function Sidebar() {
  return (
    <aside className="fixed top-0 left-0 h-full w-[248px] flex flex-col bg-panel border-r border-border z-30 overflow-y-auto">
      {/* Brand */}
      <div className="px-5 py-4 border-b border-border shrink-0">
        <Brand />
        <div className="mt-2 text-[11px] text-muted">Personal finance command center</div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-4 py-4 space-y-5">
        {SECTIONS.map((section, si) => (
          <div key={si}>
            {section.heading && (
              <p className="px-3 mb-1 text-[10px] font-semibold uppercase tracking-widest text-muted/60">
                {section.heading}
              </p>
            )}
            <ul className="space-y-0.5">
              {section.items.map(({ to, Icon, label }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={to === "/dashboard"}
                    className={({ isActive }) =>
                      `nav-item w-full${isActive ? " active" : ""}`
                    }
                  >
                    <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} aria-hidden />
                    <span className="truncate">{label}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </aside>
  );
}
