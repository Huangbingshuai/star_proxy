import { CustomerApiError } from "./api";

export function friendlyError(error: unknown, fallback: string) {
  if (error instanceof CustomerApiError) return error.message;
  return error instanceof Error ? error.message : fallback;
}

export function timeLabel(value: string | null | undefined) {
  if (!value) return "—";
  const parsed = new Date(value.endsWith("Z") || value.includes("+") ? value : `${value}Z`);
  return Number.isFinite(parsed.getTime())
    ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(parsed)
    : "—";
}

export function money(value: string | null | undefined) {
  return value === null || value === undefined ? "待核对" : `¥${value}`;
}
