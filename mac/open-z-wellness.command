#!/bin/bash
# Opens Z Wellness on this Mac. Double-click it, or run it in Terminal.
#
# The AI runs on the Windows PC. This opens an encrypted SSH tunnel to it, then opens the app
# in your browser at http://127.0.0.1:8930. It connects over the home network, or from anywhere over
# Tailscale. Nothing else is exposed, and the PC only allows this one tunnel.
#
# First time only:
#   1. ssh-keygen -t ed25519 -f ~/.ssh/z-wellness        (press Enter for no passphrase, or set one)
#   2. Copy ~/.ssh/z-wellness.pub to the PC and run scripts/setup-ssh-server.ps1 with it.
#   3. Put the PC's address in ~/.z-wellness-pc  (for example: echo 192.168.1.30 > ~/.z-wellness-pc).
#      With Tailscale on the Mac, use the PC's Tailscale address (100.x.y.z): it works at home and away.
#   4. If you set a passphrase on the key: ssh-add --apple-use-keychain ~/.ssh/z-wellness

set -euo pipefail

PORT=8930
KEY="$HOME/.ssh/z-wellness"
ACCOUNT="mom"

if [[ ! -f "$HOME/.z-wellness-pc" ]]; then
  echo "Put the PC's address in ~/.z-wellness-pc first, for example:  echo 192.168.1.30 > ~/.z-wellness-pc"
  exit 1
fi
PC="$(tr -d '[:space:]' < "$HOME/.z-wellness-pc")"

if [[ ! -f "$KEY" ]]; then
  echo "No key at $KEY. Run:  ssh-keygen -t ed25519 -f ~/.ssh/z-wellness"
  exit 1
fi

# A key with a passphrase must already be unlocked for the agent: the tunnel runs with BatchMode=yes.
# ssh-add --apple-use-keychain stores it in the Mac's Keychain; this loads it again after a reboot.
if [[ "$(uname -s)" == "Darwin" ]]; then
  ssh-add --apple-load-keychain >/dev/null 2>&1 || true
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Something on this Mac is already using port $PORT. If it's an old tunnel, close that Terminal window."
  exit 1
fi

echo "Connecting to Z Wellness on $PC ..."
# BatchMode: never wait on a hidden question (the tunnel runs in the background). accept-new: trust the PC's key the
# first time, and refuse if it ever changes. ConnectTimeout: say so quickly when the PC is off.
ssh -N -i "$KEY" -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
    -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 \
    -L "127.0.0.1:$PORT:127.0.0.1:$PORT" "$ACCOUNT@$PC" &
TUNNEL=$!
trap 'kill $TUNNEL 2>/dev/null' EXIT

for _ in $(seq 1 20); do
  if nc -z 127.0.0.1 "$PORT" 2>/dev/null; then
    open "http://127.0.0.1:$PORT/"
    echo "Z Wellness is open in your browser. Keep this window open while you use it; close it to disconnect."
    wait "$TUNNEL"
    exit 0
  fi
  if ! kill -0 "$TUNNEL" 2>/dev/null; then
    echo "Couldn't connect. Is the PC on (and Tailscale connected, if you use it), and is Z Wellness running on it?"
    exit 1
  fi
  sleep 0.5
done
echo "The tunnel opened but Z Wellness didn't answer. Is the backend running on the PC?"
exit 1
