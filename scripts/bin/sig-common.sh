# Shared setup for sig-send / sig-recv. Sourced, not executed.
# Contacts live in ~/.config/sig/contacts (override with SIG_CONTACTS), one per line:
#   account=+15551234567     # your own Signal number
#   alice=+15557654321       # a contact; type "alice", shown as "ALICE"
#   group:book=AbC...xYz=    # a group (sig-recv only); ID from `sig-recv --groups`
SIG_CONTACTS=${SIG_CONTACTS:-${XDG_CONFIG_HOME:-$HOME/.config}/sig/contacts}
LOG=${SIGNAL_LOG:-${XDG_DATA_HOME:-$HOME/.local/share}/signal-log/messages.jsonl}
SOCK=${XDG_RUNTIME_DIR:-/run/user/$UID}/signal-cli/socket

declare -A CONTACT=() GROUP=()
ACCOUNT=""
if [[ ! -r $SIG_CONTACTS ]]; then
  echo "${0##*/}: no contacts file at $SIG_CONTACTS (see sig-common.sh for the format)" >&2; exit 1
fi
# Split on the first "=" only: group IDs are base64 and end in "=", which read would drop.
while IFS= read -r line; do
  [[ $line == *=* ]] || continue
  key=${line%%=*}; val=${line#*=}
  key=${key//[[:space:]]/}; val=${val%%#*}; val=${val//[[:space:]]/}
  [[ -z $key || $key == \#* || -z $val ]] && continue
  if [[ $key == account ]]; then ACCOUNT=$val
  elif [[ ${key,,} == group:* ]]; then key=${key,,}; GROUP[${key#group:}]=$val
  else CONTACT[${key,,}]=$val; fi
done < "$SIG_CONTACTS"
[[ -n $ACCOUNT ]] || { echo "${0##*/}: no account= line in $SIG_CONTACTS" >&2; exit 1; }

# is_contact NAME -> success if NAME is a configured contact
is_contact() { [[ -n ${1:-} && -n ${CONTACT[${1,,}]+x} ]]; }

# contacts_json -> {"+number": "LABEL", ...} for every configured contact
contacts_json() {
  local k
  for k in "${!CONTACT[@]}"; do printf '%s\t%s\n' "${CONTACT[$k]}" "${k^^}"; done \
    | jq -Rn '[inputs | split("\t") | {(.[0]): .[1]}] | add // {}'
}

list_contacts() { printf '%s\n' "${!CONTACT[@]}" | sort | paste -sd' '; }

# is_group NAME -> success if NAME is a configured group
is_group() { [[ -n ${1:-} && -n ${GROUP[${1,,}]+x} ]]; }

list_groups() { printf '%s\n' "${!GROUP[@]}" | sort | paste -sd' '; }
