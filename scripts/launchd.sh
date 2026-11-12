#!/usr/bin/env bash
# Keep myTrader running in the background and start it at login.
#   scripts/launchd.sh install     write the launch agent and start it
#   scripts/launchd.sh status      is it running, and the last log lines
#   scripts/launchd.sh restart     stop and start it (after code changes)
#   scripts/launchd.sh uninstall   stop it and remove the launch agent
# Logs: ~/Library/Logs/myTrader/app.log
# bash is the program launchd starts and it does the cd itself: launchd's own WorkingDirectory would
# be read by launchd, which macOS does not let into ~/Documents or ~/Desktop. caffeinate (keeps the
# Mac awake) runs beside the app, not around it: a wrapper program would be the one macOS checks.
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
    <string>/bin/bash</string><string>-c</string>
    <string>cd "\$1" &amp;&amp; { /usr/bin/caffeinate -i -w \$\$ &amp; } &amp;&amp; exec /bin/bash ./run.sh</string>
    <string>mytrader</string><string>$ROOT</string>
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
    for _ in 1 2 3 4 5 6 7 8 9 10; do busy || break; sleep 1; done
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
