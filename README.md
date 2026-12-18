# Lumina Reader

Lumina Reader is a Windows desktop app for reading PDFs and DRM-free EPUBs, organizing a personal library, and tracking digital and physical books together. The interface is available in English and Turkish.

## What's new in v1.9.0

- **EPUB 2 and 3 support.** Scan mixed folders, filter by PDF or EPUB, and group books by format. Cover badges make different editions easy to distinguish.
- **Reading settings for each book.** Adjust EPUB typography and page width or use PDF zoom presets. Turn on **Only for this book** before making changes to keep your shared settings intact.
- **New fullscreen controls.** Move the pointer to the bottom edge to navigate, search, bookmark, read aloud, or change appearance. Exiting fullscreen restores the previous window state and keeps your place in a scrolled PDF.
- **Format-aware archive and statistics.** Filter digital editions separately, see completion counts and reading time by format, and retain format information in CSV and Excel exports.

**Upgrading from a PDF-only version?** Rescan your existing library folders to discover EPUBs. A PDF and an EPUB of the same title keep separate reading progress and annotations.

## Reading and customization

Open **Reading appearance** in the reader toolbar. The available controls depend on the book format.

| Setting | PDF | EPUB |
| --- | --- | --- |
| Layout | Fit page, fit width, zoom slider and presets | Narrow, normal, wide or full width, with independent margins on all four sides |
| Typography | Fixed by the document | Font family, text size, alignment, line spacing, paragraph spacing and first-line indentation |
| Page display | Single or dual pages, optional separate cover | Single or dual pages, optional separate cover |
| Colors | Six themes, custom text and background colors | Six themes, custom text and background colors |

The **Theme** tab also lets you swap text and background colors or preserve the original colors of illustrations. The interface theme (day, night or system) is independent of the reading theme. Turning off **Only for this book** removes that book's overrides and restores shared settings.

EPUB text reflows when you resize the window or change typography. The page number in the reader can therefore differ from the one in the library. Lumina uses a fixed reference layout for progress and statistics, and chapter and text positions for bookmarks and annotations. Publisher styling may affect the result. DRM-protected books and interactive EPUB content are not supported.

## Library and reading tools

- **Library:** Add multiple folders, optionally scan subfolders, search by title or author, and combine format filters with favorites and reading status. Reconnect moved books without losing their reading records.
- **Navigation:** Browse the table of contents, search book text, jump to a page, or return to your previous location.
- **Annotations:** Bookmark pages, highlight passages in four colors, and attach notes to a page or selected text.
- **Read aloud:** Listen with Turkish and English voices, adjustable speed and word tracking. Speech synthesis uses the online `edge-tts` service and sends the text to be spoken to that service.
- **Archive:** Manage physical and digital books, reading lists, completion dates and annual goals. Import or export CSV and XLSX records. Scan digital files before importing their records; spreadsheets do not contain the books themselves.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| F11 | Enter or leave fullscreen |
| F10 | Show and focus fullscreen controls, or return to reading |
| Esc | Close in-book search first, then leave fullscreen |
| Ctrl + F | Search the current library, archive or book |
| Left / Right or Page Up / Page Down | Turn pages when the reading area has focus |
| Ctrl + mouse wheel or Ctrl + plus/minus | Adjust PDF zoom or EPUB text size |
| Ctrl + D | Toggle a bookmark |
| Ctrl + R | Start or stop reading aloud |
| Alt + Left | Return to the previous reading location |
| F1 | Open help |

## Download

1. Open [GitHub Releases](https://github.com/metastaban/lumina-reader/releases).
2. Download the Windows installer under **Assets**. For v1.9.0, choose `LuminaReader_Setup_v1.9.0.exe`.
3. Run the installer and launch Lumina Reader from the Start menu or the optional desktop shortcut.

## Local data

The installed app stores settings, library records, progress and annotations in `%LOCALAPPDATA%\LuminaReader\lumina_settings.json`. When running from source, the data file lives in the project root instead. The two installations do not share a library automatically.

To back up your reading data, close the app and copy the JSON file and its `.bak` backup. Keep a separate backup of the original PDF and EPUB files.

## Run from source

Lumina Reader is a Python desktop application. To run it from source on Windows:

1. Install Python (tested with Python 3.11).
2. Clone this repository.
3. Create and activate a virtual environment.
4. Install the dependencies.
5. Run `main.py`.

Example commands in PowerShell:

```powershell
git clone https://github.com/metastaban/lumina-reader.git
cd lumina-reader

python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python main.py
```

## Project structure

```text
lumina-reader/
├── assets/
├── config/
├── services/
├── tests/
├── ui/
├── workers/
├── main.py
└── requirements.txt
```

## Tests

Run `python -m unittest discover -s tests -v` from the project root. The tests use temporary catalogs and an offscreen Qt platform.

## AI-Assisted Development

Lumina Reader was developed with the assistance of AI tools throughout the development process. AI was used as a collaborative tool for code generation, debugging, problem-solving, and exploring implementation approaches.

The project's architecture, feature decisions, development direction, and final implementation choices were guided and reviewed by the developer.



## License

This project is licensed under the MIT License. See the `LICENSE` file for the full license text.
