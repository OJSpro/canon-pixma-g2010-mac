#!/bin/bash
# Canon PIXMA G2010 Hub - one-time installer for macOS.
# Installs the free tools the hub needs, creates the printer queue, and puts
# a "Canon G2010 Hub" app in ~/Applications (and a shortcut on the Desktop).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
QUEUE="Canon_G2010_Gutenprint"
PPD="/Library/Printers/PPDs/Contents/Resources/Canon_PIXMA_G2000_Gutenprint.ppd"

say() { printf "\n==> %s\n" "$1"; }

# 1. Homebrew
if ! command -v brew >/dev/null 2>&1; then
  for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && eval "$("$b" shellenv)"; done
fi
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew is not installed. Install it first from https://brew.sh, then run this again."
  exit 1
fi

# 2. Tools: Python + Pillow (page layout, scan editing), SANE (scanner),
#    Tesseract (searchable PDF), qpdf (PDF passwords), Poppler (PDF previews)
say "Installing tools with Homebrew (a few minutes the first time)"
brew install python pillow sane-backends tesseract qpdf poppler

# 3. Gutenprint driver
if [ ! -f "$PPD" ]; then
  echo
  echo "The Gutenprint printer driver is missing."
  echo "Download and install it from https://sourceforge.net/projects/gimp-print/files/"
  echo "(gutenprint-5.3.x .dmg for macOS), then run ./install.sh again."
  exit 1
fi

# 4. Printer queue (USB)
if ! lpstat -p "$QUEUE" >/dev/null 2>&1; then
  say "Looking for the printer on USB (it must be switched on and plugged in)"
  URI="$(lpinfo -v 2>/dev/null | awk '/usb:\/\/Canon\/G20/ {print $2; exit}')"
  if [ -z "$URI" ]; then
    echo "No Canon G2010 found on USB. Switch it on, connect the cable and run ./install.sh again."
    exit 1
  fi
  lpadmin -p "$QUEUE" -E -v "$URI" -P "$PPD" -D "Canon G2010" -L "USB" 2>/dev/null
  echo "Printer queue $QUEUE created for $URI"
else
  echo "Printer queue $QUEUE already exists."
fi

# 5. App launcher
say "Creating the Canon G2010 Hub app"
chmod +x "$DIR/start.sh" "$DIR/hub.py"
mkdir -p "$HOME/Applications"
APP="$HOME/Applications/Canon G2010 Hub.app"
rm -rf "$APP"
osacompile -o "$APP" -e "do shell script quoted form of \"$DIR/start.sh\" & \" > /dev/null 2>&1 &\""
ln -sf "$APP" "$HOME/Desktop/Canon G2010 Hub"

say "Done. Opening the hub..."
"$DIR/start.sh"
echo "Next time: open \"Canon G2010 Hub\" from Applications, Spotlight or your Desktop."
