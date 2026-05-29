type Props = {
  label: string;
  value: string;
  sub?: string;
  tone?: "default" | "success" | "danger" | "warn";
};

const TONE: Record<NonNullable<Props["tone"]>, string> = {
  default: "text-text",
  success: "text-success",
  danger: "text-danger",
  warn: "text-[#f39c12]",
};

export default function KpiCard({ label, value, sub, tone = "default" }: Props) {
  return (
    <div className="panel">
      <div className="text-xs text-muted">{label}</div>
      <div className={`text-2xl font-bold mt-1 ${TONE[tone]}`}>{value}</div>
      {sub && <div className="text-xs text-muted mt-1">{sub}</div>}
    </div>
  );
}
