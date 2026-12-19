# dotfiles

Here lie my dotfiles. I'm using gnu-stow to manage installation of the dotfiles.
See <http://brandon.invergo.net/news/2012-05-26-using-gnu-stow-to-manage-your-dotfiles.html> for more information.

## Setup

### Prerequisites

#### macOS

```
$ # Install Homebrew if not already installed
$ /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
$ brew bundle # installs all things listed in Brewfile
```

#### WSL2 Ubuntu / Linux

```
$ # Install Homebrew (Linuxbrew)
$ /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
$ # Add brew to PATH (add to ~/.profile or ~/.bashrc for persistence)
$ eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv)"
$ brew bundle # installs all things listed in Brewfile
$ # Note: reattach-to-user-namespace and ical-buddy are macOS-only and will be skipped
```

##### Full Linux walkthrough (fresh box, nothing but the stock image)

`install.sh` does **not** apply here — its body is gated behind
`if [ "$CODESPACES" == "true" ]` and it exits without doing anything on an
ordinary machine. Use these steps instead.

**What a stock Ubuntu image actually gives you.** Checked against the
`ubuntu-standard` dependency set rather than assumed:

| Tool | Present on a fresh image? |
| --- | --- |
| `apt`, `wget`, `gpg`, `ca-certificates` | yes |
| `curl` | **no** — not in any `ubuntu-*` metapackage |
| `git` | **no** |
| `zsh` | **no** |
| `stow` | **no** |
| `gh` | **no** |

Three constraints fix the order below. Each one is a trap you only find by
hitting it:

1. **`curl` is not installed**, so the `curl … | bash` one-liner in
   `ubuntu/provision-minimal.sh`'s own header cannot be your first command on
   a truly fresh box. `wget` is there; `curl` is not.
2. **Homebrew cannot go first.** Its installer bails with *"You must install
   Git before installing Homebrew"* and the same for cURL, so brew is not a
   way to *obtain* git and curl — it is a consumer of them. This is why the
   Brewfile listing `git` and `zsh` does not help you here.
3. **The provisioning scripts install `git` and `gh`, but not `zsh` or
   `stow`.** Those two are yours to install, and `stow` is what places every
   dotfile in this repo — nothing works before it exists.

###### 1. apt bootstrap

Everything else depends on this, and apt is the only thing guaranteed present:

```
$ sudo apt update
$ sudo apt install -y curl git stow zsh
```

`git` and `curl` unblock both the clone and Homebrew; `stow` places the
dotfiles; `zsh` is the login shell. The provisioning script installs `git`
too and will simply no-op on it here.

###### 2. Clone

```
$ git clone https://github.com/wallace/dotfiles.git ~/dotfiles
```

###### 3. Provision the desktop (installs `gh`)

Run this before the shell setup — it is what gives you `gh`, Claude Code, and
the rest, all from GPG-signed vendor repos:

```
$ cd ~/dotfiles && ./ubuntu/provision.sh
```

It prompts for WhatsApp and Ubuntu Pro, so it needs a terminal it can read
from. For an unattended box, or one where you have not cloned yet:

```
$ ./ubuntu/provision-minimal.sh                       # non-interactive
$ wget -qO- https://raw.githubusercontent.com/wallace/dotfiles/main/ubuntu/provision-minimal.sh | bash
```

Note `wget -qO-`, not `curl`, in that last form — it is the case where curl
may not exist yet. Read the script before piping it into a shell. Both are
safe to re-run; see [Ubuntu desktop provisioning](#ubuntu-desktop-provisioning)
below for what they install and why.

###### 4. Homebrew and the Brewfile

Legal only now that step 1 supplied git and curl:

```
$ /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
$ eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv)"   # needed now; .zshrc handles it later
$ cd ~/dotfiles && brew bundle
```

Every formula in the Brewfile ships a prebuilt Linux bottle (x86_64 and
arm64), so this downloads binaries rather than compiling. Homebrew's installer
may still ask for `build-essential`.

###### 5. oh-my-zsh and pure

`.zshrc` calls `source $ZSH/oh-my-zsh.sh` and `prompt pure` **unguarded**, so
zsh errors on every startup if either is missing. Both must land before you
stow. `brew bundle` in step 4 installed pure and `.zshrc` picks it up from
brew's `site-functions`; oh-my-zsh needs its own installer:

```
$ CHSH=no RUNZSH=no KEEP_ZSHRC=yes sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" "" --unattended --keep-zshrc
```

`CHSH`/`RUNZSH` are set as env vars, not just `--unattended`: the flag only
reaches the script through that empty `""` positional, and it prompts to
change your shell if it gets dropped. Step 8 changes the shell instead.

###### 6. Stow the dotfiles

`stow` refuses to clobber a real file, so clear the one oh-my-zsh just wrote:

```
$ mv ~/.zshrc ~/.zshrc.bak 2>/dev/null; rm -f ~/.zshrc
$ cd ~/dotfiles && stow -t ~ zsh bash git ssh vim nvim tmux readline ctags \
    base16-shell scripts claude copilot-cli atuin irb rspec rubygems \
    ruby_debugger rbenv obsidian kitty lein
```

If a stow step aborts on a conflict, dry-run it to see what is in the way:

```
$ stow -n -v -t ~ zsh
```

Back up whatever it names, remove it, and re-run.

`stow git` deliberately does **not** create `~/.gitconfig`, so write it by hand:

```
$ printf '[include]\n\tpath = ~/dotfiles/git/.gitconfig\n' > ~/.gitconfig
```

Skip this and none of the git configuration applies — the per-OS
`.gitconfig-{linux,macos,windows}` files are pulled in *by* `git/.gitconfig`,
and nothing loads it without that shim.

The indirection exists because `git config --global` writes to `~/.gitconfig`
whenever it exists, and tools use it without asking: `gh auth setup-git`, and
the "Authenticate Git with your GitHub credentials?" step of `gh auth login`,
both install a credential helper that way. When `~/.gitconfig` was a stow
symlink into this repo, those writes landed in the working tree — showing up as
an unexplained dirty `git/.gitconfig` after an unrelated `git push`, with a
duplicate credential block that shadowed the per-OS one. A real, untracked
`~/.gitconfig` absorbs them instead. See `git/.stow-local-ignore`.

###### 7. vim

```
$ mkdir -p ~/.vim-tmp && vim +PlugUpdate +qa
```

`.vimrc` bootstraps vim-plug itself; `~/.vim-tmp` prevents backup-write errors.

###### 8. Login shell

```
$ chsh -s "$(command -v zsh)"
```

Log out and back in for this to take effect.

###### 9. Sign in, and the one non-obvious gotcha

```
$ gh auth login
$ dropbox start -i     # fetches the proprietary daemon, then sign in
```

Answering yes to `gh auth login`'s "Authenticate Git with your GitHub
credentials?" is harmless — it writes into the untracked `~/.gitconfig` shim,
not this repo — but it is also unnecessary: the per-OS
`.gitconfig-{linux,macos,windows}` files already set the `gh` credential helper
with the right path for each platform.

**Commits will fail until you enable the 1Password SSH agent.** The `git`
package sets `commit.gpgsign=true` with `gpg.format=ssh` and
`/opt/1Password/op-ssh-sign` as the signer. If the agent is off, every commit
dies with:

```
error: 1Password: Could not connect to socket. Is the agent running?
fatal: failed to write commit object
```

Fix it in 1Password → **Settings → Developer → Use the SSH agent**, which
creates `~/.1password/agent.sock`. Running 1Password is not enough on its own —
the integration is a separate toggle. To sign without 1Password at all on a
machine with a TPM, see [git-sign-tpm](#git-sign-tpm-commit-signing-without-1password).

Finally, `Super+.` stays dead until you install the Emoji Copy extension by
hand — the provisioning script sets up the font, frees the hotkey, and
installs Extension Manager for you, but deliberately does not install
extensions. See [Ubuntu desktop provisioning](#ubuntu-desktop-provisioning).

###### 10. Remote access (optional, and last)

Steps 1–9 give you a working workstation and nothing listening on the network.
If you also want to reach this box from elsewhere, two opt-in scripts do that,
and the order between them matters:

```
$ ./ubuntu/tailscale.sh                                   # install, then: sudo tailscale up
$ SSH_ALLOW_FROM=100.64.0.0/10 ./ubuntu/harden-ssh.sh     # sshd reachable over the tailnet only
```

`SSH_ALLOW_FROM` is space-separated, so to reach the box over the tailnet from
anywhere *and* over the LAN when you are home — a useful fallback for when
Tailscale is logged out or expired:

```
$ SSH_ALLOW_FROM="100.64.0.0/10 192.168.50.0/24" ./ubuntu/harden-ssh.sh
```

Tailscale first, and `sudo tailscale up` before the second command. Tailscale
hands out addresses from `100.64.0.0/10`, so that `SSH_ALLOW_FROM` confines
sshd to your tailnet with no port open to the internet — but only if the
interface already exists when ufw comes up. `harden-ssh.sh` enables the
firewall immediately and will refuse to do so over a remote session whose
client IP falls outside the block, which is the failure mode it is protecting
you from.

If this box also runs the Proton VPN app with its kill switch on, Tailscale
goes offline: the kill switch's dummy default route swallows tailscaled's own
(fwmark `0x80000`) traffic. A NetworkManager dispatcher script routes just that
marked traffic out the real uplink on whatever network you're on, leaving the
kill switch in force for everything else:

```
$ sudo install -m 755 ubuntu/networkmanager/90-tailscale-killswitch-bypass /etc/NetworkManager/dispatcher.d/
$ sudo /etc/NetworkManager/dispatcher.d/90-tailscale-killswitch-bypass - up   # apply now
```

Skip Tailscale and `./ubuntu/harden-ssh.sh` alone is still fine — see
[Ubuntu desktop provisioning](#ubuntu-desktop-provisioning) for the variants.
Neither script runs as part of provisioning, and neither has been run on a box
just because steps 1–9 succeeded.

#### Ubuntu desktop provisioning

For a fresh Ubuntu box that also needs desktop apps (vim, Telegram, Signal,
1Password, GitHub CLI, Claude Code, Claude Desktop, Dropbox, Obsidian), see
[ubuntu/](ubuntu/). They also set up emoji input: the colour emoji font, the
ibus picker font, freeing `Super+.` for the Emoji Copy shell extension, and
Extension Manager to install it with — Ubuntu ships no graphical extension
manager of its own. Set `SKIP_EMOJI=1` to opt out.

```
$ ./ubuntu/provision.sh              # interactive
$ ./ubuntu/provision-minimal.sh      # non-interactive, curl|bash-safe
```

Both scripts also remap **Caps Lock to Control** via XKB's `ctrl:nocaps`, writing
`/etc/default/keyboard` for the consoles and GNOME's own `xkb-options` for the
desktop — GNOME ignores the former, so it takes both. XKB maps per seat, so
Bluetooth keyboards pick it up along with everything else. Set `SKIP_KEYBOARD=1`
to opt out.

They also install **waypipe**, the Wayland counterpart to `ssh -X`: it proxies
Wayland protocol messages over an SSH connection so a GUI app running on the
box draws on the machine you connected from. It forwards the protocol rather
than pixels, so the viewing end must speak Wayland too — Linux to Linux works,
but from macOS or Windows there is no compositor to receive it and you want
`ssh -Y` with an X server, or a remote desktop session, instead. Set
`SKIP_WAYPIPE=1` to opt out.

Neither script installs `zsh` or `stow`; those come from step 1 of the
walkthrough above, or from the Brewfile.

Everything installs from official, GPG-signed vendor repositories with keys
pinned by fingerprint — no snaps. The one exception is **Obsidian**, which runs
no apt repo and publishes no signatures or checksums at all; its `.deb` comes
from Obsidian's own GitHub releases, so apt will never update it and re-running
the script is how you upgrade. **Dropbox** is a normal signed repo, but note
that its apt package is only the launcher — `dropbox start -i` fetches the
proprietary daemon, so the scripts also install `python3-gpg`, without which
that download's signature goes unverified.

The scripts detect Homebrew and skip the apt copy of anything your Brewfile
already provides. See
[ubuntu/DOTFILES_README.md](ubuntu/DOTFILES_README.md) for the security
rationale and [ubuntu/WHATSAPP_ALTERNATIVES.md](ubuntu/WHATSAPP_ALTERNATIVES.md)
for the WhatsApp situation.

Remote access is two separate, opt-in scripts — a firewall shouldn't switch on,
and a box shouldn't join a VPN, as a side effect of installing desktop apps:

```
$ ./ubuntu/harden-ssh.sh                                  # sshd + ufw + fail2ban, keys only
$ SSH_ALLOW_FROM=192.168.1.0/24 ./ubuntu/harden-ssh.sh    # reachable from the LAN only
$ SSH_PASSWORD_AUTH=yes ./ubuntu/harden-ssh.sh            # also accept passwords
$ SSH_ALLOW_FROM="100.64.0.0/10 192.168.1.0/24" ./ubuntu/harden-ssh.sh   # tailnet or LAN
$ ./ubuntu/tailscale.sh                                   # Tailscale from its signed apt repo
$ RDP_ALLOW_FROM=100.64.0.0/10 ./ubuntu/remote-desktop.sh # GNOME RDP, tailnet only
```

`tailscale.sh` pins Tailscale's signing key by fingerprint like every other
vendor repo here, resolves the apt suite from this box's own Ubuntu codename
(and stops with an explanation rather than guessing when Tailscale has not
published for a new release yet), installs the package and starts `tailscaled`.
It does **not** log you in: `tailscale up` needs a browser flow or an auth key,
and an auth key on a command line is a secret in `argv` and your shell history
— the same reasoning that keeps `pro attach` manual. Run `sudo tailscale up`
yourself afterwards.

The two compose: `SSH_ALLOW_FROM=100.64.0.0/10 ./ubuntu/harden-ssh.sh` puts
sshd behind your tailnet with nothing exposed to the internet. Bring Tailscale
up first — see [step 10](#10-remote-access-optional-and-last).

#### Windows (Native)

For native Windows usage (not WSL), you can use the git configuration directly.

Run these in a **normal (not elevated)** PowerShell — `cd ~` first if it opened
in `C:\windows\system32`:

```
# Install Git first: gh's login step configures Git and fails without it
# ("unable to find git executable in PATH")
winget install --id Git.Git
winget install --id GitHub.cli

# Open a NEW PowerShell window so git and gh are on PATH, then:
gh auth login      # GitHub.com, web browser, HTTPS, "Set up gh as your Git credential helper"
gh auth setup-git  # re-run if gh auth login ran before Git was installed

# Clone into your home folder
cd ~
gh repo clone wallace/dotfiles
cd dotfiles

# Copy git config to user home directory
# Remove existing files if they exist (handles symlinks/junctions)
Remove-Item $env:USERPROFILE\.gitconfig -Force -ErrorAction SilentlyContinue
Remove-Item $env:USERPROFILE\.gitconfig-windows -Force -ErrorAction SilentlyContinue
Copy-Item .\git\.gitconfig $env:USERPROFILE\.gitconfig
Copy-Item .\git\.gitconfig-windows $env:USERPROFILE\.gitconfig-windows

# Create vim backup directory
New-Item -ItemType Directory -Force -Path $env:USERPROFILE\.vim-tmp
```

If winget fails with **exit code 1618** ("Another installation is already in
progress"), Windows Installer is busy — usually Windows Update or a background
app update. `Get-Process msiexec` showing more than one process confirms it.
Wait, or restart Windows to clear a stuck install. To skip Windows Installer
entirely, use the portable zip or Scoop:

```
winget install --id GitHub.cli --installer-type zip
# or
irm get.scoop.sh | iex
scoop install gh git
```

gh's default login uses an expiring token that it refreshes; Git only picks up
the refreshed token if gh is its credential helper, so don't skip
`gh auth setup-git` or HTTPS pulls start failing within hours. (Once the git
config below is copied in, `.gitconfig-windows` sets the same helper.)

Optional tools:

```
winget install dandavison.delta  # Better diff viewer
winget install junegunn.fzf      # Fuzzy finder for branch switching
```

PowerShell setup (zsh-like experience):

```
# Install Oh-My-Posh for prompt theming
winget install JanDeDobbeleer.OhMyPosh

# Install PowerShell modules (no admin rights required with -Scope CurrentUser)
Install-Module PSReadLine -Scope CurrentUser -Force
Install-Module Terminal-Icons -Scope CurrentUser -Repository PSGallery -Force
Install-Module PSFzf -Scope CurrentUser -Repository PSGallery -Force
Install-Module posh-git -Scope CurrentUser -Force
Install-Module z -Scope CurrentUser -Force

# Install PowerShell profile using hardlink (from the dotfiles directory)
# Note: Hardlinks work like symlinks but don't require admin privileges
New-Item -ItemType Directory -Force -Path "$env:USERPROFILE\Documents\PowerShell"
New-Item -ItemType HardLink -Path "$env:USERPROFILE\Documents\PowerShell\Microsoft.PowerShell_profile.ps1" -Target "$PWD\powershell\Documents\PowerShell\Microsoft.PowerShell_profile.ps1" -Force
```

Mouse scroll direction (natural / Mac-style, e.g. for a Magic Mouse). Windows
only offers this switch for touchpads; for mice it is a per-device registry
value, set by [windows/Set-MouseScrollDirection.ps1](windows/Set-MouseScrollDirection.ps1).
Connect the mouse, then in an **elevated** PowerShell:

```
# Natural scrolling for every connected mouse (-Filter '*004C*' = Apple mice only)
powershell -ExecutionPolicy Bypass -File .\windows\Set-MouseScrollDirection.ps1
# Undo
powershell -ExecutionPolicy Bypass -File .\windows\Set-MouseScrollDirection.ps1 -Direction Traditional
```

Switch the mouse off and on (or sign out and back in) afterwards. A Magic Mouse
needs Apple's Boot Camp driver or Magic Utilities before it scrolls at all.

One-click Remote Desktop to a Linux box (e.g. GNOME Remote Desktop over
Tailscale): [windows/New-RdpShortcut.ps1](windows/New-RdpShortcut.ps1) writes a
`.rdp` file to the Desktop and saves the login in Credential Manager, so
double-clicking connects with no prompts. Run it in a **normal** PowerShell as
the user who will use the shortcut (saved credentials are per Windows user):

```
powershell -ExecutionPolicy Bypass -File .\windows\New-RdpShortcut.ps1 -ComputerName <host-or-100.x-ip> -Name <label>
# Forget the saved login
cmdkey /delete:TERMSRV/<host-or-100.x-ip>
```

For GNOME Remote Desktop the login is the one set with
`grdctl rdp set-credentials`, not the Linux account password. On first connect,
tick "Don't ask me again for connections to this computer" at the certificate
warning.

#### All Platforms

Already covered by the [full Linux walkthrough](#full-linux-walkthrough-fresh-box-nothing-but-the-stock-image) — skip this if you followed it.

```
# set up oh-my-zsh
sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)"
# remove default zshrc from oh-my-zsh
rm ~/.zshrc
```

### Steps

#### Cross-platform packages (macOS and Linux)

```
stow zsh
stow bash
stow git   # note: does not create ~/.gitconfig
stow ssh
stow vim
stow nvim
stow tmux
stow readline
stow ctags
stow base16-shell
stow scripts
stow claude
stow copilot-cli
stow atuin
stow irb
stow rspec
stow rubygems
stow ruby_debugger
stow rbenv
stow obsidian
stow kitty
stow lein
```

`stow git` does not create `~/.gitconfig` — write the shim that loads the
tracked config, or none of the git settings apply:

```
$ printf '[include]\n\tpath = ~/dotfiles/git/.gitconfig\n' > ~/.gitconfig
```

It is a real file rather than a symlink on purpose, so that `git config
--global` writes from tools like `gh auth setup-git` land there instead of in
this repo. The [Linux walkthrough](#6-stow-the-dotfiles) has the full reasoning.

The `ssh` package carries the client config, and splits per-OS the same way
`git` does — `~/.ssh/config-linux` for phoenix, `~/.ssh/config-macos` for the
work laptop, selected at connect time. The split exists because 1Password's
SSH agent socket lives at a different path on each:

| | Agent socket |
| --- | --- |
| Linux (phoenix) | `~/.1password/agent.sock` |
| macOS (work laptop) | `~/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock` |

Two rules govern edits to it, both the opposite of what you'd assume:

- **First value wins.** `ssh_config` keeps the *first* value it sees for a
  keyword and ignores every later one, so the includes sit at the top and the
  shared `Host *` defaults at the bottom. Adding a setting *below* an existing
  one silently does nothing.
- **`Match` gates application, not parsing.** A file included inside a `Match`
  block whose predicate is false is still read and syntax-checked, and one
  unknown keyword is fatal — `ssh` then refuses to run for *every* host. So a
  macOS-only keyword like `UseKeychain` cannot go in a tracked file even inside
  a `Darwin` block, because the same file is stowed onto Linux. Platform-only
  settings belong in `~/.dotoverrides/ssh/*.conf`, which is untracked, included
  first, and therefore wins.

Verify a change without connecting anywhere:

```
$ ssh -G github.com | grep -iE 'identityagent|hashknownhosts'
```

### macOS-only packages

These place files under `~/Library` or depend on macOS-only facilities, so
skip them on Linux:

| Package | Why macOS-only |
| --- | --- |
| `hammerspoon` | Hammerspoon is a macOS-only automation app |
| `launchagents` | `~/Library/LaunchAgents` — launchd is macOS |
| `chime` | launchd agent plus a Swift CoreAudio helper |
| `voice-pipeline` | MacWhisper, `osascript`, and Keychain lookups |

```
$ stow hammerspoon
$ stow launchagents
$ stow chime
$ stow voice-pipeline
```

The mail packages (`mutt`, `msmtp`, `notmuch`, `isync`) used to live in this
list because they read the macOS Keychain and hard-coded Homebrew cert paths.
They are Linux-native now — see [Mail](#mail-neomutt--gmail) below.

`powershell` is Windows-only (`Documents/PowerShell`) — see the Windows
section above.

#### Afterwards

```
$ # install latest node version and set to global in nodenv
$ curl -fLo ~/.vim/autoload/plug.vim --create-dirs \
    https://raw.githubusercontent.com/junegunn/vim-plug/master/plug.vim
$ # run PlugInstall from within vim
$ mkdir ~/.vim-tmp # add vim backup directory to prevent errors like https://stackoverflow.com/questions/8428210/cannot-create-backup-fileadd-to-overwrite
$ mkdir ~/.gitshots # add for git picture capture on git actions
```

## Tools

### Global gitignore

`stow git` links `git/.config/git/ignore` → `~/.config/git/ignore`, which git reads by
default under XDG — no `core.excludesFile` setting required. It covers things that are a
property of *the machine and its tooling* rather than any one project: editor droppings
(`*~`, `*.swp`, `tags`, `Session.vim`), OS metadata (`.DS_Store`, `Thumbs.db`), local-only
helpers (`.envrc`, `.direnv/`, `.tool-versions`, REPL histories), and AI-assistant state
(`.claude/`).

Project-specific patterns deliberately stay **out** of it — those belong in the project's
own `.gitignore`, where collaborators get them too. A global rule that hides a file only
on your machine is a good way to forget to commit something everyone else needs.

Note the interaction with this repo: the stow packages live inside the working tree, so a
global rule like `.claude/` also matches `claude/.claude/`. Repo `.gitignore` outranks the
global file, so those exceptions are re-included in `.gitignore` at the root — see the
`claude/` and `ssh/` blocks there.

### voice-pipeline

Enriches MacWhisper voice-memo transcripts (dropped into my Obsidian inbox) with speaker
labels, a summary, and extracted action items. Two stages: a deterministic Python
preprocessor (parse segments → group speaker turns → de-noise → map `Speaker N` → names
→ `#github-handle` tags) and a local LLM pass via [Ollama](https://ollama.com)
(summary + todos, temperature 0, fully offline).

`stow voice-pipeline` links `bin/voice-transcript` → `~/bin/voice-transcript` and the
code → `~/.local/share/voice-pipeline/`. Extra setup:

```
$ pip install -r ~/.local/share/voice-pipeline/requirements.txt --break-system-packages
$ ollama pull qwen3:14b        # M-series/64GB: qwen3:32b also fine
$ # in zsh/.zshrc (or a private include), point at the vault roster dir:
$ export TRANSCRIPT_ROSTER_DIR="$HOME/Documents/<vault>/03-Projects/transcript-pipeline"
```

Run: `voice-transcript /path/to/Inbox/<file>.md` (`--no-llm` for the deterministic
stage only).

**Public-repo note:** the real `people.yaml` / `speakers.yaml` rosters map colleague
names to GitHub handles and are **not** committed here — they live in the private
Obsidian vault and are `.gitignore`d; only `*.example.yaml` templates ship in this repo.
The launcher reads all machine/vault paths from environment variables, so no home path
is hardcoded.

### claude-tmux-name

Names each tmux window after the Claude Code session running in it, so the status bar
reads `1 settleup  2 sys-health` instead of three windows all called `claude`.

No scraping involved: every live claude writes `~/.claude/sessions/<pid>.json`, which
already carries `name` (the TUI session name), `nameSource` (`user` if set with
`/rename`, otherwise `derived`) and `tmux` (`<session>:<window-id>.<pane-id>`). The
script reads those records, drops any whose pid is no longer running — pane ids get
recycled, so a stale record would rename an innocent window — and configures the
window around each pane to follow Claude's live title.

Claude sets the *pane* title itself — the session name once you `/rename`, a summary of
the conversation while the name is still auto-derived — and rewrites it the moment
either changes. `pane-border-status top` shows that above each pane, and the status bar
tracks the same string through `@wname` in `tmux/.tmux.conf`, so a `/rename` lands top
and bottom at once.

The script is what keeps `#W` itself honest, for `prefix-w`, `tmux ls` and anything else
reading window names. It enables a per-window automatic rename format that takes the
live Claude pane title where there is one and falls back to the JSON `name`. Because
Claude updates the pane title directly, `/rename` updates `#W` without waiting for
another hook.

On macOS the hook adds the standard Apple Silicon and Intel Homebrew bin directories to
`PATH` before looking for tmux. The script is compatible with Apple's Bash 3.2, so it
does not depend on a separately installed Homebrew Bash.

`stow claude` links `bin/claude-tmux-name` → `~/bin/claude-tmux-name`. Wiring:

- **Claude hooks** (the stowed `~/.claude/settings.json`) run it on `SessionStart`,
  `UserPromptSubmit` and `Stop`, plus `--clear` on `SessionEnd`.
- **prefix-N** (`tmux/.tmux.conf`) runs `--all`, sweeping every live session if a hook
  was missed.

```
$ claude-tmux-name          # this session only; needs CLAUDE_PID, i.e. a hook
$ claude-tmux-name --all    # sweep every live claude session
$ claude-tmux-name --clear  # drop the window override (SCOPE=window only)
```

Env knobs: `CLAUDE_TMUX_NAME_SCOPE=window|session` (default `window`),
`CLAUDE_TMUX_NAME_PREFIX` to prepend something like `cc:`, and
`CLAUDE_TMUX_NAME_ONLY_USER=1` to ignore auto-derived names like `jrw-9c` and only
follow `/rename`.

`SCOPE=session` renames the whole tmux session instead, for the one-claude-per-session
arrangement. That assumes exactly that: if two claudes ever share a tmux session they
would fight over the name on every hook, so the script detects it, leaves the name alone
and says which session it skipped.

### sig-send / sig-recv

Send and read Signal messages from the terminal, built on
[signal-cli](https://github.com/AsamK/signal-cli) (`brew install signal-cli`, linked to
the phone as a secondary device with `signal-cli link`).

```
$ sig-send alice "running late"            # -a FILE attaches; text can also come on stdin
$ sig-recv alice 2d                        # scrollback: 30m, 6h, 2d, 1w or all (default 1d)
$ sig-recv alice -f                        # scrollback, then print new messages as they arrive
$ sig-recv 2d                              # every configured contact; your lines read Me→ALICE
```

`stow scripts` links `bin/sig-send`, `bin/sig-recv` and the shared `bin/sig-common.sh` →
`~/bin/`.

**Public-repo note:** the scripts hold no names or numbers. Your own Signal number and
your contacts live in `~/.config/sig/contacts` (or `$SIG_CONTACTS`), which is not in this
repo — keep it `chmod 600`:

```
account=+15551234567
alice=+15557654321
```

**History is local.** signal-cli keeps no message history, and receiving takes messages
off the server for good, so everything received is appended raw (JSON lines, every sender,
not just configured contacts) to `~/.local/share/signal-log/messages.jsonl`; `sig-send`
adds what you send. Scrollback reaches back only as far as that log does. The log carries
senders' Signal names, so it stays out of repos too.

**Run signal-cli as a service** so you can send while `sig-recv -f` is listening:
signal-cli locks the account, so only one copy can run at a time. With the daemon up,
`sig-send` talks to its socket and `sig-recv` only reads the log; without it, both fall
back to running signal-cli themselves, and `-f` then blocks sending. The unit carries
your number, so it is not committed either — create
`~/.config/systemd/user/signal-cli.service`:

```
[Unit]
Description=signal-cli daemon (JSON-RPC socket; logs received messages)
After=network-online.target

[Service]
ExecStartPre=/usr/bin/mkdir -p %h/.local/share/signal-log
ExecStart=/home/linuxbrew/.linuxbrew/bin/signal-cli -a +15551234567 -o json daemon --socket %t/signal-cli/socket --receive-mode on-start
StandardOutput=append:%h/.local/share/signal-log/messages.jsonl
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```

```
$ systemctl --user enable --now signal-cli.service
$ journalctl --user -u signal-cli          # if messages stop arriving
```

While it runs, any other `signal-cli` command fails on the account lock; stop the service
first. Needs `jq` and `socat`.

### tetherd (iPhone texts and notifications on Linux)

[Tether](https://github.com/zackb/tether) reads and replies to the iPhone's SMS/iMessage
over Bluetooth MAP, pulls contacts over PBAP, and mirrors notifications over ANCS — no Mac
involved. `systemd/.config/systemd/user/tetherd.service` runs its daemon from login:

```
$ stow -t ~ systemd
$ systemctl --user daemon-reload
$ systemctl --user enable --now tetherd.service
$ tether --bt-connection                   # every line should read yes
```

Logs go to `~/.local/state/tether/tetherd.log`, not the journal.

**System setup, once per machine (not in this repo):**

- **BlueZ ≥ 5.86** for notification mirroring; messages and contacts work on older
  versions. Ubuntu 26.04 ships 5.85, so phoenix runs Ubuntu 26.10's `bluez 5.87-4`
  rebuilt locally as `5.87-4~26.04.1`. That version sorts above every 26.04 update and
  below 26.10's own, so a release upgrade replaces it. Fetch the source from Launchpad,
  `apt install` the Build-Depends from its `.dsc`, then build with a system-only PATH.
  Homebrew's `pkg-config` cannot see `/usr/lib` and fails configure on `libudev`:

  ```
  $ env -i HOME=$HOME PATH=/usr/sbin:/usr/bin:/sbin:/bin dpkg-buildpackage -us -uc -b
  $ sudo apt install ./bluez_*.deb ./bluez-obexd_*.deb ./libbluetooth3_*.deb ./bluez-cups_*.deb
  ```

- **Then `tether --bt-setup`**, which prints whatever is still missing. Do this before
  pairing, because a bond made without the experimental API has no LE half. That means
  the `--experimental` drop-in for `bluetooth.service`, and
  `sudo systemctl enable --now tether-btclass@hci0`.
- **Pair with `tether --bt-pair <addr>`**, never `bluetoothctl pair`, which makes a
  Classic-only bond that can never carry notifications. Keep the iPhone on Settings →
  Bluetooth so it is discoverable. Then, under (i) for this computer, turn on Show
  Message Notifications, Sync Contacts and Share System Notifications.

**Quirks the unit works around (tetherd 0.2.17):**

- **SIGTERM never stops it.** The handler only sets a flag that nothing wakes the main
  thread to check, so every stop ends in SIGKILL after `TimeoutStopSec=5`. Outside
  systemd, `kill -9` is the only thing that works.
- **Clients start their own daemon.** A `tether` call that finds no daemon forks one,
  with no opt-out. A stray left behind while the unit was stopped holds `tetherd.lock`,
  so the unit's `ExecStartPre` kills whatever holds it. If a CLI call ever hangs, look
  for an orphaned `btmgmt`: it inherits the daemon's socket and keeps it open after the
  daemon is gone. `fuser -v $XDG_RUNTIME_DIR/tether/tetherd.lock` shows who holds the
  lock.
- **Never run `tether` under `timeout`.** GNU `timeout` signals the whole process group,
  and a daemon forked from that call gets the SIGTERM too.

### git-sign-tpm (commit signing without 1Password)

An alternative signer for a Linux box with a TPM: commits are signed with a
TPM-sealed key that has a PIN, so signing does not depend on 1Password being
unlocked. You type the PIN yourself, and other programs cannot sign silently.

- **In a terminal** the PIN is asked for there, then cached for *that terminal
  only* (each tmux pane is separate) for 10 minutes from when you typed it. Using
  the cache does not extend it. Closing the pane, locking the screen, or running
  `git-sign-lock` (`--all` for every terminal) clears it sooner. A rebase that
  re-signs ten commits asks once.
- **With no terminal** (AI agents' shells, git GUIs, editors, background tools)
  the PIN is asked for every time and never cached. If the caller runs inside
  tmux, a popup opens on your most recently active client attached to that
  session, which works over SSH. It shows what is being signed and closes
  unanswered after 90 s (`GIT_SIGN_POPUP_WAIT`). Outside tmux, a GNOME dialog
  appears instead and closes after 60 s. With neither, signing fails at once and
  says to commit from your terminal.
- `git-sign-tpm --status` lists live caches. `GIT_SIGN_TTL` (seconds) changes the
  limit.

How: each signature goes through a private `ssh-tpm-agent` that loads only the
git key, on a socket under `$XDG_RUNTIME_DIR/git-sign/`. A watcher kills it, and
the PIN with it, when any limit is hit. A terminal is identified by its tty plus
the start time of its session leader, so a reused tty number never inherits a
cache. Verification (`git log --show-signature`) passes straight to `ssh-keygen`.
Anything running as you inside that terminal during the window can sign — run
`git-sign-lock` before running untrusted code.

`stow scripts` links `bin/git-sign-tpm` and `bin/git-sign-lock` → `~/bin/`. Setup,
once per machine:

```
$ sudo apt install ssh-tpm-agent keyutils     # keyutils: see below
$ mkdir -m 700 ~/.local/share/git-signing
$ ssh-tpm-keygen -f ~/.local/share/git-signing/id_ecdsa_tpm -C "git signing ($(hostname), TPM)"   # set a PIN
$ cat >> ~/.dotoverrides/gitconfig <<EOF
[user]
	signingkey = $HOME/.local/share/git-signing/id_ecdsa_tpm.pub
[gpg "ssh"]
	program = $HOME/bin/git-sign-tpm
EOF
$ echo "$(git config user.email) $(cut -d' ' -f1,2 ~/.local/share/git-signing/id_ecdsa_tpm.pub)" >> ~/.ssh/allowed_signers
$ gh auth refresh -h github.com -s admin:ssh_signing_key
$ gh ssh-key add --type signing -t "$(hostname) TPM" ~/.local/share/git-signing/id_ecdsa_tpm.pub
```

`~/.dotoverrides/gitconfig` is machine-local and included last, so it overrides the
1Password signer from `.gitconfig-linux` on this box only; delete it to switch back.
Gotchas, each found the hard way:

- **Keep the key out of `~/.ssh`.** The always-on `ssh-tpm-agent` loads every
  `.tpm` key under `~/.ssh`, subfolders included, and would offer it to any program.
- **`keyutils` is required.** Without `/sbin/request-key` the agent fails on every
  PIN-protected key with `failed getting pin for key: no such file or directory`
  and never prompts. Homebrew's `keyutils` does not provide it.
- **Don't guess the PIN.** Repeated wrong PINs trip the TPM's dictionary-attack
  lockout.

## Platform Notes

### Mail (neomutt + Gmail)

neomutt reads a local Maildir rather than talking to Gmail directly. `mbsync`
(from isync) fills that Maildir over IMAP, `notmuch` indexes it, `msmtp` sends,
and `w3m` renders HTML mail through `~/.mutt/mailcap`:

```
Gmail --IMAP--> mbsync --> ~/.mail --> notmuch --> neomutt --msmtp--> Gmail
```

This replaced offlineimap, which is a Python app in low-maintenance mode and a
poor bet against Python 3.14. isync is C, actively maintained, and reads the
password straight from the keyring with no helper script in between.

Setup, once per machine:

1. **Create an App Password.** Gmail rejects a plain account password over
   IMAP. Turn on 2-Step Verification, then generate one at
   <https://myaccount.google.com/apppasswords>. Google does *not* offer App
   Passwords on work/school accounts — a Workspace address needs OAuth2, which
   this config does not currently do.

2. **Store it in the login keyring.** Both `.mbsyncrc` and `.msmtprc` read this
   single entry, so the secret never lands on disk:

   ```
   $ secret-tool store --label='Gmail (mbsync)' \
       account jonathan.wallace@gmail.com server imap.gmail.com
   ```

3. **Stow, and create the Maildir root** — mbsync creates the folders beneath
   it but not the directory itself:

   ```
   $ cd ~/dotfiles && stow -t ~ mutt msmtp notmuch isync scripts
   $ mkdir -p ~/.mail/jonathanwallace-gmail.com
   ```

4. **Verify auth before syncing anything.** This lists folders without
   transferring mail:

   ```
   $ mbsync -l gmail-inbox
   ```

5. **First sync — inbox first.** The `gmail-archive` channel maps to
   `[Gmail]/All Mail`, which is the entire account history; its cold sync is
   long:

   ```
   $ mailsync gmail-inbox
   $ mailsync                 # the whole `gmail` group, when you're ready
   ```

   **Expect the archive sync to be interrupted.** Gmail caps IMAP downloads at
   2500 MB/day; All Mail here is ~4 GB, so the cold sync trips it and the
   server closes the connection with:

   ```
   IMAP error: unexpected BYE response: [OVERQUOTA] Account exceeded command or bandwidth limits.
   ```

   That is throttling, not corruption or misconfiguration. The block clears in
   about an hour (up to 24), and mbsync resumes exactly where it stopped --
   `.mbsyncstate.journal` records each transfer, so re-running picks up the
   remainder rather than restarting. Just run `mailsync gmail-archive` again,
   as many times as it takes. This is a one-time cost: once the archive is
   local, incremental syncs are tiny and never approach the limit.

   `mailsync` still indexes whatever landed before the cutoff, so mail stays
   searchable between attempts.

#### Automatic syncing

Two systemd user timers (the `systemd` package) keep the Maildir current, both
activating the same `mailsync@.service` template with the channel as the
instance name:

| Timer | Runs | Why that cadence |
| --- | --- | --- |
| `mailsync@gmail-inbox.timer` | every 5 min | Inbox-only syncs finish in seconds |
| `mailsync@gmail.timer` | hourly | Full sweep reconciles ~42k UIDs in All Mail; seconds once warm, minutes on a cold index |

```
$ stow -t ~ systemd
$ systemctl --user daemon-reload
$ systemctl --user enable --now mailsync@gmail-inbox.timer mailsync@gmail.timer
$ systemctl --user list-timers 'mailsync*'
```

Two things the units have to handle that are easy to miss:

- **PATH.** systemd's user manager runs with a minimal PATH containing neither
  Homebrew nor `~/bin`, so `mbsync`, `notmuch`, and `secret-tool` are all
  invisible to it. `mailsync@.service` sets PATH explicitly rather than
  depending on a login shell that never runs.
- **Overlap.** Both timers cover `gmail-inbox`, so about once an hour they
  collide on mbsync's per-mailbox lock. `mailsync` takes an `flock` first, so
  the second run waits its turn instead of failing spuriously.

Failures stay visible — `mailsync` returns mbsync's exit status, so a dropped
network or an OVERQUOTA throttle shows up in `systemctl --user status`, while
the timer keeps firing and the index still gets whatever arrived.

Note `Linger=no`: user timers run only while you are logged in. For syncing on
a headless or logged-out box, `sudo loginctl enable-linger $USER`.

Day to day, `O` in neomutt syncs everything and `o` syncs only the inbox. Both
call `mailsync`, which runs `notmuch new` afterwards — mbsync has no equivalent
of offlineimap's `postsynchook`, so the wrapper supplies it.

#### Gmail labels in neomutt

IMAP does not carry Gmail's labels. Every message `mbsync` writes to disk
arrives with no record of which labels it had, and no amount of local
processing reconstructs them — that information exists only on Google's
servers, which makes this a one-way door. Delete mail from Gmail to reclaim
storage and its labels go with it, even though the Maildir survives.

`mail-labels` closes that gap. Gmail exposes the mapping through the IMAP
extension `X-GM-RAW`, which accepts Gmail's own search syntax, so the script
walks each label and category, resolves the matches to Message-IDs, and applies
them to notmuch as `gmail/`-prefixed tags:

```
$ mail-labels --dry-run       # report counts, change nothing
$ mail-labels                 # every label, category, and is:important
$ mail-labels --skip-important
```

As notmuch tags these are live queries rather than the inert `X-Gmail-Labels`
header a Takeout export carries, so `tag:gmail/2020-taxes` works in neomutt
today. Re-running is safe: applying a tag a message already has is a no-op.

**Two things to know before relying on a run.**

It only tags what notmuch has indexed. A run against a half-synced archive
silently covers only the local part — the first run here applied 1,311 of 1,430
fetched tags, and three small hand-made labels came out empty because every one
of their messages lived in the un-synced remainder. The script's closing
`tagged N messages` counts Message-IDs fetched from Gmail, *not* tags applied,
so it will not tell you this happened. **Finish the archive sync first**, then
run it, then check `notmuch search --output=tags '*'`.

`is:important` is 22k messages against ~1.8k for everything else combined, and
resolving it means fetching that many Message-IDs. Worth skipping with
`--skip-important` while the account is still under the OVERQUOTA throttle.

Only adding is supported: a label removed in Gmail after a run leaves its tag
behind.

#### Reaching the tags from neomutt

`.muttrc` points neomutt at the same notmuch database, which is what makes
those tags visible. Without it neomutt only ever opens the plain Maildir
directories under `mailboxes` and the database may as well not exist:

- `nm_default_url` — must be an absolute path. Unlike `folder`, a leading `~`
  is rejected outright; `$HOME` does expand, which keeps the line portable.
- `%g` in `index_format` renders a message's tags, right-justified with `%>`
  so that varying tag lengths do not start every subject in a different column.
- `sidebar_format` uses `%D`, not `%B`. `%B` is the raw mailbox name, which for
  a notmuch search is the entire URL — the sidebar read `query=tag:unre`
  instead of `Unread`. `%D` is the descriptive name and falls back to the
  mailbox name for Maildirs.
- `named-mailboxes` declares saved searches. Note `virtual-mailboxes` is gone
  in current NeoMutt; this is its replacement.

Key bindings: **`X`** prompts for any notmuch query and opens the results as a
folder — the one that earns its keep, since a label needs no sidebar entry to
be reachable. **`L`** edits tags on the selected message, **`Ctrl-T`** expands a
thread. All three are notmuch-only and do nothing in a Maildir folder.

#### What the sidebar lists

Five Maildir folders, then saved notmuch searches. The searches are the useful
part, because a Gmail label is not a folder — a labelled message lives in All
Mail and carries the label, so syncing one mbsync channel per label would store
the same message many times over. `mail-labels` imports them as tags instead
and `named-mailboxes` puts them in the sidebar.

| Entry | Query | For |
| --- | --- | --- |
| Attachments, Unread, Last 7 days | `tag:attachment`, `tag:unread`, `date:7d..` | cross-folder views |
| Direct | `folder:INBOX and not (LIST_UNSUB:http* or LIST_UNSUB:mailto* or list:*)` | mail a person sent you |
| Bulk | `folder:INBOX and (LIST_UNSUB:http* or LIST_UNSUB:mailto* or list:*)` | mail a system sent you |
| Taxes 2020, Doblet, Domains, ProgramEquity | `tag:gmail/…` | the hand-made Gmail labels |

**The Direct/Bulk split replaces Gmail's category tabs**, which is the habit
they were supporting: skim the bulk, read the rest properly. It deliberately
does not reproduce the tabs themselves. `mail-labels` does import them —
`gmail/promotions`, `gmail/updates`, `gmail/social`, `gmail/forums`,
`gmail/primary` — but between them they cover 1,818 of 42,849 messages, a 4%
snapshot frozen at whenever it last ran, with nothing re-tagging mail that
arrives afterwards. A Promotions folder reading 231 while thousands of
promotional messages sat outside it would look authoritative and be wrong.
`gmail/important` has the same problem plus 22k messages that
`mail_check_stats` would re-count on every sidebar refresh.

Splitting on `List-Unsubscribe` instead uses a header the sender set, so it
covers all 42k messages and keeps working for mail that has not arrived yet.
It is a strong signal here: 577 of 757 sampled inbox messages carry it. INBOX
divides 911 direct against 1,783 bulk, and of the unread, 552 against 1,604 —
a fair measure of what the tab habit was actually protecting against.

The category tags are still there and still reachable with `X`
(`tag:gmail/promotions`), where a partial result reads as a query rather than
as a folder.

**`List-Unsubscribe` has to be indexed explicitly.** notmuch indexes a fixed
set of headers and that is not one, hence the `[index]` section in
`.notmuch-config`. Two traps:

```
$ notmuch config set index.header.LIST_UNSUB List-Unsubscribe
$ notmuch reindex '*'          # required; ~1 minute for 42k messages
```

The reindex has to be re-run after any change to the setting, or the prefix
silently matches nothing rather than erroring. And a bare `LIST_UNSUB:*`
wildcard does not work on a custom prefix — a query needs a real term, which is
why `.muttrc` matches the `http`/`mailto` that the header value always begins
with.

**These queries use `folder:INBOX` rather than `tag:inbox`** because the
folder is the ground truth the tag is derived from, so it cannot drift if the
hook below ever fails to run. Both give the same answer.

`tag:inbox` used to be useless as a filter: `[new] tags=unread;inbox;` applies
its tags to every message notmuch indexes regardless of folder, so all 42,849
carried it, archive included. `inbox` has been dropped from that list and a
`post-new` hook maintains it instead:

```
notmuch tag +inbox -- folder:INBOX and not tag:inbox
notmuch tag -inbox -- tag:inbox and not folder:INBOX
```

Both halves matter. In Gmail's model a message lives in All Mail and INBOX is a
label, so mbsync writes ~2.7k of the 42k into both directories at once;
archiving removes the Inbox label, mbsync expunges the INBOX copy, and the
archive copy remains. A hook that only added the tag would never let go of it
and the drift would return.

The hook lives in the repo and is stowed to `~/.mail-hooks`, pointed at by
`database.hook_dir`, rather than sitting untracked at `.notmuch/hooks` inside
the Maildir — that path is data, not configuration.

**Deletion semantics differ per folder, deliberately.** INBOX, sent, and drafts
use `Expunge Both`: in Gmail's IMAP model an expunge from INBOX merely removes
the Inbox label, so the message survives in All Mail — that is an archive, not
a delete. The `flagged` and `archive` channels use `Expunge Near`, because an
expunge in Starred or All Mail *is* a permanent Gmail delete. Local deletions
there stay local. This is the equivalent of offlineimap's `realdelete=no`.

Editing `.mbsyncrc` has one sharp edge: **a blank line ends a section.**
Comments inside a section are fine, but separate keywords with a blank line and
everything after it parses as a global, failing with "not a recognized
section-starting or global keyword".

### Backups (restic)

Three restic repositories, each with its own password in the login keyring:

```
~/.mail ─────────────────► /mnt/bulk/mail-restic   nightly  (mail-backup)
/mnt/bulk/{photos,gdrive} ► /mnt/t9/bulk-restic    weekly   (bulk-backup)

  both of the above ──────► b2:jrw-restic-offsite  weekly   (offsite-backup)
```

That is 3-2-1: three copies, two kinds of media, one off the premises.

Why restic rather than tarballs: snapshots are deduplicated and incremental, so
only changed data moves after the first run, and `restic check` can prove the
repository is still readable. A backup nobody has verified is not a backup.

Why the repositories are split the way they are: `mail-restic` lives on
`/mnt/bulk` and is therefore a second copy on the same disk as everything else
there. That survives an accidental delete or a corrupted file; it does not
survive the disk. The T9 is separate hardware in the same room, which covers a
dead disk and covers nothing about fire, theft, or a mistaken `sudo`. B2 is the
copy that survives the room.

#### Setup, once per machine

Each repository needs its own password in the keyring. **Keep both in
1Password** — the password is the encryption key, and losing it makes the
repository unrecoverable regardless of what the keyring holds:

```
$ secret-tool store --label='restic (mail backup)' service restic repo mail
$ secret-tool store --label='restic (bulk backup)' service restic repo bulk
$ secret-tool store --label='restic (offsite backup)' service restic repo offsite
```

B2 additionally needs its application key, stored as two more entries:

```
$ secret-tool store --label='B2 restic (keyID)' \
      service b2 repo offsite field account
$ secret-tool store --label='B2 restic (applicationKey)' \
      service b2 repo offsite field key
```

Note `secret-tool search` is unreliable here — it reports nothing even for
entries that demonstrably exist. `secret-tool lookup` is the authoritative
check.

`/mnt/bulk` is the internal 11 TB volume. The T9 is a removable 4 TB SSD, ext4,
mounted at `/mnt/t9` from `/etc/fstab` with `nofail` so an absent drive does not
block boot. Create the repositories once:

```
$ RESTIC_REPOSITORY=/mnt/bulk/mail-restic \
  RESTIC_PASSWORD_COMMAND='secret-tool lookup service restic repo mail' restic init
$ RESTIC_REPOSITORY=/mnt/t9/bulk-restic \
  RESTIC_PASSWORD_COMMAND='secret-tool lookup service restic repo bulk' restic init
```

Then enable the timers:

```
$ stow -t ~ systemd scripts
$ systemctl --user daemon-reload
$ systemctl --user enable --now mail-backup.timer bulk-backup.timer offsite-backup.timer
```

| Timer | Runs | Covers |
| --- | --- | --- |
| `mail-backup.timer` | daily 03:30 | `~/.mail`, including the notmuch database and its `gmail/` tags |
| `bulk-backup.timer` | Sun 04:30 | `/mnt/bulk/photos` and `/mnt/bulk/gdrive` |
| `offsite-backup.timer` | Sun 06:00 | both local repositories, copied to B2 |

Daily and weekly rather than hourly because every run does `forget --prune` and
a read-data check on top of the snapshot — far too much work to repeat hourly
for a Maildir that gains a few hundred messages a day, let alone photo trees
that change a few times a year. Daily also matches the retention ladder, which
keeps 14 dailies.

#### Details the units have to handle

- **PATH and environment.** systemd's user manager sees neither Homebrew nor
  `~/bin`, and never sources `.zshrc`. Both units set PATH explicitly, and
  `mail-backup.service` repeats `MAIL_BACKUP_REPO` because the export in
  `zsh/.zshrc` is invisible to it. **Those two have to be kept in step.**
- **`RequiresMountsFor=/mnt/bulk`.** Without it a failed mount leaves the
  mountpoint an empty directory, and restic cheerfully initialises a fresh
  empty repository inside it — reporting success while backing up nothing.
- **`SuccessExitStatus=75`** on `mail-backup`. It shares `mailsync`'s flock so a
  snapshot never races a sync, and gives up with 75/`EX_TEMPFAIL` after 15
  minutes. That is a scheduling collision, not a fault.
- **`SuccessExitStatus=69`** on `bulk-backup`. The T9 is removable, so most
  weeks it is simply not plugged in; `bulk-backup` exits 69/`EX_UNAVAILABLE`
  for that. Mapping it to success keeps the unit green for the expected case,
  so a red one means something actually broke. Check `journalctl --user -u
  bulk-backup` to see which runs did real work.
- **`SuccessExitStatus=69`** on `offsite-backup` too, for the same reason: B2
  unreachable or credentials rejected, caught by a `restic cat config` probe
  before any upload begins, is a laptop on a plane rather than a broken backup.
  A red unit then means a copy genuinely failed partway.
- **Ordering.** `offsite-backup` lists `After=mail-backup.service
  bulk-backup.service` and is scheduled an hour behind them, so it copies
  snapshots that have finished being written rather than last week's. `After=`
  only orders units that are *already* being started — it does not pull them
  in, so a local backup that failed or never ran does not block the copy of
  whatever else exists.

#### What is deliberately excluded

`bulk-backup` covers `photos` and `gdrive`, not all of `/mnt/bulk`.

`mail-restic` is excluded because it is already a restic repository with its
own timer. Nesting one inside another stores opaque encrypted packs that dedupe
against nothing — double the space, no recovery benefit. Use `restic copy` if
it ever needs replicating.

`photos/` is the one that cannot be reconstructed. Three separate Google Photos
exports went into it and **no single one was complete** — each carried whole
albums the others lacked, 307 files in each direction between the most recent
two. Downloading Takeout again would not reproduce it. Merge, do not replace:

```
$ unzip -q -n takeout-*.zip -d /mnt/bulk/photos
```

`-n` never overwrites, so the existing copy wins on collision and the archive
contributes only what is new. Where the same file differs between exports it is
usually harmless — Google re-renders `-edited.jpg` images on each export, and
`supplemental-metadata.json` carries a view counter that ticks up.

#### Offsite to B2

`offsite-backup` replicates both local repositories to Backblaze B2 with
`restic copy`, rather than backing up from source a second time. Copy preserves
snapshot IDs and history, so the offsite repository is a drop-in replacement in
a disaster rather than a parallel timeline with its own snapshots; it never
re-reads the source trees, so 27 GB of photos stay on disk while only new packs
move; and it inherits whatever retention `mail-backup` and `bulk-backup`
already decided, instead of needing a third forget policy kept in step.

B2 because the data is small once deduplicated and compressed — 25.5 GiB for
photos and gdrive, 11.9 GiB for mail, so roughly 37 GB, about $0.22/month.
Glacier is cheaper to hold and dear to read, and a backup you are reluctant to
restore from is a worse backup. B2 egress is free up to 3× stored, so a full
recovery costs nothing.

Server-side encryption is left **disabled** on the bucket, deliberately. Restic
encrypts client-side before anything is uploaded, so B2 only ever receives
opaque packs. SSE-B2 layered on top would defend against raw disk access in a
Backblaze datacenter — already defeated — while doing nothing about a
compromised account, which sees the data transparently decrypted.

**Two things will bite on a rebuild.**

*The repository must be created with `--copy-chunker-params`.* Restic chooses
chunker parameters per repository, and `restic copy` between repositories with
different parameters re-chunks every blob: nothing deduplicates and the whole
world uploads. This cannot be fixed afterwards — a mismatched repository has to
be recreated. Init it from an existing repository:

```
$ export B2_ACCOUNT_ID=$(secret-tool lookup service b2 repo offsite field account)
$ export B2_ACCOUNT_KEY=$(secret-tool lookup service b2 repo offsite field key)
$ RESTIC_REPOSITORY=b2:jrw-restic-offsite:restic \
  RESTIC_PASSWORD_COMMAND='secret-tool lookup service restic repo offsite' \
  RESTIC_FROM_REPOSITORY=/mnt/t9/bulk-restic \
  RESTIC_FROM_PASSWORD_COMMAND='secret-tool lookup service restic repo bulk' \
  restic init --copy-chunker-params
```

*B2 accounts ship with a storage cap, and the default is the 10 GB free tier.*
The first seed here died at 11.8 GB with `403: Cannot upload files, storage cap
exceeded` — after uploading 664 data packs but before writing a single snapshot
object, which left a repository full of data and nothing restorable in it.
Raise it under **Caps & Alerts** before the first seed; 100 GB leaves room over
the ~37 GB in use. Check the daily *download* cap at the same time — it does
not matter until a restore, which is exactly the wrong moment to discover it.

Nothing is lost when this happens: the packs already uploaded are reused, so
re-running picks up where it stopped rather than starting over.

The script does **no** `forget` or `prune`, on purpose — retention belongs to
the local repositories, and pruning independently here would either fight those
decisions or silently drift from them. `restic check` runs structure-only for a
related reason: `--read-data` would re-download the entire repository every
week, which the free egress allowance would not survive, and restic verifies
checksums on restore anyway.

**The offsite password is the single point of failure for disaster recovery.**
If the machine is gone, the keyring holding it went with it, and that password
in 1Password is the only thing between you and 37 GB of unrecoverable
ciphertext. Confirm it is reachable *without* this machine.

#### Google Drive and Takeout

`drive-backup` mirrors Drive to `/mnt/bulk/gdrive` with `rclone copy`,
deliberately not `sync` — sync mirrors deletions, which defeats the purpose
when the point is to delete from Google and keep the local copy. Google-native
files are exported to Office formats on the way out, or they would be silently
omitted. Needs `rclone config` once, which requires a browser for OAuth.
`drive-dupes` reports names Drive allows to collide but a filesystem does not.

`takeout-sweep` moves Takeout archives from `~/Downloads` to
`/mnt/bulk/takeout` as they land. It stages, it does not extract.

Verify a Takeout download before trusting it — this is cheap and catches the
silent truncation that is the whole reason to check:

```
$ unzip -tqq takeout-*.zip      # zip: CRC-checks every entry, silent on success
$ gzip -t /mnt/bulk/takeout/*.tgz
```

#### A caution learned the hard way

The T9 was NTFS until it was reformatted. Every unclean unplug left the volume
dirty and unmountable until someone ran `ntfsfix` by hand, and it eventually
accumulated real filesystem damage — 330 unreadable directory entries whose
`stat` returned `EINVAL`, which is what prompted re-downloading Takeout in the
first place. It is ext4 now. **Unmount before unplugging**
(`udisksctl unmount -b /dev/…`) regardless.

When addressing a disk in a destructive command, use `/dev/disk/by-id/` rather
than `/dev/sdX`. The letters are assignment order, not identity, and they *do*
move between boots — the T9 and the 11 TB bulk volume swapped letters partway
through this setup, which very nearly aimed a `wipefs` at the wrong disk.

### macOS-only packages

The following packages are only installed on macOS (no Linux bottles available):

- `reattach-to-user-namespace` - Required for tmux copy/paste integration on macOS
- `ical-buddy` - Calendar integration for Alfred workflow

### WSL2 / Linux considerations

- `.zshrc` already runs `brew shellenv` on Linux when `/home/linuxbrew/.linuxbrew/bin/brew` exists, so no shell-profile edit is needed once `zsh` is stowed. You do need `eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv)"` in the *current* shell before that point.
- tmux copy/paste works differently on Linux; `reattach-to-user-namespace` is not needed
- **brew vs apt:** brew owns the CLI tooling in the Brewfile; apt owns `stow` (needed to bootstrap) plus GUI and security-sensitive apps. Installing the same tool both ways leaves two copies with brew shadowing apt on `PATH` — [ubuntu/provision.sh](ubuntu/provision.sh) detects brew and skips the apt duplicate for exactly this reason.
- `install.sh` is Codespaces-only and is a no-op on a normal Linux box.

### Windows (Native) considerations

- The git configuration uses conditional includes (`includeIf`) to load platform-specific settings
- On Windows, `.gitconfig-windows` is automatically included when working in paths starting with `C:/`
- Uses VS Code as the default editor and merge tool
- GitHub CLI (`gh`) handles credential management
- Some shell-based aliases (like `find-merge`, `show-merge`) require Git Bash or WSL
- Line endings are set to `autocrlf = true` for Windows compatibility

### GitHub Codespaces

This repo is configured as a [personal dotfiles repo for Codespaces](https://docs.github.com/en/codespaces/customizing-your-codespace/personalizing-codespaces-for-your-account).

1. Go to **Settings > Codespaces > Dotfiles** and select this repository
2. `install.sh` runs automatically when a Codespace is created

The install script will:

- Switch the default shell to zsh and install Oh-My-Zsh
- Install tools via Homebrew (fzf, ctags, delta, ripgrep, etc.)
- Stow dotfiles for vim, git, zsh, tmux, and more
- Install vim plugins and Ruby gems

To override the default git email, set the `CODESPACE_GIT_EMAIL` environment variable in your [Codespaces secrets](https://github.com/settings/codespaces). Otherwise it defaults to `jonathan.wallace@gmail.com`.

To create a new Codespace from the CLI:

```
$ scripts/bin/new-codespace.sh <branch>
```

## TODOs

- [ ] switch to neovim??
- [ ] add copilot vim integration
