const num = new Intl.NumberFormat("th-TH", { maximumFractionDigits: 1 });

export function formatNumber(n: number | null | undefined): string {
  return n == null ? "–" : num.format(n);
}

export function formatPercent(share: number | null | undefined): string {
  return share == null ? "–" : `${num.format(share * 100)}%`;
}

/** Hours to a short human duration: "45 นาที", "3.2 ชม.", "2.1 วัน". */
export function formatHours(h: number | null | undefined): string {
  if (h == null) return "–";
  if (h < 1) return `${num.format(h * 60)} นาที`;
  if (h < 48) return `${num.format(h)} ชม.`;
  return `${num.format(h / 24)} วัน`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleString("th-TH", { dateStyle: "medium", timeStyle: "short" });
}

const UNIT_TH: Record<string, string> = {
  hours: "ชม.",
  minutes: "นาที",
  days: "วัน",
  weeks: "สัปดาห์",
  seconds: "วินาที",
  percent: "%",
};

export function unitLabel(unit: string | null | undefined): string {
  return unit ? (UNIT_TH[unit] ?? unit) : "";
}

export function formatValue(v: number | null | undefined, unit: string | null | undefined): string {
  if (v == null) return "–";
  return unit === "percent" ? `${num.format(v)}%` : `${num.format(v)} ${unitLabel(unit)}`.trim();
}
