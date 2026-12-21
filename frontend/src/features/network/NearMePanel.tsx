import { FIELD, LABEL } from "../../components/ui/field";
import { Button } from "../../components/ui/button";
import { CARD_TITLE } from "../../components/ui/typography";
import { RADIUS_PRESETS, type Unit, formatDistance } from "./nearMe";
import type { NearMe } from "./useNearMe";

export function NearMePanel({ near }: { near: NearMe }) {
  if (!near.available) return null;
  const { position, radius, unit, radiusKm } = near;

  return (
    <div className="space-y-2">
      <h2 className={CARD_TITLE}>Near me</h2>

      {position ? (
        <>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="near-me-radius" className={LABEL}>
                Distance
              </label>
              <select
                id="near-me-radius"
                className={FIELD}
                value={radius}
                onChange={(e) => near.setRadius(Number(e.target.value))}
              >
                {RADIUS_PRESETS.map((preset) => (
                  <option key={preset} value={preset}>
                    {preset} {unit}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="near-me-unit" className={LABEL}>
                Unit
              </label>
              <select
                id="near-me-unit"
                className={FIELD}
                value={unit}
                onChange={(e) => near.setUnit(e.target.value as Unit)}
              >
                <option value="km">km</option>
                <option value="mi">mi</option>
              </select>
            </div>
          </div>
          {position.accuracyKm > radiusKm && (
            <p className="text-sm text-warning">
              Your device could only place you within about{" "}
              {formatDistance(position.accuracyKm, unit)}, which is wider than
              this distance, so the list may be off.
            </p>
          )}
          <Button variant="outline" size="sm" onClick={near.clear}>
            Clear location
          </Button>
        </>
      ) : (
        <Button
          variant="outline"
          size="sm"
          onClick={near.locate}
          disabled={near.locating}
        >
          {near.locating ? "Finding you…" : "Near me"}
        </Button>
      )}

      {near.message && (
        <p role="status" className="text-sm text-warning">
          {near.message}
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        Your location stays in this tab. It is never sent to the node or saved.
      </p>
    </div>
  );
}
