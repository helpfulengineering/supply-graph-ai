"""Canonical storage constants for object keys and metadata."""

from uuid import UUID

SUPPLY_TREE_SOLUTIONS_PREFIX = "supply-tree-solutions"
SUPPLY_TREE_SOLUTIONS_METADATA_PREFIX = f"{SUPPLY_TREE_SOLUTIONS_PREFIX}/metadata"

AUTH_API_KEYS_PREFIX = "auth/api-keys"
# digest -> key_id pointers, so a token resolves in one lookup (#409)
AUTH_API_KEY_INDEX_PREFIX = "auth/api-key-index"
# One object per revoked key, never overwritten or deleted (see AuthStorage)
AUTH_REVOCATIONS_PREFIX = "auth/revocations"
# digest -> account_id pointers, so a recovery code resolves in one lookup (#414)
AUTH_RECOVERY_INDEX_PREFIX = "auth/recovery-index"
# username -> account_id, so sign-in resolves in one lookup (#570)
AUTH_USERNAME_INDEX_PREFIX = "auth/usernames"
AUTH_ACCOUNTS_PREFIX = "auth/accounts"
# A minted invite and its digest pointer (#569). Credential-adjacent: a
# migrate, copy, or wipe of auth/ moves these too.
AUTH_INVITES_PREFIX = "auth/invites"
AUTH_INVITE_INDEX_PREFIX = "auth/invite-index"
# account_id -> its latest setup or reset link (see auth/setup_links.py)
AUTH_SETUP_LINKS_PREFIX = "auth/setup-links"
# account_id -> the admin role; session -> when its password was last entered for
# admin work, and when it last did some (see auth/admin_role.py)
AUTH_ADMINS_PREFIX = "auth/admins"
AUTH_ADMIN_UNLOCKS_PREFIX = "auth/admin-unlocks"
AUTH_ADMIN_ACTIVITY_PREFIX = "auth/admin-activity"
# How many sign-up, sign-in and recovery attempts a day, one object per server
# process (see auth/attempt_counts.py). Numbers only.
ATTEMPT_COUNTS_PREFIX = "auth/attempt-counts"
IDENTITY_GRANTS_PREFIX = "identity/grants"
# Members' identities; the private key inside each is encrypted
IDENTITY_KEYS_PREFIX = "identity/keys"
# account_id -> did, so each request resolves its caller in one lookup
IDENTITY_BY_ACCOUNT_PREFIX = "identity/by-account"
PROVENANCE_PREFIX = "provenance"
VISIBILITY_PREFIX = "visibility"
# How a manifest was generated, beside the design and out of its content hash.
GENERATION_PROVENANCE_PREFIX = "generation-provenance"
DISCLOSURE_PREFIX = "disclosure"
SPACE_CLAIMS_PREFIX = "identity/space-claims"
ATTESTATIONS_PREFIX = "identity/attestations"
BINDINGS_PREFIX = "identity/bindings"
DIRECTORY_PREFIX = "identity/directory"
LLM_CREDENTIALS_PREFIX = "llm/credentials"
# One object per language model run by a signed-out visitor, by UTC day
LLM_SIGNED_OUT_RUNS_PREFIX = "llm/signed-out-runs"
# Choices an operator makes while the node runs (see node_settings)
NODE_SETTINGS_PREFIX = "node-settings"

STORAGE_OBJECT_TYPE_SUPPLY_TREE = "supply_tree"
STORAGE_OBJECT_TYPE_SUPPLY_TREE_SOLUTION = "supply_tree_solution"
STORAGE_OBJECT_TYPE_SOLUTION_METADATA = "solution_metadata"
STORAGE_OBJECT_TYPE_API_KEY = "api_key"
STORAGE_OBJECT_TYPE_ACCOUNT = "account"
STORAGE_OBJECT_TYPE_CAPABILITY_GRANT = "capability_grant"
STORAGE_OBJECT_TYPE_PROVENANCE = "record_provenance"
STORAGE_OBJECT_TYPE_VISIBILITY = "record_visibility"
STORAGE_OBJECT_TYPE_GENERATION_PROVENANCE = "generation_provenance"
STORAGE_OBJECT_TYPE_DISCLOSURE = "record_disclosure"
STORAGE_OBJECT_TYPE_SPACE_CLAIM = "space_claim"
STORAGE_OBJECT_TYPE_ATTESTATION = "attestation"
STORAGE_OBJECT_TYPE_BINDING = "identity_binding"
STORAGE_OBJECT_TYPE_DIRECTORY = "directory_entry"
STORAGE_OBJECT_TYPE_LLM_CREDENTIAL = "llm_credential"

DEFAULT_SOLUTION_TTL_DAYS = 30


def build_solution_key(solution_id: UUID) -> str:
    """Build storage key for a supply tree solution payload."""
    return f"{SUPPLY_TREE_SOLUTIONS_PREFIX}/{solution_id}.json"


def build_solution_metadata_key(solution_id: UUID) -> str:
    """Build storage key for a supply tree solution metadata payload."""
    return f"{SUPPLY_TREE_SOLUTIONS_METADATA_PREFIX}/{solution_id}.json"
