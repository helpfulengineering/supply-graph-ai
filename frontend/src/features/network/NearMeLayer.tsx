import { useEffect } from "react";
import L from "leaflet";
import { useMap } from "react-leaflet";
import { fitPadding } from "./mapFraming";

/** You are here: not a thing to click or tab to, so a plain non-interactive icon. */
const YOU = L.divIcon({
  className: "near-me-position",
  html: `<span style="display:block;width:14px;height:14px;border-radius:9999px;background:var(--primary);border:2px solid var(--card);box-shadow:0 0 0 3px color-mix(in srgb, var(--primary) 35%, transparent)"></span>`,
  iconSize: [14, 14],
  iconAnchor: [7, 7],
});

/**
 * The reader's position and chosen radius (#698), framed when either changes.
 *
 * Drawn from the values the page hands down and kept nowhere else; unmounting
 * (Clear, leaving, the idle timeout) removes both layers.
 */
export function NearMeLayer({
  lat,
  lon,
  radiusKm,
}: {
  lat: number;
  lon: number;
  radiusKm: number;
}) {
  const map = useMap();

  useEffect(() => {
    const you = L.marker([lat, lon], {
      icon: YOU,
      interactive: false,
      keyboard: false,
    }).addTo(map);
    const circle = L.circle([lat, lon], {
      radius: radiusKm * 1000,
      className: "near-me-circle",
      interactive: false,
      weight: 2,
      fillOpacity: 0.08,
    }).addTo(map);

    const size = map.getSize();
    const pad = fitPadding(size.x, size.y);
    // Not animated: Leaflet drops a zoom requested while another animates, so
    // a radius picked right after the first fix would leave the map unframed.
    map.fitBounds(circle.getBounds(), { padding: [pad, pad], animate: false });

    return () => {
      you.remove();
      circle.remove();
    };
  }, [map, lat, lon, radiusKm]);

  return null;
}
