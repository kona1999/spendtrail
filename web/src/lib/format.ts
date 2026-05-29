const SYMBOL_KEY = "spendtrail.currencySymbol";

export function getCurrencySymbol(): string {
  return localStorage.getItem(SYMBOL_KEY) ?? "$";
}

export function setCurrencySymbol(s: string): void {
  localStorage.setItem(SYMBOL_KEY, s);
}

export function fmtMoney(value: number | null | undefined, sym?: string): string {
  const s = sym ?? getCurrencySymbol();
  const n = Number(value ?? 0);
  return `${s}${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
