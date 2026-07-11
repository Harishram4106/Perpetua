import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Parse an API timestamp. Timestamps may arrive with an explicit offset
 * ("2026-07-11T13:58:46+05:30", "...Z") or naive; naive values are UTC.
 */
export function parseApiDate(value: string): Date {
  const hasTimezone = /(Z|[+-]\d{2}:?\d{2})$/.test(value);
  return new Date(hasTimezone ? value : value + "Z");
}
