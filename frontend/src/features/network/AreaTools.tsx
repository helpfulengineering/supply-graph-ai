import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { useMap } from "react-leaflet";
import { Button } from "../../components/ui/button";
import { CAPTION } from "../../components/ui/typography";
import { type Area, makeArea } from "./area";

/** Not interactive: the box is a selection to read, not a thing to click. */
const BOX_STYLE: L.PathOptions = {
  className: "network-area",
  interactive: false,
  weight: 2,
  fillOpacity: 0.08,
};

/**
 * Drawing a selection box on the map (#697): the draw mode, the box it leaves,
 * and the two controls that start one.
 *
 * A drag in draw mode draws instead of panning, and one box ends the mode.
 * "Use this view" is the way to a box that needs no pointer: pan and zoom are
 * already operable from the keyboard.
 */
export function AreaTools({
  area,
  onAreaChange,
}: {
  area: Area | null;
  onAreaChange: (area: Area) => void;
}) {
  const map = useMap();
  const [drawing, setDrawing] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  // Read when a draw finishes, so a parent re-rendering mid-drag does not tear
  // the gesture down by handing over a new callback.
  const commit = useRef(onAreaChange);
  useEffect(() => {
    commit.current = onAreaChange;
  }, [onAreaChange]);

  // A click on a button lying on the map is not a click on the map.
  useEffect(() => {
    if (panel.current) L.DomEvent.disableClickPropagation(panel.current);
  }, []);

  useEffect(() => {
    if (!area) return;
    const box = L.rectangle(
      [
        [area.south, area.west],
        [area.north, area.east],
      ],
      BOX_STYLE,
    ).addTo(map);
    return () => {
      box.remove();
    };
  }, [map, area]);

  useEffect(() => {
    if (!drawing) return;
    const el = map.getContainer();
    const couldPan = map.dragging.enabled();
    map.dragging.disable();
    el.classList.add("network-drawing");

    let from: L.LatLng | null = null;
    let preview: L.Rectangle | null = null;

    const down = (e: PointerEvent) => {
      if (!e.isPrimary) return;
      from = map.mouseEventToLatLng(e);
      el.setPointerCapture(e.pointerId);
      preview = L.rectangle(L.latLngBounds(from, from), BOX_STYLE).addTo(map);
    };
    const move = (e: PointerEvent) => {
      if (from && preview)
        preview.setBounds(L.latLngBounds(from, map.mouseEventToLatLng(e)));
    };
    const up = (e: PointerEvent) => {
      if (!from) return;
      const to = map.mouseEventToLatLng(e);
      const next = makeArea(from.lat, from.lng, to.lat, to.lng);
      if (next) commit.current(next);
      setDrawing(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawing(false);
    };

    // Otherwise the browser takes the drag for a text selection, and scrolls the
    // page away once it nears the edge of the window.
    const keepStill = (e: MouseEvent) => e.preventDefault();

    el.addEventListener("mousedown", keepStill);
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    document.addEventListener("keydown", escape);
    return () => {
      el.removeEventListener("mousedown", keepStill);
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      document.removeEventListener("keydown", escape);
      preview?.remove();
      el.classList.remove("network-drawing");
      if (couldPan) map.dragging.enable();
    };
  }, [drawing, map]);

  const useThisView = () => {
    const b = map.getBounds();
    const next = makeArea(b.getSouth(), b.getWest(), b.getNorth(), b.getEast());
    if (next) onAreaChange(next);
  };

  return (
    <div
      ref={panel}
      className="absolute right-2 top-2 z-[1000] flex flex-col items-end gap-2"
    >
      <Button
        variant={drawing ? "default" : "outline"}
        size="sm"
        aria-pressed={drawing}
        onClick={() => setDrawing((on) => !on)}
      >
        Select area
      </Button>
      <Button variant="outline" size="sm" onClick={useThisView}>
        Use this view as the area
      </Button>
      {drawing && (
        <p
          role="status"
          className={`${CAPTION} rounded-md border border-border bg-card/95 px-2 py-1 shadow-sm`}
        >
          Drag on the map to draw a box. Esc cancels.
        </p>
      )}
    </div>
  );
}
