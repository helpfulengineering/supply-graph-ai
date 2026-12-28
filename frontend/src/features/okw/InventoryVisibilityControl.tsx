import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getInventoryVisibility,
  setInventoryVisibility,
} from "../../api/ohm/machines";
import type { VisibilityLevel } from "../../api/ohm/okw";
import { useAuth } from "../../context/AuthContext";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/button";
import { PANEL_ACCENT } from "../../components/ui/surface";
import { SECTION_LABEL } from "../../components/ui/typography";
import { cn } from "@/lib/utils";
import { LevelPicker } from "../okh/VisibilityControl";

const AUDIENCE: Record<VisibilityLevel, string> = {
  private: "Only you.",
  members: "Everyone signed in to this node.",
  followers:
    "Anyone visiting this node, signed in or not, and the nodes that follow this one.",
  public: "Everyone, and any other node that asks for this one's catalogue.",
};

const NOTE_SEEN = "ohm_inventory_note_seen";

/** Who sees the machines. The API keeps it within who sees the facility. */
export function InventoryVisibilityControl({
  id,
  owned,
}: {
  id: string;
  /** Whether the viewer created the facility. */
  owned: boolean;
}) {
  const { reportAuthFailure } = useAuth();
  const queryClient = useQueryClient();
  const queryKey = ["okw", "inventory-visibility", id];
  const [noteSeen, setNoteSeen] = useState(
    () => localStorage.getItem(NOTE_SEEN) !== null,
  );
  const query = useQuery({
    queryKey,
    queryFn: () => getInventoryVisibility(id),
  });
  const mutation = useMutation({
    mutationFn: (level: VisibilityLevel) => setInventoryVisibility(id, level),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKey, data);
      void queryClient.invalidateQueries({
        queryKey: ["okw", "disclosure-preview", id],
      });
    },
    onError: reportAuthFailure,
  });

  const effective = query.data?.effective;
  const chosen = query.data?.inventory_visibility;
  const error = (query.error ?? mutation.error) as Error | null;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h2 className={SECTION_LABEL}>Machine inventory visible to</h2>
        {effective && <Badge variant="indigo">{effective}</Badge>}
      </div>
      {query.isLoading && (
        <p className="text-sm text-muted-foreground">Loading…</p>
      )}
      {owned && query.data && chosen === null && !noteSeen && (
        <div role="note" className={cn(PANEL_ACCENT, "space-y-2 text-sm")}>
          <p className="text-foreground">
            Machines now have a setting of their own. You have not chosen one
            yet, so{" "}
            {effective === "followers" || effective === "public"
              ? "the Equipment choice you made earlier still counts"
              : "it is members, or less if the facility itself is shown to fewer"}
            . Who sees yours today: {AUDIENCE[query.data.effective]}
          </p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              localStorage.setItem(NOTE_SEEN, "1");
              setNoteSeen(true);
            }}
          >
            Got it
          </Button>
        </div>
      )}
      {effective && (
        <LevelPicker
          label="Machine inventory visible to"
          level={chosen ?? effective}
          audience={AUDIENCE}
          disabled={!owned}
          applying={mutation.isPending}
          onApply={(level) => mutation.mutate(level)}
        />
      )}
      {chosen && chosen !== effective && (
        <p className="text-sm text-foreground">
          You chose {chosen}, but machines are never shown more widely than the
          facility itself, which is {effective}.
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        Hidden machines still match designs. Serial numbers and notes are only
        ever shown to the facility’s creator.
      </p>
      {error && (
        <p className="text-sm text-destructive" role="alert">
          {error.message}
        </p>
      )}
    </div>
  );
}
