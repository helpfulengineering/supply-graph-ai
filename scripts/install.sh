#!/usr/bin/env sh
#
# Install and start an Open Hardware Manager node. No prompts, no arguments.
#
# Published as a release asset with a checksum, so the documented path is to
# fetch it, check it, and read it before running it:
#
#   curl -fsSLO https://www.openhardwaremanager.org/install.sh
#   curl -fsSLO https://github.com/helpfulengineering/supply-graph-ai/releases/latest/download/install.sh.sha256
#   sha256sum -c install.sh.sha256
#   sh install.sh
#
# The one-liner works too, for those who want it:
#
#   curl -fsSL https://www.openhardwaremanager.org/install.sh | sh
#
# Installation and configuration are deliberately separate. This script's job
# ends at a healthy, reachable instance; everything that needs a decision —
# which storage, which LLM — is configured afterwards through the running
# instance, in Settings.
#
# That separation is what makes it non-interactive rather than merely quiet. A
# piped script cannot prompt: its stdin is the script text, so a `read` either
# swallows the rest of the script or hits end-of-file. Rather than working
# around that with /dev/tty, there is nothing to ask.
#
# POSIX sh, not bash: the one-liner above runs under whatever /bin/sh is, which
# on Debian and Alpine is not bash.
#
# Environment:
#   OHM_VERSION   pin a version (default: the latest release)
#   OHM_PORT      host port for the web interface (default: 8080)
#   OHM_API_PORT  host port for the API (default: 8001)
#   OHM_API_BIND  host interface for the API port (default: 127.0.0.1).
#                 The web interface proxies /v1 over the container network, so
#                 nothing needs the API's host port to reach this node. Set it
#                 to 0.0.0.0 to use the node as an API server from another
#                 machine — and read #344 and #478 before you do.
#   OHM_DATA_DIR  host directory for data and configuration
#                 (default: ~/.ohm/node)
#   OHM_NAME      name prefix for the containers (default: ohm)
#   OHM_SECRETS_FILE
#                 where the node's admin key and encryption secrets are kept,
#                 and reused on a reinstall (default: ~/.ohm/<name>-secrets.env)

set -eu

IMAGE_REPO="${OHM_IMAGE_REPO:-touchthesun/openhardwaremanager}"
FRONTEND_REPO="${OHM_FRONTEND_REPO:-touchthesun/openhardwaremanager-frontend}"
RELEASES_API="${OHM_RELEASES_API:-https://api.github.com/repos/helpfulengineering/supply-graph-ai/releases/latest}"
# Two containers, because a node is two things. The API serves /v1; the web
# interface is a separate image that serves the pages and reverse-proxies /v1
# to the API, so the browser talks to one origin and there is no CORS to get
# wrong. Installing only the API would produce something healthy that an
# operator cannot open — and the next step this script prints, pasting a key
# into Settings, is a page the API does not serve.
PORT="${OHM_PORT:-8080}"
API_PORT="${OHM_API_PORT:-8001}"
# Loopback, because a bare `-p 8001:8001` binds every interface: a node
# installed on a laptop joining a cafe network would publish its raw API to
# that network. Same treatment #341 gave the monitoring port in compose.
API_BIND="${OHM_API_BIND:-127.0.0.1}"
DATA_DIR="${OHM_DATA_DIR:-$HOME/.ohm/node}"
NAME="${OHM_NAME:-ohm}"
API_NAME="${NAME}-api"
WEB_NAME="${NAME}-web"
NETWORK="${NAME}-net"
HEALTH_TIMEOUT="${OHM_HEALTH_TIMEOUT:-180}"

# One mount, not two. A fresh install writes its object storage and its
# configuration in different places, and if either is left in the container
# they die on the first upgrade — the configuration silently, which is worse,
# because the node comes back up pointed at whatever the environment says.
#
# Both live under /app/storage because the image's entrypoint already chowns
# that path to the unprivileged user it drops to; a volume mounted anywhere
# else would be root-owned and unwritable. The object store gets a subdirectory
# rather than the mount root, so the config file is not itself an object in the
# bucket it configures — it would otherwise be listed, served, and erased by a
# storage wipe.
#
# The node's identity keys are a third thing that must live on the mount. Left
# at its default, OHM_FEDERATION_DATA_DIR resolves under the unprivileged user's
# home, which the image never creates: the first identity mint fails with a 500,
# and the obvious workaround (mkdir /home/ohm) is worse, because the keys then
# live inside the container while the space claim they sign for persists on the
# mount — a claim whose admin can never sign again after the first upgrade.
# tests/parity/test_home_rooted_defaults.py fails if a home-rooted default is
# left unset here.
CONTAINER_MOUNT="/app/storage"
CONTAINER_OBJECTS="${CONTAINER_MOUNT}/objects"
CONTAINER_CONFIG="${CONTAINER_MOUNT}/config/storage-config.json"
CONTAINER_FEDERATION="${CONTAINER_MOUNT}/federation"

die() {
    printf '\n[X] %s\n' "$1" >&2
    shift
    for line in "$@"; do printf '    %s\n' "$line" >&2; done
    exit 1
}

say() { printf '  %s\n' "$1"; }

# A secret with no dependency on openssl, which is not everywhere. Hex from
# urandom is fine for both uses: the admin key is a bearer token, and the
# encryption salt and password are fed to PBKDF2.
mint() {
    if [ -r /dev/urandom ]; then
        LC_ALL=C tr -dc 'a-f0-9' < /dev/urandom 2>/dev/null | dd bs=1 count=48 2>/dev/null
    else
        die "Cannot generate a secret: /dev/urandom is not readable." \
            "This host cannot mint the credentials a node needs."
    fi
}

fetch() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$1" 2>/dev/null
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- "$1" 2>/dev/null
    else
        return 1
    fi
}

printf '\nOpen Hardware Manager\n\n'

# Run a command as root. `-n` on sudo: this script cannot supply a password
# (see the piped-stdin note at the top), so a sudo that needs one must fail
# fast, not hang.
as_root() {
    if [ "$(id -u)" -eq 0 ]; then
        "$@"
    elif command -v sudo >/dev/null 2>&1; then
        sudo -n "$@"
    else
        return 1
    fi
}

# Install Docker Engine from Docker's apt repository. Ubuntu/Debian only —
# that is the droplet / cloud-host case this script automates. Every apt call
# redirects stdin from /dev/null so a `curl | sh` pipe cannot feed the rest of
# this script into dpkg's prompts.
install_docker_apt() {
    # shellcheck disable=SC1091
    . /etc/os-release
    codename="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"
    arch=$(dpkg --print-architecture)
    case "${ID:-}" in
        ubuntu) docker_distro="ubuntu" ;;
        debian) docker_distro="debian" ;;
        *) return 1 ;;
    esac
    [ -n "$codename" ] && [ -n "$arch" ] || return 1

    export DEBIAN_FRONTEND=noninteractive
    as_root apt-get update -qq </dev/null || return 1
    as_root apt-get install -y -qq ca-certificates curl </dev/null || return 1
    as_root install -m 0755 -d /etc/apt/keyrings || return 1
    as_root curl -fsSL "https://download.docker.com/linux/${docker_distro}/gpg" \
        -o /etc/apt/keyrings/docker.asc || return 1
    as_root chmod a+r /etc/apt/keyrings/docker.asc || return 1

    # Heredoc on as_root's stdin reaches tee; do not redirect it away.
    as_root tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF || return 1
Types: deb
URIs: https://download.docker.com/linux/${docker_distro}
Suites: ${codename}
Components: stable
Architectures: ${arch}
Signed-By: /etc/apt/keyrings/docker.asc
EOF

    as_root apt-get update -qq </dev/null || return 1
    as_root apt-get install -y -qq \
        docker-ce docker-ce-cli containerd.io \
        docker-buildx-plugin docker-compose-plugin </dev/null || return 1

    # apt may leave the unit installed but inactive on a headless host.
    if command -v systemctl >/dev/null 2>&1; then
        as_root systemctl enable --now docker >/dev/null 2>&1 || \
            as_root systemctl start docker >/dev/null 2>&1 || true
    fi
    command -v docker >/dev/null 2>&1
}

# Convenience installer for non-apt Linux: Docker's own non-interactive script.
install_docker_get() {
    (command -v curl >/dev/null 2>&1 || command -v wget >/dev/null 2>&1) || return 1
    installer=$(fetch "https://get.docker.com") && [ -n "$installer" ] || return 1
    if [ "$(id -u)" -eq 0 ]; then
        printf '%s' "$installer" | sh
    else
        printf '%s' "$installer" | as_root sh
    fi
    command -v docker >/dev/null 2>&1
}

# --- Docker ---------------------------------------------------------------
# Auto-installed rather than a die-with-instructions, matching this script's
# no-prompt design: a fresh Linux host without Docker is the common case (a
# cloud droplet, a bare CI runner). Ubuntu/Debian get Docker's apt repo
# directly; other Linux falls back to get.docker.com. macOS is different —
# Docker Desktop needs a GUI to accept its license and start, so there is
# genuinely nothing to automate there, and that path still dies with
# instructions.
if ! command -v docker >/dev/null 2>&1; then
    case "$(uname -s)" in
        Linux)
            say "Docker: not found, installing ..."
            if ! as_root true >/dev/null 2>&1; then
                die \
                    "Docker is not installed, and this script cannot elevate to root." \
                    "Run as root, or install Docker yourself, then run this again:" \
                    "  https://docs.docker.com/get-docker/"
            fi
            installed=""
            if [ -r /etc/os-release ]; then
                # shellcheck disable=SC1091
                . /etc/os-release
                case "${ID:-}" in
                    ubuntu|debian)
                        install_docker_apt && installed="yes"
                        ;;
                esac
            fi
            if [ -z "$installed" ]; then
                install_docker_get && installed="yes"
            fi
            [ -n "$installed" ] || die \
                "Could not install Docker automatically." \
                "Install Docker yourself, then run this again:" \
                "  https://docs.docker.com/get-docker/"
            say "Docker: installed"
            ;;
        *)
            die \
                "Docker is not installed." \
                "OHM runs as a container. Install Docker, then run this again:" \
                "  https://docs.docker.com/get-docker/"
            ;;
    esac
fi

# A user just added to the docker group by the install above isn't in that
# group in THIS shell — group membership is read at login, not re-checked —
# so a plain `docker info` can fail here even though the daemon is fine and
# `docker` will work for the operator on their next login. Fall back to sudo
# for the rest of this run rather than telling them to log out and back in.
# `-n`: this script cannot supply a password (see the piped-stdin note at the
# top), so a sudo that needs one must fail fast, not hang.
if docker info >/dev/null 2>&1; then
    DOCKER="docker"
elif [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && sudo -n docker info >/dev/null 2>&1; then
    DOCKER="sudo -n docker"
    say "Docker: ok (via sudo — log out and back in to use docker without sudo)"
else
    die \
        "Docker is installed but not running." \
        "Start Docker Desktop (or the docker service) and run this again."
fi

[ "$DOCKER" = "docker" ] && say "Docker: ok"

# --- Version --------------------------------------------------------------
# Resolved at install time rather than hardcoded. A pinned version in this file
# would need a row in the version registry, whose own guidance prefers floating
# pointers to registry rows.
if [ -n "${OHM_VERSION:-}" ]; then
    VERSION="${OHM_VERSION#v}"
    say "Version: ${VERSION} (pinned)"
else
    TAG=$(fetch "$RELEASES_API" | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    [ -n "$TAG" ] || die \
        "Could not resolve the latest release." \
        "Check network access to api.github.com, or pin a version:" \
        "  OHM_VERSION=0.11.1 sh install.sh"
    VERSION="${TAG#v}"
    say "Version: ${VERSION} (latest release)"
fi

IMAGE="${IMAGE_REPO}:${VERSION}"
FRONTEND_IMAGE="${FRONTEND_REPO}:${VERSION}"

# --- Port -----------------------------------------------------------------
in_use=$($DOCKER ps --format '{{.Ports}}' 2>/dev/null || true)
for p in "$PORT" "$API_PORT"; do
    if printf '%s' "$in_use" | grep -q ":${p}->"; then
        die "Port ${p} is already in use by another container." \
            "Free it, or choose other ports:" \
            "  OHM_PORT=9080 OHM_API_PORT=9001 sh install.sh"
    fi
done

existing=$($DOCKER ps -a --format '{{.Names}}' 2>/dev/null || true)
for n in "$API_NAME" "$WEB_NAME"; do
    if printf '%s' "$existing" | grep -qx "${n}"; then
        die "A container named '${n}' already exists." \
            "Remove the old node if you meant to reinstall (its secrets are kept" \
            "and reused, so its saved settings stay readable):" \
            "  docker rm -f ${API_NAME} ${WEB_NAME}" \
            "Or install alongside it under another name:" \
            "  OHM_NAME=ohm-2 OHM_PORT=9080 OHM_API_PORT=9001 sh install.sh"
    fi
done

say "Ports ${PORT} and ${API_PORT}: free"

# --- Secrets --------------------------------------------------------------
# The most important thing this script does besides starting the container.
# Credential storage refuses to operate under the built-in default encryption
# keys, so a node installed without a minted secret is one whose FIRST
# configuration action fails — it starts, it looks healthy, and it cannot be
# given storage credentials.
# Both spellings, deliberately. OHM_ENCRYPTION_* is the current name; images
# published before that rename (#371, which landed after v0.11.1) read only
# LLM_ENCRYPTION_*, ignore the new names, and then refuse to start in
# production because they see no encryption configured. Since this script
# installs the LATEST RELEASE by default, it has to work with the images that
# actually exist, not only with the ones the current source would produce.
#
# Harmless on newer images: the resolver prefers OHM_ and only warns when it
# falls back, which it will not do while both are set. Remove the LLM_ pair
# once the oldest supported release understands OHM_.
#
# Kept, and reused. Minted fresh on every run, the pair that encrypts the saved
# storage settings changed whenever the node was reinstalled, and a node that
# can no longer read its settings starts anyway on local disk (#665). The file
# lives beside the data directory, not in it: the container mounts that, chowns
# it on every start, and a backup of it would carry the keys next to the data
# they encrypt.
SECRETS_FILE="${OHM_SECRETS_FILE:-${HOME}/.ohm/${NAME}-secrets.env}"

saved_secret() { sed -n "s/^$1=//p" "$SECRETS_FILE" | head -n 1; }

if [ -f "$SECRETS_FILE" ]; then
    ADMIN_KEY=$(saved_secret API_KEYS)
    ENCRYPTION_SALT=$(saved_secret OHM_ENCRYPTION_SALT)
    ENCRYPTION_PASSWORD=$(saved_secret OHM_ENCRYPTION_PASSWORD)
    [ -n "$ADMIN_KEY" ] && [ -n "$ENCRYPTION_SALT" ] && [ -n "$ENCRYPTION_PASSWORD" ] || die \
        "${SECRETS_FILE} is incomplete." \
        "It must hold API_KEYS, OHM_ENCRYPTION_SALT and OHM_ENCRYPTION_PASSWORD." \
        "Restore it from your backup. Do not delete it to get a fresh set: the" \
        "node's saved storage settings could then no longer be read."
    say "Credentials: reused from ${SECRETS_FILE}"
else
    # An operator bringing an existing node under this script passes the pair it
    # already runs on (`docker inspect` shows it), once.
    ADMIN_KEY="${API_KEYS:-}"
    ENCRYPTION_SALT="${OHM_ENCRYPTION_SALT:-}"
    ENCRYPTION_PASSWORD="${OHM_ENCRYPTION_PASSWORD:-}"

    if [ -n "$ENCRYPTION_SALT" ] || [ -n "$ENCRYPTION_PASSWORD" ]; then
        [ -n "$ENCRYPTION_SALT" ] && [ -n "$ENCRYPTION_PASSWORD" ] || die \
            "OHM_ENCRYPTION_SALT and OHM_ENCRYPTION_PASSWORD go together." \
            "Give both, or neither to mint a new pair."
    else
        if [ -e "${DATA_DIR}/config/storage-config.json" ]; then
            die "${DATA_DIR} holds saved storage settings, and there are no saved secrets to read them." \
                "A new set would make them unreadable, and the node would start on local disk." \
                "Pass the pair this node already runs on, once:" \
                "  docker inspect ${API_NAME}     (the Env section)" \
                "  OHM_ENCRYPTION_SALT=... OHM_ENCRYPTION_PASSWORD=... API_KEYS=... sh install.sh"
        fi
        ENCRYPTION_SALT=$(mint)
        ENCRYPTION_PASSWORD=$(mint)
    fi
    [ -n "$ADMIN_KEY" ] || ADMIN_KEY="ohm_$(mint)"

    [ -n "$ADMIN_KEY" ] && [ -n "$ENCRYPTION_SALT" ] && [ -n "$ENCRYPTION_PASSWORD" ] || die \
        "Failed to mint credentials." \
        "Without them the node could not be configured after install."

    (
        umask 077
        mkdir -p "$(dirname "$SECRETS_FILE")"
        printf 'API_KEYS=%s\nOHM_ENCRYPTION_SALT=%s\nOHM_ENCRYPTION_PASSWORD=%s\n' \
            "$ADMIN_KEY" "$ENCRYPTION_SALT" "$ENCRYPTION_PASSWORD" > "$SECRETS_FILE"
    ) || die \
        "Could not save the credentials to ${SECRETS_FILE}." \
        "Without them a reinstall could not read this node's saved settings."
    say "Credentials: minted, saved to ${SECRETS_FILE}"
fi

# --- Data directory -------------------------------------------------------
mkdir -p "$DATA_DIR" || die \
    "Could not create ${DATA_DIR}." \
    "Choose a writable location:" \
    "  OHM_DATA_DIR=/srv/ohm sh install.sh"

say "Data: ${DATA_DIR}"

# --- Start ----------------------------------------------------------------
printf '  Pulling %s ...\n' "$IMAGE"
$DOCKER pull "$IMAGE" >/dev/null 2>&1 || die \
    "Could not pull ${IMAGE}." \
    "Check the version exists and that this host can reach Docker Hub."

printf '  Pulling %s ...\n' "$FRONTEND_IMAGE"
$DOCKER pull "$FRONTEND_IMAGE" >/dev/null 2>&1 || die \
    "Could not pull ${FRONTEND_IMAGE}." \
    "Check the version exists and that this host can reach Docker Hub."

# A user-defined network, so the web container can reach the API by name.
$DOCKER network create "$NETWORK" >/dev/null 2>&1 || true

# LLM is enabled with no credential on purpose. It resolves from the credential
# store before the environment, and enabled-with-nothing-configured reports
# cleanly as unavailable — so "enabled" here means "a key added in Settings
# works without a restart". Installing with it disabled would produce a node
# that can never be given an LLM without reinstalling.
$DOCKER run -d \
    --name "$API_NAME" \
    --network "$NETWORK" \
    --restart unless-stopped \
    -p "${API_BIND}:${API_PORT}:8001" \
    -v "${DATA_DIR}:${CONTAINER_MOUNT}" \
    -e "API_KEYS=${ADMIN_KEY}" \
    -e "OHM_ENCRYPTION_SALT=${ENCRYPTION_SALT}" \
    -e "OHM_ENCRYPTION_PASSWORD=${ENCRYPTION_PASSWORD}" \
    -e "LLM_ENCRYPTION_SALT=${ENCRYPTION_SALT}" \
    -e "LLM_ENCRYPTION_PASSWORD=${ENCRYPTION_PASSWORD}" \
    -e "STORAGE_PROVIDER=local" \
    -e "LOCAL_STORAGE_PATH=${CONTAINER_OBJECTS}" \
    -e "OHM_STORAGE_CONFIG_PATH=${CONTAINER_CONFIG}" \
    -e "OHM_FEDERATION_DATA_DIR=${CONTAINER_FEDERATION}" \
    -e "LLM_ENABLED=true" \
    -e "ENVIRONMENT=production" \
    "$IMAGE" >/dev/null || die \
    "The API container failed to start." \
    "See what it said with:  docker logs ${API_NAME}"

say "API: started"

# --- Health ---------------------------------------------------------------
# The API first, because the web container proxies to it and would come up
# looking fine while every page it serves failed.
printf '  Waiting for the API '
elapsed=0
healthy=""
while [ "$elapsed" -lt "$HEALTH_TIMEOUT" ]; do
    if fetch "http://localhost:${API_PORT}/health" >/dev/null 2>&1; then
        healthy="yes"
        break
    fi
    if [ -z "$($DOCKER ps -q -f "name=^${API_NAME}$")" ]; then
        printf '\n'
        die "The API container exited while starting." \
            "See why with:  docker logs ${API_NAME}"
    fi
    printf '.'
    sleep 3
    elapsed=$((elapsed + 3))
done
printf '\n'

if [ -z "$healthy" ]; then
    # A half-installed node is worse than none: the next run would fail on the
    # name collision and the operator would have to work out why themselves.
    $DOCKER rm -f "$API_NAME" >/dev/null 2>&1 || true
    $DOCKER network rm "$NETWORK" >/dev/null 2>&1 || true
    die "The API did not become healthy within ${HEALTH_TIMEOUT}s." \
        "The container has been removed so you can run this again." \
        "If it keeps happening, start it by hand to see the logs:" \
        "  docker run --rm ${IMAGE}"
fi

say "API: healthy"

$DOCKER run -d \
    --name "$WEB_NAME" \
    --network "$NETWORK" \
    --restart unless-stopped \
    -p "${PORT}:8080" \
    -e "API_UPSTREAM_URL=http://${API_NAME}:8001" \
    "$FRONTEND_IMAGE" >/dev/null || {
    $DOCKER rm -f "$API_NAME" >/dev/null 2>&1 || true
    $DOCKER network rm "$NETWORK" >/dev/null 2>&1 || true
    die "The web container failed to start." \
        "The API container has been removed so you can run this again."
}

# 127.0.0.1 and /healthz, not localhost and /. Same trap the web image's own
# HEALTHCHECK hit: on Ubuntu, localhost prefers ::1, the published port is
# IPv4-only, and curl -f then fails every attempt while Next.js is up and
# logging Ready. /healthz is the cheap probe that does not SSR the homepage —
# material on a 1 GB droplet where / can stall under memory pressure.
printf '  Waiting for the web interface '
elapsed=0
web_up=""
while [ "$elapsed" -lt "$HEALTH_TIMEOUT" ]; do
    if fetch "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1; then
        web_up="yes"
        break
    fi
    printf '.'
    sleep 3
    elapsed=$((elapsed + 3))
done
printf '\n'

[ -n "$web_up" ] || die \
    "The API is healthy but the web interface did not answer on port ${PORT}." \
    "The API is still running and usable at http://localhost:${API_PORT}." \
    "See what the web container said with:  docker logs ${WEB_NAME}"

say "Web: ready"

# --- Done -----------------------------------------------------------------
# Say which interface the API landed on. An operator who overrode the default
# should see that it took effect; one who did not should learn the port exists
# and is deliberately local, rather than assuming it is exposed.
if [ "$API_BIND" = "127.0.0.1" ] || [ "$API_BIND" = "localhost" ]; then
    API_REACH="this machine only"
else
    API_REACH="published on ${API_BIND} — reachable from other machines"
fi

# The operator's own way in: a one-time link that makes them the first admin. The
# node decides, and refuses when it has an admin, so a reinstall does not hand out
# a new way in. Run in the container, where the key already is: here it would show
# in the host's process list. As the app's user, or its log files would be root's.
made=$($DOCKER exec -u ohm "$API_NAME" sh -c \
    'OHM_API_KEY="${API_KEYS%%,*}" ohm identity setup-link create --admin' 2>&1) || true
SETUP_PATH=$(printf '%s\n' "$made" | sed -n 's/^ *\(\/setup#[^ ]*\).*/\1/p' | head -n 1)

if [ -n "$SETUP_PATH" ]; then
    NEXT="  Next: open this link and choose a username and password. It makes you this
  node's admin. It works once, for 24 hours, so do not share it:

    http://localhost:${PORT}${SETUP_PATH}

  From another computer, put this machine's address in place of localhost.
  If you already have an account on this node, make that one an admin instead:
    http://localhost:${PORT}/docs/guides/manage-people/#make-someone-an-admin"
else
    case "$made" in
    *"already has an admin"*)
        NEXT="  Next: open http://localhost:${PORT} and sign in as usual." ;;
    *)
        NEXT="  A link to set up your admin account could not be made. Use the admin key
  instead: open http://localhost:${PORT}/settings/session and paste API_KEYS from
  the file above." ;;
    esac
fi

cat <<EOF

  Your node is running.

    Open        http://localhost:${PORT}
    API         http://localhost:${API_PORT}  (${API_REACH})

  Its admin key and encryption secrets are saved in
    ${SECRETS_FILE}
  (readable only by you). Keep that file with your backups: reinstalling reuses
  it, and the node's saved settings cannot be read without it.

${NEXT}

  The node starts on local storage in ${DATA_DIR}, which works. Point it at a
  cloud provider under Settings → Storage when you want to.

    docker logs ${API_NAME}                  what the API is doing
    docker stop ${API_NAME} ${WEB_NAME}      stop the node
    docker start ${API_NAME} ${WEB_NAME}     start it again

EOF
