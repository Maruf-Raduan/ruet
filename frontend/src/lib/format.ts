/** Times are shown on the city's clock (UTC+6), whatever the computer's own time zone is. */
const CITY_ZONE = "Asia/Dhaka";

const time = new Intl.DateTimeFormat("en-GB", {
  timeZone: CITY_ZONE,
  hour: "2-digit",
  minute: "2-digit",
});
const timeWithSeconds = new Intl.DateTimeFormat("en-GB", {
  timeZone: CITY_ZONE,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const day = new Intl.DateTimeFormat("en-GB", {
  timeZone: CITY_ZONE,
  day: "numeric",
  month: "short",
  year: "numeric",
});
const taka = new Intl.NumberFormat("en-US");

export const formatTime = (iso: string) => time.format(new Date(iso));
export const formatSeconds = (iso: string) => timeWithSeconds.format(new Date(iso));
export const formatDay = (iso: string) => day.format(new Date(iso));
export const formatDayTime = (iso: string) => `${formatDay(iso)}, ${formatTime(iso)}`;
export const formatTaka = (amount: number) => `${taka.format(amount)} Tk`;

/** The time, with the day in front if it isn't the day of `usual`. */
export const formatTimeNear = (iso: string, usual: string) =>
  formatDay(iso) === formatDay(usual) ? formatTime(iso) : `${formatDay(iso).slice(0, -5)}, ${formatTime(iso)}`;

export function formatUsd(amount: string | number): string {
  const value = Number(amount);
  return `$${value.toFixed(value !== 0 && value < 1 ? 4 : 2)}`;
}

/** ACCOUNT_CHECK becomes "Account check". */
export function plainWords(code: string): string {
  const words = code.replaceAll("_", " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** Whole city minutes from one moment to another. */
export const minutesBetween = (from: string, to: string) =>
  Math.round((new Date(to).getTime() - new Date(from).getTime()) / 60_000);

/** Makes the service's own notes easier to read: 24266 Tk becomes 24,266 Tk, and
 * POLICE_REPORT becomes police report. Never use it on what a customer wrote. */
export const readable = (text: string) =>
  text
    .replace(/\b\d{4,}(?= (?:Tk|taka)\b)/gi, (digits) => taka.format(Number(digits)))
    .replace(/\b[A-Z]{2,}(?:_[A-Z]+)+\b/g, (code) => code.replaceAll("_", " ").toLowerCase())
    .replace(/(?<=Still missing: )[A-Z, a-z]+/, (names) => names.toLowerCase());

/** For the `lang` attribute, which gives Bangla script its own size and line height. */
export const langOf = (text: string) => (/[\u0980-\u09ff]/.test(text) ? "bn" : undefined);
