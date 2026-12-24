import os
import sys
import json
import logging
import tempfile
import time
import uuid
from copy import deepcopy
from datetime import datetime, date
from config.formats import book_format
from services.pdf_metadata import pdf_changes
from config.text_search import search_key
from config.i18n import detect_system_language, Translator, SUPPORTED_LANGUAGES, t

if getattr(sys, "frozen", False):
    BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    USER_DATA_DIR = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "LuminaReader"
    )
else:
    BUNDLE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    USER_DATA_DIR = BUNDLE_DIR

os.makedirs(USER_DATA_DIR, exist_ok=True)

LOGO_PATH = os.path.join(BUNDLE_DIR, "logo.png")
ASSETS_DIR = os.path.join(BUNDLE_DIR, "assets")
ICONS_DIR = os.path.join(ASSETS_DIR, "icons")
APP_ICON_PATH = os.path.join(ICONS_DIR, "app_icon.ico")
CACHE_DIR = os.path.join(USER_DATA_DIR, ".cache", "covers")
SETTINGS_FILE = os.path.join(USER_DATA_DIR, "lumina_settings.json")
logger = logging.getLogger(__name__)

READING_PRESETS = [
    {"key": "obsidian", "bg": 0x12141A, "fg": 0xE4E6EB},
    {"key": "midnight", "bg": 0x0B1120, "fg": 0xCBD5E1},
    {"key": "charcoal", "bg": 0x1C1C1E, "fg": 0xD1D1D6},
    {"key": "sepia", "bg": 0xF4ECD8, "fg": 0x3B2E2A},
    {"key": "cream", "bg": 0xFAF8F5, "fg": 0x1F2937},
    {"key": "forest", "bg": 0x111C18, "fg": 0xD1E5DC},
]

HIGHLIGHT_COLORS = [
    {"key": "yellow", "hex": "#FACC15"},
    {"key": "green", "hex": "#4ADE80"},
    {"key": "blue", "hex": "#60A5FA"},
    {"key": "pink", "hex": "#F472B6"},
]


class SettingsManager:
    def __init__(self, report_error=None):
        self._report_error = report_error
        self._load_issue = None
        self._save_failed = False
        detected_lang = detect_system_language()
        default_voice = "tr-TR-EmelNeural" if detected_lang == "tr" else "en-US-AriaNeural"
        cur_year = datetime.now().year
        default_list = f"{cur_year} Okuma Hedefi" if detected_lang == "tr" else f"{cur_year} Reading Goal"

        self.data = {
            "libraries": [],
            "loose_books": [],
            "collections": [],
            "active_library_id": "all",
            "recent_books": [],
            "favorites": [],
            "text_color": 0xE4E6EB,
            "bg_color": 0x12141A,
            "dual_page": False,
            "dual_cover_page": True,     # Show the cover on its own in two-page mode.
            "preserve_images": True,
            "fit_mode": "fit_width",
            "zoom": 1.35,
            "sort_by": "recent",
            "new_book_days": 14,
            "tts_voice": default_voice,
            "tts_speed": 1.0,
            "tts_auto_next": True,
            "tts_word_highlight": True,
            "books": {},
            "annotations": {},
            "physical_books": [],
            "reading_lists": [default_list],
            "reading_logs": [],
            "yearly_goal": 24,
            "daily_minutes_goal": 30,
        }
        self.load()
        self._migrate_legacy_library()
        self._ensure_archive_defaults(detected_lang)

        # Use the system language if the stored language is missing or invalid.
        lang = self.data.get("language")
        if lang not in SUPPORTED_LANGUAGES:
            lang = detected_lang
            self.data["language"] = lang
            if not self._load_issue:
                self.save()
        Translator.set_language(lang)
        if self._load_issue and self._report_error:
            self._report_error(*self._load_issue)

    @staticmethod
    def today_display_str() -> str:
        return datetime.now().strftime("%d.%m.%Y")

    @staticmethod
    def today_iso_str() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    @staticmethod
    def parse_display_date(date_str: str):
        """Parse a DD.MM.YYYY date, allowing slash or hyphen separators; return None if invalid."""
        cleaned = (date_str or "").strip()
        if not cleaned:
            return None
        parts = cleaned.replace("/", ".").replace("-", ".").split(".")
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            return None
        if len(parts[2]) != 4:
            return None
        try:
            day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
            if not (1900 <= year <= 2100):
                return None
            return date(year, month, day)
        except ValueError:
            return None

    @classmethod
    def validate_finished_date(cls, date_str: str) -> tuple[bool, str, str]:
        """Validate an optional non-future completion date and return (valid, error code, normalized date)."""
        cleaned = (date_str or "").strip()
        if not cleaned:
            return True, "", ""
        parsed = cls.parse_display_date(cleaned)
        if parsed is None:
            return False, "invalid", ""
        if parsed > date.today():
            return False, "future", ""
        return True, "", parsed.strftime("%d.%m.%Y")

    def _ensure_archive_defaults(self, detected_lang: str):
        self.data.setdefault("physical_books", [])
        self.data.setdefault("reading_logs", [])
        self.data.setdefault("yearly_goal", 24)
        cur_year = datetime.now().year
        lang = self.data.get("language") or detected_lang
        default_list = f"{cur_year} Okuma Hedefi" if lang == "tr" else f"{cur_year} Reading Goal"
        rlists = self.data.setdefault("reading_lists", [])
        if not rlists:
            rlists.append(default_list)

    @staticmethod
    def _read_settings(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("Settings JSON must contain an object")
        return data

    @staticmethod
    def _write_settings(path, data):
        temp_file = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(path),
            prefix=".lumina-settings-", suffix=".tmp", delete=False,
        )
        temp_path = temp_file.name
        try:
            with temp_file as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, path)
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    def load(self):
        problem = None
        try:
            self.data.update(self._read_settings(SETTINGS_FILE))
            return
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            problem = exc

        try:
            self.data.update(self._read_settings(SETTINGS_FILE + ".bak"))
        except FileNotFoundError:
            if problem is not None:
                self._load_issue = ("unreadable", str(problem))
        except (OSError, ValueError) as exc:
            self._load_issue = ("unreadable", str(problem or exc))
        else:
            self._load_issue = ("recovered", SETTINGS_FILE + ".bak")

    def save(self, *, notify=True):
        try:
            try:
                previous = self._read_settings(SETTINGS_FILE)
            except FileNotFoundError:
                previous = None
            except ValueError:
                # Never rotate an invalid primary over the last usable backup.
                self._read_settings(SETTINGS_FILE + ".bak")
                previous = None

            if previous is not None:
                self._write_settings(SETTINGS_FILE + ".bak", previous)
            self._write_settings(SETTINGS_FILE, self.data)
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Could not save Lumina Reader data: %s", exc)
            if notify and self._report_error and not self._save_failed:
                self._save_failed = True
                self._report_error("save", str(exc))
            return False
        self._save_failed = False
        return True

    def _migrate_legacy_library(self):
        legacy_folder = self.data.pop("last_folder", "")
        legacy_books = self.data.pop("library_books", [])
        if legacy_folder and not self.data.get("libraries"):
            lib_id = f"lib_{uuid.uuid4().hex[:8]}"
            self.data["libraries"] = [{
                "id": lib_id,
                "name": os.path.basename(legacy_folder) or legacy_folder,
                "folder_path": legacy_folder,
                "include_subfolders": False,
                "books": legacy_books
            }]
            self.data["active_library_id"] = lib_id
            self.save()

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value, autosave=True):
        self.data[key] = value
        if key == "language":
            Translator.set_language(value)
        if autosave:
            self.save()

    # --- Multiple libraries ---
    def get_libraries(self) -> list:
        return self.data.setdefault("libraries", [])

    def library_sources(self):
        """Only real folders belong to get_libraries() and can be rescanned."""
        sources = list(self.get_libraries())
        if self.data["loose_books"]:
            sources.append({"id": "files", "name": t("library.files"), "books": self.data["loose_books"]})
        return sources

    def get_library(self, lib_id: str):
        for lib in self.library_sources():
            if lib.get("id") == lib_id:
                return lib
        return None

    def get_active_library_id(self) -> str:
        active_id = self.data.get("active_library_id", "all")
        if active_id != "all" and not self.get_library(active_id):
            active_id = "all"
            self.data["active_library_id"] = active_id
        return active_id

    def set_active_library(self, lib_id: str):
        self.data["active_library_id"] = lib_id
        self.save()

    def add_library(self, name: str, folder_path: str, include_subfolders: bool) -> dict:
        norm_target = os.path.normcase(os.path.abspath(folder_path))
        for lib in self.get_libraries():
            if os.path.normcase(os.path.abspath(lib["folder_path"])) == norm_target:
                lib["name"] = name
                lib["include_subfolders"] = include_subfolders
                self.data["active_library_id"] = lib["id"]
                self.save()
                return lib

        new_lib = {
            "id": f"lib_{uuid.uuid4().hex[:8]}",
            "name": name.strip() or os.path.basename(folder_path) or folder_path,
            "folder_path": folder_path,
            "include_subfolders": include_subfolders,
            "books": []
        }
        self.get_libraries().append(new_lib)
        self.data["active_library_id"] = new_lib["id"]
        self.save()
        return new_lib

    def _merge_scan(self, book, previous):
        path = book["file_path"]
        if previous is not None:
            book["added_at"] = previous.get("added_at", 0)
            if previous.get("relinked"):
                book["relinked"] = True
        elif "added_at" not in book:
            book["added_at"] = time.time()
        state = self.data["books"].get(path, {})
        # Older releases stored user edits in the reading record, not the PDF.
        if state.get("title"):
            overrides = state.get("metadata_fields", ("title", "author", "publisher"))
            for field in ("title", "author", "publisher"):
                if field in overrides:
                    book[field] = state.get(field, "")
                else:
                    state[field] = book.get(field, "")
            if overrides:
                book["edited"] = True
        return book

    def update_library_books(self, lib_id: str, books_meta: list, *, autosave=True):
        lib = self.get_library(lib_id)
        if lib is None:
            return False
        previous = {self._path_key(b["file_path"]): b for b in lib.get("books", []) if b.get("file_path")}
        loose = {self._path_key(b["file_path"]): b for b in self.data["loose_books"]}
        merged = []
        for incoming in books_meta:
            book = dict(incoming)
            key = self._path_key(book["file_path"])
            prior = previous.pop(key, None)
            if key in loose:
                book["file_path"] = loose[key]["file_path"]
            self._merge_scan(book, prior or loose.get(key))
            if key in loose:
                loose[key].update(book)
                if not book.get("missing"):
                    loose[key].pop("missing", None)
            merged.append(book)
        # Retain references to moved files and explicitly reconnected books.
        merged.extend(b for b in previous.values()
                      if b.get("relinked") or not os.path.isfile(b["file_path"]))
        if merged == lib["books"]:
            return False
        lib["books"] = merged
        if autosave:
            self._prune_collections()
            self.save()
        return True

    def commit_scan(self, results):
        if not results:
            return False

        def change():
            for lib_id, books in results.items():
                self.update_library_books(lib_id, books, autosave=False)
            self._prune_collections()
        return self._catalog_change(change)

    def update_library_subfolders(self, lib_id: str, include_subfolders: bool):
        lib = self.get_library(lib_id)
        if lib is not None:
            lib["include_subfolders"] = include_subfolders
            self.save()

    def remove_library(self, lib_id: str):
        self.data["libraries"] = [l for l in self.get_libraries() if l.get("id") != lib_id]
        if self.data.get("active_library_id") == lib_id:
            self.data["active_library_id"] = "all"
        self._prune_collections()
        self.save()

    def get_books_for_library(self, lib_id: str) -> list:
        if lib_id == "all":
            seen = set()
            merged = []
            for lib in self.library_sources():
                for book in lib.get("books", []):
                    fp = book.get("file_path")
                    key = self._path_key(fp) if fp else None
                    if key and key not in seen:
                        seen.add(key)
                        merged.append(book)
            return merged
        lib = self.get_library(lib_id)
        return list(lib.get("books", [])) if lib else []

    def collection(self, collection_id):
        return next((c for c in self.data["collections"] if c["id"] == collection_id), None)

    def _prune_collections(self):
        if not self.data["collections"]:
            return
        valid = {b["file_path"] for b in self.get_books_for_library("all")}
        for collection in self.data["collections"]:
            collection["paths"] = [path for path in collection["paths"] if path in valid]

    def _catalog_change(self, change):
        """Save a multi-record edit once, rolling back the whole edit on failure."""
        original = self.data
        self.data = deepcopy(original)
        try:
            change()
            if self.save():
                return True
        except Exception:
            self.data = original
            raise
        self.data = original
        return False

    def save_collection(self, name, *, collection_id=None, paths=()):
        name = name.strip()
        if not name or any(c["id"] != collection_id and search_key(c["name"]) == search_key(name)
                           for c in self.data["collections"]):
            raise ValueError("invalid collection name")
        key = collection_id or f"collection_{uuid.uuid4().hex}"

        def change():
            if collection_id:
                self.collection(key)["name"] = name
            else:
                self.data["collections"].append({"id": key, "name": name, "paths": list(dict.fromkeys(paths))})

        return key if self._catalog_change(change) else None

    def delete_collection(self, collection_id):
        return self._catalog_change(lambda: self.data["collections"].remove(self.collection(collection_id)))

    def add_file_books(self, books, collection_id=None):
        """Index explicit files by reference; never link their containing folders."""
        known = {self._path_key(b["file_path"]): b["file_path"] for b in self.get_books_for_library("all")}
        added = []

        def change():
            collection = self.collection(collection_id)
            members = set(collection["paths"]) if collection else set()
            for book in books:
                path = book["file_path"]
                key = self._path_key(path)
                if key not in known:
                    self.data["loose_books"].append(self._merge_scan(dict(book), None))
                    known[key] = path
                    added.append(path)
                if collection and known[key] not in members:
                    collection["paths"].append(known[key])
                    members.add(known[key])
            self.data["active_library_id"] = "all"
            self.data["library_format"] = "all"

        return len(added) if self._catalog_change(change) else None

    def apply_book_action(self, action, paths, collection_id=None):
        """Use catalog order, not widget order, and process each book only once."""
        selected = set(paths)
        books = {b["file_path"]: b for b in self.get_books_for_library("all")
                 if b["file_path"] in selected}
        if not books:
            return False

        def change():
            if action in ("add", "detach"):
                target = self.collection(collection_id)
                if action == "add":
                    target["paths"] = list(dict.fromkeys([*target["paths"], *books]))
                else:
                    target["paths"] = [p for p in target["paths"] if p not in books]
            elif action == "favorite":
                self.data["favorites"] = list(dict.fromkeys([*self.data["favorites"], *books]))
            elif action == "unfavorite":
                self.data["favorites"] = [p for p in self.data["favorites"] if p not in books]
            elif action == "remove":
                self._remove_books(set(books))
            elif action in ("finish", "reset"):
                for path, book in books.items():
                    if action == "finish":
                        self.mark_book_completed(path, book["total_pages"], autosave=False)
                    else:
                        self.reset_book_progress(path, autosave=False)
            else:
                raise ValueError(action)
        return self._catalog_change(change)

    # --- Favorites and digital book state ---
    @staticmethod
    def _path_key(path):
        return os.path.normcase(os.path.abspath(path))

    def relink_book(self, old_path, new_path, total_pages):
        """Move the book reference and all user data as one saved change."""
        if book_format(old_path) != book_format(new_path):
            return "format"
        old_key, new_key = self._path_key(old_path), self._path_key(new_path)
        catalogs = [book for lib in self.library_sources() for book in lib.get("books", [])]
        user_paths = (
            list(self.data.get("books", {})) + list(self.data.get("annotations", {}))
            + self.data.get("favorites", []) + self.data.get("recent_books", [])
            + [entry["book_ref"] for entry in self.data.get("reading_logs", [])
               if entry.get("book_type") == "digital" and entry.get("book_ref")]
        )
        if old_key == new_key or any(self._path_key(path) == new_key for path in user_paths):
            return "conflict"
        if not any(book.get("file_path") == old_path for book in catalogs):
            return "missing"

        original_data = self.data
        self.data = deepcopy(original_data)
        committed = False
        try:
            for library in self.library_sources():
                books = library.get("books", [])
                source = next((book for book in books if book.get("file_path") == old_path), None)
                if source is not None:
                    library["books"][:] = [
                        book for book in books
                        if book is source or (book.get("file_path")
                            and self._path_key(book["file_path"]) not in (old_key, new_key))
                    ]
                    source.pop("missing", None)
                    source.pop("modified_at", None)
                    source.update(file_path=new_path, file_name=os.path.basename(new_path),
                                  format=book_format(new_path), total_pages=total_pages, relinked=True)
            for collection in self.data["collections"]:
                collection["paths"] = list(dict.fromkeys(
                    new_path if p == old_path else p for p in collection["paths"]
                ))
            for key in ("books", "annotations"):
                entries = self.data.get(key, {})
                if old_path in entries:
                    entries[new_path] = entries.pop(old_path)
            if new_path in self.data.get("books", {}):
                self.data["books"][new_path]["total_pages"] = total_pages
            for key in ("recent_books", "favorites"):
                self.data[key] = [new_path if path == old_path else path for path in self.data.get(key, [])]
            for entry in self.data.get("reading_logs", []):
                if entry.get("book_type") == "digital" and entry.get("book_ref") == old_path:
                    entry["book_ref"] = new_path
            committed = self.save()
            return "ok" if committed else "save_error"
        finally:
            if not committed:
                self.data = original_data

    def is_favorite(self, file_path) -> bool:
        return file_path in self.data.get("favorites", [])

    def toggle_favorite(self, file_path) -> bool:
        favs = self.data.setdefault("favorites", [])
        if file_path in favs:
            favs.remove(file_path)
            state = False
        else:
            favs.append(file_path)
            state = True
        self.save()
        return state

    def remove_book(self, file_path):
        self._remove_books({file_path})
        self.save()

    def _remove_books(self, paths):
        for lib in self.library_sources():
            lib.setdefault("books", [])[:] = [b for b in lib.get("books", []) if b.get("file_path") not in paths]
        for collection in self.data["collections"]:
            collection["paths"] = [p for p in collection["paths"] if p not in paths]
        for key in ("recent_books", "favorites"):
            self.data[key] = [p for p in self.data[key] if p not in paths]
        for path in paths:
            self.data["books"].pop(path, None)
            self.data["annotations"].pop(path, None)
        self.get_active_library_id()

    def get_book_state(self, file_path):
        default_state = {
            "page": 0,
            "total_pages": 0,
            "last_opened": 0,
            "title": "",
            "author": "",
            "publisher": "",
            "reading_list": "",
            "finished_date": "",
            "status_override": "",
        }
        saved = self.data.get("books", {}).get(file_path)
        if not saved:
            return default_state
        merged = dict(default_state)
        merged.update(saved)
        return merged

    def update_book_progress(self, file_path, page, total_pages, title="", author="", *, anchor=None):
        state = self.get_book_state(file_path)
        state["page"] = page
        state["ever_opened"] = True
        if anchor is not None:
            state["epub_anchor"] = anchor
            if any(anchor) and page == 0 and state["status_override"] != "completed":
                state["status_override"] = "reading"
        state["total_pages"] = total_pages
        state["last_opened"] = time.time()
        if title:
            state["title"] = title
        if author:
            state["author"] = author

        if total_pages > 1 and page >= total_pages - 1:
            if not state.get("finished_date"):
                state["finished_date"] = self.today_display_str()
            state["status_override"] = ""
        elif page > 0 and state.get("status_override") == "unread":
            state["status_override"] = ""

        self.data.setdefault("books", {})[file_path] = state

        recent = [p for p in self.data.get("recent_books", []) if p != file_path]
        recent.insert(0, file_path)
        self.data["recent_books"] = recent[:40]
        return self.save()

    def mark_book_completed(self, file_path: str, total_pages: int, *, autosave=True):
        total = max(1, int(total_pages))
        state = self.get_book_state(file_path)
        prev_page = int(state.get("page", 0))
        state.pop("epub_anchor", None)
        state["page"] = max(0, total - 1)
        state["total_pages"] = total
        state["last_opened"] = time.time()
        state["status_override"] = "completed"
        if not state.get("finished_date"):
            state["finished_date"] = self.today_display_str()
        self.data.setdefault("books", {})[file_path] = state
        diff = max(0, (total - 1) - prev_page)
        if diff > 0:
            self.log_reading_activity(file_path, "digital", pages_read=diff, seconds=0, autosave=False, source="manual")
        if autosave:
            self.save()

    def reset_book_progress(self, file_path: str, *, autosave=True):
        state = self.get_book_state(file_path)
        if state.get("last_opened"):
            state["ever_opened"] = True
        state["page"] = 0
        state.pop("epub_anchor", None)
        state["last_opened"] = 0
        state["finished_date"] = ""
        state["status_override"] = ""
        self.data.setdefault("books", {})[file_path] = state
        self.data["recent_books"] = [p for p in self.data.get("recent_books", []) if p != file_path]
        if autosave:
            self.save()

    def save_with_pdf_edits(self, edits, *, notify=True):
        with pdf_changes(edits):
            if edits:
                for path, fields in edits.items():
                    record = self.data["books"][path]
                    record["pending_pdf"] = sorted(set(record.get("pending_pdf", [])) - fields.keys())
                for lib in self.library_sources():
                    for book in lib["books"]:
                        path = book["file_path"]
                        if path in edits:
                            info = os.stat(path)
                            book.update(file_size=info.st_size, modified_at=info.st_mtime_ns)
                            book.pop("missing", None)
            if not self.save(notify=notify):
                raise OSError("Could not save the catalog")

    def update_digital_book_archive_meta(
        self,
        file_path: str,
        title: str,
        author: str,
        publisher: str,
        status: str,
        current_page_1based: int,
        total_pages: int,
        reading_list: str,
        finished_date: str,
        *,
        autosave: bool = True,
        write_pdf: bool = True,
    ):
        """Return changed bibliographic fields for a pending bulk transaction."""
        if autosave:
            original = self.data
            self.data = deepcopy(original)
            try:
                fields = self.update_digital_book_archive_meta(
                    file_path, title, author, publisher, status, current_page_1based,
                    total_pages, reading_list, finished_date, autosave=False,
                )
                record = self.data["books"][file_path]
                if write_pdf and book_format(file_path) == "pdf":
                    fields.update({key: record[key] for key in record.get("pending_pdf", [])})
                edits = {file_path: fields} if fields and write_pdf else {}
                self.save_with_pdf_edits(edits)
                return fields
            except Exception:
                self.data = original
                raise
        total = max(1, int(total_pages))
        state = self.get_book_state(file_path)
        legacy_fields = ("title", "author", "publisher") if state.get("title") else ()
        overrides = set(state.get("metadata_fields", legacy_fields))
        old_page = int(state.get("page", 0))
        was_reading = state.get("status_override") in ("reading", "completed")
        old_page_1b = old_page + 1 if old_page > 0 or was_reading else 0

        if status == "unread":
            state["page"] = 0
            state["status_override"] = "unread"
            state["finished_date"] = ""
            new_page_1b = 0
        elif status == "completed":
            state["page"] = max(0, total - 1)
            state["status_override"] = "completed"
            state["finished_date"] = finished_date.strip() or state.get("finished_date") or self.today_display_str()
            state["last_opened"] = state.get("last_opened") or time.time()
            new_page_1b = total
        else:
            clamped_1b = max(1, min(total - 1 if total > 1 else 1, int(current_page_1based or 1)))
            state["page"] = max(0, clamped_1b - 1)
            state["status_override"] = "reading"
            state["finished_date"] = finished_date.strip()
            state["last_opened"] = time.time()
            new_page_1b = clamped_1b

        if state["page"] != old_page or status == "unread":
            state.pop("epub_anchor", None)
        state["total_pages"] = total
        state["title"] = title.strip()
        state["author"] = author.strip()
        state["publisher"] = publisher.strip()
        state["reading_list"] = reading_list.strip()

        if reading_list.strip():
            self.ensure_reading_list(reading_list.strip(), autosave=False)

        fields = {}
        for lib in self.library_sources():
            for book in lib.get("books", []):
                if book.get("file_path") != file_path:
                    continue
                for field in ("title", "author", "publisher"):
                    if state[field] != book.get(field, ""):
                        fields[field] = state[field]
                    book[field] = state[field]
                if fields or overrides:
                    book["edited"] = True

        state["metadata_fields"] = sorted(overrides | fields.keys())
        if book_format(file_path) == "pdf":
            state["pending_pdf"] = sorted(set(state.get("pending_pdf", [])) | fields.keys())
        self.data.setdefault("books", {})[file_path] = state

        diff = max(0, new_page_1b - old_page_1b)
        if diff > 0:
            parsed_fin = self.parse_display_date(state.get("finished_date", ""))
            act_iso = parsed_fin.strftime("%Y-%m-%d") if parsed_fin else None
            self.log_reading_activity(
                file_path, "digital", pages_read=diff, seconds=0, autosave=False, activity_date_iso=act_iso, source="manual"
            )

        return fields if book_format(file_path) == "pdf" else {}

    # --- Reading lists and physical books ---
    def get_reading_lists(self) -> list:
        rlists = list(self.data.setdefault("reading_lists", []))
        seen = set(rlists)

        for pb in self.data.get("physical_books", []):
            rl = (pb.get("reading_list") or "").strip()
            if rl and rl not in seen:
                seen.add(rl)
                rlists.append(rl)

        for st in self.data.get("books", {}).values():
            rl = (st.get("reading_list") or "").strip()
            if rl and rl not in seen:
                seen.add(rl)
                rlists.append(rl)

        return rlists

    def ensure_reading_list(self, name: str, autosave: bool = True):
        cleaned = (name or "").strip()
        if not cleaned:
            return
        rlists = self.data.setdefault("reading_lists", [])
        if cleaned not in rlists:
            rlists.append(cleaned)
            if autosave:
                self.save()

    def get_physical_books(self) -> list:
        return self.data.setdefault("physical_books", [])

    def get_physical_book(self, book_id: str):
        for b in self.get_physical_books():
            if b.get("id") == book_id:
                return b
        return None

    def add_physical_book(
        self,
        title: str,
        author: str,
        publisher: str,
        status: str,
        current_page: int,
        total_pages: int,
        reading_list: str,
        finished_date: str,
        *,
        autosave: bool = True,
    ) -> dict:
        total = max(1, int(total_pages or 1))
        cur = max(0, min(total, int(current_page or 0)))

        if status == "completed":
            cur = total
            fin_date = finished_date.strip() or self.today_display_str()
        elif status == "unread":
            cur = 0
            fin_date = ""
        else:
            if cur <= 0:
                cur = 1
            elif cur >= total and total > 1:
                status = "completed"
                fin_date = finished_date.strip() or self.today_display_str()
            else:
                fin_date = finished_date.strip()

        if reading_list.strip():
            self.ensure_reading_list(reading_list.strip(), autosave=False)

        item = {
            "id": f"phys_{uuid.uuid4().hex[:10]}",
            "title": title.strip(),
            "author": author.strip(),
            "publisher": publisher.strip(),
            "status": status,
            "current_page": cur,
            "total_pages": total,
            "reading_list": reading_list.strip(),
            "finished_date": fin_date,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        self.get_physical_books().insert(0, item)

        if cur > 0:
            parsed_fin = self.parse_display_date(fin_date)
            act_iso = parsed_fin.strftime("%Y-%m-%d") if parsed_fin else None
            self.log_reading_activity(
                item["id"], "physical", pages_read=cur, seconds=0, autosave=False, activity_date_iso=act_iso, source="manual"
            )

        if autosave:
            self.save()
        return item

    def update_physical_book(
        self,
        book_id: str,
        title: str,
        author: str,
        publisher: str,
        status: str,
        current_page: int,
        total_pages: int,
        reading_list: str,
        finished_date: str,
        *,
        autosave: bool = True,
    ):
        target = self.get_physical_book(book_id)
        if target is None:
            return

        prev_page = int(target.get("current_page", 0))
        total = max(1, int(total_pages or 1))
        cur = max(0, min(total, int(current_page or 0)))

        if status == "completed":
            cur = total
            fin_date = finished_date.strip() or target.get("finished_date") or self.today_display_str()
        elif status == "unread":
            cur = 0
            fin_date = ""
        else:
            if cur >= total and total > 1:
                status = "completed"
                fin_date = finished_date.strip() or target.get("finished_date") or self.today_display_str()
            else:
                if cur <= 0:
                    cur = 1
                fin_date = finished_date.strip()

        if reading_list.strip():
            self.ensure_reading_list(reading_list.strip(), autosave=False)

        target["title"] = title.strip()
        target["author"] = author.strip()
        target["publisher"] = publisher.strip()
        target["status"] = status
        target["current_page"] = cur
        target["total_pages"] = total
        target["reading_list"] = reading_list.strip()
        target["finished_date"] = fin_date
        target["updated_at"] = time.time()

        diff = max(0, cur - prev_page)
        if diff > 0:
            parsed_fin = self.parse_display_date(fin_date)
            act_iso = parsed_fin.strftime("%Y-%m-%d") if parsed_fin else None
            self.log_reading_activity(
                book_id, "physical", pages_read=diff, seconds=0, autosave=False, activity_date_iso=act_iso, source="manual"
            )

        if autosave:
            self.save()

    def remove_physical_book(self, book_id: str):
        self.data["physical_books"] = [
            b for b in self.get_physical_books() if b.get("id") != book_id
        ]
        self.save()

    # --- Reading activity log for statistics ---
    def log_reading_activity(
        self,
        book_ref: str,
        book_type: str,
        pages_read: int = 0,
        seconds: int = 0,
        autosave: bool = True,
        activity_date_iso: str = None,
        source: str = "reading",
    ):
        pages = max(0, int(pages_read))
        secs = max(0, int(seconds))
        if pages == 0 and secs == 0:
            return

        target_date = activity_date_iso or self.today_iso_str()
        logs = self.data.setdefault("reading_logs", [])

        # Never mix manual corrections, timed reading, playback or legacy totals.
        for entry in reversed(logs):
            if (entry.get("date") == target_date and entry.get("book_ref") == book_ref
                    and entry.get("book_type") == book_type and entry.get("source") == source):
                entry["pages"] = int(entry.get("pages", 0)) + pages
                entry["seconds"] = int(entry.get("seconds", 0)) + secs
                if autosave:
                    self.save()
                return

        logs.append({
            "date": target_date,
            "book_ref": book_ref,
            "source": source,
            "book_type": book_type,  # 'digital' | 'physical'
            "pages": pages,
            "seconds": secs,
        })
        if autosave:
            self.save()

    # --- Bookmarks, highlights, and notes ---
    def get_book_annotations(self, file_path) -> dict:
        ann = self.data.setdefault("annotations", {})
        entry = ann.setdefault(file_path, {
            "bookmarks": [],
            "highlights": [],
            "page_notes": []
        })
        entry.setdefault("bookmarks", [])
        entry.setdefault("highlights", [])
        entry.setdefault("page_notes", [])
        return entry

    def is_bookmarked(self, file_path, page: int) -> bool:
        return page in self.get_book_annotations(file_path)["bookmarks"]

    def toggle_bookmark(self, file_path, page: int) -> bool:
        bms = self.get_book_annotations(file_path)["bookmarks"]
        if page in bms:
            bms.remove(page)
            added = False
        else:
            bms.append(page)
            bms.sort()
            added = True
        self.save()
        return added

    def add_highlight(self, file_path, page: int, rects: list, text: str, color: str, note: str = "", *, anchor=None) -> dict:
        item = {
            "id": f"hl_{uuid.uuid4().hex[:10]}",
            "page": page,
            "rects": rects,
            "text": text.strip(),
            "color": color,
            "note": note.strip(),
            "created_at": time.time()
        }
        if anchor is not None:
            item["anchor"] = anchor
        self.get_book_annotations(file_path)["highlights"].append(item)
        self.save()
        return item

    def update_highlight_note(self, file_path, hl_id: str, note: str):
        for hl in self.get_book_annotations(file_path)["highlights"]:
            if hl.get("id") == hl_id:
                hl["note"] = note.strip()
                self.save()
                return

    def remove_highlight(self, file_path, hl_id: str):
        ann = self.get_book_annotations(file_path)
        ann["highlights"] = [h for h in ann["highlights"] if h.get("id") != hl_id]
        self.save()

    def add_page_note(self, file_path, page: int, text: str, *, anchor=None) -> dict:
        item = {
            "id": f"note_{uuid.uuid4().hex[:10]}",
            "page": page,
            "text": text.strip(),
            "created_at": time.time()
        }
        if anchor is not None:
            item["anchor"] = anchor
        self.get_book_annotations(file_path)["page_notes"].append(item)
        self.save()
        return item

    def remove_page_note(self, file_path, note_id: str):
        ann = self.get_book_annotations(file_path)
        ann["page_notes"] = [n for n in ann["page_notes"] if n.get("id") != note_id]
        self.save()

    def add_libraries_batch(self, items: list, active_lib_id: str = "all") -> list:
        """Save multiple folder selections and return the added or updated library entries."""
        added_libs = []
        existing_map = {
            os.path.normcase(os.path.abspath(lib["folder_path"])): lib
            for lib in self.get_libraries()
        }

        for entry in items:
            folder_path = entry["folder_path"]
            name = entry["name"].strip() or os.path.basename(folder_path) or folder_path
            inc_sub = bool(entry.get("include_subfolders", False))
            norm = os.path.normcase(os.path.abspath(folder_path))

            if norm in existing_map:
                lib = existing_map[norm]
                lib["name"] = name
                lib["include_subfolders"] = inc_sub
                added_libs.append(lib)
            else:
                new_lib = {
                    "id": f"lib_{uuid.uuid4().hex[:8]}",
                    "name": name,
                    "folder_path": folder_path,
                    "include_subfolders": inc_sub,
                    "books": []
                }
                self.get_libraries().append(new_lib)
                existing_map[norm] = new_lib
                added_libs.append(new_lib)

        if added_libs:
            self.data["active_library_id"] = active_lib_id if len(added_libs) > 1 else added_libs[0]["id"]
            self.save()
        return added_libs

    def rename_library(self, lib_id: str, new_name: str):
        lib = self.get_library(lib_id)
        cleaned = new_name.strip()
        if lib is not None and cleaned:
            lib["name"] = cleaned
            self.save()
