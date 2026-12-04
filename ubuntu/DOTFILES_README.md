# Ubuntu provisioning

Scripts to take a fresh Ubuntu box to a working desktop — vim, Telegram,
Signal, 1Password, GitHub CLI, Claude Code, Claude Desktop, Dropbox and
Obsidian — using official, signed sources wherever the vendor offers them, and
saying so plainly where one does not.

The design goal is **auditability over convenience**. Everything here should be
something you can verify yourself, update through one channel, and reason about
six months from now.

## Quick start

```bash
git clone https://github.com/<you>/dotfiles.git ~/dotfiles
~/dotfiles/ubuntu/provision.sh
```

Or non-interactively, straight from the network:

```bash
curl -fsSL https://raw.githubusercontent.com/<you>/dotfiles/main/ubuntu/provision-minimal.sh | bash
```

Read the script before you pipe it into a shell. That goes for this one too.

## What you get

| Software | Source | Why |
|---|---|---|
| vim, git | Ubuntu archive (or your Brewfile) | Distro-maintained, security-patched by Canonical |
| Telegram Desktop | Ubuntu archive (`universe`) | Official Debian packaging, updates with the system |
| Signal Desktop | `updates.signal.org` | Signal's own signed apt repo — the only official Linux build |
| GitHub CLI | `cli.github.com` | GitHub's own signed repo; Ubuntu's `gh` lags badly on LTS |
| Claude Code | `claude.ai/install.sh` | Anthropic's native installer; self-updating binary |
| Claude Desktop | `downloads.claude.ai` | Anthropic's signed apt repo (Linux beta) |
| Dropbox | `linux.dropbox.com/ubuntu` | Dropbox's own signed apt repo, indexed per Ubuntu codename |
| Obsidian | GitHub releases (`obsidianmd/obsidian-releases`) | No apt repo exists — see [Obsidian: the exception](#obsidian-the-exception) |
| Ubuntu Pro | `ubuntu.com/pro` | Free personal tier; the only source of Canonical security updates for `universe` |
| WhatsApp | your browser | Meta ships no Linux client — see [WHATSAPP_ALTERNATIVES.md](WHATSAPP_ALTERNATIVES.md) |
| Caps Lock as Control | XKB `ctrl:nocaps` | No extra package and no input daemon; applies per seat, so Bluetooth keyboards get it too |

## Files

```
ubuntu/
├── provision-minimal.sh      # non-interactive; safe for curl | bash
├── provision.sh              # interactive; prompts for WhatsApp
├── harden-ssh.sh             # opt-in: sshd + ufw + fail2ban
├── tailscale.sh              # opt-in: Tailscale from its signed apt repo
├── remote-desktop.sh         # opt-in: GNOME RDP, allow-listed source
├── lib/
│   └── common.sh             # shared helpers, pinned key fingerprints
├── DOTFILES_README.md        # this file
└── WHATSAPP_ALTERNATIVES.md  # the WhatsApp situation, in detail
```

`provision-minimal.sh` inlines a copy of `lib/common.sh` so it works when piped
from curl, where a sibling file wouldn't exist. When run from a clone it sources
the real library instead. Changes to the security-critical helpers must be made
in **both** places.

## Ubuntu Pro

`provision.sh` checks whether the machine is attached to an Ubuntu Pro
subscription and reports what is missing. It does **not** attach for you.

The reason to bother: `universe` packages get no Canonical security support
without it, and this repo installs one that matters — `harden-ssh.sh` pulls in
`fail2ban`, which lives in universe. Attaching also enables `livepatch`, which
applies high and critical kernel CVE fixes without a reboot; that is the gap
`unattended-upgrades` cannot close on its own, since it can install a kernel
but not make it the running one.

Attaching is deliberately manual. `pro attach` with no token prints a short
code you approve in a browser, so the token never reaches argv, `ps`, or your
shell history — whereas a token passed as an environment variable or argument
would land in all three. That is a bad trade for a script that is otherwise
safe to read and re-run, so the script instructs rather than automates:

```bash
sudo pro attach      # no token argument — use the browser code flow
```

Attaching auto-enables `esm-infra`, `esm-apps` and `livepatch`. The script
re-checks each one individually afterwards, because attached is not the same
as covered — a service can be disabled on its own, and a box with `livepatch`
off still needs a reboot for every kernel CVE.

Verify coverage yourself:

```bash
pro security-status
```

Note this step is in `provision.sh` only, not `provision-minimal.sh`: the
attach flow needs a browser and a person, which is exactly what the minimal
script has neither of.

## Remote access (`harden-ssh.sh`, `tailscale.sh`, `remote-desktop.sh`)

Both deliberately **not** part of `provision.sh`. That script sets up a
workstation; these open a listening port and turn on a firewall, or join the
machine to a private network. A firewall switching on
as a side effect of installing Signal is how people lock themselves out of
machines they aren't sitting in front of.

```bash
./harden-ssh.sh                                  # keys only, SSH open to any source
SSH_ALLOW_FROM=192.168.1.0/24 ./harden-ssh.sh    # LAN only — the strongest option here
SSH_ALLOW_FROM="100.64.0.0/10 192.168.1.0/24" ./harden-ssh.sh   # tailnet or LAN
SSH_PASSWORD_AUTH=yes ./harden-ssh.sh            # also accept passwords
SSH_PORT=2222 ./harden-ssh.sh                    # non-default port
SSH_ALLOW_USERS="jrw deploy" ./harden-ssh.sh     # accounts allowed to log in
```

| Setting | Default | Notes |
|---|---|---|
| `PasswordAuthentication` | `no` | Keys always work. Passwords are opt-in because a reachable box with them enabled is guessed at continuously. |
| `PermitRootLogin` | `no` | Log in as yourself, then `sudo`. |
| `AllowUsers` | you alone | Every other account is refused before authentication, whatever its keys or password say. The script refuses a list that omits you. |
| ufw inbound | deny | The SSH allow rule is written *before* the policy flips — the reverse order is the classic way to lose a remote box. |
| fail2ban `sshd` | 5 tries / 10 min → 1 h | Ban time multiplies on repeat offences, up to a week. |

### Tailscale (`tailscale.sh`)

Same shape as every other vendor repo here: the signing key is pinned by
fingerprint (`2596A99EAAB33821893C0A79458CA832957F5868`) and verified from the
downloaded file before it goes anywhere apt would read it.

Two things specific to this one:

- **The apt suite is resolved, not assumed.** Tailscale publishes a separate
  suite per Ubuntu release and a new release can lag by weeks. The script reads
  this box's `VERSION_CODENAME`, probes that the suite exists, and stops with
  an explanation rather than silently substituting another codename — which
  would install binaries built against a different libc. `TS_SUITE=noble` is
  the escape hatch. The signing key itself is byte-identical across suites, so
  the pin does not move when the codename does.
- **It does not log you in.** `tailscale up` needs a browser flow or an auth
  key, and an auth key on a command line lands in `argv`, in `ps`, and in your
  shell history. Same reasoning that keeps `pro attach` manual in
  `provision.sh`: the script gets you one interactive command from done, then
  tells you what it is.

The two scripts compose. Tailscale assigns addresses from the `100.64.0.0/10`
CGNAT range, which `harden-ssh.sh` accepts as a source restriction directly:

```bash
./tailscale.sh && sudo tailscale up
SSH_ALLOW_FROM=100.64.0.0/10 ./harden-ssh.sh
```

That leaves sshd reachable over the tailnet and closed to the internet. Bring
Tailscale up *first*: `harden-ssh.sh` enables ufw immediately, and refuses to
do it over a remote session whose client IP is outside the allowed block.

### Remote desktop (`remote-desktop.sh`)

GNOME's RDP server, for when you want a GUI app from this box on another
screen. Faster than `ssh -Y`, which round-trips every drawing operation, and
unlike `waypipe` it works from macOS and Windows — neither has a Wayland
compositor for waypipe to draw on.

```bash
RDP_ALLOW_FROM=100.64.0.0/10 ./remote-desktop.sh              # tailnet only
RDP_ALLOW_FROM="100.64.0.0/10 192.168.1.0/24" ./remote-desktop.sh
```

`RDP_ALLOW_FROM` is **required**, where `harden-ssh.sh`'s `SSH_ALLOW_FROM` may
be left unset. That asymmetry is deliberate: sshd here is keys-only, so an
exposed port costs an attacker a key they do not have. RDP authenticates with a
username and password, which is a different class of risk, and defaulting to an
open port would be that trade made silently on your behalf.

Three things it handles that the Settings panel leaves you to find out about:

- **The certificate.** RDP will not start without one and `grdctl` has no
  command to generate one — the Settings panel does it out of sight. The script
  makes a self-signed cert when none exists, and leaves an existing one alone:
  regenerating changes the fingerprint and every client that trusted the old
  one starts warning again. The fingerprint is printed so you can check it on
  first connect rather than clicking through blind.
- **View-only is the default.** Leave it and the connection works, the desktop
  appears, and nothing responds to the mouse — which reads as a broken session
  rather than a setting. The script turns it off unless you ask for it.
- **Credentials stay manual.** `grdctl rdp set-credentials user pass` puts the
  password in `argv`, in `ps`, and in your shell history. The script reports
  whether credentials exist and tells you how to set them without that. Note
  that `grdctl status` prints the password in the clear, so it is not a command
  to run in front of an audience.

It adds ufw *rules* but never enables the firewall — that belongs to
`harden-ssh.sh`, which has the lockout guards for it. It configures the user
service, which shares the session you are logged into, so it stops answering
when you log out; Remote Login in Settings is the headless alternative.

Five things this script handles that a hand-rolled version usually doesn't:

- **Lockout by empty `authorized_keys`.** With passwords off, `authorized_keys`
  is the only way in — and on a fresh box it's empty. The script counts real
  keys in it before changing anything, and refuses to proceed with no terminal
  to confirm on. It also fixes the `StrictModes` permission trap: `sshd` ignores
  `authorized_keys` outright if `~`, `~/.ssh`, or the file is group-writable,
  and the only symptom is `Permission denied (publickey)` with a valid key.
- **The silent fail2ban failure.** The stock `sshd` jail reads `/var/log/auth.log`.
  Ubuntu server and cloud images from 24.04 on ship without `rsyslog`, so that
  file never appears — the jail starts cleanly, reports green, and bans nobody.
  The script picks the `systemd` journal backend when `auth.log` is absent.
- **Drop-in precedence.** `sshd` takes the *first* value it sees for a keyword,
  and among `sshd_config.d/*.conf` the lowest filename wins. A `50-cloud-init.conf`
  setting `PasswordAuthentication no` silently beats a later drop-in. The script
  names any conflicting file, then re-reads the *effective* config with `sshd -T`
  and warns if what you asked for is not what won.
- **Lockout refusal.** If it's running over SSH, it works out whether the
  client address is actually inside one of the `SSH_ALLOW_FROM` blocks rather
  than asking you to eyeball it — a question that gets easy to get wrong once
  the list has more than one entry, at the exact moment it matters. Provably
  outside means refuse, not prompt: answering "yes" there is a guaranteed
  disconnect. It only falls back to asking when the answer is genuinely
  undecidable (IPv6 on one side), and with no terminal to ask on, it aborts.
- **CIDRs that are wrong in silence.** `SSH_ALLOW_FROM` is validated properly,
  not just checked for a slash. `192.168.1.0/99` would make the rule match
  nothing and firewall SSH off from everyone; `192.168.1.5/24` has host bits
  the mask discards, so it quietly means all 254 addresses rather than the one
  you named. Both are refused, naming the block the input would really have
  meant. Leading zeros go too — `010.1.1.1` is octal to a shell doing
  arithmetic, and `inet_pton` has rejected the form for years.

Socket activation is handled too: on Ubuntu 22.10+ `ssh` is socket-activated, so
restarting `ssh.service` alone leaves the old port bound.

After it finishes, **open a second terminal and confirm you can still get in**
before closing the first. A broken SSH config only becomes obvious once the last
session ends.

## Security principles

### Official sources only

Every apt repository here is run by the vendor whose software it serves:
Canonical, Signal, GitHub, Anthropic, 1Password, Dropbox. No PPAs from
individuals, no third-party rebuilds, no "trusted" mirrors.

Where a vendor runs no repository at all, the package still comes from that
vendor's own build — never a repackager's. Obsidian is the only case, and it
gets [its own section](#obsidian-the-exception) rather than a footnote.

### Keys pinned by fingerprint

Downloading a signing key over HTTPS proves only that *something* answered for
that hostname. The scripts verify each key against a fingerprint hardcoded in
`lib/common.sh` and **refuse to install on mismatch**:

```
Anthropic    31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE
Signal       DBA36B5181D0C816F630E889D980A17457F6FB06
GitHub CLI   2C6106201985B60E6C7AC87323F3D4EA75716059
1Password    3FEF9748469ADBE15DA7CA80AC2D62742012EA22
Dropbox      1C61A2656FB57B7E4DE0F4C1FC918B335044912E
```

Verify them yourself against the vendors' own documentation:

- Anthropic — <https://code.claude.com/docs/en/setup#binary-integrity-and-code-signing>
- Signal — <https://signal.org/download/linux/>
- GitHub CLI — <https://github.com/cli/cli/blob/trunk/docs/install_linux.md>
- 1Password — <https://support.1password.com/install-linux/#debian-or-ubuntu>

Dropbox is the awkward one: it documents a keyserver fetch rather than a
fingerprint, and publishes the key itself only under its Fedora path. The pin
above is checkable against the Ubuntu archive it actually signs:

```bash
curl -fsSL https://linux.dropbox.com/ubuntu/dists/noble/Release.gpg \
  | gpg --list-packets | grep 'issuer fpr'
```

You can check any of them without running the scripts:

```bash
curl -fsSL https://updates.signal.org/desktop/apt/keys.asc | gpg --show-keys
```

> **Note:** the GitHub CLI key expires **2026-09-05**. When GitHub rolls it, the
> pin in `lib/common.sh` must be updated or `install_github_cli` will correctly
> refuse to proceed. This is the pin doing its job, not a bug.

### Keys scoped to their repository

Each key is installed to its own file under `/usr/share/keyrings/` and bound to
one repository with `signed-by=`. No key here can vouch for packages from any
other repo. The deprecated `apt-key add` pattern — which trusts a key for
*everything* — is not used.

### No snaps

`snapd` runs a root daemon, auto-updates on its own schedule, and offers
confinement that most desktop apps opt out of anyway. Its update path is opaque:
you cannot easily pin a version or defer a refresh. Everything here installs as
a `.deb` — from a signed repo wherever one exists — or as a user-owned binary
under `~/.local`.

### Dropbox: what apt actually installs

The signed repo is genuine, but the `dropbox` package is only the launcher and
the Nautilus extension. The sync engine itself is proprietary and is downloaded
into `~/.dropbox-dist` the first time you run `dropbox start -i` — outside apt,
after provisioning has finished.

That download *is* signature-checked, but only when `python3-gpg` can be
imported. Without it the launcher prints "we will not be able to verify binary
signatures" and installs the daemon anyway. The package merely `Suggests:` it,
so `install_dropbox` installs `python3-gpg` explicitly rather than leave the
only check on that binary silently switched off.

### Obsidian: the exception

Obsidian is the one thing here that no signed channel can deliver, and it is
worth stating rather than burying:

- There is **no Obsidian apt repository**. Every Linux artifact is a plain file
  on a GitHub release: no detached signature, no published checksum.
- Their own [download page](https://obsidian.md/download) labels the Flathub
  build **"Community maintained"**, so the Flatpak is not a first-party
  artifact either — and the snap is out under the rule above.
- That leaves the official `.deb` (amd64 only) as the only first-party package
  apt can install. `install_obsidian` resolves the newest one from the releases
  API, records its SHA-256 under
  `~/.local/share/dotfiles-provisioning/obsidian.sha256`, and installs it with
  `apt-get install ./file.deb` so dependencies resolve.

The recorded checksum proves nothing about the download it describes — there is
nothing upstream to compare it to. It makes the *next* one comparable, on this
box or another.

The real cost is the update path: **apt will never upgrade Obsidian.** The app
updates its own JavaScript layer in place, but the Electron shell underneath —
the browser engine you actually want patched — only moves when a new package is
installed. Re-running either provisioning script does that; nothing else will.

If that trade is not acceptable, the honest alternative is the Flatpak, which
does auto-update. It is community-built, by Obsidian's own labelling, which is
the trade in the other direction.

### Minimal privilege

- The scripts **refuse to run as root**. They call `sudo` only for apt and
  `/usr/share/keyrings`; everything under `$HOME` is written as you.
- `sudo` is primed once up front. Under `curl | bash` stdin is the script
  itself, so a mid-run password prompt would read script text as your password.
  The script fails with an explanation instead.
- Claude Code installs to `~/.local/bin` — no root, no system-wide install.

### One update path

```bash
sudo apt update && sudo apt upgrade    # Signal, Telegram, gh, Dropbox, Claude Desktop
claude update                          # Claude Code (also self-updates)
./provision.sh                         # Obsidian — nothing else will upgrade it
```

Everything except Claude Code and Obsidian flows through apt. That is the point:
one command tells you what is stale, and one command fixes it. Obsidian is
carved out for the reasons above, and it is the only thing here you have to
remember separately.

## Homebrew coexistence

This repo's `Brewfile` installs `vim`, `git`, `gh`, and other CLI tools. If
Linuxbrew is present, those shadow the apt copies on `PATH`, and you'd be
patching the same tool twice.

The scripts detect Homebrew and skip the apt copy of anything brew already
provides. The split:

- **apt** owns GUI apps and security-sensitive software (Signal, Telegram,
  Claude Desktop). Signed repos, pinned keys, one update channel.
- **brew** owns developer CLI tooling that outpaces Ubuntu LTS (ripgrep, delta,
  neovim, fzf). Not security-critical, and worth having current.

Homebrew is deliberately *not* used for the messaging apps. Bottles aren't
GPG-signed the way apt repos are — the trust is HTTPS plus checksums in a
formula — and brew updates outside `apt upgrade` on its own schedule. For an app
holding your private conversations, the signed-repo path is worth keeping. (It's
also moot in practice: casks are macOS-only, so Linuxbrew has no Signal or
Telegram to install.)

If you'd rather apt own everything, run `brew uninstall vim git gh` and re-run
the script.

## Idempotence

Safe to run repeatedly. Installed packages are skipped, apt sources are rewritten
only when their content changes, and `PATH` lines are added only if absent. Re-run
it after `apt upgrade`, on a second machine, or when you're unsure of the state.

## Customising

**Add a package from the Ubuntu archive** — edit `install_base`:

```bash
apt_install_unless_brew vim git ripgrep fd-find
```

**Add a third-party repo** — always with a pinned fingerprint:

```bash
readonly VENDOR_FPR="AAAA....."          # in lib/common.sh, verified out-of-band

install_vendor() {
  install_keyring "https://vendor.example/key.asc" \
                  "/usr/share/keyrings/vendor.gpg" "$VENDOR_FPR"
  write_apt_source /etc/apt/sources.list.d/vendor.list \
"deb [signed-by=/usr/share/keyrings/vendor.gpg] https://vendor.example/apt stable main"
  apt_update_once
  apt_install vendor-package
}
```

Then call it from `main()`. If a vendor publishes no fingerprint you can verify
independently, that is information about the vendor.

**Skip things** — `provision-minimal.sh` honours environment flags:

```bash
SKIP_DESKTOP=1 SKIP_SIGNAL=1 ./provision-minimal.sh    # headless box
SKIP_KEYBOARD=1 ./provision-minimal.sh                 # leave Caps Lock alone
SKIP_DROPBOX=1 SKIP_OBSIDIAN=1 ./provision-minimal.sh  # no GUI apps
```

The full set: `SKIP_DESKTOP`, `SKIP_SIGNAL`, `SKIP_1PASSWORD`, `SKIP_TELEGRAM`,
`SKIP_GH`, `SKIP_DROPBOX`, `SKIP_OBSIDIAN`, `SKIP_KEYBOARD`.

## Keyboard: Caps Lock as Control

`setup_keyboard` applies XKB's `ctrl:nocaps`. XKB maps per seat rather than per
device, so one setting covers the builtin keyboard, USB keyboards and Bluetooth
ones alike — nothing needs to run as root at input-event level, and no keyd-style
daemon gets added to the boot path.

It takes two writes, because two consumers read this and neither falls back to
the other:

| Write | Covers | Needs |
|---|---|---|
| `/etc/default/keyboard` (`XKBOPTIONS`) | virtual consoles, non-GNOME X11 | root; works headless |
| GSettings `org.gnome.desktop.input-sources xkb-options` | GNOME, Wayland and X11 | a session D-Bus |

GNOME never consults `/etc/default/keyboard`, so the desktop keeps stock Caps
Lock however that file reads — hence the second write, which is exactly the value
Settings → Keyboard produces. Without a session bus (`curl | bash` on a headless
box, or a bare SSH connection) that half is skipped with a warning rather than
written somewhere no session reads.

Both halves preserve any XKB options already configured and are idempotent. Each
warns and continues rather than calling `die()`: a keyboard that cannot be
remapped should not cost you the rest of the run.

There is deliberately no dconf system database. That would need
`/etc/dconf/profile/user`, which stock Ubuntu does not ship, and introducing it
rewires how every GSettings key on the box resolves — too much blast radius for
one modifier, and it would only set a *default* that the per-user value shadows.

To undo:

```bash
sudo sed -i 's/^XKBOPTIONS=.*/XKBOPTIONS=""/' /etc/default/keyboard
gsettings reset org.gnome.desktop.input-sources xkb-options
```

## Screenshot: Shift+Super+4

Apple keyboards have no Print Screen key, so `setup_screenshot_hotkey`
(`lib/common.sh`) adds the macOS chord **Shift+Super+4** (Shift+⌘+4) to
`org.gnome.shell.keybindings show-screenshot-ui`, next to `Print`. That opens
GNOME's screenshot UI in area-select mode. GNOME has no direct "area" binding:
`screenshot` (Shift+Print) captures the full screen immediately.

Ubuntu Dock binds the same chord by default (`app-shift-hotkey-4`, "new window
of dock app 4"). The script clears that, but only if it still has the stock
value, then restarts the dock extension. The dock only grabs its hotkeys when
it starts, so without the restart the chord keeps opening dock app 4. Skip all
of this with `SKIP_SCREENSHOT=1` (provision-minimal.sh).

**Use `/usr/bin/gsettings`, not the Homebrew one.** Homebrew's `glib` installs
a `gsettings` that comes first on PATH but has no dconf module. It writes to
`~/.config/glib-2.0/settings/keyfile` instead, reports success, and reads its
own writes back, while GNOME never sees them. The scripts wrap `gsettings` to
call `/usr/bin/gsettings` for this reason.

To undo:

```bash
gsettings reset org.gnome.shell.keybindings show-screenshot-ui
gsettings reset org.gnome.shell.extensions.dash-to-dock app-shift-hotkey-4
gnome-extensions disable ubuntu-dock@ubuntu.com && gnome-extensions enable ubuntu-dock@ubuntu.com
```

## Verifying what the scripts did

```bash
# Which repos are configured, and which key signs each
grep -r "" /etc/apt/sources.list.d/

# Confirm an installed keyring is the key you expect
gpg --show-keys /usr/share/keyrings/claude-desktop-archive-keyring.asc

# Where a package came from
apt-cache policy signal-desktop

# Confirm nothing arrived via snap
snap list 2>/dev/null || echo "snapd not installed — good"

# Obsidian is not in any repo — this is the record of what was installed
cat ~/.local/share/dotfiles-provisioning/obsidian.sha256

# Dropbox's daemon lives outside apt entirely
ls ~/.dropbox-dist 2>/dev/null || echo "daemon not fetched yet — run: dropbox start -i"
```

## Troubleshooting

**`claude: command not found` after install**
`~/.local/bin` isn't on `PATH` in the current shell. Open a new terminal, or:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

**`SIGNING KEY FINGERPRINT MISMATCH`**
The script is working as designed — the downloaded key is not what was pinned.
Either the vendor rotated their key (check their docs, then update the pin) or
something is intercepting the download. Do not bypass the check to "get it
working."

**`NO_PUBKEY BAA929FF1A7ECACE` on `apt update`**
Anthropic's keyring is missing or unreadable. Re-run the script, or fetch it
manually per <https://code.claude.com/docs/en/desktop-linux>.

**`E: Unable to locate package telegram-desktop`**
The `universe` component isn't enabled:

```bash
sudo add-apt-repository universe && sudo apt update
```

**`E: Unable to locate package claude-desktop`**
Check `dpkg --print-architecture` returns `amd64` or `arm64` — Anthropic
publishes no other architectures. Then confirm
`/etc/apt/sources.list.d/claude-desktop.list` exists and `apt update` reports no
errors for `downloads.claude.ai`.

**Signal skipped on arm64**
Expected. Signal ships official Linux builds for amd64 only. The community arm64
builds are exactly the unofficial binaries these scripts avoid.

**`sudo password required but stdin is not a terminal`**
You piped the script from curl and sudo needs a password. Run `sudo -v` first,
then re-run.

**AppImage won't launch (`dlopen(): error loading libfuse.so.2`)**
Ubuntu 22.04+ dropped FUSE 2: `sudo apt install libfuse2`.

## Scope

Single-developer machine setup. Not a fleet tool — there's no state reconciliation,
no inventory, no rollback. For managing more than a handful of boxes, use Ansible
or a real config-management system; the security reasoning here still applies.
