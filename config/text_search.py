import unicodedata

from config.i18n import Translator


_TURKISH_CASE = str.maketrans("Iİ", "ıi")
_TURKISH_ORDER = {letter: index for index, letter in enumerate(
    "abcçdefgğhıijklmnoöpqrsştuüvwxyz", start=100
)}


def search_key(text):
    normalized = unicodedata.normalize("NFC", text)
    if Translator.get_language() == "tr":
        normalized = normalized.translate(_TURKISH_CASE)
    return normalized.casefold()


def sort_key(text):
    folded = search_key(text)
    if Translator.get_language() != "tr":
        return folded
    return tuple(_TURKISH_ORDER.get(char, 1000 + ord(char) if ord(char) > 32 else ord(char))
                 for char in folded)
