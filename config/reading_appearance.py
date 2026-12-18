"""Reader-only preferences. Per-book profiles travel with the reading record."""
from copy import deepcopy


class ReadingAppearance:
    DEFAULTS = {
        "dual_page": False, "dual_cover_page": True, "fit_mode": "fit_width", "zoom": 1.35,
        "text_color": 0xE4E6EB, "bg_color": 0x12141A, "preserve_images": True,
        "epub_font_size": 12, "epub_margins": {}, "epub_typography": {}, "epub_page_width": 760,
    }

    def __init__(self, settings, path=""):
        self.settings = settings
        self.path = path

    @property
    def local(self):
        return "reading_appearance" in self.settings.get("books", {}).get(self.path, {})

    def get(self, key, default=None):
        if self.local:
            profile = self.settings.get("books")[self.path]["reading_appearance"]
            if key in profile:
                return profile[key]
        return self.settings.get(key, self.DEFAULTS.get(key, default))

    def set(self, key, value, *, autosave=True):
        if not self.local:
            self.settings.set(key, value, autosave=autosave)
            return
        self.settings.get("books")[self.path]["reading_appearance"][key] = value
        if autosave:
            self.settings.save()

    def set_local(self, enabled):
        if not self.path or self.local == enabled:
            return
        state = self.settings.data.setdefault("books", {}).setdefault(self.path, {})
        if enabled:
            state["reading_appearance"] = {key: deepcopy(self.get(key)) for key in self.DEFAULTS}
        else:
            state.pop("reading_appearance", None)
        self.settings.save()
