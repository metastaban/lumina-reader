import os
import re
import json
import asyncio
import hashlib
import edge_tts
from config.settings import USER_DATA_DIR

TTS_CACHE_DIR = os.path.join(USER_DATA_DIR, ".cache", "tts")

TTS_VOICES = [
    {"id": "tr-TR-EmelNeural", "label": "Emel (TR • Kadın)"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet (TR • Erkek)"},
    {"id": "en-US-AriaNeural", "label": "Aria (EN • Female)"},
    {"id": "en-US-GuyNeural", "label": "Guy (EN • Male)"},
]


class TtsService:
    def __init__(self):
        os.makedirs(TTS_CACHE_DIR, exist_ok=True)

    @staticmethod
    def prepare_words_for_tts(raw_words: list, filter_rects: list = None) -> tuple[str, list]:
        """
        PDF kelime listesinden akıcı TTS metni üretir ve her kelimenin sayfa koordinatlarını korur.
        Satır sonunda tire (-) ile bölünmüş kelimeleri birleştirerek hecelemeyi önler.
        Dönüş: (temiz_metin, [{"norm": str, "rects": [[x0,y0,x1,y1], ...]}, ...])
        """
        if not raw_words:
            return "", []

        # Eğer yalnızca seçili bir aralık okunacaksa ilgili kelimeleri filtrele
        selected_words = []
        if filter_rects:
            for w in raw_words:
                wx = (w[0] + w[2]) * 0.5
                wy = (w[1] + w[3]) * 0.5
                for r in filter_rects:
                    if (r[0] - 2) <= wx <= (r[2] + 2) and (r[1] - 2) <= wy <= (r[3] + 2):
                        selected_words.append(w)
                        break
        else:
            selected_words = list(raw_words)

        if not selected_words:
            return "", []

        tokens = []
        i = 0
        n = len(selected_words)
        while i < n:
            w = selected_words[i]
            text = w[4].strip()
            rect = [w[0], w[1], w[2], w[3]]
            block_no = w[5]
            line_no = w[6]

            # Satır sonu tire birleştirmesi (örn: "kitap-" + "lar" -> "kitaplar")
            if (
                len(text) >= 2
                and text.endswith("-")
                and (i + 1) < n
                and selected_words[i + 1][6] != line_no
            ):
                nxt = selected_words[i + 1]
                nxt_text = nxt[4].strip()
                if nxt_text and nxt_text[0].islower():
                    merged_text = text[:-1] + nxt_text
                    merged_rects = [rect, [nxt[0], nxt[1], nxt[2], nxt[3]]]
                    tokens.append({
                        "text": merged_text,
                        "rects": merged_rects,
                        "block": block_no,
                        "line": nxt[6],
                    })
                    i += 2
                    continue

            tokens.append({
                "text": text,
                "rects": [rect],
                "block": block_no,
                "line": line_no,
            })
            i += 1

        # Okuma metnini ve normalize kelime haritasını oluştur
        pieces = []
        word_entries = []
        prev_block = None

        for tok in tokens:
            t_str = tok["text"]
            if not t_str:
                continue
            if prev_block is not None:
                pieces.append("\n" if tok["block"] != prev_block else " ")
            pieces.append(t_str)
            prev_block = tok["block"]

            norm = re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", t_str).lower()
            if norm:
                word_entries.append({
                    "norm": norm,
                    "rects": tok["rects"],
                })

        full_text = "".join(pieces).strip()
        full_text = full_text.replace("\u00ad", "")
        return full_text, word_entries

    @staticmethod
    def speed_to_rate_str(speed: float) -> str:
        pct = round((speed - 1.0) * 100)
        return f"{pct:+d}%"

    def synthesize(self, text: str, voice: str = "tr-TR-EmelNeural", speed: float = 1.0) -> tuple[str, list]:
        """
        Metni MP3'e dönüştürür ve kelime zaman damgalarını döndürür.
        Aynı metin+ses+hız daha önce üretildiyse doğrudan önbellekten döndürür.
        """
        cleaned = (text or "").strip()
        if not cleaned:
            return "", []

        rate_str = self.speed_to_rate_str(speed)
        digest = hashlib.md5(f"{voice}_{rate_str}_{cleaned}".encode("utf-8")).hexdigest()
        mp3_path = os.path.join(TTS_CACHE_DIR, f"{digest}.mp3")
        json_path = os.path.join(TTS_CACHE_DIR, f"{digest}.json")

        if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0 and os.path.exists(json_path):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    return mp3_path, json.load(f)
            except Exception:
                pass

        timings = []

        async def _generate():
            comm = edge_tts.Communicate(cleaned, voice, rate=rate_str, boundary="WordBoundary")
            with open(mp3_path, "wb") as audio_file:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        audio_file.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_ms = chunk["offset"] // 10_000
                        dur_ms = chunk["duration"] // 10_000
                        timings.append({
                            "text": chunk["text"],
                            "start_ms": start_ms,
                            "end_ms": start_ms + dur_ms,
                        })

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_generate())
        finally:
            loop.close()

        if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0:
            try:
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(timings, f, ensure_ascii=False)
            except Exception:
                pass
            return mp3_path, timings

        return "", []