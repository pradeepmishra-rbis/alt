/** Display formatting. Everything goes through Intl, so numbers and dates follow the viewer's locale and time zone. */
const locale = typeof navigator === "undefined" ? "en-US" : navigator.language;

export function money(value: string | number | null | undefined, currency = "USD"): string {
  if (value === null || value === undefined) return "–";
  const n = Number(value);
  return new Intl.NumberFormat(locale, {
    style: "currency", currency, minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2,
  }).format(n);
}

export function exactMoney(value: string | number, currency = "USD"): string {
  return new Intl.NumberFormat(locale, { style: "currency", currency, minimumFractionDigits: 2 }).format(Number(value));
}

export function compactMoney(value: string | number, currency = "USD"): string {
  return new Intl.NumberFormat(locale, {
    style: "currency", currency, notation: "compact", maximumFractionDigits: 1,
  }).format(Number(value));
}

export function percent(value: number | string | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "–";
  return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: digits }).format(Number(value));
}

export function count(value: number): string {
  return new Intl.NumberFormat(locale).format(value);
}

export function decimal(value: string | number, digits = 2): string {
  return new Intl.NumberFormat(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(
    Number(value),
  );
}

/** Dates without a time are calendar dates and must not shift with the time zone. */
export function day(value: string | null | undefined): string {
  if (!value) return "–";
  const plain = /^\d{4}-\d{2}-\d{2}$/.test(value);
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: plain ? "UTC" : undefined }).format(
    new Date(value),
  );
}

export function moment(value: string | null | undefined): string {
  if (!value) return "–";
  return new Intl.DateTimeFormat(locale, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  }).format(new Date(value));
}

export function ago(value: string, now = Date.now()): string {
  const seconds = (new Date(value).getTime() - now) / 1000;
  const units: [Intl.RelativeTimeFormatUnit, number][] = [["day", 86400], ["hour", 3600], ["minute", 60]];
  const format = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return format.format(Math.round(seconds / size), unit);
  }
  return format.format(0, "minute");
}

/** "ELIGIBILITY_PENDING" becomes "Eligibility pending". */
export function words(value: string): string {
  if (value === "K1") return "K-1";
  const text = value.replace(/_/g, " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}
