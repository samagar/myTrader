#!/usr/bin/env bash
# Keep myTrader running in the background and start it at login.
#   scripts/launchd.sh install     write the launch agent and start it
#   scripts/launchd.sh status      is it running, and the last log lines
#   scripts/launchd.sh restart     stop and start it (after code changes)
#   scripts/launchd.sh uninstall   stop it and remove the launch agent
# Logs: ~/Library/Logs/myTrader/app.log
# The agent runs scripts/serve.py with the project's Python (not run.sh with bash): macOS lets only
# programs with Full Disk Access read ~/Documents, and Python and Node are the ones to allow.
set -eu
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.mytrader.app"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOGS="$HOME/Library/Logs/myTrader"
DOMAIN="gui/$(id -u)"

busy() { lsof -nP -iTCP:8000 -iTCP:5173 -sTCP:LISTEN >/dev/null 2>&1; }
loaded() { launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; }

case "${1:-}" in
  install)
    mkdir -p "$HOME/Library/LaunchAgents" "$LOGS"
    cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$ROOT/backend/.venv/bin/python</string><string>$ROOT/scripts/serve.py</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>HOME</key><string>$HOME</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardOutPath</key><string>$LOGS/app.log</string>
  <key>StandardErrorPath</key><string>$LOGS/app.log</string>
</dict>
</plist>
PLIST
    plutil -lint "$PLIST" >/dev/null
    if loaded; then launchctl bootout "$DOMAIN/$LABEL" || true; fi
    if busy; then
      echo "Written: $PLIST"
      echo "Not started: ports 8000 or 5173 are in use (a ./run.sh in a terminal?)."
      echo "Stop that with Ctrl-C, then run: scripts/launchd.sh restart"
      exit 0
    fi
    launchctl bootstrap "$DOMAIN" "$PLIST"
    echo "Installed and started. Logs: $LOGS/app.log"
    ;;
  restart)
    [ -f "$PLIST" ] || { echo "Not installed. Run: scripts/launchd.sh install" >&2; exit 1; }
    if loaded; then launchctl bootout "$DOMAIN/$LABEL" || true; fi
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do loaded || busy || break; sleep 1; done
    sleep 1
    if busy; then echo "Ports 8000/5173 are still in use; stop whatever holds them first." >&2; exit 1; fi
    launchctl bootstrap "$DOMAIN" "$PLIST"
    echo "Restarted."
    ;;
  status)
    if loaded; then echo "Loaded: $LABEL"; else echo "Not loaded"; fi
    lsof -nP -iTCP:8000 -iTCP:5173 -sTCP:LISTEN 2>/dev/null | awk 'NR>1{print $1, $9}' | sort -u || true
    [ -f "$LOGS/app.log" ] && tail -n 8 "$LOGS/app.log"
    ;;
  uninstall)
    if loaded; then launchctl bootout "$DOMAIN/$LABEL" || true; fi
    rm -f "$PLIST"
    echo "Removed. Logs are kept in $LOGS."
    ;;
  *)
    echo "Usage: scripts/launchd.sh install|restart|status|uninstall" >&2
    exit 2
    ;;
esac
