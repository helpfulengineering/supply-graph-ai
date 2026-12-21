import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IDLE_MS, useNearMe } from "./useNearMe";

type Success = (position: GeolocationPosition) => void;
type Failure = (error: { code: number }) => void;

/** A geolocation the test answers by hand, so "pending" is a state it can hold. */
function installGeolocation() {
  let ok: Success = () => {};
  let fail: Failure = () => {};
  const getCurrentPosition = vi.fn(
    (onOk: Success, onFail: Failure, _options?: PositionOptions) => {
      ok = onOk;
      fail = onFail;
    },
  );
  Object.defineProperty(navigator, "geolocation", {
    value: { getCurrentPosition },
    configurable: true,
  });
  return {
    getCurrentPosition,
    allow: (lat = 52.52, lon = 13.405, accuracy = 40) =>
      ok({
        coords: { latitude: lat, longitude: lon, accuracy },
      } as GeolocationPosition),
    refuse: (code: number) => fail({ code }),
  };
}

function setSecure(value: boolean | undefined) {
  Object.defineProperty(window, "isSecureContext", {
    value,
    configurable: true,
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  setSecure(true);
});

afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, "geolocation");
  setSecure(undefined);
});

describe("useNearMe availability", () => {
  it("is unavailable where the browser has no geolocation", () => {
    Reflect.deleteProperty(navigator, "geolocation");
    const { result } = renderHook(() => useNearMe());
    expect(result.current.available).toBe(false);
  });

  it("is available where it does", () => {
    installGeolocation();
    const { result } = renderHook(() => useNearMe());
    expect(result.current.available).toBe(true);
    expect(result.current.position).toBeNull();
  });
});

describe("useNearMe locating", () => {
  it("asks for one fresh, ordinary-accuracy fix with a bounded wait", () => {
    const geo = installGeolocation();
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    expect(geo.getCurrentPosition).toHaveBeenCalledTimes(1);
    expect(geo.getCurrentPosition.mock.calls[0]![2]).toEqual({
      maximumAge: 0,
      timeout: 10_000,
      enableHighAccuracy: false,
    });
    expect(result.current.locating).toBe(true);
  });

  it("holds the position and its accuracy once the browser answers", () => {
    const geo = installGeolocation();
    const onLocated = vi.fn();
    const { result } = renderHook(() => useNearMe(onLocated));
    act(() => result.current.locate());
    act(() => geo.allow(52.52, 13.405, 1500));
    expect(result.current.position).toEqual({
      lat: 52.52,
      lon: 13.405,
      accuracyKm: 1.5,
    });
    expect(result.current.locating).toBe(false);
    expect(onLocated).toHaveBeenCalledTimes(1);
  });

  it.each([
    [1, /blocked for this site/i],
    [2, /couldn.t work out where you are/i],
    [3, /took too long/i],
  ])("explains failure code %i in one sentence and holds nothing", (code, say) => {
    const geo = installGeolocation();
    const onLocated = vi.fn();
    const { result } = renderHook(() => useNearMe(onLocated));
    act(() => result.current.locate());
    act(() => geo.refuse(code));
    expect(result.current.message).toMatch(say);
    expect(result.current.position).toBeNull();
    expect(result.current.locating).toBe(false);
    expect(onLocated).not.toHaveBeenCalled();
  });

  it("says why, without asking, on a page the browser will not share location with", () => {
    const geo = installGeolocation();
    setSecure(false);
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    expect(geo.getCurrentPosition).not.toHaveBeenCalled();
    expect(result.current.message).toMatch(/served over http/i);
    expect(result.current.message).toMatch(/https/i);
  });

  it("can try again after a failure, and the old sentence goes", () => {
    const geo = installGeolocation();
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.refuse(3));
    act(() => result.current.locate());
    expect(result.current.message).toBeNull();
    act(() => geo.allow());
    expect(result.current.position).not.toBeNull();
  });
});

describe("useNearMe forgetting", () => {
  it("forgets on Clear", () => {
    const geo = installGeolocation();
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.allow());
    act(() => result.current.clear());
    expect(result.current.position).toBeNull();
  });

  it("drops an answer that arrives after Clear", () => {
    const geo = installGeolocation();
    const onLocated = vi.fn();
    const { result } = renderHook(() => useNearMe(onLocated));
    act(() => result.current.locate());
    act(() => result.current.clear());
    act(() => geo.allow());
    expect(result.current.position).toBeNull();
    expect(onLocated).not.toHaveBeenCalled();
  });

  it("drops an answer that arrives after the page is left", () => {
    const geo = installGeolocation();
    const onLocated = vi.fn();
    const { result, unmount } = renderHook(() => useNearMe(onLocated));
    act(() => result.current.locate());
    unmount();
    act(() => geo.allow());
    expect(onLocated).not.toHaveBeenCalled();
  });

  it("forgets after ten idle minutes, and says so", () => {
    const geo = installGeolocation();
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.allow());
    act(() => {
      vi.advanceTimersByTime(IDLE_MS - 1);
    });
    expect(result.current.position).not.toBeNull();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current.position).toBeNull();
    expect(result.current.message).toMatch(/forgot/i);
  });

  it("counts idle time from the last interaction, not from the fix", () => {
    const geo = installGeolocation();
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.allow());
    act(() => {
      vi.advanceTimersByTime(IDLE_MS - 1000);
    });
    act(() => result.current.setRadius(10));
    act(() => {
      vi.advanceTimersByTime(IDLE_MS - 1);
    });
    expect(result.current.position).not.toBeNull();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current.position).toBeNull();
  });

  it("leaves no timer running once the page is left", () => {
    const geo = installGeolocation();
    const { result, unmount } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.allow());
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("useNearMe radius and unit", () => {
  const language = (value: string) =>
    vi.spyOn(navigator, "language", "get").mockReturnValue(value);

  it("starts at 25 in the browser locale's unit", () => {
    installGeolocation();
    language("de-DE");
    const km = renderHook(() => useNearMe()).result.current;
    expect([km.radius, km.unit, km.radiusKm]).toEqual([25, "km", 25]);

    language("en-US");
    const mi = renderHook(() => useNearMe()).result.current;
    expect([mi.radius, mi.unit]).toEqual([25, "mi"]);
    expect(mi.radiusKm).toBeCloseTo(40.23, 2);
  });

  it("follows a change of radius or unit", () => {
    installGeolocation();
    language("de-DE");
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.setRadius(100));
    act(() => result.current.setUnit("mi"));
    expect(result.current.radiusKm).toBeCloseTo(160.93, 2);
  });

  it("counts changing either as an interaction", () => {
    const geo = installGeolocation();
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.allow());
    act(() => {
      vi.advanceTimersByTime(IDLE_MS - 1000);
    });
    act(() => result.current.setRadius(50));
    act(() => {
      vi.advanceTimersByTime(IDLE_MS - 1000);
    });
    act(() => result.current.setUnit("km"));
    act(() => {
      vi.advanceTimersByTime(IDLE_MS - 1);
    });
    expect(result.current.position).not.toBeNull();
  });
});

describe("useNearMe keeps the position in this tab", () => {
  it("writes it to no address, storage, or request", () => {
    const geo = installGeolocation();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const beacon = vi.fn();
    Object.defineProperty(navigator, "sendBeacon", {
      value: beacon,
      configurable: true,
    });
    const before = window.location.href;
    const { result } = renderHook(() => useNearMe());
    act(() => result.current.locate());
    act(() => geo.allow(52.123456, 13.654321));

    expect(window.location.href).toBe(before);
    for (const store of [window.localStorage, window.sessionStorage]) {
      expect(JSON.stringify(store)).not.toMatch(/52\.12|13\.65/);
      expect(store.length).toBe(0);
    }
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(beacon).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
