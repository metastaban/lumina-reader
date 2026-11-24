# Lumina Reader

A modern Windows PDF reader built with Python and PySide6.

Lumina Reader provides a customizable reading experience with library management, reading tools, annotations, search, and text-to-speech.

## Features

- **PDF library:** Import books from multiple folders, browse subfolders, search by book title or author, and sort your collection.
- **Smart collections:** Favorites, Continue Reading, Recently Added, and Completed.
- **Customizable reading experience:** Six built-in themes — Obsidian, Midnight Blue, Charcoal, Sepia, Cream, and Forest — plus custom text and background colors.
- **Page display options:** Fit-to-width and fit-to-page modes, fullscreen reading, and dual-page viewing options.
- **Reading tools:** Table of contents, bookmarks, highlights in four colors, page notes, and text selection notes.
- **In-book search:** Search PDF text asynchronously.
- **Text-to-speech:** Turkish and English reading voices powered by edge-tts, with word tracking.
- **Performance:** Neighbor-page prefetching and cover caching.

## Download

The recommended way to install Lumina Reader on Windows is to download the installer from the [GitHub Releases page](https://github.com/metastaban/lumina-reader/releases).

Choose the latest release and download the `.exe` installer attached to it.

## Installation

1. Open the [Releases page](https://github.com/metastaban/lumina-reader/releases).
2. Download the latest `LuminaReader_Setup` installer.
3. Run the installer and follow the setup instructions.
4. Launch Lumina Reader from the Start menu or desktop shortcut, if selected during installation.

## Run from source

Lumina Reader is a Python desktop application. To run it from source on Windows:

1. Install a supported version of Python.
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
├── ui/
├── workers/
├── main.py
└── requirements.txt
```

## Language

The application includes Turkish and English interface translations.

## Releases and versioning

Release notes and Windows installer downloads are published on the [GitHub Releases page](https://github.com/metastaban/lumina-reader/releases).


## AI-Assisted Development

Lumina Reader was developed with the assistance of AI tools throughout the development process. AI was used as a collaborative tool for code generation, debugging, problem-solving, and exploring implementation approaches.

The project's architecture, feature decisions, development direction, and final implementation choices were guided and reviewed by the developer.



## License

This project is licensed under the MIT License. See the `LICENSE` file for the full license text.