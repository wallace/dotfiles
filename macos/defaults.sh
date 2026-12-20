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

# ---------------------------------------------------------------------------
# Keyboard: disable Spotlight hotkeys
# ---------------------------------------------------------------------------
#
# Frees Cmd-Space (and Cmd-Opt-Space) for other launchers. These live in
# com.apple.symbolichotkeys:
#   64  Show Spotlight search          Cmd-Space      (32, 49, 1048576)
#   65  Show Finder search window      Cmd-Opt-Space  (32, 49, 1572864)
# Parameters are (ASCII char, virtual key code, modifier mask). The binding is
# kept so re-enabling in System Settings restores the usual shortcut.

say "Disabling Spotlight hotkeys"

disable_hotkey() {
  local id="$1" mods="$2"
  defaults write com.apple.symbolichotkeys AppleSymbolicHotKeys -dict-add "$id" "
    <dict>
      <key>enabled</key><false/>
      <key>value</key>
      <dict>
        <key>parameters</key>
        <array><integer>32</integer><integer>49</integer><integer>$mods</integer></array>
        <key>type</key><string>standard</string>
      </dict>
    </dict>"
}

disable_hotkey 64 1048576
disable_hotkey 65 1572864

# Apply without logging out (private tool; skip quietly if Apple removes it).
ACTIVATE=/System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings
[ -x "$ACTIVATE" ] && "$ACTIVATE" -u || true

# ---------------------------------------------------------------------------
# Alfred: hotkey -> Cmd-Space
# ---------------------------------------------------------------------------
#
# Alfred keeps the hotkey per machine in its (possibly synced) preferences
# bundle, at preferences/local/<localhash>/hotkey/prefs.plist; prefs.json
# says which bundle and hash this machine uses. Alfred only grabs the hotkey
# at launch, so it must be restarted after Spotlight releases Cmd-Space.
# Skipped if Alfred hasn't been launched yet (no prefs.json).

ALFRED_JSON="$HOME/Library/Application Support/Alfred/prefs.json"
if [ -f "$ALFRED_JSON" ]; then
  say "Setting Alfred hotkey to Cmd-Space"

  bundle=$(plutil -extract current raw -o - "$ALFRED_JSON" 2>/dev/null ||
    echo "$HOME/Library/Application Support/Alfred/Alfred.alfredpreferences")
  hash=$(plutil -extract localhash raw -o - "$ALFRED_JSON")
  hotkey_dir="$bundle/preferences/local/$hash/hotkey"
  mkdir -p "$hotkey_dir"

  cat > "$hotkey_dir/prefs.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>default</key>
    <dict>
        <key>key</key><integer>49</integer>
        <key>mod</key><integer>1048576</integer>
        <key>string</key><string> </string>
    </dict>
</dict>
</plist>
EOF

  # Restart Alfred so it picks up the hotkey. (AppleScript quit can hang.)
  if pgrep -x Alfred >/dev/null; then
    pkill -x Alfred || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do pgrep -x Alfred >/dev/null || break; sleep 1; done
    sleep 2
    open -b com.runningwithcrayons.Alfred || true
  fi
fi

say "Done"
