# Canon PIXMA G2010 Printer & Scanner Tool for Mac (macOS)

**Free, open-source app to print, scan and run maintenance on a Canon PIXMA G2010 from a Mac, with no Canon Mac driver needed.**

Canon does not ship a full macOS driver for the PIXMA G2010 (G2000 series) ink-tank printer. Many Mac users can't print, can't scan, and can't run **nozzle check, head cleaning, deep cleaning or ink flush**: those buttons only exist in Canon's Windows IJ Printer Utility. This tool brings all of it to macOS in one simple local page: **Print, Scan, Maintenance and Help**.

![Print tab: file preview, pages per sheet, borderless and two-sided printing](docs/print.png)

## What it does

### Print
- Drag and drop PDF, JPG, PNG, HEIC (iPhone photos), TIFF or TXT files
- **Live print preview** that matches the printed sheet exactly
- **Several photos per sheet** (2, 4 quarters, 6, 9, 16) with margins, like Windows photo printing
- **Borderless printing** on photo paper
- **Guided two-sided (duplex) printing**: prints odd pages, shows a picture of how to flip and reload the stack, then prints the even pages
- Paper size (A4, Letter, Legal, 4×6), paper type (plain, glossy, matte, envelope), quality (draft to photo), color or black & white, copies, page range, orientation, reverse order

### Scan (flatbed)
- Color, grayscale or black & white, 75 to 600 dpi, A4, Letter, whole glass or 4×6 photo
- Scan many pages, then **save as one PDF, a searchable PDF (OCR), JPEG or PNG**
- **Password-protected PDF**
- Page tools: rotate, auto-crop or draw your own crop box, straighten (auto-detects text direction), photo enhance, document clean-up (whiter paper, darker text), undo
- Full-size page viewer

### Maintenance (the Windows-only Canon utility functions, now on Mac)
- **Nozzle check** pattern
- **Cleaning** and **Deep cleaning** of the print head
- **Ink flush** (system cleaning)
- **Print head alignment**
- **Feed roller cleaning** and **bottom plate cleaning**
- Test page and remote power off

These send Canon's own maintenance commands (the same command strings Canon's utility uses) to the printer over USB.

![Maintenance tab: nozzle check, cleaning, deep cleaning, ink flush, alignment](docs/maint.png)

### Error codes and help
- Searchable help for **every Canon G2010 error and support code** (E02, E03, E04, E05, E08, E60, P02, P07, **P08**, P10, 1000, 1300, 1640, 5100, 5200, 5B00 …) with Canon's official fix steps
- A **red alert bar** appears in the hub when the printer stops or gets stuck. Type the code from the printer's display to see the fix.

![Error alert with the fix for P08](docs/error-help.png)

## Requirements

- A Mac (Apple silicon or Intel) running a recent macOS
- Canon PIXMA **G2010** connected by **USB** (other G2000-series models such as G2000 and G2012 may work but are untested)
- [Homebrew](https://brew.sh)
- [Gutenprint](https://sourceforge.net/projects/gimp-print/files/) printer driver for macOS (free)

## Install (about 10 minutes, one time)

1. **Install Homebrew** if you don't have it: follow the one-line command at [brew.sh](https://brew.sh).
2. **Install Gutenprint**: download the latest `gutenprint-5.3.x` `.dmg` from [SourceForge](https://sourceforge.net/projects/gimp-print/files/) and run the installer.
3. **Switch the printer on** and connect it to the Mac with the USB cable.
4. Open **Terminal** and run:

   ```bash
   git clone https://github.com/OJSpro/canon-pixma-g2010-mac.git ~/CanonG2010Hub
   cd ~/CanonG2010Hub
   ./install.sh
   ```

The installer:
- installs the free tools (Python, Pillow, SANE, Tesseract, qpdf, Poppler)
- creates the printer queue `Canon_G2010_Gutenprint`
- adds a **Canon G2010 Hub** app to `~/Applications` and a shortcut on your Desktop
- opens the hub

## How to open it

Open **Canon G2010 Hub** in any of these ways:
- from **Applications** (in your home folder),
- from **Spotlight**: press ⌘ Space and type "Canon",
- from the **Desktop** shortcut.

It opens in your browser at `http://127.0.0.1:8765`. You can also drag the app to your Dock.

Everything runs **only on your Mac**. Nothing is sent to the internet, and there is no AI and no account.

## Using it

| Tab | How |
|---|---|
| **Print** | Drop files on the left, check the preview in the middle, pick settings on the right, press **Print**. |
| **Scan** | Put the page face down on the glass, press **Scan**, repeat for more pages. Click pages to select them, edit with the toolbar, then **Save**. Files go to `Documents/Scans`. |
| **Maintenance** | Load plain A4 paper, then press **Print nozzle check**. Gaps in the lines mean run **Cleaning**, then check again. |
| **Help** | Search an error code (for example `P08`) or a problem (for example `jam`). |

## How it works

- `hub.py`: a small Python web server (standard library only, bound to `127.0.0.1`) that drives:
  - **CUPS** (`lp`) for printing through the Gutenprint G2000 driver
  - **SANE** (`scanimage`, pixma backend) for scanning
  - **Pillow** for page layout and scan editing
  - **Tesseract** for searchable PDFs
  - **qpdf** for PDF passwords
  - **Poppler** for PDF previews
- `index.html`: the single-page interface.
- **Maintenance** sends Canon's BJL maintenance commands (`@CLEANING=1ALL`, `@CLEANING=2ALL`, `@CLEANING=4ALL`, `@TESTPRINT=NOZZLECHECK`, `@TESTPRINT=REGICHECK`, `@ROLLERCLEANING=…`) inside an IVEC job as a raw print job.

## Limits

- **Ink levels** can't be read on the G2010 by any software. Check the tank windows.
- The hub can't read the code on the printer's display, which is why you type it into the alert bar.
- Head alignment, roller and bottom-plate cleaning, ink flush and power off use Canon's official command strings but have had less real-world testing than nozzle check and deep cleaning.
- Two-sided printing is manual (the G2010 has no automatic duplex unit). Try a 4-page test on scrap paper the first time.

## Troubleshooting

- **"Hub not running"**: open the Canon G2010 Hub app again.
- **Status says Stopped**: fix the printer (see Help), then click **Resume printer**.
- **Scanner not found**: the printer must be on, connected by USB and not busy printing.
- **Uninstall**:
  1. Delete `~/CanonG2010Hub` and `~/Applications/Canon G2010 Hub.app`.
  2. Remove the queue with `lpadmin -x Canon_G2010_Gutenprint`.

## Need this for another printer?

This hub was built for the Canon PIXMA G2010, but the same approach works for many printers and scanners that lack a proper macOS driver, from Canon, Epson, HP, Brother and others.

**Want a similar print, scan and maintenance tool for your printer on macOS?** Email **[rahul@ojspro.com](mailto:rahul@ojspro.com)**.

## License

MIT. Free to use, change and share. Not affiliated with or endorsed by Canon Inc. "Canon" and "PIXMA" are trademarks of Canon Inc.

---

*Keywords: Canon G2010 Mac driver, Canon PIXMA G2010 macOS, Canon G2010 scanner Mac, Canon G2010 nozzle check Mac, Canon G2010 head cleaning Mac, Canon G2010 P08 error, Canon G2000 series Mac, IJ Printer Utility for Mac alternative, IJ Scan Utility Mac alternative, Gutenprint Canon G2010, SANE pixma G2010, Canon ink tank printer Mac.*
