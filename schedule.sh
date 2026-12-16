#!/bin/bash
# Run fetch.py every hour in the background (macOS), so the dashboard stays current.
#   ./schedule.sh install     start hourly updates
#   ./schedule.sh uninstall   stop them
#   ./schedule.sh status      show whether it's running and the latest log lines
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.reeldashboard.fetch"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PY="$(command -v python3)"

case "${1:-}" in
  install)
    mkdir -p "$DIR/data" "$HOME/Library/LaunchAgents"
    cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DIR/fetch.py</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>StartInterval</key><integer>3600</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$DIR/data/fetch.log</string>
  <key>StandardErrorPath</key><string>$DIR/data/fetch.log</string>
</dict></plist>
PL
    launchctl unload "$PLIST" 2>/dev/null || true
    launchctl load "$PLIST"
    echo "✓ Hourly updates are on. Log: $DIR/data/fetch.log"
    ;;
  uninstall)
    launchctl unload "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "✓ Hourly updates are off."
    ;;
  status)
    launchctl list | grep "$LABEL" && echo "running" || echo "not scheduled"
    tail -n 5 "$DIR/data/fetch.log" 2>/dev/null || true
    ;;
  *) echo "Usage: ./schedule.sh install | uninstall | status"; exit 1 ;;
esac
