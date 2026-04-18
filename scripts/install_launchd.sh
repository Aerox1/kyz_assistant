#!/usr/bin/env bash
# Install / manage the macOS launchd service for the assistant agent.
#
# Usage (from anywhere):
#   scripts/install_launchd.sh install     (default) render plist, bootstrap service
#   scripts/install_launchd.sh uninstall    stop + remove the service
#   scripts/install_launchd.sh status       show launchctl state
#   scripts/install_launchd.sh tail         tail stdout + stderr logs
#   scripts/install_launchd.sh restart      bootout + bootstrap
#
# What it does:
#   - reads scripts/com.user.assistant-agent.plist (template with __PROJECT_ROOT__)
#   - substitutes the real project path
#   - writes to ~/Library/LaunchAgents/com.user.assistant-agent.plist
#   - launchctl bootstrap gui/<uid> ...  (new-style; works on modern macOS)

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
LABEL="com.user.assistant-agent"
PLIST_SRC="$HERE/$LABEL.plist"
PLIST_DST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID_NUM="$(id -u)"
DOMAIN="gui/$UID_NUM"
LOG_DIR="$PROJECT_ROOT/data/logs"

usage() {
    sed -n '2,20p' "$0" >&2
    exit 1
}

render_plist() {
    mkdir -p "$(dirname "$PLIST_DST")" "$LOG_DIR"
    if [[ ! -f "$PLIST_SRC" ]]; then
        echo "template missing: $PLIST_SRC" >&2
        exit 1
    fi
    sed "s|__PROJECT_ROOT__|$PROJECT_ROOT|g" "$PLIST_SRC" > "$PLIST_DST"
    chmod 644 "$PLIST_DST"
}

bootout_quiet() {
    # bootout exits non-zero if the service isn't loaded — swallow it.
    launchctl bootout "$DOMAIN/$LABEL" >/dev/null 2>&1 || true
}

cmd="${1:-install}"

case "$cmd" in
    install)
        render_plist
        bootout_quiet
        launchctl bootstrap "$DOMAIN" "$PLIST_DST"
        launchctl enable "$DOMAIN/$LABEL"
        echo "Installed $LABEL."
        echo "  plist : $PLIST_DST"
        echo "  logs  : $LOG_DIR/agent.{out,err}.log"
        echo "  project: $PROJECT_ROOT"
        echo
        echo "Verify:  $0 status"
        ;;
    uninstall)
        bootout_quiet
        rm -f "$PLIST_DST"
        echo "Removed $LABEL and $PLIST_DST."
        ;;
    restart)
        render_plist
        bootout_quiet
        launchctl bootstrap "$DOMAIN" "$PLIST_DST"
        echo "Restarted $LABEL."
        ;;
    status)
        echo "Domain: $DOMAIN"
        echo "Label:  $LABEL"
        echo "Plist:  $PLIST_DST"
        echo "---"
        if launchctl print "$DOMAIN/$LABEL" 2>/dev/null | head -30; then
            :
        else
            echo "(service not loaded)"
        fi
        ;;
    tail)
        mkdir -p "$LOG_DIR"
        touch "$LOG_DIR/agent.out.log" "$LOG_DIR/agent.err.log"
        exec tail -n 50 -F "$LOG_DIR/agent.out.log" "$LOG_DIR/agent.err.log"
        ;;
    *)
        usage
        ;;
esac
