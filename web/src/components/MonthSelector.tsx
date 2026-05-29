type Props = {
  available: string[];
  selected: string[];
  onChange: (months: string[]) => void;
};

export default function MonthSelector({ available, selected, onChange }: Props) {
  const toggle = (m: string) => {
    onChange(
      selected.includes(m) ? selected.filter((x) => x !== m) : [...selected, m],
    );
  };

  if (available.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-2 items-center">
      <span className="text-muted text-sm mr-2">Months:</span>
      <button
        className="btn-ghost text-xs"
        onClick={() => onChange(selected.length === available.length ? [] : available)}
      >
        {selected.length === available.length ? "Clear all" : "Select all"}
      </button>
      {available.map((m) => {
        const on = selected.includes(m);
        return (
          <button
            key={m}
            onClick={() => toggle(m)}
            className={`text-xs px-3 py-1 rounded-full border transition-colors ${
              on
                ? "bg-accent text-white border-accent"
                : "bg-transparent text-muted border-border hover:border-accent"
            }`}
          >
            {m}
          </button>
        );
      })}
    </div>
  );
}
