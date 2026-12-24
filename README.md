# Lumina Reader

Lumina Reader is a Windows desktop app for reading PDFs and DRM-free EPUBs, organizing a personal library, and tracking digital and physical books together. The interface is available in English and Turkish.

## What's new in v1.11.0

- **Footnote previews.** Click a recognized footnote in an EPUB or PDF to read it without leaving the page. Copy the text or go to the source when you need more context.
- **Reading trends.** Compare reading time, pages read and books finished with the previous period. Choose a preset or a custom date range, then select a day on the reading calendar for details.
- **Daily reading goals.** Set a target in minutes alongside your annual book goal. Listening time is shown separately and does not count toward the daily target.

### Library improvements in v1.10.0

- **Faster rescans.** Lumina checks file size and modification time before opening a book. Unchanged books stay on screen while the scan runs, and missing covers can be regenerated separately.
- **More ways to organize books.** Add individual files, drag and drop books, create collections across folders, and switch between grid and list views.
- **Bulk actions.** Select multiple books to manage favorites, collections, completion status and reading progress together.
- **Newly Added and Unread are separate filters.** Sort by author, date added or file size, as well as title, progress and recent activity.
- **PDF metadata editing.** Save title, author and publisher changes to the original PDF or keep them in Lumina only.

**Upgrading from v1.9.0 or earlier?** The first rescan may take longer while Lumina records file sizes and modification times. Books with no known date added are not marked as new. Subsequent scans reuse the saved information.

## Managing your library

- **Add books:** Choose **Add files** or press **Ctrl + O** to select one or more PDFs or DRM-free EPUB 2/3 books without scanning their parent folder. You can also drop files or a folder onto the library.
- **Organize:** Create a collection under **My collections**, then drag books onto it. A book can belong to several collections without moving or copying the file. Removing a book from a collection leaves it in the library.
- **Select:** Use **Select**, Ctrl + click, Shift + click or Ctrl + A. Selection carries over between grid and list views. Filtering a book out also removes it from the selection.
- **Remove with care:** Bulk removal from the library deletes the selected books' reading progress, notes and bookmarks from Lumina, but does not delete the files on disk.
- **Rescan:** Use the normal scan for everyday updates. Right-click the scan button or a linked folder and choose **Full scan** to reread all book metadata and rebuild covers. If a file has moved, open its library entry to reconnect it.
- **Find recent additions:** **Newly Added** uses the date a book first entered Lumina, not its Windows creation date. The default is 14 days; choose 7, 14, 30 or 60 days in **Settings**. Opening a book clears its **New** badge without removing it from the date filter.

### Editing PDF metadata

When editing a PDF in the library or archive, **Save metadata changes to the PDF file too** is checked by default. Clear it to keep changes in Lumina only. Title and author are written to PDF document properties and XMP; publisher is stored in XMP. Reading progress, annotations and reading lists stay in Lumina. EPUB files are not modified.

For CSV and XLSX imports, writing to the original PDFs is **off by default**. Review the matched books in the import preview before enabling it. Keep backups of your original documents.

## Reading and customization

Open **Reading appearance** in the reader toolbar. Enable **Only for this book** before editing to keep shared settings intact. In fullscreen, move the pointer to the bottom edge or press F10 to access the controls.

| Setting | PDF | EPUB |
| --- | --- | --- |
| Layout | Fit page, fit width, zoom slider and presets | Narrow, normal, wide or full width, with independent margins on all four sides |
| Typography | Fixed by the document | Font family, text size, alignment, line spacing, paragraph spacing and first-line indentation |
| Page display | Single or dual pages, optional separate cover | Single or dual pages, optional separate cover |
| Colors | Six themes, custom text and background colors | Six themes, custom text and background colors |

The **Theme** tab also lets you swap text and background colors or preserve the original colors of illustrations. The interface theme (day, night or system) is independent of the reading theme. Turning off **Only for this book** removes that book's overrides and restores shared settings.

EPUB text reflows when you resize the window or change typography. The page number in the reader can therefore differ from the one in the library. Lumina uses a fixed reference layout for progress and statistics, and chapter and text positions for bookmarks and annotations. Publisher styling may affect the result. DRM-protected books and interactive EPUB content are not supported.

### Footnotes and internal links

Click a footnote marker to open a preview. Choose **Copy** to copy the note, press **Esc** to dismiss it, or choose **Go to source** to visit the note in the book. Press **Alt + Left** to return after following a link.

Lumina checks the EPUB link and its destination, so it can recognize notes in another chapter or in a paragraph below the note number. In PDFs, previews depend on the text and layout. If Lumina cannot identify a note, the internal link opens its destination instead.

## Reading statistics

Use the activity chart to switch between reading time, pages read and books finished. The calendar shows reading and listening days in blue. Amber marks days with only manual progress, older records or book completions.

Manual page updates and older records with an unknown source appear separately from measured reading. To change your daily reading target or annual book goal, choose **Edit goals**.

## Library and reading tools

- **Library:** Link multiple folders, optionally scan subfolders, search by title or author, and group by library, author or format. PDF and EPUB editions of the same title keep separate progress and annotations.
- **Navigation:** Browse the table of contents, search book text, jump to a page, or return to your previous location.
- **Annotations:** Bookmark pages, highlight passages in four colors, and attach notes to a page or selected text.
- **Read aloud:** Listen with Turkish and English voices, adjustable speed and word tracking. Speech synthesis uses the online `edge-tts` service and sends the text to be spoken to that service.
- **Archive:** Manage physical and digital books, reading lists, completion dates and annual goals. Compare completion counts and reading time by format. Add digital books before importing CSV or XLSX records; spreadsheets do not contain the books themselves.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl + O | Add PDF or EPUB files to the library |
| Ctrl + click / Shift + click | Toggle a book in the selection / select a range |
| Ctrl + A | Select all visible books when not editing text |
| Esc in the library | Leave selection mode |
| F11 | Enter or leave fullscreen |
| F10 | Show and focus fullscreen controls, or return to reading |
| Esc in the reader | Dismiss a footnote preview, close in-book search or leave fullscreen |
| Ctrl + F | Search the current library, archive or book |
| Left / Right or Page Up / Page Down | Turn pages when the reading area has focus |
| Ctrl + mouse wheel or Ctrl + plus/minus | Adjust PDF zoom or EPUB text size |
| Ctrl + D | Toggle a bookmark |
| Ctrl + R | Start or stop reading aloud |
| Alt + Left | Return to the previous reading location |
| F1 | Open help |

## Download

1. Open [GitHub Releases](https://github.com/metastaban/lumina-reader/releases).
2. Download the Windows installer under **Assets**. For v1.11.0, choose `LuminaReader_Setup_v1.11.0.exe`.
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
