const DAY = 86_400_000;

/** Said of a key that has expired, or will within `days`. The time is UTC. */
export function keyExpiry(
  expiresAt: string | null | undefined,
  days: number,
): string | null {
  if (!expiresAt) return null;
  const left =
    (Date.parse(`${expiresAt.replace(/Z$/, "")}Z`) - Date.now()) / DAY;
  if (left <= 0) return "expired";
  if (left > days) return null;
  return left <= 1
    ? "expires within a day"
    : `expires in ${Math.ceil(left)} days`;
}
