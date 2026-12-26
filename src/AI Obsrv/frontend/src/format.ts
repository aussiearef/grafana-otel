export const formatCount = (value: number) => value.toLocaleString("en-US");

export function formatSeconds(value: number): string {
  if (value < 1) return `${Math.round(value * 1000)} ms`;
  return `${value.toFixed(2)} s`;
}

/** Costs here are fractions of a cent, so keep three significant digits. */
export function formatUsd(value: number): string {
  if (value === 0) return "$0";
  const decimals = Math.max(2, 2 - Math.floor(Math.log10(value)));
  return `$${value.toFixed(Math.min(decimals, 10))}`;
}

export const formatPrice = (value: number) => `$${value.toFixed(2)}`;

export const formatTimestamp = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" });
