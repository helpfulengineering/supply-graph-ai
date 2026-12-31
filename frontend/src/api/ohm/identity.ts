/**
 * Identity API wrappers (Track F — F0/F1/F3).
 *
 * Every type here is generated from the API schema. The hand-written copies
 * that used to live in this file were not merely duplication: each one had
 * drifted, marking fields optional that the server always sends, so the UI was
 * defensively null-checking values that cannot be null.
 *
 * The wrappers below still split between typed `apiClient` and raw
 * `identityFetch`. That split no longer tracks anything real — every identity
 * path is in schema.d.ts now — so the remaining `identityFetch` callers are a
 * migration waiting to happen, not a category. Left alone here because
 * swapping transports changes error handling, which is a change with its own
 * tests to write.
 */
import {
  apiClient,
  ApiError,
  apiBaseUrl,
  errorMessage,
  fetchAsAdmin,
  reasonFromError,
  requestIdFromError,
} from "./client";
import { readCsrfToken, usesSession } from "../../features/auth/sessionHint";
import { authHeader } from "../../features/auth/tokenStorage";
import type { components } from "../generated/schema";

export type AuthenticatedUser = components["schemas"]["AuthenticatedUser"];
export type APIKeyResponse = components["schemas"]["APIKeyResponse"];
export type APIKeyCreate = components["schemas"]["APIKeyCreate"];
export type Account = components["schemas"]["Account"];
export type AccountSummary = components["schemas"]["AccountSummary"];
export type Script = components["schemas"]["Script"];
export type ScriptWithKey = components["schemas"]["ScriptWithKey"];
export type AccountCreate = components["schemas"]["AccountCreate"];
export type Identity = components["schemas"]["Identity"];
export type IdentityMint = components["schemas"]["IdentityMint"];
export type AdministeredOrganisation =
  components["schemas"]["AdministeredOrganisation"];
export type AffiliationSummary = components["schemas"]["AffiliationSummary"];
export type CapabilityGrant = components["schemas"]["CapabilityGrant"];
export type GrantIssue = components["schemas"]["GrantIssue"];

/**
 * The node's identity/trust posture.
 *
 * Generated from the API schema now that the route declares a response model
 * (#373). It used to be hand-written, which meant a knob added on the server
 * reached the UI only if someone remembered to restate it here — and three of
 * them (open_registration, admin_break_glass, key_ttl_days) were added by hand
 * in exactly that way over the last few changes.
 */
export type SecurityPolicyPublic =
  components["schemas"]["SecurityPolicyResponse"];

export type InviteSummary = components["schemas"]["InviteSummary"];
export type MintedInvite = components["schemas"]["MintedInviteResponse"];
export type MemberInventoryRow = components["schemas"]["MemberInventoryRow"];
export type SignupDay = components["schemas"]["SignupDay"];

/** A stranger can register here without an invite. */
export function registrationIsOpen(
  policy:
    | Pick<SecurityPolicyPublic, "registration" | "open_registration">
    | undefined,
): boolean {
  if (!policy) return false;
  if (policy.registration) return policy.registration === "open";
  return policy.open_registration === true;
}

/** A node's claim on its own space DID. */
export type SpaceClaim = components["schemas"]["SpaceClaim"];

async function identityFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const csrf = readCsrfToken();
  const request = new Request(`${apiBaseUrl}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(usesSession() ? {} : authHeader()),
      ...(csrf && method !== "GET" && method !== "HEAD" && method !== "OPTIONS"
        ? { "X-OHM-CSRF": csrf }
        : {}),
      ...(init?.headers ?? {}),
    },
  });
  const res = await fetchAsAdmin(request);
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    body = undefined;
  }
  if (!res.ok) {
    throw new ApiError(
      res.status,
      errorMessage(body, `Request failed (${res.status})`),
      requestIdFromError(body, res),
    );
  }
  return body as T;
}

export async function fetchWhoami(): Promise<AuthenticatedUser> {
  const { data, error, response } = await apiClient.GET("/api/identity/whoami");
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load identity"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function mintInvite(body: {
  ttl_days: number;
  use_limit?: number | null;
}): Promise<MintedInvite> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/invites",
    { body },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to mint invite"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function listInvites(): Promise<InviteSummary[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/invites",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to list invites"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function issueCoordinate(
  subjectDid: string,
): Promise<CapabilityGrant> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/coordinate",
    { body: { subject_did: subjectDid } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to grant coordinate"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function listAdministered(): Promise<AdministeredOrganisation[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/affiliations/administered",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load organisations"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function affiliateMember(
  spaceDid: string,
  subjectDid: string,
): Promise<CapabilityGrant> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/affiliations",
    { body: { space_did: spaceDid, subject_did: subjectDid } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to affiliate"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function unaffiliateMember(grantId: string): Promise<void> {
  const { error, response } = await apiClient.DELETE(
    "/api/identity/affiliations/{grant_id}",
    { params: { path: { grant_id: grantId } } },
  );
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to unaffiliate"),
      requestIdFromError(error, response),
    );
  }
}

export async function renewAffiliation(
  grantId: string,
): Promise<CapabilityGrant> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/affiliations/{grant_id}/renew",
    { params: { path: { grant_id: grantId } } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to renew affiliation"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function listAffiliations(): Promise<AffiliationSummary[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/affiliations",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load affiliations"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function listMembers(): Promise<MemberInventoryRow[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/members",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load members"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function fetchSignupStats(): Promise<SignupDay[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/signup-stats",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load sign-up counts"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

/** Sent and forgotten: a lost count must not get in anyone's way. */
export function reportFormOpened(
  form: components["schemas"]["FormOpened"]["form"],
): void {
  apiClient
    .POST("/api/identity/form-opened", { body: { form } })
    .catch(() => undefined);
}

export async function revokeInvite(inviteId: string): Promise<InviteSummary> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/invites/{invite_id}/revoke",
    { params: { path: { invite_id: inviteId } } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to revoke invite"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function fetchSecurityPolicy(): Promise<SecurityPolicyPublic> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/security-policy",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load security policy"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export type RegistrationCreate = components["schemas"]["RegistrationCreate"];
export type RegistrationResponse =
  components["schemas"]["RegistrationResponse"];

/**
 * Register a person on this node. Deliberately unauthenticated: a node operator
 * should not be the only way to become someone on a node.
 *
 * A username and password. The response carries a recovery code. The session
 * is a cookie, not a token.
 */
export async function registerPerson(input: {
  username: string;
  password: string;
  display_name: string;
  invite?: string;
}): Promise<RegistrationResponse> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/register",
    { body: input },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Registration failed"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

/** Sign in. The session is the Set-Cookie on the response, not the body. */
export async function loginPerson(
  username: string,
  password: string,
): Promise<AuthenticatedUser> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/login",
    {
      body: { username, password },
    },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Sign-in failed"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

let signOut: Promise<unknown> = Promise.resolve();

/**
 * Settles once no sign-out is on its way.
 *
 * The answer to a sign-out deletes the session cookie. If it arrived after a
 * sign-in, it would delete the new one.
 */
export function signOutSettled(): Promise<unknown> {
  return signOut;
}

/**
 * End the browser session. Reads the CSRF cookie itself so a caller can clear
 * the session hint immediately afterwards without the header disappearing.
 */
export function logoutSession(): Promise<void> {
  const csrf = readCsrfToken();
  const ended = fetch(`${apiBaseUrl}/api/identity/logout`, {
    method: "POST",
    credentials: "include",
    headers: csrf ? { "X-OHM-CSRF": csrf } : {},
  }).then(() => undefined);
  signOut = ended.catch(() => undefined);
  return ended;
}

/**
 * Trade a recovery code for a new password and a session on the same account.
 *
 * Unauthenticated by necessity. Redeeming revokes the account's keys and
 * sessions and issues a replacement code. The session arrives as a cookie.
 */
export async function redeemRecoveryCode(
  code: string,
  password: string,
): Promise<RegistrationResponse> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/recover",
    { body: { code, password } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "That recovery code is not valid"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

export type OpenedSetupLink = components["schemas"]["OpenedSetupLink"];

/** Look at a link from an admin, without spending it. */
export async function checkSetupLink(token: string): Promise<OpenedSetupLink> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/setup-links/check",
    { body: { token } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "That link could not be checked"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

/** Choose how to sign in with a link. The session arrives as a cookie. */
export async function redeemSetupLink(
  body: components["schemas"]["SetupLinkUse"],
): Promise<RegistrationResponse> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/setup-links/use",
    { body },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "That link could not be used"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

/** A one-time link for an account, or for a new person. Shown once. */
export async function createSetupLink(
  body: components["schemas"]["SetupLinkCreate"],
): Promise<components["schemas"]["CreatedSetupLink"]> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/setup-links",
    { body },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to create the link"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

export async function listSetupLinks(): Promise<
  components["schemas"]["SetupLinkSummary"][]
> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/setup-links",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to list links"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

export async function revokeSetupLink(accountId: string): Promise<void> {
  const { error, response } = await apiClient.POST(
    "/api/identity/setup-links/{account_id}/revoke",
    { params: { path: { account_id: accountId } } },
  );
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to cancel the link"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
}

/** Replace your own password. Signs out every other browser. */
export async function changePassword(
  current: string,
  next: string,
): Promise<void> {
  const { error, response } = await apiClient.POST("/api/identity/password", {
    body: { current_password: current, new_password: next },
  });
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "The password was not changed"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
}

/**
 * Enter your own password to use the admin role in this browser. `next` replaces
 * a password the node says is too weak for an admin.
 */
export async function unlockAdmin(
  password: string,
  next?: string,
): Promise<void> {
  const { error, response } = await apiClient.POST(
    "/api/identity/admin/unlock",
    { body: { password, new_password: next } },
  );
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Admin access was not unlocked"),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
}

/** End admin access in this browser now, and stay signed in. */
export async function lockAdmin(): Promise<void> {
  const { error, response } = await apiClient.POST("/api/identity/admin/lock");
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Admin access was not locked"),
      requestIdFromError(error, response),
    );
  }
}

/** Make an account an admin, or stop it being one. */
export async function setAdmin(
  accountId: string,
  admin: boolean,
): Promise<void> {
  const path = "/api/identity/accounts/{account_id}/admin";
  const params = { path: { account_id: accountId } };
  const { error, response } = await (admin
    ? apiClient.PUT(path, { params })
    : apiClient.DELETE(path, { params }));
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to change who is an admin"),
      requestIdFromError(error, response),
    );
  }
}

/** The keys you may see: every key on the node for an admin, unless `mine`. */
export async function listApiKeys(mine = false): Promise<APIKeyResponse[]> {
  const { data, error, response } = await apiClient.GET("/api/identity/keys", {
    params: { query: { mine } },
  });
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to list API keys"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function createApiKey(
  body: APIKeyCreate,
): Promise<APIKeyResponse> {
  const { data, error, response } = await apiClient.POST("/api/identity/keys", {
    body,
  });
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to create API key"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function revokeOtherApiKeys(): Promise<string> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/keys/revoke-others",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to revoke other keys"),
      requestIdFromError(error, response),
    );
  }
  return data.message ?? "Done";
}

export async function renewApiKey(keyId: string): Promise<APIKeyResponse> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/keys/{key_id}/renew",
    { params: { path: { key_id: keyId } } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to renew key"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function revokeApiKey(keyId: string): Promise<void> {
  const { error, response } = await apiClient.DELETE(
    "/api/identity/keys/{key_id}",
    {
      params: { path: { key_id: keyId } },
    },
  );
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to revoke API key"),
      requestIdFromError(error, response),
    );
  }
}

function scriptAnswer<T>(
  answer: { data?: T; error?: unknown; response: Response },
  failed: string,
): T {
  const { data, error, response } = answer;
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, failed),
      requestIdFromError(error, response),
      reasonFromError(error),
    );
  }
  return data;
}

export async function listScripts(): Promise<Script[]> {
  return scriptAnswer(
    await apiClient.GET("/api/identity/scripts"),
    "Failed to list scripts",
  );
}

export async function addScript(
  body: components["schemas"]["ScriptCreate"],
): Promise<ScriptWithKey> {
  return scriptAnswer(
    await apiClient.POST("/api/identity/scripts", { body }),
    "Failed to add the script",
  );
}

/** Its next key lasts as long as this one did. */
export async function replaceScriptKey(id: string): Promise<ScriptWithKey> {
  return scriptAnswer(
    await apiClient.POST("/api/identity/scripts/{account_id}/replace-key", {
      params: { path: { account_id: id } },
      body: {},
    }),
    "Failed to replace the key",
  );
}

export async function disableScript(id: string): Promise<Script> {
  return scriptAnswer(
    await apiClient.POST("/api/identity/scripts/{account_id}/disable", {
      params: { path: { account_id: id } },
    }),
    "Failed to disable the script",
  );
}

export async function listAccounts(): Promise<AccountSummary[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/accounts",
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to list accounts"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function createAccount(body: AccountCreate): Promise<Account> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/accounts",
    {
      body,
    },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to create account"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function disableAccount(accountId: string): Promise<void> {
  const { error, response } = await apiClient.POST(
    "/api/identity/accounts/{account_id}/disable",
    { params: { path: { account_id: accountId } } },
  );
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to disable account"),
      requestIdFromError(error, response),
    );
  }
}

export async function mintIdentity(body: IdentityMint): Promise<Identity> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/identities",
    {
      body,
    },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to mint identity"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function getIdentity(did: string): Promise<Identity> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/identities/{did}",
    {
      params: { path: { did } },
    },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to load identity"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function rotateIdentity(did: string): Promise<Identity> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/identities/{did}/rotate",
    { params: { path: { did } } },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to rotate identity"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function listGrants(
  subjectDid: string,
): Promise<CapabilityGrant[]> {
  const { data, error, response } = await apiClient.GET(
    "/api/identity/grants",
    {
      params: { query: { subject_did: subjectDid } },
    },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to list grants"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function issueGrant(body: GrantIssue): Promise<CapabilityGrant> {
  const { data, error, response } = await apiClient.POST(
    "/api/identity/grants",
    {
      body,
    },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to issue grant"),
      requestIdFromError(error, response),
    );
  }
  return data;
}

export async function revokeGrant(grantId: string): Promise<void> {
  const { error, response } = await apiClient.DELETE(
    "/api/identity/grants/{grant_id}",
    {
      params: { path: { grant_id: grantId } },
    },
  );
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Failed to revoke grant"),
      requestIdFromError(error, response),
    );
  }
}

export async function bootstrapEdgeGrant(
  subjectDid: string,
): Promise<CapabilityGrant> {
  const q = new URLSearchParams({ subject_did: subjectDid });
  return identityFetch<CapabilityGrant>(
    `/api/identity/grants/bootstrap-edge?${q}`,
    {
      method: "POST",
    },
  );
}

export async function listSpaceClaims(): Promise<SpaceClaim[]> {
  return identityFetch<SpaceClaim[]>("/api/identity/spaces");
}

export async function claimSpace(
  spaceDid: string,
  adminDid: string,
): Promise<SpaceClaim> {
  return identityFetch<SpaceClaim>("/api/identity/spaces/claim", {
    method: "POST",
    body: JSON.stringify({ space_did: spaceDid, admin_did: adminDid }),
  });
}

/** A durable, signed claim one DID makes about another. */
export type Attestation = components["schemas"]["Attestation"];

/** Body for certifying a release. */
export type CertifyRequest = components["schemas"]["CertifyRequest"];

export async function listAttestations(opts: {
  subject_did?: string;
  content_hash?: string;
}): Promise<Attestation[]> {
  const q = new URLSearchParams();
  if (opts.subject_did) q.set("subject_did", opts.subject_did);
  if (opts.content_hash) q.set("content_hash", opts.content_hash);
  const qs = q.toString();
  return identityFetch<Attestation[]>(
    `/api/identity/attestations${qs ? `?${qs}` : ""}`,
  );
}

export async function certifyRelease(
  body: CertifyRequest,
): Promise<Attestation> {
  return identityFetch<Attestation>("/api/identity/attestations/certify", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listReputation(
  subjectDid: string,
): Promise<Attestation[]> {
  return identityFetch<Attestation[]>(
    `/api/identity/reputation/${encodeURIComponent(subjectDid)}`,
  );
}

/** A DID bound to an external identifier (domain / oauth). */
export type IdentityBinding = components["schemas"]["IdentityBinding"];

/** Challenge to publish at .well-known to prove a domain. */
export type DomainBindStartResponse =
  components["schemas"]["DomainBindStartResponse"];

/** A DID as it appears in the node's public directory. */
export type DirectoryEntry = components["schemas"]["DirectoryEntry"];

export async function startDomainBinding(
  subjectDid: string,
  domain: string,
): Promise<DomainBindStartResponse> {
  return identityFetch<DomainBindStartResponse>(
    "/api/identity/bindings/domain",
    {
      method: "POST",
      body: JSON.stringify({ subject_did: subjectDid, domain }),
    },
  );
}

export async function verifyDomainBinding(
  subjectDid: string,
  domain: string,
): Promise<IdentityBinding> {
  return identityFetch<IdentityBinding>(
    "/api/identity/bindings/domain/verify",
    {
      method: "POST",
      body: JSON.stringify({ subject_did: subjectDid, domain }),
    },
  );
}

export async function bindOAuth(body: {
  subject_did: string;
  provider: string;
  external_subject: string;
}): Promise<IdentityBinding> {
  return identityFetch<IdentityBinding>("/api/identity/bindings/oauth", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listBindings(
  subjectDid?: string,
): Promise<IdentityBinding[]> {
  const q = subjectDid
    ? `?${new URLSearchParams({ subject_did: subjectDid })}`
    : "";
  return identityFetch<IdentityBinding[]>(`/api/identity/bindings${q}`);
}

export async function listDirectory(): Promise<DirectoryEntry[]> {
  return identityFetch<DirectoryEntry[]>("/api/identity/directory");
}

export async function publishDirectoryEntry(body: {
  did: string;
  display_name?: string;
  base_url?: string | null;
  domain?: string | null;
}): Promise<DirectoryEntry> {
  return identityFetch<DirectoryEntry>("/api/identity/directory", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
