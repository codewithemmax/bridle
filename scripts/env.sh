# Shared settings for scripts/*.sh. Source it, do not run it.
# Reads .env if present, otherwise uses the defaults from .env.example.

BRIDLE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -f "$BRIDLE_ROOT/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    . "$BRIDLE_ROOT/.env"
    set +a
fi

# Native bun in WSL wins over a Windows bun shim on PATH.
if [ -x "$HOME/.bun/bin/bun" ]; then
    PATH="$HOME/.bun/bin:$PATH"
fi

BRIDLE_VM_HOST="${BRIDLE_VM_HOST:-localhost}"
SSH_PORT="${SSH_PORT:-2222}"
AIPROXY_PORT="${AIPROXY_PORT:-7001}"
PANELD_PORT="${PANELD_PORT:-7002}"
VM_DIR="${VM_DIR:-$HOME/bridle-vm}"
VM_DIR="${VM_DIR/#\~/$HOME}"

SSH_OPTS=(-p "$SSH_PORT" -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
SCP_OPTS=(-P "$SSH_PORT" -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)

load_qnx_env() {
    if ! command -v qcc >/dev/null 2>&1; then
        if [ -f "$HOME/qnx800/qnxsdp-env.sh" ]; then
            # shellcheck disable=SC1091
            . "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
        else
            echo "error: qcc not found and ~/qnx800/qnxsdp-env.sh missing" >&2
            return 1
        fi
    fi
}

# T-6.3a: `pidin -p NAME` exits 0 even when nothing matches, so test for the name in its output.
# Prints a command for the VM's shell that succeeds only if a process called NAME is running.
pidin_has() { printf '%s' "pidin -p $1 -F %N 2>/dev/null | grep -qE \"(^|/)$1 *\$\""; }
