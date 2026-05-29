const CURRENCIES: { symbol: string; label: string }[] = [
  { symbol: "$", label: "$ USD" },
  { symbol: "₹", label: "₹ INR" },
  { symbol: "€", label: "€ EUR" },
  { symbol: "£", label: "£ GBP" },
  { symbol: "¥", label: "¥ JPY" },
  { symbol: "A$", label: "A$ AUD" },
  { symbol: "C$", label: "C$ CAD" },
];

export default function CurrencySelect({
  value,
  onChange,
}: {
  value: string;
  onChange: (symbol: string) => void;
}) {
  // If the saved symbol isn't one of the presets, show it as an extra option
  // so the dropdown reflects reality rather than silently snapping to $.
  const known = CURRENCIES.some((c) => c.symbol === value);

  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="text-xs py-1 px-2"
      title="Display currency"
      aria-label="Display currency"
    >
      {!known && <option value={value}>{value}</option>}
      {CURRENCIES.map((c) => (
        <option key={c.symbol} value={c.symbol}>
          {c.label}
        </option>
      ))}
    </select>
  );
}
