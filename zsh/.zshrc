export ZSH="$HOME/.oh-my-zsh"

# One OS probe, set before anything branches on it. $OSTYPE is a zsh builtin,
# so this costs no subshell -- the $(uname) calls it replaces ran on every
# shell start.
IS_MACOS=0; IS_LINUX=0
case "$OSTYPE" in
  darwin*) IS_MACOS=1 ;;
  linux*)  IS_LINUX=1 ;;
esac

# Consolidate all PATH exports at the beginning
export BUN_INSTALL="$HOME/.bun"
export PATH="$HOME/bin:$PATH"
export PATH="$BUN_INSTALL/bin:$PATH"
export PATH="$HOME/.local/bin:$PATH"
export PATH="$HOME/.rbenv/shims:$PATH"
export PATH="$HOME/.nodenv/shims:$PATH"

export GOPATH="$HOME/go"
export PATH="$PATH:${GOPATH}/bin"
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$PYENV_ROOT/bin:$PATH"
export PATH="$PATH:$HOME/.maestro/bin"

# macOS-only paths. Every one of these is a Homebrew prefix or a ~/Library
# location that does not exist on Linux: exporting them on phoenix points
# JAVA_HOME and DOTNET_ROOT at nothing and pads PATH with directories that
# never resolve. bash/.bash_profile has gated its equivalent block on
# `uname = Darwin` for a while; this brings .zshrc in line.
if (( IS_MACOS )); then
    export PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH"
    export PATH="/opt/homebrew/opt/mysql@5.7/bin:$PATH"
    export JAVA_HOME=/Library/Java/JavaVirtualMachines/zulu-17.jdk/Contents/Home
    export GEOS_LIBRARY_PATH=/opt/homebrew/lib
    export DOTNET_ROOT="/opt/homebrew/opt/dotnet/libexec"
    export ANDROID_HOME="$HOME/Library/Android/sdk"
    export PATH="$PATH:$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools"
fi

# Linux-only paths -- the mirror image of the block above.
if (( IS_LINUX )); then
    # restic repository for mail-backup, on the internal bulk volume. This
    # used to live on the T9 under /run/media, but a removable drive made the
    # backup dependent on someone remembering to plug it in -- and NTFS meant
    # every unclean unplug left the volume dirty and unmountable until it was
    # fixed by hand. /mnt/bulk is internal ext4, always present, so the backup
    # can be scheduled rather than run by hand.
    export MAIL_BACKUP_REPO="/mnt/bulk/mail-restic"
fi

# Check if system is Linux/Ubuntu (only init brew if installed)
if (( IS_LINUX )) && [ -x "/home/linuxbrew/.linuxbrew/bin/brew" ]; then
    eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv)"
fi

ZSH_THEME=""

# Pure prompt setup
if (( IS_LINUX )); then
    [ -d "/home/linuxbrew/.linuxbrew/share/zsh/site-functions" ] \
        && fpath+=("/home/linuxbrew/.linuxbrew/share/zsh/site-functions")
    [ -d "$HOME/.zsh/pure" ] && fpath+=("$HOME/.zsh/pure")
else
    fpath+=("/opt/homebrew/share/zsh/site-functions")
fi
autoload -U promptinit; promptinit
prompt pure

plugins=(git)

# Our own completion functions (_set-speaker-count, _transcript-speakers, ...).
# Must be on fpath before oh-my-zsh runs compinit.
[ -d "$HOME/.zsh/completions" ] && fpath=("$HOME/.zsh/completions" $fpath)

source $ZSH/oh-my-zsh.sh

# Voice-pipeline commands: one recording per line, newest first, with a
# heading per group (zsh otherwise packs entries that share a description
# into unreadable columns).
() {
  local ctx=':completion:*:*:(transcript-speakers|set-speaker-count|retranscribe):*'
  zstyle $ctx list-grouped false
  zstyle $ctx group-name ''
  zstyle $ctx sort false
  zstyle "$ctx:descriptions" format '%F{yellow}%B%d%b%f'
}

# Set a larger history size (after oh-my-zsh loads)
HISTSIZE=200000
SAVEHIST=200000

# Lazy load nvm
export NVM_DIR="$HOME/.nvm"
nvm() {
    unset -f nvm
    [ -s "/opt/homebrew/opt/nvm/nvm.sh" ] && source "/opt/homebrew/opt/nvm/nvm.sh"
    nvm "$@"
}

# Lazy load nodenv
nodenv() {
    unset -f nodenv
    eval "$(nodenv init -)"
    nodenv "$@"
}

# Use rvm in Codespaces, rbenv (lazy) everywhere else
if [ -n "$CODESPACES" ]; then
    [[ -s "$HOME/.rvm/scripts/rvm" ]] && source "$HOME/.rvm/scripts/rvm"
else
    rbenv() {
        unset -f rbenv
        eval "$(rbenv init -)"
        rbenv "$@"
    }
fi

# Lazy load pyenv
pyenv() {
    unset -f pyenv
    eval "$(pyenv init -)"
    pyenv "$@"
}

# direnv (cannot be lazy loaded - needs to hook every prompt)
if command -v direnv &> /dev/null; then
    eval "$(direnv hook zsh)"
fi

export EDITOR=nvim

# Aliases
if (( IS_MACOS )) && [[ -x /Applications/Tailscale.app/Contents/MacOS/Tailscale ]]; then
    alias tailscale="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
fi

# Base16 Shell with existence check
BASE16_SHELL="$HOME/.config/base16-shell/"
if [ -s "$BASE16_SHELL/profile_helper.sh" ]; then
    eval "$("$BASE16_SHELL/profile_helper.sh")"
fi

# Less configuration
export LESS="-RSM~gIsw"

# FZF configuration (with more focused search)
[ -f ~/.fzf.zsh ] && source ~/.fzf.zsh
export FZF_DEFAULT_COMMAND='rg --files --hidden --glob "!.git/*"'
export FZF_COMPLETION_TRIGGER=',,'

# Vi mode configuration
bindkey -v
export KEYTIMEOUT=1
bindkey '^R' history-incremental-search-backward
bindkey -M vicmd v edit-command-line

# Atuin replaces Ctrl-R and up-arrow history search while preserving zsh's
# history file as a fallback.
if command -v atuin &> /dev/null; then
    eval "$(atuin init zsh)"
fi

# Additional environment variables
export COMPOSE_PROFILES="tourneys,frontend"

# Source codespaces related things if we are in one
[ -n "$CODESPACES" ] && source $HOME/.zsh/codespaces.zsh

# Windows SSH Agent bridge (WSL2 only)
if [[ $(uname -r) == *"WSL2"* ]]; then
    export SSH_AUTH_SOCK="$HOME/.ssh/agent.sock"
    NPIPERELAY="/mnt/c/Users/jonat/go/bin/npiperelay.exe"
    SSH_BRIDGE_LOG="$HOME/.ssh/agent.sock.log"

    if ! ss -a 2>/dev/null | grep -q "$SSH_AUTH_SOCK"; then
        mkdir -p "$(dirname "$SSH_AUTH_SOCK")"
        rm -f "$SSH_AUTH_SOCK"
        (setsid socat UNIX-LISTEN:"$SSH_AUTH_SOCK",fork EXEC:"$NPIPERELAY -ei -s //./pipe/openssh-ssh-agent" &) >>"$SSH_BRIDGE_LOG" 2>&1
    fi
fi

# SSH Agent: macOS uses the launchd-managed agent (SSH_AUTH_SOCK is set
# automatically). On Linux, rely on systemd --user or your DE's agent.
# WSL2 handling above is the only case where we manage the socket ourselves.

# bun completions
[ -s "$HOME/.bun/_bun" ] && source "$HOME/.bun/_bun"

# Git rebase function - checkout main, pull, checkout branch, rebase main, and force push
grebase() {
    if [ -z "$1" ]; then
        echo "Usage: grebase <branch-name>"
        echo "Example: grebase wallace/axts-9-display-pain-level-in-web"
        return 1
    fi

    local branch="$1"
    echo "🔄 Checking out main..."
    git co main && \
    echo "⬇️  Pulling latest changes..." && \
    git pull && \
    echo "🔄 Checking out branch: $branch..." && \
    git co "$branch" && \
    echo "🔀 Rebasing $branch onto main..." && \
    git rebase main && \
    echo "⬆️  Force pushing..." && \
    ggfl
}
export TRANSCRIPT_ROSTER_DIR="$HOME/Documents/first-obsidian/03-Projects/transcript-pipeline"
export VOICE_PIPELINE_PYTHON="$HOME/.venvs/voice-pipeline/bin/python"
[ -f "$HOME/.config/voice-pipeline/env" ] && { set -a; source "$HOME/.config/voice-pipeline/env"; set +a; }

# ─── Copilot CLI: lean by default, load MCP servers & skills on demand ────────
#
# Default session loads NO MCP servers and NO custom skills. Sources & switches:
#   - User MCP servers   : ~/.copilot/mcp-config.json is empty (all moved to snippets)
#   - Built-in MCP        : github-mcp-server / computer-use -> off via the alias below
#   - Port MCP + skill    : port@agent-skills plugin disabled in ~/.copilot/settings.json
#   - Custom skills       : ~/.copilot/skills/ is empty (all moved to the library)
#   - Repo workspace MCP  : .github/mcp.json in a repo still loads; silence per-session with
#                           `copilot --disable-mcp-server <name>` (e.g. github-agentic-workflows)
#
# Library locations:
#   MCP snippets : ~/.copilot/snippets/mcp/<name>.json   (one server each)
#   Skills       : ~/.copilot/snippets/skills/<name>/    (each has a SKILL.md)
#
# Load things on demand with the copilot-load helper (~/.local/bin/copilot-load):
#   copilot-load list                                  # show available MCP + skills
#   copilot-load run --mcp datadog,splunk              # start with these MCP servers
#   copilot-load run --skill identify-noisy-neighbor   # start with this skill
#   copilot-load run --mcp datadog --skill adversarial-review -- -p "..."  # args after --
# Inside tmux, Copilot's pane/window name follows /rename for the duration of
# the run. Set COPILOT_TMUX_NAME=0 to keep tmux's normal automatic naming.
#
# Add new items interactively (prompts for details):
#   copilot-load add-mcp        # name, http/local, url or command+args, headers/env
#   copilot-load add-skill      # name, then copy a folder or scaffold a new SKILL.md
#
# Mid-session toggles inside Copilot: /mcp (servers), /skills (skills), /plugin (Port),
# and /env to see everything currently loaded.
#
# Restore-all (undo the lean defaults): copy back the newest backups -
#   ~/.copilot/mcp-config.json.bak.*  and  ~/.copilot/settings.json.bak.*
alias copilot='copilot --disable-builtin-mcps'
# autoMode context lives in an untracked file (ignored in settings.local.json).
# Only pass --settings when it exists: on a fresh machine the file is absent and
# `claude --settings <missing file>` refuses to start.
unalias claude 2>/dev/null
claude() {
  if [[ -f ~/.claude/automode.json ]]; then
    command claude --settings ~/.claude/automode.json "$@"
  else
    command claude "$@"
  fi
}
alias weechat='PYTHONHOME=/usr weechat'  # system python plugin; brew python3 on PATH hijacks its sys.path
[ -x /usr/bin/gsettings ] && alias gsettings='/usr/bin/gsettings'  # brew glib's gsettings has no dconf backend; writes a keyfile GNOME never reads
# chat: go to the running WeeChat if any tmux pane has it; otherwise start it in
# a new "chat" window (inside tmux) or a "chat" session (outside). tmux-run
# commands skip zsh aliases, so PYTHONHOME is spelled out here.
chat() {
  local cmd='PYTHONHOME=/usr weechat' target
  target=$(tmux list-panes -a -F '#{pane_current_command} #{session_name}:#{window_index}.#{pane_index}' 2>/dev/null |
    awk '$1 == "weechat" {print $2; exit}')
  if [[ -n $target ]]; then
    if [[ -n $TMUX ]]; then tmux switch-client -t "$target"; else tmux attach -t "$target"; fi
    tmux select-window -t "$target"; tmux select-pane -t "$target"
  elif [[ -n $TMUX ]]; then
    tmux new-window -n chat "$cmd"
  else
    tmux new -As chat "$cmd"
  fi
}

# 1Password's SSH agent, for tools that don't read ~/.ssh/config (which does
# set IdentityAgent). The socket is in a different place on each OS and this
# file is stowed on both, so branch rather than hardcoding the Linux path.
if (( IS_MACOS )); then
    export SSH_AUTH_SOCK="$HOME/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock"
elif (( IS_LINUX )); then
    export SSH_AUTH_SOCK="$HOME/.1password/agent.sock"
fi
