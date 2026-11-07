#!/bin/bash
# Opens MomLLM on this Mac. Double-click it, or run it in Terminal.
#
# The AI runs on the Windows PC. This opens an encrypted SSH tunnel to it, then opens the app
# in your browser at http://127.0.0.1:8930. Nothing is exposed beyond your home network,
# and the PC only allows this one tunnel.
#
# First time only:
#   1. ssh-keygen -t ed25519 -f ~/.ssh/momllm        (press Enter for no passphrase, or set one)
#   2. Copy ~/.ssh/momllm.pub to the PC and run scripts/setup-ssh-server.ps1 with it.
#   3. Put the PC's address in ~/.momllm-pc  (for example: echo 192.168.1.20 > ~/.momllm-pc)

set -euo pipefail

PORT=8930
KEY="$HOME/.ssh/momllm"
ACCOUNT="mom"

if [[ ! -f "$HOME/.momllm-pc" ]]; then
  echo "Put the PC's address in ~/.momllm-pc first, for example:  echo 192.168.1.20 > ~/.momllm-pc"
  exit 1
fi
PC="$(tr -d '[:space:]' < "$HOME/.momllm-pc")"

if [[ ! -f "$KEY" ]]; then
  echo "No key at $KEY. Run:  ssh-keygen -t ed25519 -f ~/.ssh/momllm"
  exit 1
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Something on this Mac is already using port $PORT. If it's an old tunnel, close that Terminal window."
  exit 1
fi

echo "Connecting to MomLLM on $PC ..."
ssh -N -i "$KEY" -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
    -L "127.0.0.1:$PORT:127.0.0.1:$PORT" "$ACCOUNT@$PC" &
TUNNEL=$!
trap 'kill $TUNNEL 2>/dev/null' EXIT

for _ in $(seq 1 20); do
  if nc -z 127.0.0.1 "$PORT" 2>/dev/null; then
    open "http://127.0.0.1:$PORT/"
    echo "MomLLM is open in your browser. Keep this window open while you use it; close it to disconnect."
    wait "$TUNNEL"
    exit 0
  fi
  if ! kill -0 "$TUNNEL" 2>/dev/null; then
    echo "Couldn't connect. Is the PC on, and is MomLLM running on it?"
    exit 1
  fi
  sleep 0.5
done
echo "The tunnel opened but MomLLM didn't answer. Is the backend running on the PC?"
exit 1
