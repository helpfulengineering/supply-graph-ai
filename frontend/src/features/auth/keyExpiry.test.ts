import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { keyExpiry } from "./keyExpiry";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2027-01-10T12:00:00Z"));
});
afterEach(() => vi.useRealTimers());

it.each([
  ["2027-01-10T11:59:00", "expired"],
  ["2027-01-10T12:01:00", "expires within a day"],
  ["2027-01-10T12:01:00Z", "expires within a day"],
  ["2027-01-15T12:00:00", "expires in 5 days"],
  ["2027-01-24T12:00:00", "expires in 14 days"],
  ["2027-01-24T12:01:00", null],
  [null, null],
])("says of %s: %s", (expiresAt, said) => {
  expect(keyExpiry(expiresAt, 14)).toBe(said);
});
