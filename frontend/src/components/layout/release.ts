export interface Release {
  /** The commit the web image was built from, if `/build-info.json` answered. */
  web: string | null;
  /** What the API says about itself, if it answered. */
  api: { version: string; build: string } | null;
}

const UNKNOWN = "unknown";
const short = (build: string) =>
  build === UNKNOWN ? build : build.slice(0, 7);

/**
 * What the footer says about the running release, or null if nothing answered.
 *
 * The web and the API roll out separately, so the version alone cannot say
 * whether a deploy finished: the API's number is the release, and the two
 * builds are the proof that both halves are on it. When they agree there is one
 * build to read; when they differ both are shown and flagged. A build of
 * "unknown" (no commit baked in, as in a local build) is missing information,
 * not a disagreement, so it is shown but never flagged.
 */
export function describeRelease({
  web,
  api,
}: Release): { text: string; mismatch: boolean } | null {
  if (!api) return web ? { text: `web ${short(web)}`, mismatch: false } : null;

  const release = `v${api.version}`;
  if (!web) return { text: `${release} · API ${short(api.build)}`, mismatch: false };
  if (web === api.build) return { text: `${release} · ${short(web)}`, mismatch: false };

  return {
    text: `${release} · API ${short(api.build)} · web ${short(web)}`,
    mismatch: web !== UNKNOWN && api.build !== UNKNOWN,
  };
}
