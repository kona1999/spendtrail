import { Home, Upload, BarChart3, Trophy, MoreHorizontal } from "lucide-react";

export type MobileTab = "home" | "upload" | "charts" | "goals" | "more";

const TABS: { key: MobileTab; Icon: typeof Home; label: string }[] = [
  { key: "home",   Icon: Home,          label: "Home"    },
  { key: "upload", Icon: Upload,        label: "Upload"  },
  { key: "charts", Icon: BarChart3,     label: "Spending"},
  { key: "goals",  Icon: Trophy,        label: "Goals"   },
  { key: "more",   Icon: MoreHorizontal,label: "More"    },
];

export default function BottomTabBar({
  active,
  onChange,
}: {
  active: MobileTab;
  onChange: (tab: MobileTab) => void;
}) {
  return (
    <nav
      className="fixed bottom-0 left-0 right-0 bg-panel border-t border-border z-50"
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
    >
      <div className="flex">
        {TABS.map(({ key, Icon, label }) => (
          <button
            key={key}
            onClick={() => onChange(key)}
            aria-label={label}
            className={`flex-1 flex flex-col items-center gap-1 py-3 text-xs font-medium transition-colors ${
              active === key ? "text-accent" : "text-muted"
            }`}
          >
            <Icon
              className="w-5 h-5"
              strokeWidth={active === key ? 2.5 : 1.5}
              aria-hidden
            />
            {label}
          </button>
        ))}
      </div>
    </nav>
  );
}
