import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { type Point, type Unit, toKm, unitForLocale } from "./nearMe";

/** How long a held position outlives the last time anyone touched Near Me. */
export const IDLE_MS = 10 * 60 * 1000;

export interface Fix extends Point {
  /** How far off the browser says the fix could be. */
  accuracyKm: number;
}

// A fresh, ordinary-accuracy fix: a cached one would be a position this tab
// never asked for, and high accuracy turns on GPS to answer a 5 km question.
const REQUEST: PositionOptions = {
  maximumAge: 0,
  timeout: 10_000,
  enableHighAccuracy: false,
};

const SAYS = {
  denied:
    "Location was blocked for this site; allow it in your browser's site settings, then try again.",
  unavailable:
    "Your device couldn't work out where you are. Try again in a moment.",
  timeout: "Finding your location took too long. Try again.",
  insecure:
    "This node is served over http, so your browser won't share location. Ask the operator to enable https.",
  forgotten: "Your location was forgotten after ten minutes of inactivity.",
};

const FAILURE: Record<number, string> = {
  1: SAYS.denied,
  3: SAYS.timeout,
};

const noSubscription = () => () => {};

/**
 * The reader's position, for as long as this component is mounted.
 *
 * It is held in component state and nowhere else — not the address, not web
 * storage, not the query cache, not a request — and it ends on `clear`, on
 * leaving the page, and after `IDLE_MS` without a `touch`. A request that
 * answers after any of those is dropped rather than resurrecting a position
 * the reader already ended.
 */
export function useNearMe(onLocated?: () => void) {
  // Read through a store so the server render and first client render agree
  // (no geolocation), and the button appears only where the browser has one.
  const available = useSyncExternalStore(
    noSubscription,
    () => "geolocation" in navigator,
    () => false,
  );
  const [position, setPosition] = useState<Fix | null>(null);
  const [locating, setLocating] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [lastTouch, setLastTouch] = useState(0);
  const [radius, pickRadius] = useState(25);
  const [unit, pickUnit] = useState<Unit>(() =>
    unitForLocale(typeof navigator === "undefined" ? "" : navigator.language),
  );

  // Each request gets a number; ending one (or leaving) moves the counter on,
  // and an answer carrying an old number is dropped.
  const request = useRef(0);
  useEffect(
    () => () => {
      request.current++;
    },
    [],
  );

  const located = useRef(onLocated);
  useEffect(() => {
    located.current = onLocated;
  }, [onLocated]);

  useEffect(() => {
    if (!position) return;
    const timer = setTimeout(() => {
      setPosition(null);
      setMessage(SAYS.forgotten);
    }, IDLE_MS);
    return () => clearTimeout(timer);
  }, [position, lastTouch]);

  const locate = useCallback(() => {
    setMessage(null);
    if (window.isSecureContext === false) {
      setMessage(SAYS.insecure);
      return;
    }
    const id = ++request.current;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        if (id !== request.current) return;
        setLocating(false);
        setPosition({
          lat: coords.latitude,
          lon: coords.longitude,
          accuracyKm: coords.accuracy / 1000,
        });
        located.current?.();
      },
      (error) => {
        if (id !== request.current) return;
        setLocating(false);
        setMessage(FAILURE[error.code] ?? SAYS.unavailable);
      },
      REQUEST,
    );
  }, []);

  const clear = useCallback(() => {
    request.current++;
    setLocating(false);
    setPosition(null);
    setMessage(null);
  }, []);

  const touch = () => setLastTouch((n) => n + 1);
  const setRadius = (value: number) => {
    pickRadius(value);
    touch();
  };
  const setUnit = (value: Unit) => {
    pickUnit(value);
    touch();
  };

  return {
    available,
    position,
    locating,
    message,
    locate,
    clear,
    radius,
    unit,
    radiusKm: toKm(radius, unit),
    setRadius,
    setUnit,
  };
}

export type NearMe = ReturnType<typeof useNearMe>;
