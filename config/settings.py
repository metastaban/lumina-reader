import os
import sys
import json
import time
import uuid
from config.i18n import detect_system_language, Translator, SUPPORTED_LANGUAGES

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
    def __init__(self):
        detected_lang = detect_system_language()
        default_voice = "tr-TR-EmelNeural" if detected_lang == "tr" else "en-US-AriaNeural"

        self.data = {
            "libraries": [],
            "active_library_id": "all",
            "recent_books": [],
            "favorites": [],
            "text_color": 0xE4E6EB,
            "bg_color": 0x12141A,
            "dual_page": False,
            "dual_cover_page": True,     # Çift sayfada kapağı tek göster
            "preserve_images": True,
            "fit_mode": "fit_width",
            "zoom": 1.35,
            "sort_by": "recent",
            "tts_voice": default_voice,
            "tts_speed": 1.0,
            "tts_auto_next": True,
            "tts_word_highlight": True,
            "books": {},
            "annotations": {}
        }
        self.load()
        self._migrate_legacy_library()

        # İlk açılışta veya geçersiz kayıt varsa cihaz dilini kontrol et; yoksa 'en' kullan
        lang = self.data.get("language")
        if lang not in SUPPORTED_LANGUAGES:
            lang = detected_lang
            self.data["language"] = lang
            self.save()
        Translator.set_language(lang)

    def load(self):
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    self.data.update(loaded)
            except Exception:
                pass

    def save(self):
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=4, ensure_ascii=False)
        except Exception:
            pass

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

    # --- ÇOKLU KÜTÜPHANE YÖNETİMİ ---
    def get_libraries(self) -> list:
        return self.data.setdefault("libraries", [])

    def get_library(self, lib_id: str):
        for lib in self.get_libraries():
            if lib.get("id") == lib_id:
                return lib
        return None

    def get_active_library_id(self) -> str:
        active_id = self.data.get("active_library_id", "all")
        if active_id != "all" and not self.get_library(active_id):
            libs = self.get_libraries()
            active_id = libs[0]["id"] if libs else "all"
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

    def update_library_books(self, lib_id: str, books_meta: list):
        lib = self.get_library(lib_id)
        if lib is not None:
            lib["books"] = books_meta
            self.save()

    def update_library_subfolders(self, lib_id: str, include_subfolders: bool):
        lib = self.get_library(lib_id)
        if lib is not None:
            lib["include_subfolders"] = include_subfolders
            self.save()

    def remove_library(self, lib_id: str):
        self.data["libraries"] = [l for l in self.get_libraries() if l.get("id") != lib_id]
        if self.data.get("active_library_id") == lib_id:
            libs = self.get_libraries()
            self.data["active_library_id"] = libs[0]["id"] if libs else "all"
        self.save()

    def get_books_for_library(self, lib_id: str) -> list:
        if lib_id == "all":
            seen = set()
            merged = []
            for lib in self.get_libraries():
                for book in lib.get("books", []):
                    fp = book.get("file_path")
                    if fp and fp not in seen:
                        seen.add(fp)
                        merged.append(book)
            return merged
        lib = self.get_library(lib_id)
        return list(lib.get("books", [])) if lib else []

    # --- FAVORİLER & KİTAP DURUMU ---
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
        for lib in self.get_libraries():
            lib["books"] = [b for b in lib.get("books", []) if b.get("file_path") != file_path]
        self.data["recent_books"] = [p for p in self.data.get("recent_books", []) if p != file_path]
        self.data["favorites"] = [p for p in self.data.get("favorites", []) if p != file_path]
        self.data.get("books", {}).pop(file_path, None)
        self.data.get("annotations", {}).pop(file_path, None)
        self.save()

    def get_book_state(self, file_path):
        return self.data["books"].get(file_path, {
            "page": 0,
            "total_pages": 0,
            "last_opened": 0,
            "title": "",
            "author": ""
        })

    def update_book_progress(self, file_path, page, total_pages, title="", author=""):
        state = self.get_book_state(file_path)
        state["page"] = page
        state["total_pages"] = total_pages
        state["last_opened"] = time.time()
        if title:
            state["title"] = title
        if author:
            state["author"] = author

        self.data["books"][file_path] = state

        recent = [p for p in self.data["recent_books"] if p != file_path]
        recent.insert(0, file_path)
        self.data["recent_books"] = recent[:40]
        self.save()

    def mark_book_completed(self, file_path: str, total_pages: int):
        total = max(1, int(total_pages))
        state = self.get_book_state(file_path)
        state["page"] = max(0, total - 1)
        state["total_pages"] = total
        state["last_opened"] = time.time()
        self.data["books"][file_path] = state
        self.save()

    def reset_book_progress(self, file_path: str):
        state = self.get_book_state(file_path)
        state["page"] = 0
        state["last_opened"] = 0
        self.data["books"][file_path] = state
        self.data["recent_books"] = [p for p in self.data.get("recent_books", []) if p != file_path]
        self.save()

    # --- YER İMLERİ, VURGULAR VE NOTLAR ---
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

    def add_highlight(self, file_path, page: int, rects: list, text: str, color: str, note: str = "") -> dict:
        item = {
            "id": f"hl_{uuid.uuid4().hex[:10]}",
            "page": page,
            "rects": rects,
            "text": text.strip(),
            "color": color,
            "note": note.strip(),
            "created_at": time.time()
        }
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

    def add_page_note(self, file_path, page: int, text: str) -> dict:
        item = {
            "id": f"note_{uuid.uuid4().hex[:10]}",
            "page": page,
            "text": text.strip(),
            "created_at": time.time()
        }
        self.get_book_annotations(file_path)["page_notes"].append(item)
        self.save()
        return item

    def remove_page_note(self, file_path, note_id: str):
        ann = self.get_book_annotations(file_path)
        ann["page_notes"] = [n for n in ann["page_notes"] if n.get("id") != note_id]
        self.save()

    def add_libraries_batch(self, items: list, active_lib_id: str = "all") -> list:
        """
        items: [{"name": str, "folder_path": str, "include_subfolders": bool}, ...]
        Birden fazla klasörü tek seferde kaydeder ve eklenen/güncellenen kütüphane listesini döndürür.
        """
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