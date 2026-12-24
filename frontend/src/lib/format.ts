const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatNumber(value: number): string {
  return Math.round(value).toLocaleString("en-US");
}

/** "2026-11" becomes "Nov 2026". */
export function formatMonth(month: string): string {
  const [year, number] = month.split("-");
  return `${MONTH_NAMES[Number(number) - 1]} ${year}`;
}

export function formatChange(percent: number): string {
  return `${percent > 0 ? "+" : ""}${percent}%`;
}
