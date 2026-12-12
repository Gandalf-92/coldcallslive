#!/bin/zsh
# Start Anrufe. Run it from the Terminal (the microphone permission belongs to the Terminal).
#   ./start.sh          starts the server in the foreground, Ctrl+C quits
#   ./start.sh stop     stops a running server
#   ./start.sh mikro    10-second mic test: speak, the transcript comes back
#   ./start.sh qr       shows the QR code for the phone page (needs uv, otherwise just the address)
set -e
HIER="$(cd "$(dirname "$0")" && pwd)"
cd "$HIER"
PORT=$(python3 -c 'import eintragen; print(eintragen.einstellungen().get("port") or 8791)')
SPRACHE=$(python3 -c 'import eintragen; print(eintragen.einstellungen().get("sprache") or "en-US")')

if [[ "$1" == "stop" ]]; then
  pkill -f "$HIER/server.py" && echo "Server stopped." || echo "No server was running."
  exit 0
fi

if [[ ! -x ./hoeren || hoeren.swift -nt hoeren ]]; then
  echo "Building hoeren (mic -> transcript) ..."
  swiftc -O hoeren.swift -o hoeren
fi
if [[ ! -x ./pdftext || pdftext.swift -nt pdftext ]]; then
  swiftc -O pdftext.swift -o pdftext 2>/dev/null || echo "pdftext could not be built: PDFs cannot be read in the setup screen."
fi

if [[ "$1" == "mikro" ]]; then
  echo "Speak now for 10 seconds ($SPRACHE). Devices:"; ./hoeren --liste
  ./hoeren --stille 0 --max 10 --sprache "$SPRACHE" | grep -v '"pegel"'
  exit 0
fi

URL="http://$(scutil --get LocalHostName).local:$PORT/"
qr() {  # QR code in the terminal, at most 15 s, otherwise just the address
  perl -e 'alarm 15; exec @ARGV' uv run --with segno python3 -c "import segno,sys; segno.make(sys.argv[1]).terminal(compact=True)" "$URL" 2>/dev/null || echo "$URL"
}
if [[ "$1" == "qr" ]]; then qr; exit 0; fi

if pgrep -f "$HIER/server.py" >/dev/null; then
  echo "Server is already running. ./start.sh stop to stop it."
  exit 0
fi

echo "Phone page: $URL   (also: http://$(ipconfig getifaddr en0):$PORT/)"
( sleep 2; qr ) &
exec python3 "$HIER/server.py" --port $PORT
