#!/bin/sh
# Keep the owner's own long-running programs alive across workspace restarts.
#
# Every executable file in ~/.config/olympus/autostart.d is started when the
# workspace starts and started again within a minute whenever it exits. Each
# program must stay in the foreground. Remove the file (or its execute bit) to
# stop it from coming back. Output goes to ~/.local/state/olympus/autostart.
set -u
directory="$HOME/.config/olympus/autostart.d"
state="$HOME/.local/state/olympus/autostart"
[ -d "$directory" ] || exit 0
command -v flock >/dev/null 2>&1 || { echo "flock is missing; user services are not managed." >&2; exit 0; }
mkdir -p "$state"
for entry in "$directory"/*; do
  [ -f "$entry" ] && [ -x "$entry" ] || continue
  name="$(basename "$entry")"
  log="$state/$name.log"
  # The program keeps its log open in append mode, so truncating in place is safe.
  if [ -f "$log" ] && [ "$(wc -c < "$log")" -gt 5242880 ]; then
    tail -c 1048576 "$log" > "$log.1" 2>/dev/null || true
    : > "$log"
  fi
  # flock returns at once while an earlier instance still holds the lock.
  setsid flock -n "$state/$name.lock" "$entry" >> "$log" 2>&1 < /dev/null &
done
exit 0
