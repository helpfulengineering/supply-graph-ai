import type { QueryClient } from "@tanstack/react-query";

/**
 * Ask the node for an identity list again, after a change to it.
 *
 * Invalidating alone is not enough while the list loads for the first time: that
 * request is kept, and its answer from before the change is what stays on screen.
 */
export async function reloadList(queryClient: QueryClient, list: string) {
  const queryKey = ["identity", list];
  await queryClient.cancelQueries({ queryKey });
  await queryClient.invalidateQueries({ queryKey });
}
