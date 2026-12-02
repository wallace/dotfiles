#!/usr/bin/env bash
#
# defaults.sh — macOS settings for a new user account.
#
# Run once as the new user (no sudo). Safe to re-run: each step overwrites
# rather than appends.
#
# Usage:
#   ~/dotfiles/macos/defaults.sh

set -euo pipefail

if [ "$(uname -s)" != "Darwin" ]; then
  echo "defaults.sh is macOS-only." >&2
  exit 1
fi

say() { printf '\n==> %s\n' "$*"; }

# ---------------------------------------------------------------------------
# Keyboard: Caps Lock -> Control
# ---------------------------------------------------------------------------
#
# System Settings stores this per keyboard (vendor/product ID) under
# com.apple.keyboard.modifiermapping.*, so it has to be redone for every
# external keyboard. hidutil remaps at the HID layer for every keyboard,
# including ones plugged in later, but the mapping is lost at logout, so a
# LaunchAgent reapplies it at each login.
#
# Usage IDs (HID Usage Tables, keyboard page 0x07):
#   0x700000039  Caps Lock
#   0x7000000E0  Left Control

say "Remapping Caps Lock to Control"

KEYMAP='{"UserKeyMapping":[{"HIDKeyboardModifierMappingSrc":0x700000039,"HIDKeyboardModifierMappingDst":0x7000000E0}]}'

# Takes effect now, for this session.
/usr/bin/hidutil property --set "$KEYMAP" >/dev/null

# Persist across logins.
LABEL="local.keyboard.capslock-to-control"
AGENT_DIR="$HOME/Library/LaunchAgents"
PLIST="$AGENT_DIR/$LABEL.plist"
mkdir -p "$AGENT_DIR"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>

    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/hidutil</string>
        <string>property</string>
        <string>--set</string>
        <string>$KEYMAP</string>
    </array>

    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
EOF

# Reload so a re-run picks up any change to the plist.
domain="gui/$(id -u)"
launchctl bootout "$domain/$LABEL" 2>/dev/null || true
launchctl bootstrap "$domain" "$PLIST"

say "Done"
