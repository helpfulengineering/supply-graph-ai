import type L from "leaflet";

/**
 * Fit the map to `bounds`, and make sure the fit holds.
 *
 * While a zoom animates, Leaflet drops or overwrites any view set on the map,
 * `animate: false` included, and says nothing: `setView` reports it as handled
 * and the running zoom ends where it was already going. So a fit asked for
 * mid-zoom waits for that zoom to land.
 *
 * Never animated itself. An animated zoom starts a frame after it is asked
 * for, so two fits in one commit would end on the first instead of the last.
 *
 * Returns a cleanup that drops a fit still waiting.
 */
export function frameMap(
  map: L.Map,
  bounds: L.LatLngBounds,
  options: L.FitBoundsOptions,
): () => void {
  const fit = () => {
    // Private, and the only place Leaflet says so: its zoomstart event does
    // not tell an animated zoom from an instant one.
    if ((map as L.Map & { _animatingZoom?: boolean })._animatingZoom) {
      map.once("moveend", fit);
      return;
    }
    map.fitBounds(bounds, { ...options, animate: false });
  };
  fit();
  return () => {
    map.off("moveend", fit);
  };
}
