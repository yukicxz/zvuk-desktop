import json
import math
import mimetypes
import os
import random
import re
import shutil
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

IS_FROZEN = getattr(sys, "frozen", False)
BASE_DIR = os.environ.get("ZVUK_APP_ROOT") or (
    os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
_IS_ASAR = "app.asar" in BASE_DIR.lower()
DATA_DIR = os.environ.get("ZVUK_DATA_DIR") or (
    os.path.join(os.path.dirname(sys.executable), "data") if (IS_FROZEN or _IS_ASAR) else os.path.join(BASE_DIR, "data")
)
COVERS_DIR = os.path.join(DATA_DIR, "covers")
DOWNLOADS_DIR = os.environ.get("ZVUK_DOWNLOADS_DIR") or (
    os.path.join(DATA_DIR, "downloads") if (IS_FROZEN or _IS_ASAR or os.environ.get("ZVUK_DATA_DIR")) else os.path.join(BASE_DIR, "downloads")
)
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
COVERS_MAP_PATH = os.path.join(DATA_DIR, "covers.json")
DOWNLOADS_INDEX_PATH = os.path.join(DATA_DIR, "downloads.json")
MODELS_DIR = os.path.join(DATA_DIR, "models")
UPDATES_DIR = os.path.join(DATA_DIR, "updates")
HISTORY_PATH = os.path.join(DATA_DIR, "history.json")
PLAYLIST_ORIGINALS_PATH = os.path.join(DATA_DIR, "playlist_originals.json")
HISTORY_LOCK = threading.Lock()
ORIGINALS_LOCK = threading.Lock()

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(COVERS_DIR, exist_ok=True)
os.makedirs(DOWNLOADS_DIR, exist_ok=True)
os.makedirs(MODELS_DIR, exist_ok=True)
os.makedirs(UPDATES_DIR, exist_ok=True)


def _norm_iso_date(ts_str):
    s = str(ts_str or "").strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return time.strftime("%Y-%m-%d")


def load_local_history():
    with HISTORY_LOCK:
        try:
            if os.path.isfile(HISTORY_PATH):
                with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
        return []


def save_local_history(items):
    with HISTORY_LOCK:
        try:
            trimmed = items[:5000]
            tmp = HISTORY_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(trimmed, f, ensure_ascii=False)
            os.replace(tmp, HISTORY_PATH)
        except Exception:
            pass


def merge_history_entries(new_entries):
    """Merge timestamped plays into persistent multi-day history (max 5000 plays)."""
    existing = load_local_history()
    by_key = {}
    ordered = []

    def _entry_key(it):
        tid = str(it.get("id") or "")
        pa = str(it.get("playedAt") or "")
        # Bucket to minute precision so re-syncing cloud history never duplicates
        bucket = pa[:16] if len(pa) >= 16 else (it.get("date") or "")
        return (tid, bucket)

    for it in list(new_entries or []) + existing:
        if not isinstance(it, dict) or not it.get("id"):
            continue
        pa = str(it.get("playedAt") or "").strip()
        if not pa:
            pa = time.strftime("%Y-%m-%dT%H:%M:%S")
        dt = _norm_iso_date(it.get("date") or pa)
        item = {
            "id": str(it.get("id")),
            "title": it.get("title") or "Без названия",
            "artists": it.get("artists") or "Неизвестный исполнитель",
            "artistIds": list(it.get("artistIds") or []),
            "album": it.get("album") or "",
            "releaseId": str(it.get("releaseId") or ""),
            "duration": int(it.get("duration") or 0),
            "hasFlac": bool(it.get("hasFlac", False)),
            "liked": str(it.get("id")) in LIKED_SET if LIKED_SET else bool(it.get("liked", False)),
            "cover": it.get("cover") or "",
            "playedAt": pa,
            "date": dt,
            "source": it.get("source") or "pc",
        }
        k = _entry_key(item)
        if k in by_key:
            # Prefer entry with richer releaseId / artistIds / cover
            prev = by_key[k]
            if not prev.get("releaseId") and item["releaseId"]:
                prev["releaseId"] = item["releaseId"]
            if not prev.get("artistIds") and item["artistIds"]:
                prev["artistIds"] = item["artistIds"]
            if not prev.get("cover") and item["cover"]:
                prev["cover"] = item["cover"]
            continue
        by_key[k] = item
        ordered.append(item)

    ordered.sort(key=lambda x: str(x.get("playedAt") or ""), reverse=True)
    save_local_history(ordered)
    return ordered


def load_playlist_originals():
    with ORIGINALS_LOCK:
        try:
            if os.path.isfile(PLAYLIST_ORIGINALS_PATH):
                with open(PLAYLIST_ORIGINALS_PATH, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    return d
        except Exception:
            pass
        return {}


def ensure_playlist_original(pid, track_ids):
    """Remember a playlist's very first server order so the user can always restore it."""
    pid = str(pid or "")
    if not pid or not track_ids:
        return False
    with ORIGINALS_LOCK:
        data = {}
        try:
            if os.path.isfile(PLAYLIST_ORIGINALS_PATH):
                with open(PLAYLIST_ORIGINALS_PATH, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    data = d
        except Exception:
            data = {}
        if pid in data and data[pid].get("trackIds"):
            return False
        data[pid] = {
            "savedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "trackIds": [str(x) for x in track_ids],
        }
        try:
            tmp = PLAYLIST_ORIGINALS_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, PLAYLIST_ORIGINALS_PATH)
        except Exception:
            pass
        return True


def read_package_meta():
    for root in (BASE_DIR, os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        try:
            with open(os.path.join(root, "package.json"), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            continue
    return {"version": "1.1.1", "githubRepo": "yukicxz/zvuk-desktop"}


PKG_META = read_package_meta()
APP_VERSION = os.environ.get("ZVUK_APP_VERSION") or str(PKG_META.get("version") or "1.0.0")

UPDATE_STATE = {
    "currentVersion": APP_VERSION,
    "repo": "",
    "state": "idle",  # idle | checking | available | up_to_date | downloading | ready | error | not_configured
    "latestVersion": "",
    "releaseName": "",
    "releaseNotes": "",
    "releaseUrl": "",
    "downloadUrl": "",
    "assetName": "",
    "assetKind": "zip",  # zip | installer
    "percent": 0,
    "downloadedMb": 0,
    "totalMb": 0,
    "downloadedPath": "",
    "error": "",
}
UPDATE_LOCK = threading.Lock()
if IS_FROZEN and hasattr(sys, "_MEIPASS"):
    sys.path.insert(0, os.path.join(sys._MEIPASS, "zvuk_pkg"))
sys.path.insert(0, os.path.join(BASE_DIR, "backend", "zvuk_pkg"))

from zvuk_music import Client, Quality  # noqa: E402

PORT = int(os.environ.get("ZVUK_BACKEND_PORT", "47821"))

STATE_LOCK = threading.RLock()
LLM_LOCK = threading.Lock()
LOCAL_LLM = None
LOCAL_LLM_NAME = ""
LOCAL_LLM_LAST_USED = 0.0
CLIENT = None
LIKED_IDS = []
LIKED_SET = set()
HIDDEN_IDS = []
HIDDEN_SET = set()
LIKED_ARTIST_SET = set()
LIKED_RELEASE_SET = set()
TRACK_CACHE = {}
USER_PLAYLIST_CACHE = {}  # title_lower -> (pid, [track_ids])
PLAYLIST_META_CACHE = {}  # pid -> (ts, title, [track_ids])
STREAM_URL_CACHE = {}  # (tid, quality) -> (ts, url, used_q)
FACTS_CACHE = {}  # artist_id -> (ts, facts_list)
FACTS_PREFETCH_CACHE = {}  # artist_id -> [fact_dicts]
FACTS_PREFETCH_INFLIGHT = set()
COLLECTION_CACHE = {"ts": 0.0, "data": None}
ARTIST_PAGE_CACHE = {}  # aid -> (ts, dict)
RELEASE_PAGE_CACHE = {}  # rid -> (ts, dict)
CLIPS_CACHE = {}  # artist_lower -> (ts, list)
SEARCH_CACHE = {}  # q_lower -> (ts, dict)
OLLAMA_PULL_STATE = {
    "active": False,
    "kind": "",  # "install" | "pull"
    "model": "",
    "percent": 0,
    "status": "",
    "completedMb": 0,
    "totalMb": 0,
    "error": "",
}

RECOMMENDED_OLLAMA_MODELS = [
    {
        "name": "zvuk-ai-1.7b.gguf",
        "title": "Zvuk-AI 1.7B",
        "size": "1.4 ГБ",
        "featured": True,
        "badge": "✦ Рекомендуется · Фирменная модель v2.1",
        "desc": "Специально обучена под Звук Desktop (Q6_K): точная Нейро-волна, ИИ-синтез артистов, акустическая DJ-сортировка, разбор текстов и факты без выдумок (~1.9 ГБ RAM в работе, 0 МБ в трее)",
        "url": "https://github.com/yukicxz/zvuk-desktop/releases/download/v1.1.0/zvuk-ai-1.7b.gguf",
    },
    {
        "name": "qwen3-4b-q4_k_m.gguf",
        "size": "2.5 ГБ",
        "desc": "Универсальный баланс: хорошо подбирает волны и факты, но тяжелее Zvuk-AI (~3.5 ГБ RAM)",
        "url": "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf",
    },
    {
        "name": "qwen3-1.7b-q4_k_m.gguf",
        "size": "1.1 ГБ",
        "desc": "Базовая быстрая модель без дообучения под музыку (~1.6 ГБ RAM)",
        "url": "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf",
    },
    {
        "name": "gemma-3-4b-it-q4_k_m.gguf",
        "size": "2.5 ГБ",
        "desc": "Альтернатива от Google: живой стиль текста в фактах, по скорости на уровне Qwen3 4B (~3.5 ГБ RAM)",
        "url": "https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF/resolve/main/google_gemma-3-4b-it-Q4_K_M.gguf",
    },
    {
        "name": "qwen3-8b-q4_k_m.gguf",
        "size": "5.0 ГБ",
        "desc": "Тяжёлая флагманская модель: подробные ответы, но высокая нагрузка на CPU (~6 ГБ RAM)",
        "url": "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf",
    },
    {
        "name": "qwen2.5-3b-instruct.gguf",
        "size": "1.9 ГБ",
        "desc": "Предыдущее поколение: легче 4B, но уступает Zvuk-AI и Qwen3 по точности (~2.5 ГБ RAM)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
    },
]

# Universal global catalog seeds for genres, moods, activities & languages (works identically for every user!)
UNIVERSAL_CATALOG_SEEDS = {
    "genre:underground": {"artists": ["Kordhell", "DVRST", "Ghostface Playa", "$uicideboy$", "BONES", "Freddie Dredd", "INTERWORLD", "Pharmacist"], "queries": ["phonk", "memphis rap", "drift phonk"]},
    "genre:emo": {"artists": ["Lil Peep", "XXXTENTACION", "Juice WRLD", "Trippie Redd", "Lil Tracy", "NOTHING,NOWHERE.", "Brennan Savage"], "queries": ["emo rap", "cloud rap"]},
    "genre:hyperpop": {"artists": ["100 gecs", "glaive", "ericdoa", "midwxst", "osquinn", "aldn", "sqwore", "17 SEVENTEEN", "Lida"], "queries": ["hyperpop", "glitchcore"]},
    "genre:jpop": {"artists": ["YOASOBI", "Ado", "Kenshi Yonezu", "LiSA", "Eve", "Vaundy", "Fujii Kaze", "Creepy Nuts", "Official HIGE DANdism"], "queries": ["j-pop", "anime opening", "japanese pop"]},
    "genre:lofi": {"artists": ["Jinsang", "Idealism", "Kupla", "Nujabes", "eevee", "SwuM", "potsu", "Lofi Girl"], "queries": ["lofi hip hop", "chillhop beats"]},
    "genre:hiphop": {"artists": ["Kendrick Lamar", "Travis Scott", "Playboi Carti", "Kanye West", "A$AP Rocky", "21 Savage", "Oxxxymiron", "Скриптонит", "Big Baby Tape"], "queries": ["hip hop", "trap rap"]},
    "genre:rock": {"artists": ["Linkin Park", "Nirvana", "Arctic Monkeys", "Radiohead", "Deftones", "Muse", "Кино", "Король и Шут", "Ария", "Земфира"], "queries": ["rock hits", "alternative rock"]},
    "genre:russian_rock": {"artists": ["Ария", "Кипелов", "Король и Шут", "Кино", "Агата Кристи", "Наутилус Помпилиус", "Сплин", "Би-2", "ДДТ", "Земфира", "Сектор Газа"], "queries": ["русский рок", "ария рок"]},
    "genre:metal": {"artists": ["Metallica", "Slipknot", "System Of A Down", "Rammstein", "Bring Me The Horizon", "Avenged Sevenfold", "Ария", "Эпидемия"], "queries": ["heavy metal", "nu metal"]},
    "genre:electronic": {"artists": ["Daft Punk", "The Prodigy", "Pendulum", "Skrillex", "Flume", "Fred again..", "Deadmau5", "Sewerslvt", "Crystal Castles"], "queries": ["electronic music", "drum and bass", "synthwave"]},
    "genre:pop": {"artists": ["The Weeknd", "Billie Eilish", "Dua Lipa", "Lana Del Rey", "Bruno Mars", "Zivert", "Полина Гагарина", "Монеточка"], "queries": ["pop hits", "indie pop"]},
    "mood:sad": {"artists": ["Billie Eilish", "Joji", "Lil Peep", "Lana Del Rey", "Cigarettes After Sex", "Radiohead", "Три дня дождя", "Пирокинезис"], "queries": ["sad songs", "грустная музыка"]},
    "mood:dark": {"artists": ["$uicideboy$", "BONES", "Ghostemane", "Crystal Castles", "Deftones", "Molchat Doma", "IC3PEAK", "Lorn"], "queries": ["dark wave", "dark trap", "post punk"]},
    "mood:calm": {"artists": ["Nujabes", "Bonobo", "Cigarettes After Sex", "Tycho", "Khruangbin", "Ólafur Arnalds", "Lofi Girl"], "queries": ["calm chill", "ambient relax"]},
    "mood:energetic": {"artists": ["The Prodigy", "Pendulum", "Daft Punk", "Kordhell", "Chase & Status", "Linkin Park", "Skillet"], "queries": ["energetic workout", "high energy"]},
    "mood:aggressive": {"artists": ["Slipknot", "Ghostemane", "Scarlxrd", "City Morgue", "Denzel Curry", "Rammstein", "Kordhell"], "queries": ["aggressive phonk", "hardcore rage"]},
    "mood:romantic": {"artists": ["The Weeknd", "Frank Ocean", "Lana Del Rey", "Sade", "Daniel Caesar", "Cigarettes After Sex"], "queries": ["romantic r&b", "love songs"]},
    "mood:dreamy": {"artists": ["Beach House", "Tame Impala", "M83", "Men I Trust", "Cocteau Twins", "Clairo", "Joji"], "queries": ["dream pop", "shoegaze atmospheric"]},
    "mood:nostalgia": {"artists": ["Кино", "Depeche Mode", "Daft Punk", "Gorillaz", "Linkin Park", "ДДТ", "Tears For Fears", "M83"], "queries": ["2000s nostalgia", "retro synthwave"]},
    "mood:euphoria": {"artists": ["Porter Robinson", "M83", "Odesza", "Flume", "RÜFÜS DU SOL", "Madeon", "Daft Punk"], "queries": ["euphoric electronic", "uplifting indie"]},
    "activity:workout": {"artists": ["Kordhell", "DVRST", "Eminem", "Linkin Park", "Pendulum", "Skillet", "Rammstein", "Neffex"], "queries": ["gym workout phonk", "тренировка зал"]},
    "activity:gaming": {"artists": ["Kordhell", "DVRST", "Ghostface Playa", "INTERWORLD", "Pendulum", "Sub Focus", "100 gecs", "Sewerslvt"], "queries": ["gaming phonk", "valorant montage music"]},
    "activity:party": {"artists": ["Calvin Harris", "David Guetta", "Fisher", "Fred again..", "Disclosure", "Daft Punk", "The Weeknd"], "queries": ["party dance hits", "club house"]},
    "activity:road": {"artists": ["Kavinsky", "The Midnight", "Depeche Mode", "The Weeknd", "Arctic Monkeys", "Кино", "Скриптонит"], "queries": ["night drive synthwave", "музыка в дорогу"]},
    "activity:walk": {"artists": ["Tame Impala", "Mac DeMarco", "Men I Trust", "Gorillaz", "Frank Ocean", "Монеточка", "СБПЧ"], "queries": ["indie walk", "вечерняя прогулка"]},
    "activity:chill": {"artists": ["Bonobo", "Tycho", "Nujabes", "Khruangbin", "Mac DeMarco", "Tom Misch", "FKJ"], "queries": ["chillout lounge", "chill beats"]},
    "activity:focus": {"artists": ["Tycho", "Nujabes", "Boards of Canada", "Aphex Twin", "Hans Zimmer", "Max Richter", "Jinsang"], "queries": ["lofi study focus", "ambient coding"]},
    "activity:sleep": {"artists": ["Brian Eno", "Max Richter", "Nils Frahm", "Ólafur Arnalds", "Grouper", "Stars of the Lid"], "queries": ["ambient sleep", "calm piano night"]},
    "lang:russian": {"artists": ["Кино", "Скриптонит", "Земфира", "Король и Шут", "Ария", "Монеточка", "Три дня дождя", "Баста", "Би-2"], "queries": ["русские хиты", "русская музыка"]},
    "lang:japanese": {"artists": ["YOASOBI", "Ado", "Kenshi Yonezu", "Fujii Kaze", "Vaundy", "LiSA", "Anri", "Tatsuro Yamashita"], "queries": ["japanese music", "city pop japan"]},
    "lang:instrumental": {"artists": ["Nujabes", "Tycho", "Hans Zimmer", "Ludovico Einaudi", "Ólafur Arnalds", "Polyphia", "Jinsang"], "queries": ["instrumental beats", "lofi instrumental"]},
}

WIKI_CACHE = {}
CATALOG_SEED_CACHE = {}  # key -> (ts, [artist_ids])

FEED_THEMES = [
    {
        "slug": "sad_rap",
        "title": "Грустный рэп",
        "subtitle": "Хип-хоп-лирика как состояние души",
        "mode": "balanced", "mood": "sad", "genre": "emo", "activity": "any", "language": "any",
        "tags": [
            {"label": "хип-хоп", "genre": "hiphop"},
            {"label": "печаль", "mood": "sad"},
            {"label": "рэп меланхолия", "genre": "emo", "mood": "sad"},
        ],
    },
    {
        "slug": "phonk_underground",
        "title": "Фонк и андеграунд",
        "subtitle": "Тяжёлый бас, дрифт и ночной драйв",
        "mode": "balanced", "mood": "dark", "genre": "underground", "activity": "gaming", "language": "any",
        "tags": [
            {"label": "фонк", "genre": "underground"},
            {"label": "андеграунд", "genre": "underground", "mood": "dark"},
            {"label": "ночной драйв", "activity": "road", "mood": "dark"},
        ],
    },
    {
        "slug": "night_chill",
        "title": "Ночной чилл",
        "subtitle": "Спокойные ритмы для позднего вечера",
        "mode": "balanced", "mood": "calm", "genre": "lofi", "activity": "sleep", "language": "any",
        "tags": [
            {"label": "чилл", "activity": "chill"},
            {"label": "лоу-фай", "genre": "lofi"},
            {"label": "перед сном", "activity": "sleep", "mood": "calm"},
        ],
    },
    {
        "slug": "japan_vibe",
        "title": "Японский вайб",
        "subtitle": "Токио, сити-поп, аниме и ночной дождь",
        "mode": "balanced", "mood": "dreamy", "genre": "jpop", "activity": "any", "language": "japanese",
        "tags": [
            {"label": "японский", "language": "japanese"},
            {"label": "j-pop / аниме", "genre": "jpop"},
            {"label": "мечтательное", "mood": "dreamy"},
        ],
    },
    {
        "slug": "hyperpop_energy",
        "title": "Гиперпоп и глитч",
        "subtitle": "Быстрые биты, неон и чистая энергия",
        "mode": "balanced", "mood": "energetic", "genre": "hyperpop", "activity": "party", "language": "any",
        "tags": [
            {"label": "гиперпоп", "genre": "hyperpop"},
            {"label": "бодрое", "mood": "energetic"},
            {"label": "электроника", "genre": "electronic"},
        ],
    },
    {
        "slug": "dark_aggression",
        "title": "Агрессивный андеграунд",
        "subtitle": "Максимальный темп для зала и катки",
        "mode": "balanced", "mood": "aggressive", "genre": "underground", "activity": "workout", "language": "any",
        "tags": [
            {"label": "агрессивное", "mood": "aggressive"},
            {"label": "тренировка", "activity": "workout"},
            {"label": "игры", "activity": "gaming"},
        ],
    },
    {
        "slug": "russian_wave",
        "title": "Русский андеграунд и рэп",
        "subtitle": "Треки на русском под твой вкус",
        "mode": "balanced", "mood": "any", "genre": "hiphop", "activity": "any", "language": "russian",
        "tags": [
            {"label": "русский", "language": "russian"},
            {"label": "хип-хоп", "genre": "hiphop"},
            {"label": "в дорогу", "activity": "road"},
        ],
    },
    {
        "slug": "fresh_discoveries",
        "title": "Свежие открытия",
        "subtitle": "То, чего ещё нет в твоём Любимом",
        "mode": "discovery", "mood": "any", "genre": "any", "activity": "any", "language": "any",
        "tags": [
            {"label": "открытия", "mode": "discovery"},
            {"label": "популярное", "mode": "popular"},
            {"label": "под настроение", "mode": "balanced"},
        ],
    },
]

WAVE_TRASH_WORDS = [
    "instrumental", "type beat", "karaoke", "tribute", "originally performed",
    "piano version", "music box", "lullaby", "8d audio", "sleep music", "meditation",
]

RECENT_ARTISTS_CACHE = {"ts": 0, "items": []}
HOME_RECS_CACHE = {"ts": 0, "data": None}
MIX_CACHE = {}  # mix_id -> {"ts": ..., "data": ...}


def is_trash_track(tr_dict, allow_chill_inst=False):
    art_str = str(tr_dict.get("artists", "") or "")
    art_low = art_str.lower()
    # Respect user's explicit 18+ filter toggle from Profile
    if load_config().get("hideExplicit") and tr_dict.get("explicit"):
        return True
    # Reject SEO-spam compilation artists on Zvuk ("Русский рок", "Музыка для бега, Силовые тренировки, ...")
    if len(art_str) > 85 or art_str.count(",") >= 4:
        return True
    seo_spam = (
        "музыка для души", "музыка для бега", "музыка для трениров",
        "русские народные песни", "новогодние песни", "поздравление с праздником",
        "хоровые песни", "накачай пресс",
    )
    if any(s in art_low for s in seo_spam):
        return True
    if not allow_chill_inst and any(s in art_low for s in ("музыка для сна", "спокойная музыка", "расслабляющая музыка", "релакс музыка", "для засыпания")):
        return True
    blob = (tr_dict.get("title", "") + " " + art_str).lower()
    if not allow_chill_inst and any(s in blob for s in ("для лёгкого засыпания", "для легкого засыпания", "для глубокого сна")):
        return True
    for w in WAVE_TRASH_WORDS:
        if allow_chill_inst and w in ("instrumental", "piano version"):
            continue
        if w in blob:
            return True
    return False


def serialize_history_track(mc):
    tid = str(mc.get("id", ""))
    if not tid:
        return None
    rel = mc.get("release") or {}
    img = (rel.get("image") or {}).get("src", "")
    if img and "{size}" in img:
        img = img.replace("{size}", "400x400")
    arts = mc.get("artists") or []
    a_names = ", ".join(a.get("title", "") for a in arts if a.get("title"))
    a_ids = [str(a.get("id")) for a in arts if a.get("id")]
    a_list = [{"id": str(a.get("id")), "title": a.get("title", "")} for a in arts if a.get("id") and a.get("title")]
    rel_date = str(rel.get("date") or "")[:10]
    existing_cached = TRACK_CACHE.get(tid) or {}
    if not rel_date and existing_cached.get("releaseDate"):
        rel_date = existing_cached["releaseDate"]
    obj = {
        "id": tid,
        "title": mc.get("title") or "Без названия",
        "artists": a_names or "Неизвестный исполнитель",
        "artistIds": a_ids,
        "artistsList": a_list,
        "album": rel.get("title", ""),
        "releaseId": str(rel.get("id", "")) if rel.get("id") else "",
        "releaseDate": rel_date,
        "duration": int(mc.get("duration") or 0),
        "cover": img,
        "hasFlac": bool(mc.get("has_flac", False)),
        "explicit": bool(mc.get("explicit", False)),
        "liked": tid in LIKED_SET,
        "_partial": not bool(rel_date),
    }
    # Never overwrite a full cached track (with releaseDate) with a partial history stub
    if not (existing_cached and not existing_cached.get("_partial") and obj["_partial"]):
        TRACK_CACHE[tid] = obj
    if len(TRACK_CACHE) > 4000:
        for old_k in list(TRACK_CACHE.keys())[:1000]:
            TRACK_CACHE.pop(old_k, None)
    return obj


def get_home_recommendations(force_refresh=False):
    import time as _time
    c = get_client()
    if not c:
        return {"recentTracks": [], "recentArtists": [], "dailyMixes": [], "newReleases": []}
    if not force_refresh and HOME_RECS_CACHE["data"] and (_time.time() - HOME_RECS_CACHE["ts"] < 180):
        return HOME_RECS_CACHE["data"]

    if not LIKED_IDS:
        refresh_likes_index()

    recent_tracks = []
    seen_rt = set()
    artist_order = []
    artist_seen = set()

    # 1. Real listening history
    try:
        hist = c.get_listening_history() or []
        for entry in hist:
            mc = entry.get("media_content") if isinstance(entry, dict) else None
            if not mc or not mc.get("id"):
                continue
            tr_obj = serialize_history_track(mc)
            if not tr_obj:
                continue
            if tr_obj["id"] not in seen_rt:
                seen_rt.add(tr_obj["id"])
                recent_tracks.append(tr_obj)
            # Only primary artist (avoids random featured producers like Masta Drag / Nedarb!)
            if tr_obj["artistIds"]:
                aid = tr_obj["artistIds"][0]
                if aid not in artist_seen:
                    artist_seen.add(aid)
                    artist_order.append(aid)
    except Exception as e:
        print(f"[backend] listening history err: {e}", flush=True)

    # 2. Supplement primary artists with recent likes
    liked_sample = fetch_tracks_by_ids(LIKED_IDS[:45])
    for tr in liked_sample:
        if tr.get("artistIds"):
            aid = tr["artistIds"][0]
            if aid not in artist_seen:
                artist_seen.add(aid)
                artist_order.append(aid)

    top_aids = artist_order[:16]
    recent_artists = []
    similar_artists = []
    seen_sim = set(top_aids)
    new_releases = []
    seen_rel = set()

    if top_aids:
        try:
            ars = c.get_artists(top_aids, with_releases=True, releases_limit=3, with_related_artists=True, related_artists_limit=4)
            ar_map = {str(a.id): a for a in (ars or [])}
            for aid in top_aids:
                ar = ar_map.get(aid)
                if not ar:
                    continue
                img = ""
                try:
                    if ar.image:
                        img = ar.image.get_url(300, 300)
                except Exception:
                    pass
                recent_artists.append({"id": aid, "title": ar.title or "Артист", "image": img})
                # Collect similar artists for discovery
                for ra in (getattr(ar, "related_artists", None) or [])[:3]:
                    raid = str(ra.id)
                    if raid in seen_sim:
                        continue
                    seen_sim.add(raid)
                    ra_img = ""
                    try:
                        if ra.image:
                            ra_img = ra.image.get_url(300, 300)
                    except Exception:
                        pass
                    similar_artists.append({
                        "id": raid,
                        "title": ra.title or "Артист",
                        "image": ra_img,
                        "because": ar.title or "",
                    })
                # Collect latest release for "Новинки от твоих артистов"
                for rel in (getattr(ar, "releases", None) or [])[:2]:
                    rid = str(rel.id)
                    if rid in seen_rel:
                        continue
                    seen_rel.add(rid)
                    r_img = ""
                    try:
                        if rel.image:
                            r_img = rel.image.get_url(300, 300)
                    except Exception:
                        pass
                    new_releases.append({
                        "id": rid,
                        "title": rel.title or "Релиз",
                        "artists": ar.title or "",
                        "artistIds": [aid],
                        "artistsList": [{"id": aid, "title": ar.title or ""}],
                        "date": str(getattr(rel, "date", "") or "")[:10],
                        "image": r_img,
                    })
        except Exception as e:
            print(f"[backend] recent artists/releases err: {e}", flush=True)

    new_releases.sort(key=lambda x: x.get("date", ""), reverse=True)
    random.shuffle(similar_artists)

    first_artist = recent_artists[0] if recent_artists else None
    second_artist = recent_artists[1] if len(recent_artists) > 1 else None
    # Pick distinct cover tracks so the 4 mix cards never show duplicate album artwork
    distinct_cov_tracks = []
    seen_cov_urls = set()
    for tr in recent_tracks:
        cov = tr.get("cover") or ""
        if cov and cov not in seen_cov_urls:
            seen_cov_urls.add(cov)
            distinct_cov_tracks.append(tr)
        if len(distinct_cov_tracks) >= 4:
            break
    while len(distinct_cov_tracks) < 4:
        idx_fb = len(distinct_cov_tracks)
        distinct_cov_tracks.append(recent_tracks[idx_fb] if idx_fb < len(recent_tracks) else {})

    daily_mixes = [
        {
            "id": "mix_day",
            "title": "Плейлист дня",
            "subtitle": "Свежий баланс любимых треков и открытий",
            "mode": "balanced",
            "cover": distinct_cov_tracks[0].get("cover", ""),
            "coverTrackId": distinct_cov_tracks[0].get("id", ""),
        },
        {
            "id": "mix_dejavu",
            "title": "Дежавю",
            "subtitle": "Новые треки в твоём вкусе, которых ещё нет в Любимом",
            "mode": "discovery",
            "cover": distinct_cov_tracks[1].get("cover", ""),
            "coverTrackId": distinct_cov_tracks[1].get("id", ""),
        },
        {
            "id": "mix_repeat",
            "title": "На повторе",
            "subtitle": "То, что ты слушал и лайкал в последнее время",
            "mode": "repeat",
            "cover": distinct_cov_tracks[2].get("cover", ""),
            "coverTrackId": distinct_cov_tracks[2].get("id", ""),
        },
        {
            "id": "mix_forgotten",
            "title": "Забытое любимое",
            "subtitle": "Треки из глубины твоего «Любимого», которые давно не включал",
            "mode": "forgotten",
            "cover": distinct_cov_tracks[3].get("cover", ""),
            "coverTrackId": distinct_cov_tracks[3].get("id", ""),
        },
    ]
    if first_artist:
        daily_mixes.append({
            "id": "mix_artist_1",
            "title": f"Похоже на {first_artist['title']}",
            "subtitle": "Бесконечная волна вокруг твоего недавнего артиста",
            "mode": "balanced",
            "isWave": True,
            "seedArtistId": first_artist["id"],
            "cover": first_artist["image"],
        })
    if second_artist:
        daily_mixes.append({
            "id": "mix_artist_2",
            "title": f"Похоже на {second_artist['title']}",
            "subtitle": "Бесконечный поток из похожих артистов и треков",
            "mode": "balanced",
            "isWave": True,
            "seedArtistId": second_artist["id"],
            "cover": second_artist["image"],
        })

    mood_waves = [
        {"id": "mw_night", "title": "Ночной чилл", "subtitle": "Спокойные и атмосферные треки", "mood": "calm", "activity": "sleep", "genre": "any"},
        {"id": "mw_drive", "title": "Драйв и энергия", "subtitle": "Бодрый ритм и кач", "mood": "energetic", "activity": "any", "genre": "any"},
        {"id": "mw_sad", "title": "Меланхолия", "subtitle": "Глубокое и грустное настроение", "mood": "sad", "activity": "any", "genre": "any"},
        {"id": "mw_phonk", "title": "Андеграунд и фонк", "subtitle": "Тяжёлый бас и андеграунд", "mood": "aggressive", "activity": "gaming", "genre": "underground"},
        {"id": "mw_hyper", "title": "Гиперпоп волна", "subtitle": "Быстрые биты и глитч-вайб", "mood": "any", "activity": "any", "genre": "hyperpop"},
        {"id": "mw_jpop", "title": "Японский вайб", "subtitle": "Аниме, J-Pop и ночной Токио", "mood": "dreamy", "activity": "any", "genre": "jpop"},
    ]

    data = {
        "recentTracks": recent_tracks[:20],
        "recentArtists": recent_artists,
        "similarArtists": similar_artists[:14],
        "dailyMixes": daily_mixes,
        "newReleases": new_releases[:14],
        "moodWaves": mood_waves,
    }
    HOME_RECS_CACHE["ts"] = _time.time()
    HOME_RECS_CACHE["data"] = data
    return data


def get_recent_artists(limit=14):
    return get_home_recommendations()["recentArtists"][:limit]


def load_config():
    default = {
        "token": "",
        "quality": "flac",
        "volume": 0.85,
        "discordRpc": True,
        "discordClientId": "",
        "minimizeToTray": True,
        "localLlmUrl": "http://127.0.0.1:11434",
        "localLlmModel": "",
        "aiProvider": "builtin",
        "aiApiKey": "",
        "theme": "dark",
        "crossfadeSec": 0,
        "eq": {
            "enabled": False,
            "preset": "yandex_mine",
            "preamp": -12,
            "gains": [12, 7.5, 1, 0, 0, -2.5, -3.5, 1, 2, 4.5],
        },
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                data = json.load(f)
                default.update(data)
        except Exception:
            pass
    return default


def save_config(cfg):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def load_covers_map():
    if os.path.exists(COVERS_MAP_PATH):
        try:
            with open(COVERS_MAP_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_covers_map(cmap):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(COVERS_MAP_PATH, "w", encoding="utf-8") as f:
        json.dump(cmap, f, ensure_ascii=False, indent=2)


def init_client(token=None):
    global CLIENT
    with STATE_LOCK:
        cfg = load_config()
        tok = (token if token is not None else cfg.get("token", "")).strip()
        if not tok:
            CLIENT = None
            return None
        CLIENT = Client(tok).init()
        refresh_likes_index()
        return CLIENT


def get_client():
    global CLIENT
    if CLIENT is None:
        init_client()
    return CLIENT


def refresh_likes_index():
    global LIKED_IDS, LIKED_SET, HIDDEN_IDS, HIDDEN_SET, LIKED_ARTIST_SET, LIKED_RELEASE_SET
    if CLIENT is None:
        return
    try:
        liked = CLIENT.get_liked_tracks()
        LIKED_IDS = [str(t.id) for t in (liked or [])]
        LIKED_SET = set(LIKED_IDS)
    except Exception as e:
        print(f"[backend] refresh_likes_index err: {e}", flush=True)
    try:
        hid = CLIENT.get_hidden_tracks() or []
        HIDDEN_IDS = [str(t.id) for t in hid]
        HIDDEN_SET = set(HIDDEN_IDS)
    except Exception:
        pass
    try:
        col = CLIENT.get_collection()
        if col:
            LIKED_ARTIST_SET = set(str(a.id) for a in (col.artists or []))
            LIKED_RELEASE_SET = set(str(r.id) for r in (col.releases or []))
    except Exception:
        pass


def load_downloads_index():
    if os.path.exists(DOWNLOADS_INDEX_PATH):
        try:
            with open(DOWNLOADS_INDEX_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


def save_downloads_index(items):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(DOWNLOADS_INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def fetch_wiki_summary(artist_name):
    import urllib.parse
    for lang in ("ru", "en"):
        try:
            slug = urllib.parse.quote(artist_name.replace(" ", "_"))
            url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{slug}"
            req = urllib.request.Request(url, headers={"User-Agent": "ZvukDesktop/1.0"})
            with urllib.request.urlopen(req, timeout=3.5) as r:
                d = json.loads(r.read().decode("utf-8"))
                ext = (d.get("extract") or "").strip()
                if ext and len(ext) > 40 and d.get("type") != "disambiguation":
                    return ext
        except Exception:
            continue
    return ""


def list_local_gguf_models():
    out = []
    if not os.path.isdir(MODELS_DIR):
        return out
    for fn in sorted(os.listdir(MODELS_DIR)):
        if fn.lower().endswith(".gguf"):
            fp = os.path.join(MODELS_DIR, fn)
            try:
                sz = os.path.getsize(fp)
                if sz > 50 * 1024 * 1024:
                    out.append({"name": fn, "sizeMb": round(sz / (1024 * 1024))})
            except Exception:
                pass
    return out


def resolve_local_model_path(model_name):
    if not model_name:
        models = list_local_gguf_models()
        return os.path.join(MODELS_DIR, models[0]["name"]) if models else ""
    alias_map = {
        "qwen2.5:3b": "qwen2.5-3b-instruct.gguf",
        "qwen2.5:1.5b": "qwen2.5-1.5b-instruct.gguf",
        "qwen2.5:7b": "qwen2.5-7b-instruct.gguf",
        "gemma2:2b": "gemma-2-2b-it.gguf",
    }
    clean = alias_map.get(model_name.strip().lower(), model_name.strip())
    p = os.path.join(MODELS_DIR, os.path.basename(clean))
    if os.path.isfile(p):
        return p
    models = list_local_gguf_models()
    return os.path.join(MODELS_DIR, models[0]["name"]) if models else ""


def unload_local_llm_now():
    import gc
    global LOCAL_LLM, LOCAL_LLM_NAME
    freed = False
    with LLM_LOCK:
        if LOCAL_LLM is not None:
            try:
                if hasattr(LOCAL_LLM, "close"):
                    LOCAL_LLM.close()
            except Exception:
                pass
            LOCAL_LLM = None
            LOCAL_LLM_NAME = ""
            freed = True
    if freed:
        gc.collect()
    return freed


def unload_local_llm_if_idle():
    while True:
        time.sleep(25)
        if LOCAL_LLM is not None and (time.time() - LOCAL_LLM_LAST_USED) > 75:
            unload_local_llm_now()


threading.Thread(target=unload_local_llm_if_idle, daemon=True).start()


ZVUK_AI_SYS_PROMPT = (
    "Ты Zvuk-AI — специализированный музыкальный ИИ-ассистент для Zvuk Desktop. "
    "Отвечай точно, лаконично и по-русски. Если просят JSON — верни строго валидный JSON без пояснений и без markdown-обёрток. "
    "Никогда не выдумывай несуществующих артистов, альбомы или инструменты, которых нет в тексте."
)


def get_active_ai_label():
    cfg = load_config()
    prov = (cfg.get("aiProvider") or "builtin").lower()
    if prov == "builtin":
        return ""
    if prov in ("ollama", "local"):
        fp = resolve_local_model_path(cfg.get("localLlmModel", ""))
        if not fp:
            return ""
        nm = os.path.basename(fp)
        if "zvuk-ai" in nm.lower():
            return "Zvuk-AI 1.7B"
        return re.sub(r"(-instruct)?\.gguf$", "", nm, flags=re.I)
    return (cfg.get("localLlmModel") or prov).strip()


def call_inprocess_gguf(prompt, model_name="", max_tokens=200, temperature=0.45, stop=None):
    global LOCAL_LLM, LOCAL_LLM_NAME, LOCAL_LLM_LAST_USED
    fp = resolve_local_model_path(model_name)
    if not fp or not os.path.isfile(fp):
        return ""
    try:
        from llama_cpp import Llama
    except Exception as e:
        print(f"[backend] llama_cpp import err: {e}", flush=True)
        return ""
    if not LLM_LOCK.acquire(timeout=25):
        return ""
    try:
        if LOCAL_LLM is None or LOCAL_LLM_NAME != fp:
            LOCAL_LLM = None
            threads = max(2, min(8, (os.cpu_count() or 4) // 2))
            try:
                # Auto-offload to Metal/CUDA if user has GPU-enabled llama_cpp; falls back to CPU cleanly
                LOCAL_LLM = Llama(model_path=fp, n_ctx=1536, n_threads=threads, n_batch=128, n_gpu_layers=-1, verbose=False)
            except Exception:
                LOCAL_LLM = Llama(model_path=fp, n_ctx=1536, n_threads=threads, n_batch=128, n_gpu_layers=0, verbose=False)
            LOCAL_LLM_NAME = fp
        LOCAL_LLM_LAST_USED = time.time()
        bn_low = os.path.basename(fp).lower()
        if "zvuk-ai" in bn_low:
            # Exact Qwen3 enable_thinking=False ChatML format matching fine-tuning 1:1 (2x faster, zero thinking leakage)
            raw_prompt = (
                f"<|im_start|>system\n{ZVUK_AI_SYS_PROMPT}<|im_end|>\n"
                f"<|im_start|>user\n{prompt}<|im_end|>\n"
                "<|im_start|>assistant\n<think>\n\n</think>\n\n"
            )
            stop_seq = list(stop) if stop else []
            for s in ("<|im_end|>", "<|endoftext|>"):
                if s not in stop_seq:
                    stop_seq.append(s)
            res = LOCAL_LLM.create_completion(
                prompt=raw_prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                repeat_penalty=1.12,
                stop=stop_seq,
            )
            LOCAL_LLM_LAST_USED = time.time()
            txt = ((res.get("choices") or [{}])[0]).get("text", "")
        else:
            user_prompt = prompt
            if "qwen3" in bn_low and "/no_think" not in user_prompt:
                user_prompt = user_prompt + "\n/no_think"
            msgs = [{"role": "user", "content": user_prompt}]
            kwargs = {
                "messages": msgs,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "repeat_penalty": 1.12,
            }
            if stop:
                kwargs["stop"] = stop
            res = LOCAL_LLM.create_chat_completion(**kwargs)
            LOCAL_LLM_LAST_USED = time.time()
            txt = ((res.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        txt = re.sub(r"<think>.*?</think>", "", txt or "", flags=re.S)
        txt = re.sub(r"</?think>\s*", "", txt).strip()
        return txt
    except Exception as e:
        print(f"[backend] in-process LLM err: {e}", flush=True)
        return ""
    finally:
        LLM_LOCK.release()


def bg_pull_gguf_model(model_name):
    rec = next((m for m in RECOMMENDED_OLLAMA_MODELS if m["name"] == model_name), None)
    if not rec or not rec.get("url"):
        OLLAMA_PULL_STATE.update({"active": False, "error": "Неизвестная модель"})
        return
    src_host = "GitHub" if "github.com" in str(rec.get("url") or "").lower() else "HuggingFace"
    OLLAMA_PULL_STATE.update({"active": True, "kind": "pull", "model": model_name, "percent": 0, "status": f"Подключаюсь к {src_host}...", "completedMb": 0, "totalMb": 0, "error": ""})
    tmp_path = os.path.join(MODELS_DIR, model_name + ".part")
    dst_path = os.path.join(MODELS_DIR, model_name)
    try:
        req = urllib.request.Request(rec["url"], headers={"User-Agent": "Mozilla/5.0 ZvukDesktop/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            tot = int(resp.headers.get("Content-Length") or 0)
            comp = 0
            with open(tmp_path, "wb") as f:
                while True:
                    chunk = resp.read(1024 * 512)
                    if not chunk:
                        break
                    f.write(chunk)
                    comp += len(chunk)
                    pct = int(round((comp / tot) * 100)) if tot > 0 else 0
                    OLLAMA_PULL_STATE.update({
                        "status": "Скачиваю GGUF...",
                        "percent": min(100, max(0, pct)),
                        "completedMb": round(comp / (1024 * 1024), 1),
                        "totalMb": round(tot / (1024 * 1024), 1) if tot else 0,
                    })
        os.replace(tmp_path, dst_path)
        cfg = load_config()
        cfg["aiProvider"] = "ollama"
        cfg["localLlmModel"] = model_name
        save_config(cfg)
        OLLAMA_PULL_STATE.update({"active": False, "percent": 100, "status": f"Модель {model_name} готова!", "error": ""})
    except Exception as e:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        OLLAMA_PULL_STATE.update({"active": False, "error": str(e)})


def call_ai_text(prompt, timeout=30, max_tokens=200, temperature=0.45, stop=None):
    cfg = load_config()
    provider = (cfg.get("aiProvider") or "builtin").lower()
    llm_url = (cfg.get("localLlmUrl") or "").strip().rstrip("/")
    llm_model = (cfg.get("localLlmModel") or "").strip()
    api_key = (cfg.get("aiApiKey") or "").strip()

    if provider == "builtin":
        return ""
    if provider in ("ollama", "local"):
        return call_inprocess_gguf(prompt, llm_model, max_tokens=max_tokens, temperature=temperature, stop=stop)
    try:
        if provider == "gemini" and api_key:
            model = llm_model or "gemini-2.0-flash"
            ep = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
            req = urllib.request.Request(ep, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = json.loads(r.read().decode("utf-8"))
                return (((raw.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])[0].get("text", "")
        if provider == "openai" and llm_url and llm_model:
            ep = f"{llm_url}/chat/completions" if not llm_url.endswith("/chat/completions") else llm_url
            hdrs = {"Content-Type": "application/json"}
            if api_key:
                hdrs["Authorization"] = f"Bearer {api_key}"
            payload = json.dumps({"model": llm_model, "messages": [{"role": "user", "content": prompt}], "temperature": temperature, "max_tokens": max_tokens}).encode("utf-8")
            req = urllib.request.Request(ep, data=payload, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = json.loads(r.read().decode("utf-8"))
                return ((raw.get("choices") or [{}])[0].get("message") or {}).get("content", "")
    except Exception as e:
        print(f"[backend] AI call err: {e}", flush=True)
    return ""


WIKI_MUSIC_RE = re.compile(
    r"(рэпер|музыкант|певец|певица|группа|коллектив|альбом|трек|хип-хоп|рок|поп|метал|электрон|исполнител|диджей|продюсер|вокалист|композитор|сингл|лейбл|"
    r"rapper|musician|singer|band|album|song|hip[\s-]hop|rock|metal|electronic|record\s+producer|songwriter|vocalist|discography|musical|music\s+duo)",
    re.I,
)
WIKI_NON_MUSIC_RE = re.compile(
    r"(аниме-студи|анимационн|студия\s+анимац|манга|телесериал|кинофильм|мультфильм|anime\s+studio|animation\s+studio|television\s+series|anatomical|skeletal\s+system|город\s+в\s+|река\s+в\s+)",
    re.I,
)


def _fact_tokens(txt):
    return set(w for w in re.findall(r"[a-zа-яё0-9]{3,}", (txt or "").lower()))


def _is_duplicate_fact(candidate, seen_list):
    c_norm = re.sub(r"\W+", "", (candidate or "").lower())[:40]
    if not c_norm:
        return True
    c_toks = _fact_tokens(candidate)
    for ex in seen_list:
        e_norm = re.sub(r"\W+", "", (ex or "").lower())[:40]
        if c_norm == e_norm or (len(c_norm) > 20 and c_norm in re.sub(r"\W+", "", (ex or "").lower())):
            return True
        if c_toks:
            e_toks = _fact_tokens(ex)
            if e_toks:
                inter = len(c_toks & e_toks)
                if inter / max(1, min(len(c_toks), len(e_toks))) >= 0.58:
                    return True
    return False


def fetch_wiki_summary(artist_name):
    key = (artist_name or "").strip().lower()
    if not key:
        return ""
    cached = WIKI_CACHE.get(key)
    if cached and (time.time() - cached[0] < 86400):
        return cached[1]

    base = artist_name.strip()
    candidates = [
        ("ru", f"{base} (рэпер)"),
        ("ru", f"{base} (музыкант)"),
        ("ru", f"{base} (группа)"),
        ("ru", base),
        ("en", f"{base} (rapper)"),
        ("en", f"{base} (musician)"),
        ("en", f"{base} (band)"),
        ("en", base),
    ]
    out = ""
    for lang, title_q in candidates:
        try:
            q = urllib.parse.quote(title_q.replace(" ", "_"))
            url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{q}"
            req = urllib.request.Request(url, headers={"User-Agent": "ZvukDesktop/1.0 (https://github.com/yukicxz/zvuk-desktop)"})
            with urllib.request.urlopen(req, timeout=2.5) as r:
                d = json.loads(r.read().decode("utf-8"))
                ext = (d.get("extract") or "").strip()
                if not ext or len(ext) < 45 or d.get("type") == "disambiguation":
                    continue
                if WIKI_NON_MUSIC_RE.search(ext):
                    continue
                if not WIKI_MUSIC_RE.search(ext):
                    continue
                out = ext[:420]
                break
        except Exception:
            continue
    if len(WIKI_CACHE) > 150:
        WIKI_CACHE.pop(next(iter(WIKI_CACHE)), None)
    WIKI_CACHE[key] = (time.time(), out)
    return out


def call_local_llm_facts(artist_name, bio, top_tracks, releases, related_names, exclude_texts=None):
    excl_list = [str(x).strip() for x in (exclude_texts or []) if x]
    seen_all = list(excl_list)
    if bio:
        seen_all.extend([s.strip() for s in re.split(r"(?<=[.!?])\s+", bio) if len(s.strip()) > 25])
    excl_note = f" Не повторяй уже показанное: {'; '.join(x[:45] for x in excl_list[:3])}." if excl_list else ""
    wiki_bio = fetch_wiki_summary(artist_name) if len(bio or "") < 120 else ""
    grounded_bio = (bio[:320] if bio else "") + (f" {wiki_bio[:320]}" if wiki_bio else "")
    prompt = (
        f"Напиши ровно 2 коротких интересных и РАЗНЫХ факта на русском про артиста «{artist_name}» "
        f"(по 1-2 законченных предложения на строку, формат: 1. ... и 2. ...). "
        f"НЕ копируй дословно биографию, а сделай акцент на стиле, ключевых треках, релизах или связях с похожими артистами. "
        f"СТРОГО опирайся ТОЛЬКО на реальные данные ниже, ничего не выдумывай! Без фразы 'Знаете ли вы'.{excl_note}\n"
        f"Реальная биография: {grounded_bio.strip() or 'нет'}\n"
        f"Реальные треки: {', '.join(top_tracks[:6]) or 'нет'}\n"
        f"Реальные релизы: {', '.join(releases[:6]) or 'нет'}\n"
        f"Похожие артисты: {', '.join(related_names[:4]) or 'нет'}"
    )
    content = call_ai_text(prompt, timeout=30, max_tokens=170, temperature=0.35)
    if not content:
        return []
    out = []
    raw_lines = []
    if content.strip().startswith("["):
        try:
            m = re.search(r"\[.*\]", content, re.S)
            if m:
                for it in json.loads(m.group(0)):
                    if isinstance(it, dict) and it.get("text"):
                        raw_lines.append(str(it["text"]))
        except Exception:
            pass
    if not raw_lines:
        for ln in content.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            ln = re.sub(r"^(\d+[\.\)]\s*|[-•*]\s*)", "", ln).strip()
            if len(ln) >= 24:
                raw_lines.append(ln)
    for t in raw_lines:
        t = re.sub(r"^(знаете\s+ли\s+вы,?\s*что\s*)", "", t, flags=re.I).strip()
        if len(t) < 22 or WIKI_NON_MUSIC_RE.search(t):
            continue
        if _is_duplicate_fact(t, seen_all):
            continue
        seen_all.append(t)
        t = t[0].upper() + t[1:]
        t_low = t.lower()
        mention_track = next((tn for tn in top_tracks if tn and tn.lower() in t_low), "")
        mention_artist = next((rn for rn in related_names if rn and rn.lower() in t_low), "")
        out.append({"text": t, "mentionTrack": mention_track, "mentionArtist": mention_artist})
        if len(out) >= 2:
            break
    return out


def _check_yt_embeddable(vid):
    try:
        req = urllib.request.Request(
            f"https://www.youtube.com/watch?v={vid}",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"},
        )
        with urllib.request.urlopen(req, timeout=4) as r:
            html = r.read().decode("utf-8", errors="ignore")
        m_st = re.search(r'"playabilityStatus"\s*:\s*\{\s*"status"\s*:\s*"([^"]+)"', html)
        m_emb = re.search(r'"playableInEmbed"\s*:\s*(true|false)', html)
        if m_st and m_st.group(1) in ("ERROR", "UNPLAYABLE"):
            return False
        if m_emb and m_emb.group(1) == "false":
            return False
        # Treat OK and bot-check LOGIN_REQUIRED on headless urllib as playable in Electron Chromium
        return True
    except Exception:
        return True


def fetch_youtube_clips(artist_name, limit=8):
    import urllib.parse
    from concurrent.futures import ThreadPoolExecutor
    q = urllib.parse.quote(f"{artist_name} official music video")
    url = f"https://www.youtube.com/results?search_query={q}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36", "Accept-Language": "ru,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=8) as r:
            html = r.read().decode("utf-8", errors="ignore")
        m = re.search(r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", html, re.S)
        if not m:
            return []
        data = json.loads(m.group(1))
        sections = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        raw_clips = []
        seen = set()
        for sec in sections:
            items = sec.get("itemSectionRenderer", {}).get("contents", [])
            for it in items:
                vr = it.get("videoRenderer")
                if not vr or not vr.get("videoId"):
                    continue
                vid = vr["videoId"]
                if vid in seen:
                    continue
                seen.add(vid)
                title = "".join(r.get("text", "") for r in vr.get("title", {}).get("runs", []))
                chan = "".join(r.get("text", "") for r in vr.get("ownerText", {}).get("runs", []))
                dur = vr.get("lengthText", {}).get("simpleText", "")
                thumbs = vr.get("thumbnail", {}).get("thumbnails", [])
                thumb = thumbs[-1]["url"] if thumbs else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                raw_clips.append({"videoId": vid, "title": title, "channel": chan, "duration": dur, "thumb": thumb, "thumbnail": thumb, "url": f"https://www.youtube.com/watch?v={vid}", "embeddable": True})
                if len(raw_clips) >= max(limit + 6, 14):
                    break
            if len(raw_clips) >= max(limit + 6, 14):
                break
        if raw_clips:
            with ThreadPoolExecutor(max_workers=min(6, len(raw_clips))) as ex:
                flags = list(ex.map(lambda cl: _check_yt_embeddable(cl["videoId"]), raw_clips))
            for cl, ok in zip(raw_clips, flags):
                cl["embeddable"] = bool(ok)
            # Prioritize embeddable videos so in-app player always works smoothly!
            embeddable = [cl for cl in raw_clips if cl["embeddable"]]
            non_emb = [cl for cl in raw_clips if not cl["embeddable"]]
            return (embeddable + non_emb)[:limit]
        return []
    except Exception as e:
        print(f"[backend] yt clips err: {e}", flush=True)
        return []


def build_artist_facts(ar, pop_tracks, releases, related, skip_ai=False):
    aid = str(ar.id)
    cached = FACTS_CACHE.get(aid)
    if cached and (time.time() - cached[0] < 3600):
        return cached[1]

    facts = []
    bio = (getattr(ar, "description", "") or "").strip()
    top_t_names = [t["title"] for t in pop_tracks[:6]]
    rel_names = [r["title"] for r in releases[:6]]
    rel_ar_names = [ra["title"] for ra in related[:6]]

    # 1. Try local LLM / Cloud AI if configured (unless non-blocking fast load requested)
    active_ai_model = get_active_ai_label()
    llm_items = [] if skip_ai else call_local_llm_facts(ar.title, bio, top_t_names, rel_names, rel_ar_names)
    for item in llm_items:
        txt = (item.get("text") or "").strip()
        if not txt:
            continue
        action = None
        mt = (item.get("mentionTrack") or "").lower()
        ma = (item.get("mentionArtist") or "").lower()
        if mt:
            for tr in pop_tracks:
                if mt in tr["title"].lower():
                    action = {"type": "play_track", "label": f"▶ Включить «{tr['title']}»", "track": tr}
                    break
        if not action and ma:
            for ra in related:
                if ma in ra["title"].lower():
                    action = {"type": "open_artist", "label": f"Перейти к {ra['title']}", "id": ra["id"]}
                    break
        facts.append({"text": txt, "source": f"✦ ИИ · {active_ai_model or 'LLM'}", "action": action})

    if len(facts) < 3:
        wiki_txt = bio if len(bio) > 80 else fetch_wiki_summary(ar.title)
        if wiki_txt:
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", wiki_txt) if len(s.strip()) > 30]
            if sentences:
                snippet = " ".join(sentences[:2])
                act = {"type": "wave_artist", "label": f"◉ Поток по {ar.title}", "id": aid, "title": ar.title}
                facts.append({"text": snippet, "source": "Звук / Wiki", "action": act})

        if pop_tracks:
            top_tr = pop_tracks[0]
            facts.append({
                "text": f"Один из самых популярных треков {ar.title} в Звуке — «{top_tr['title']}»{(' из релиза «' + top_tr['album'] + '»') if top_tr.get('album') else ''}.",
                "source": "Топ-трек",
                "action": {"type": "play_track", "label": f"▶ Включить «{top_tr['title']}»", "track": top_tr},
                "secondaryAction": {"type": "wave_track", "label": "◉ Волна по треку", "id": top_tr["id"], "title": top_tr["title"]},
            })

        collab_found = None
        for tr in pop_tracks[:25]:
            if len(tr.get("artistIds", [])) > 1:
                for idx_a, caid in enumerate(tr["artistIds"]):
                    if caid != aid:
                        a_parts = [x.strip() for x in tr["artists"].split(",")]
                        cname = a_parts[idx_a] if idx_a < len(a_parts) else a_parts[-1]
                        collab_found = (tr, caid, cname)
                        break
            if collab_found:
                break
        if collab_found:
            ctr, caid, cname = collab_found
            facts.append({
                "text": f"У {ar.title} есть совместный трек «{ctr['title']}» с {cname}.",
                "source": "Коллаборация",
                "action": {"type": "play_track", "label": f"▶ Слушать «{ctr['title']}»", "track": ctr},
                "secondaryAction": {"type": "open_artist", "label": f"Перейти к {cname}", "id": caid},
            })

        if releases:
            newest = releases[0]
            oldest = releases[-1]
            if newest["id"] != oldest["id"] and oldest.get("date") and newest.get("date"):
                facts.append({
                    "text": f"Дискография {ar.title} в Звуке насчитывает {len(releases)} релизов (с {oldest['date']} по {newest['date']}). Свежий релиз — «{newest['title']}».",
                    "source": "Дискография",
                    "action": {"type": "open_release", "label": f"Послушать «{newest['title']}»", "id": newest["id"]},
                })
            else:
                facts.append({
                    "text": f"Топ-релиз {ar.title} — «{newest['title']}»{(' (' + newest['date'] + ')') if newest.get('date') else ''}.",
                    "source": "Релиз",
                    "action": {"type": "open_release", "label": f"Открыть «{newest['title']}»", "id": newest["id"]},
                })

        if related:
            ra = related[0]
            facts.append({
                "text": f"Слушатели {ar.title} чаще всего также включают {ra['title']} — похожий вайб и звучание.",
                "source": "Похожий стиль",
                "action": {"type": "open_artist", "label": f"Перейти к {ra['title']}", "id": ra["id"]},
                "secondaryAction": {"type": "wave_artist", "label": f"◉ Волна {ra['title']}", "id": ra["id"], "title": ra["title"]},
            })

    FACTS_CACHE[aid] = (time.time(), facts)
    return facts


def refresh_playlist_cache():
    c = get_client()
    if not c:
        return
    try:
        col = c.get_collection()
        pids = [str(p.id) for p in (col.playlists or [])] if col else []
        if not pids:
            return
        for pl in c.get_playlists(pids):
            title_l = (pl.title or "").strip().lower()
            tids = [str(t.id) for t in (pl.tracks or [])]
            USER_PLAYLIST_CACHE[title_l] = (str(pl.id), tids)
    except Exception as e:
        print(f"[backend] refresh_playlist_cache err: {e}", flush=True)


def serialize_track(tr):
    tid = str(tr.id)
    cover = ""
    try:
        if tr.release and tr.release.image:
            cover = tr.release.image.get_url(400, 400)
        elif hasattr(tr, "get_cover_url"):
            cover = tr.get_cover_url(400, 400) or ""
    except Exception:
        cover = ""
    artists_list = tr.artists or []
    artists_str = ", ".join(a.title for a in artists_list if getattr(a, "title", None))
    if not artists_str and getattr(tr, "artist_names", None):
        artists_str = ", ".join(tr.artist_names)
    artist_ids = [str(a.id) for a in artists_list if getattr(a, "id", None)]
    artists_objs = [{"id": str(a.id), "title": a.title} for a in artists_list if getattr(a, "id", None) and getattr(a, "title", None)]
    rel_date = ""
    try:
        if tr.release and getattr(tr.release, "date", None):
            rel_date = str(tr.release.date)[:10]
    except Exception:
        pass
    obj = {
        "id": tid,
        "title": tr.title or "Без названия",
        "artists": artists_str or "Неизвестный исполнитель",
        "artistIds": artist_ids,
        "artistsList": artists_objs,
        "album": tr.release.title if tr.release else "",
        "releaseId": str(tr.release.id) if (tr.release and tr.release.id) else "",
        "releaseDate": rel_date,
        "duration": int(tr.duration or 0),
        "cover": cover,
        "hasFlac": bool(getattr(tr, "has_flac", False)),
        "explicit": bool(getattr(tr, "explicit", False)),
        "liked": tid in LIKED_SET,
        "_partial": False,
    }
    TRACK_CACHE[tid] = obj
    if len(TRACK_CACHE) > 4000:
        for old_k in list(TRACK_CACHE.keys())[:1000]:
            TRACK_CACHE.pop(old_k, None)
    return obj


def fetch_tracks_by_ids(track_ids):
    c = get_client()
    if not c or not track_ids:
        return []
    str_ids = [str(x) for x in track_ids]
    missing = [tid for tid in str_ids if (tid not in TRACK_CACHE) or TRACK_CACHE[tid].get("_partial") or ("artistsList" not in TRACK_CACHE[tid])]
    if len(missing) > 60:
        from concurrent.futures import ThreadPoolExecutor
        batches = [missing[i : i + 100] for i in range(0, len(missing), 100)]
        def _fetch_one(b):
            try:
                trs = c.get_tracks(b)
                for tr in trs or []:
                    serialize_track(tr)
            except Exception as e:
                print(f"[backend] get_tracks batch err: {e}", flush=True)
        with ThreadPoolExecutor(max_workers=min(4, len(batches))) as ex:
            list(ex.map(_fetch_one, batches))
    elif missing:
        try:
            trs = c.get_tracks(missing)
            for tr in trs or []:
                serialize_track(tr)
        except Exception as e:
            print(f"[backend] get_tracks batch err: {e}", flush=True)
    out = []
    for tid in str_ids:
        if tid in TRACK_CACHE:
            item = dict(TRACK_CACHE[tid])
            item["liked"] = tid in LIKED_SET
            out.append(item)
    return out


def mine_instant_more_facts(ar_title, bio, pop_tracks, rels, related, existing):
    seen_texts = [str(x).strip() for x in (existing or []) if x]
    # Also exclude sentences already visible in the artist's bio section so we NEVER duplicate the bio!
    if bio:
        seen_texts.extend([s.strip() for s in re.split(r"(?<=[.!?])\s+", bio) if len(s.strip()) > 25])
    candidates = []

    def _add(text, source, action=None):
        t = (text or "").strip()
        t = re.sub(r"^(знаете\s+ли\s+вы,?\s*что\s*)", "", t, flags=re.I).strip()
        if len(t) < 24 or WIKI_NON_MUSIC_RE.search(t):
            return
        if _is_duplicate_fact(t, seen_texts):
            return
        seen_texts.append(t)
        t = t[0].upper() + t[1:]
        candidates.append({"text": t, "source": source, "action": action})

    # Music-verified Wikipedia summary as ONE cohesive card (never split across 2 cards!)
    wiki_txt = fetch_wiki_summary(ar_title)
    if wiki_txt and re.search(r"[а-яё]", wiki_txt, re.I):
        wsents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", wiki_txt) if len(s.strip()) > 25]
        if wsents:
            cohesive = " ".join(wsents[:2])[:320].strip()
            _add(cohesive, "Wikipedia")

    # Rich discography, stats & collaboration facts with interactive buttons
    if rels:
        years = sorted(set(r.get("date", "") for r in rels if r.get("date", "").isdigit()))
        if len(years) >= 2:
            oldest = next((r for r in reversed(rels) if r.get("date") == years[0]), rels[-1])
            _add(
                f"Дискография {ar_title} в Звуке охватывает период с {years[0]} по {years[-1]} год — всего доступно {len(rels)} релизов.",
                "Дискография · Звук",
                {"type": "open_release", "label": f"Релиз «{oldest['title']}»", "id": oldest["id"]},
            )
        albums_only = [r for r in rels if r.get("type") in ("album", "ep")]
        singles_only = [r for r in rels if r.get("type") == "single"]
        if albums_only and singles_only:
            _add(
                f"В каталоге исполнителя {len(albums_only)} полноформатных альбомов/EP и {len(singles_only)} синглов.",
                "Каталог · Звук",
                {"type": "open_release", "label": f"Альбом «{albums_only[0]['title']}»", "id": albums_only[0]["id"]},
            )
        newest = rels[0]
        _add(
            f"Один из самых свежих релизов {ar_title} — «{newest['title']}»" + (f" ({newest['date']} г.)." if newest.get("date") else "."),
            "Свежий релиз",
            {"type": "open_release", "label": f"Открыть «{newest['title']}»", "id": newest["id"]},
        )

    if pop_tracks:
        collabs = [t for t in pop_tracks if "," in (t.get("artists") or "")]
        for ct in collabs[:2]:
            _add(
                f"Среди популярных совместных работ — «{ct['title']}» ({ct['artists']}).",
                "Коллаборация",
                {"type": "play_track", "label": f"▶ Включить «{ct['title']}»", "track": ct},
            )
        flac_cnt = sum(1 for t in pop_tracks if t.get("hasFlac"))
        if flac_cnt > 0:
            pct = round(100 * flac_cnt / len(pop_tracks))
            longest = max(pop_tracks, key=lambda x: x.get("duration") or 0)
            _add(
                f"{pct}% популярных треков {ar_title} доступны в HiFi FLAC; самый продолжительный трек в топе — «{longest['title']}» ({(longest.get('duration') or 0) // 60}:{(longest.get('duration') or 0) % 60:02d}).",
                "HiFi · Звук",
                {"type": "play_track", "label": f"▶ Включить «{longest['title']}»", "track": longest},
            )
        if len(pop_tracks) >= 3:
            picks = list(pop_tracks[1:min(14, len(pop_tracks))])
            random.shuffle(picks)
            for pick in picks[:2]:
                _add(
                    f"Трек «{pick['title']}» стабильно держится в топе прослушиваний {ar_title} — отличный старт для персональной волны.",
                    "Хит артиста",
                    {"type": "wave_track", "label": f"◉ Волна по «{pick['title']}»", "id": pick["id"], "title": pick["title"]},
                )

    if related:
        rel_sample = list(related[:min(8, len(related))])
        random.shuffle(rel_sample)
        for ra in rel_sample[:2]:
            _add(
                f"По звучанию и аудитории к {ar_title} особенно близок {ra['title']} — слушатели часто объединяют их в одних плейлистах.",
                "Похожий вайб",
                {"type": "open_artist", "label": f"Перейти к {ra['title']}", "id": ra["id"]},
            )

    random.shuffle(candidates)
    return candidates[:2]


def bg_prefetch_artist_facts(aid, ar_title, bio, pop_tracks, rels, related, existing):
    if aid in FACTS_PREFETCH_INFLIGHT or not get_active_ai_label():
        return
    if len(FACTS_PREFETCH_CACHE.get(aid) or []) >= 2:
        return
    FACTS_PREFETCH_INFLIGHT.add(aid)
    try:
        model_lbl = get_active_ai_label() or "ИИ"
        llm_items = call_local_llm_facts(
            ar_title, bio,
            [t["title"] for t in pop_tracks[:5]],
            [r["title"] for r in rels[:5]],
            [ra["title"] for ra in related[:4]],
            exclude_texts=existing,
        )
        ready = []
        for item in llm_items:
            txt = (item.get("text") or "").strip()
            if not txt:
                continue
            action = None
            mt = (item.get("mentionTrack") or "").lower()
            ma = (item.get("mentionArtist") or "").lower()
            if mt:
                for tr in pop_tracks:
                    if mt in tr["title"].lower():
                        action = {"type": "play_track", "label": f"▶ Включить «{tr['title']}»", "track": tr}
                        break
            if not action and ma:
                for ra in related:
                    if ma in ra["title"].lower():
                        action = {"type": "open_artist", "label": f"Перейти к {ra['title']}", "id": ra["id"]}
                        break
            ready.append({"text": txt, "source": f"✦ ИИ · {model_lbl}", "action": action})
        if ready:
            FACTS_PREFETCH_CACHE.setdefault(aid, []).extend(ready)
    except Exception:
        pass
    finally:
        FACTS_PREFETCH_INFLIGHT.discard(aid)


def get_custom_cover_url(key):
    cmap = load_covers_map()
    fn = cmap.get(str(key))
    if fn and os.path.exists(os.path.join(COVERS_DIR, fn)):
        ts = int(os.path.getmtime(os.path.join(COVERS_DIR, fn)))
        return f"http://127.0.0.1:{PORT}/covers/{fn}?v={ts}"
    return None


def parse_lrc(raw_text, lyr_type):
    if not raw_text:
        return {"type": "none", "lines": [], "raw": ""}
    lrc_re = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")
    synced = []
    for line in raw_text.splitlines():
        m = lrc_re.match(line.strip())
        if m:
            mins = int(m.group(1))
            secs = float(m.group(2))
            txt = m.group(3).strip()
            synced.append({"time": round(mins * 60 + secs, 2), "text": txt})
    if synced:
        return {"type": "synced", "lines": synced, "raw": raw_text}
    plain = [{"time": None, "text": ln.strip()} for ln in raw_text.splitlines()]
    return {"type": "plain", "lines": plain, "raw": raw_text}


PROMPT_WAVE_CACHE = {}  # prompt_lower -> (ts, parsed_dict)


def _is_placeholder_artist(name):
    low = (name or "").strip().lower()
    if not low or len(low) < 2:
        return True
    if re.match(r"^(артист|исполнитель|группа|певец|музыкант|artist|band|singer|musician)\s*\d*$", low):
        return True
    if low in ("any", "none", "null", "n/a", "unknown", "другой", "разные"):
        return True
    return False


def parse_prompt_to_wave_params(prompt_text):
    """Parse any natural-language music wave prompt using the active LLM first (for real artists & queries) + fast rules fallback."""
    p = (prompt_text or "").strip().lower()
    active_lbl = get_active_ai_label()
    cache_key = f"{active_lbl}|{p}"
    cached = PROMPT_WAVE_CACHE.get(cache_key)
    if cached and (time.time() - cached[0] < 1800):
        return dict(cached[1])

    mood, activity, genre, language, mode = "any", "any", "any", "any", "balanced"
    valid_moods = {"any", "energetic", "calm", "sad", "dark", "romantic", "aggressive", "dreamy", "euphoria", "nostalgia"}
    valid_acts = {"any", "workout", "road", "walk", "focus", "chill", "party", "sleep", "gaming"}
    valid_genres = {"any", "underground", "emo", "hyperpop", "jpop", "lofi", "hiphop", "rock", "russian_rock", "metal", "electronic", "pop"}
    valid_langs = {"any", "russian", "foreign", "japanese", "instrumental"}
    valid_modes = {"balanced", "discovery", "familiar", "recent_added", "forgotten"}

    # Lightweight keyword extraction (used as fallback or to complement LLM)
    if any(w in p for w in ("валорант", "valorant", "кс", "cs2", "csgo", "дота", "dota", "катка", "игр", "гейм", "кибер", "шутер", "апекс", "фортнайт")):
        activity, mood = "gaming", "energetic"
    elif any(w in p for w in ("зал", "трен", "спорт", "пробеж", "бегать", "для бега", "качалк", "жим", "workout", "gym")):
        activity, mood = "workout", "energetic"
    elif any(w in p for w in ("работ", "учеб", "учёб", "код", "програм", "фокус", "концентр", "focus", "study")):
        activity = "focus"
    elif any(w in p for w in ("дорог", "рул", "машин", "трасс", "еду", "поездк", "drive", "car")):
        activity = "road"
    elif any(w in p for w in ("гуля", "прогул", "пешк", "улиц", "walk")):
        activity = "walk"
    elif any(w in p for w in ("спат", "сон", "перед сном", "уснуть", "sleep")):
        activity, mood = "sleep", "calm"
    elif any(w in p for w in ("тусов", "вечерин", "клуб", "танц", "party")):
        activity, mood = "party", "energetic"

    if any(w in p for w in ("груст", "грущ", "печал", "тоск", "депрес", "одинок", "дожд", "боль", "sad", "cry")):
        mood = "sad"
    elif any(w in p for w in ("мрач", "темн", "тёмн", "ночн", "ночь", "готик", "dark", "night")):
        mood = "dark"
    elif any(w in p for w in ("агрес", "зло", "жестк", "жёстк", "мясо", "разнос", "rage", "angry")):
        mood = "aggressive"
    elif any(w in p for w in ("бодр", "энерг", "драйв", "кач", "весел", "весё", "hype")):
        mood = "energetic"
    elif any(w in p for w in ("спокой", "чилл", "расслаб", "релакс", "тих", "chill", "calm")):
        mood = "calm"
    elif any(w in p for w in ("романт", "любов", "нежн", "свидан", "love")):
        mood = "romantic"
    elif any(w in p for w in ("мечт", "космос", "атмосфер", "вайб", "эстетик", "aesthetic", "dream")):
        mood = "dreamy"
    elif any(w in p for w in ("ностальг", "старое", "воспомин", "прошл")):
        mood = "nostalgia"

    if any(w in p for w in ("русский рок", "ру рок", "рус рок", "ария", "кипелов", "киш", "король и шут", "цой", "агата кристи", "ддт", "сплин")):
        genre, language = "russian_rock", "russian"
    elif any(w in p for w in ("фонк", "phonk", "андеграунд", "underground", "мемфис", "memphis")):
        genre = "underground"
    elif any(w in p for w in ("эмо", "emo", "клауд", "cloud")):
        genre = "emo"
    elif any(w in p for w in ("гиперпоп", "hyperpop", "глитч", "glitch", "спидап", "speed up")):
        genre = "hyperpop"
    elif any(w in p for w in ("япон", "аниме", "токио", "anime", "jpop", "j-pop", "камакур")):
        genre, language = "jpop", "japanese"
    elif any(w in p for w in ("лоуфай", "лоу-фай", "lofi", "lo-fi")):
        genre = "lofi"
    elif any(w in p for w in ("рок", "пост-панк", "постпанк", "панк", "гитар", "rock", "punk")):
        genre = "rock"
    elif any(w in p for w in ("метал", "хардкор", "metal", "hardcore")):
        genre = "metal"
    elif any(w in p for w in ("электро", "техно", "драм", "днб", "dnb", "edm", "брейккор", "синтвейв", "synthwave")):
        genre = "electronic"
    elif any(w in p for w in ("рэп", "хип-хоп", "хипхоп", "трэп", "rap", "trap")):
        genre = "hiphop"
    elif any(w in p for w in ("поп", "инди", "pop", "indie")):
        genre = "pop"

    if language == "any":
        if any(w in p for w in ("русск", "на русском", "ру ", "отечеств")):
            language = "russian"
        elif any(w in p for w in ("англ", "иностран", "зарубеж", "english")):
            language = "foreign"
        elif any(w in p for w in ("без слов", "инструментал", "бит", "instrumental")):
            language = "instrumental"

    if genre == "rock" and language == "russian":
        genre = "russian_rock"

    # Extract direct artist mention from phrases like "В стиле $uicideboy$" / "Вайб как Bones"
    direct_artist = ""
    m_style = re.match(r"^(?:в\s+стиле|вайб\s+как|как|похожее\s+на|похожие\s+на)\s+(.+)$", (prompt_text or "").strip(), flags=re.I)
    if m_style:
        direct_artist = m_style.group(1).strip(" «»\"'")

    # ALWAYS ask active AI (local GGUF or cloud) for real matching artists & search queries!
    # (Skip slow generic LLM guess for direct "В стиле <Артист>" prompts — SberZvuk's own artist + related_artists graph is 10x more accurate & instant!)
    ai_artists = []
    ai_queries = []
    ai_used = False
    if p and active_lbl and not direct_artist:
        sys_p = (
            "Ты музыкальный диджей. По запросу пользователя назови 5-6 РЕАЛЬНЫХ известных исполнителей или групп, идеально подходящих по жанру и настроению.\n"
            "Пример:\n"
            'Запрос: "русский рок в машину"\n'
            'Ответ: {"artists":["Кино","Ария","Король и Шут","Сплин","ДДТ"],"genre":"russian_rock","mood":"energetic","activity":"road","language":"russian"}\n\n'
            f'Запрос: "{prompt_text}"\n'
            "Ответь СТРОГО одним JSON-объектом (только реальные имена музыкантов, без пояснений и без заглушек):"
        )
        txt = call_ai_text(sys_p, timeout=25, max_tokens=110, temperature=0.25)
        if txt:
            try:
                m = re.search(r"\{.*\}", txt, re.S)
                if m:
                    obj = json.loads(m.group(0))
                    raw_a = obj.get("artists") or []
                    raw_q = obj.get("queries") or []
                    if isinstance(raw_a, list):
                        ai_artists = [str(x).strip() for x in raw_a if not _is_placeholder_artist(str(x))][:8]
                    if isinstance(raw_q, list):
                        ai_queries = [str(x).strip() for x in raw_q if str(x).strip() and not _is_placeholder_artist(str(x))][:3]
                    if obj.get("genre") in valid_genres and obj.get("genre") != "any":
                        genre = obj["genre"]
                    if obj.get("mood") in valid_moods and obj.get("mood") != "any":
                        mood = obj["mood"]
                    if obj.get("activity") in valid_acts and obj.get("activity") != "any":
                        activity = obj["activity"]
                    if obj.get("language") in valid_langs and obj.get("language") != "any":
                        language = obj["language"]
                    if genre == "rock" and language == "russian":
                        genre = "russian_rock"
                    ai_used = bool(ai_artists or ai_queries)
            except Exception as e:
                print(f"[backend] prompt-wave AI parse err: {e}", flush=True)

    if direct_artist and not any(a.lower() == direct_artist.lower() for a in ai_artists):
        ai_artists.insert(0, direct_artist)

    result_obj = {
        "mode": mode,
        "mood": mood,
        "activity": activity,
        "genre": genre,
        "language": language,
        "artists": ai_artists,
        "queries": ai_queries,
        "aiParsed": ai_used,
    }
    if p:
        PROMPT_WAVE_CACHE[cache_key] = (time.time(), dict(result_obj))
    return result_obj


def resolve_catalog_wave_tracks(artist_names=None, queries=None, language="any", exclude=None, count=25, allow_inst=False):
    """Build a pure, universal wave directly from SberZvuk's global catalog (works identically for every user!)."""
    from concurrent.futures import ThreadPoolExecutor
    c = get_client()
    if not c:
        return [], []
    excl = set(str(x) for x in (exclude or [])) | HIDDEN_SET
    names = [str(x).strip() for x in (artist_names or []) if str(x).strip()]
    qlist = [str(x).strip() for x in (queries or []) if str(x).strip()]

    found_artist_ids = []
    direct_tracks = []
    seen_tids = set(excl)

    def _search_artist(aname):
        try:
            sr = c.search(aname, limit=3, tracks=True, artists=True, releases=False, playlists=False, podcasts=False, episodes=False, profiles=False, books=False)
            a_id = None
            a_items = (sr.artists.items if sr and sr.artists else []) or []
            if a_items:
                # Prefer exact or closest title match
                low = aname.lower()
                best = next((a for a in a_items if (a.title or "").lower() == low), a_items[0])
                a_id = str(best.id)
            t_items = [serialize_track(t) for t in ((sr.tracks.items if sr and sr.tracks else []) or [])[:4]]
            return a_id, t_items
        except Exception:
            return None, []

    def _search_query(qstr):
        try:
            sr = c.search(qstr, limit=14, tracks=True, artists=True, releases=False, playlists=False, podcasts=False, episodes=False, profiles=False, books=False)
            a_ids = [str(a.id) for a in ((sr.artists.items if sr and sr.artists else []) or [])[:3]]
            t_items = [serialize_track(t) for t in ((sr.tracks.items if sr and sr.tracks else []) or [])]
            return a_ids, t_items
        except Exception:
            return [], []

    random.shuffle(names)
    with ThreadPoolExecutor(max_workers=6) as ex:
        a_futs = [ex.submit(_search_artist, nm) for nm in names[:6]]
        q_futs = [ex.submit(_search_query, qs) for qs in qlist[:3]]
        for f in a_futs:
            aid, trs = f.result()
            if aid and aid not in found_artist_ids:
                found_artist_ids.append(aid)
            for tr in trs:
                if tr["id"] not in seen_tids:
                    seen_tids.add(tr["id"])
                    direct_tracks.append(tr)
        for f in q_futs:
            aids, trs = f.result()
            if len(found_artist_ids) < 2:
                for aid in aids:
                    if aid not in found_artist_ids:
                        found_artist_ids.append(aid)
            for tr in trs:
                if tr["id"] not in seen_tids:
                    seen_tids.add(tr["id"])
                    direct_tracks.append(tr)

    # Expand via real popular tracks + related artists of the matched artists
    pop_tids = []
    if found_artist_ids:
        try:
            ars = c.get_artists(found_artist_ids[:6], with_popular_tracks=True, tracks_limit=12, with_related_artists=True, related_artists_limit=6) or []
            rel_ids = []
            for ar in ars:
                for t in (getattr(ar, "popular_tracks", None) or []):
                    tid = str(t.id)
                    if tid not in seen_tids:
                        seen_tids.add(tid)
                        pop_tids.append(tid)
                for ra in (getattr(ar, "related_artists", None) or []):
                    rid = str(ra.id)
                    if rid not in found_artist_ids and rid not in rel_ids:
                        rel_ids.append(rid)
            random.shuffle(rel_ids)
            if rel_ids and len(pop_tids) < count * 2:
                rars = c.get_artists(rel_ids[:5], with_popular_tracks=True, tracks_limit=8) or []
                for rar in rars:
                    for t in (getattr(rar, "popular_tracks", None) or []):
                        tid = str(t.id)
                        if tid not in seen_tids:
                            seen_tids.add(tid)
                            pop_tids.append(tid)
        except Exception as e:
            print(f"[backend] catalog wave expand err: {e}", flush=True)

    random.shuffle(pop_tids)
    hydrated_pop = fetch_tracks_by_ids(pop_tids[: count + 25])
    hydrated_pop = [tr for tr in hydrated_pop if not is_trash_track(tr, allow_chill_inst=allow_inst) and tr["id"] not in excl]
    # Prefer verified popular tracks of matched + related artists; only pad with raw query search tracks if needed
    if len(hydrated_pop) >= count:
        clean = hydrated_pop
    else:
        seen_hp = {t["id"] for t in hydrated_pop}
        extra_dir = [tr for tr in direct_tracks if tr["id"] not in seen_hp and not is_trash_track(tr, allow_chill_inst=allow_inst) and tr["id"] not in excl]
        random.shuffle(extra_dir)
        clean = hydrated_pop + extra_dir
    if language and language not in ("any", "instrumental"):
        lf = [t for t in clean if detect_track_lang(t) == language]
        if len(lf) >= max(4, count // 3):
            clean = lf + [t for t in clean if t not in lf][: max(0, count - len(lf))]
    return clean[:count], found_artist_ids[:8]


def _pick_universal_seeds(genre="any", mood="any", activity="any", language="any"):
    artists, queries = [], []
    keys = []
    if genre == "rock" and language == "russian":
        keys.append("genre:russian_rock")
    elif genre and genre != "any":
        keys.append(f"genre:{genre}")
    if activity and activity != "any":
        keys.append(f"activity:{activity}")
    if mood and mood != "any":
        keys.append(f"mood:{mood}")
    if language and language in ("russian", "japanese", "instrumental"):
        keys.append(f"lang:{language}")
    for k in keys:
        entry = UNIVERSAL_CATALOG_SEEDS.get(k)
        if entry:
            artists.extend(entry.get("artists") or [])
            queries.extend(entry.get("queries") or [])
    # Deduplicate preserving order
    artists = list(dict.fromkeys(artists))
    queries = list(dict.fromkeys(queries))
    return artists, queries


def detect_track_lang(tr_dict):
    txt = (tr_dict.get("title", "") + " " + tr_dict.get("artists", ""))
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", txt):
        return "japanese"
    if re.search(r"[а-яА-ЯёЁ]", txt):
        return "russian"
    return "foreign"


def build_wave(
    mode="balanced",
    mood="any",
    activity="any",
    genre="any",
    language="any",
    era="any",
    playlist_id=None,
    seed_artist_id=None,
    seed_artist_ids_multi=None,
    seed_track_id=None,
    seed_queries=None,
    exclude_ids=None,
    count=25,
):
    c = get_client()
    if not c:
        return []
    exclude = set(str(x) for x in (exclude_ids or [])) | HIDDEN_SET
    if not LIKED_IDS:
        refresh_likes_index()
    if not USER_PLAYLIST_CACHE:
        refresh_playlist_cache()

    if mode == "recent_added":
        fresh_likes = [tid for tid in LIKED_IDS[:45] if tid not in exclude]
        random.shuffle(fresh_likes)
        return fetch_tracks_by_ids(fresh_likes[:count])

    if mode == "recent_listened":
        # Strictly play tracks the user ACTUALLY listened to recently (cloud + local multi-day history!)
        hist_pool = []
        seen_rl = set(exclude)
        try:
            for entry in (c.get_listening_history() or []):
                mc = entry.get("media_content") if isinstance(entry, dict) else None
                if mc and mc.get("id"):
                    tid = str(mc["id"])
                    if tid not in seen_rl:
                        seen_rl.add(tid)
                        hist_pool.append(tid)
        except Exception:
            pass
        for item in load_local_history():
            tid = str(item.get("id") or "")
            if tid and tid not in seen_rl:
                seen_rl.add(tid)
                hist_pool.append(tid)
        if hist_pool:
            # Keep top 80 most recently listened tracks and shuffle them
            recent_slice = hist_pool[:80]
            random.shuffle(recent_slice)
            return fetch_tracks_by_ids(recent_slice[:count])
        # Fallback only if user has zero history at all
        fresh_fb = [tid for tid in LIKED_IDS[:35] if tid not in exclude]
        random.shuffle(fresh_fb)
        return fetch_tracks_by_ids(fresh_fb[:count])
    else:
        seed_pool_ids = []

    if mode == "forgotten":
        deep_pool = LIKED_IDS[len(LIKED_IDS) // 3 :] if len(LIKED_IDS) > 40 else LIKED_IDS
        cands = [tid for tid in deep_pool if tid not in exclude]
        random.shuffle(cands)
        return fetch_tracks_by_ids(cands[:count])

    # Strict 2-artist synthesis endless wave (ONLY tracks by those 2 artists!)
    if mode == "synthesis_wave" and seed_artist_ids_multi:
        ars = c.get_artists([str(x) for x in seed_artist_ids_multi[:2]], with_popular_tracks=True, tracks_limit=60) or []
        buckets = []
        for ar in ars:
            b = [str(t.id) for t in (getattr(ar, "popular_tracks", None) or []) if str(t.id) not in exclude]
            random.shuffle(b)
            buckets.append(b)
        interleaved = []
        seen_sw = set(exclude)
        max_len = max((len(b) for b in buckets), default=0)
        for i in range(max_len):
            for b in buckets:
                if i < len(b) and b[i] not in seen_sw:
                    seen_sw.add(b[i])
                    interleaved.append(b[i])
        return fetch_tracks_by_ids(interleaved[:count])

    # Prompt-wave / multi-artist catalog wave refill (keeps exact genre/artists across refills!)
    if mode == "catalog_wave" and (seed_artist_ids_multi or seed_queries):
        allow_inst = activity in ("focus", "sleep") or language == "instrumental"
        tracks_cw = []
        seen_cw = set(exclude)
        if seed_artist_ids_multi:
            try:
                ars = c.get_artists([str(x) for x in seed_artist_ids_multi[:6]], with_popular_tracks=True, tracks_limit=14, with_related_artists=True, related_artists_limit=6) or []
                tids_cw = []
                rel_aids = []
                for ar in ars:
                    for t in (getattr(ar, "popular_tracks", None) or []):
                        tid = str(t.id)
                        if tid not in seen_cw:
                            seen_cw.add(tid)
                            tids_cw.append(tid)
                    for ra in (getattr(ar, "related_artists", None) or []):
                        rid = str(ra.id)
                        if rid not in rel_aids:
                            rel_aids.append(rid)
                random.shuffle(rel_aids)
                if rel_aids:
                    rars = c.get_artists(rel_aids[:5], with_popular_tracks=True, tracks_limit=10) or []
                    for rar in rars:
                        for t in (getattr(rar, "popular_tracks", None) or []):
                            tid = str(t.id)
                            if tid not in seen_cw:
                                seen_cw.add(tid)
                                tids_cw.append(tid)
                random.shuffle(tids_cw)
                tracks_cw = fetch_tracks_by_ids(tids_cw[: count + 15])
                tracks_cw = [tr for tr in tracks_cw if not is_trash_track(tr, allow_chill_inst=allow_inst) and tr["id"] not in exclude]
            except Exception:
                pass
        if len(tracks_cw) < count and seed_queries:
            q_trs, _ = resolve_catalog_wave_tracks([], seed_queries, language=language, exclude=exclude | {t["id"] for t in tracks_cw}, count=count - len(tracks_cw), allow_inst=allow_inst)
            tracks_cw.extend(q_trs)
        if tracks_cw:
            return tracks_cw[:count]

    # Special "Треки артиста" mode: 100% tracks by this artist only!
    if mode == "artist_only" and seed_artist_id:
        ar = c.get_artist(str(seed_artist_id), with_popular_tracks=True, tracks_limit=50, with_releases=True, releases_limit=10)
        pool = []
        seen_a = set(exclude)
        if ar:
            for tr in (getattr(ar, "popular_tracks", None) or []):
                tid = str(tr.id)
                if tid not in seen_a:
                    seen_a.add(tid)
                    pool.append(tid)
            if len(pool) < count:
                for rel in (getattr(ar, "releases", None) or [])[:6]:
                    try:
                        full_rel = c.get_release(str(rel.id))
                        for tr in (getattr(full_rel, "tracks", None) or []):
                            tid = str(tr.id)
                            if tid not in seen_a:
                                seen_a.add(tid)
                                pool.append(tid)
                    except Exception:
                        pass
                    if len(pool) >= count * 2:
                        break
        random.shuffle(pool)
        return fetch_tracks_by_ids(pool[:count])

    # Special "На повторе" mix: recent listening history + fresh likes
    if mode == "repeat":
        recs = get_home_recommendations()
        pool = [t["id"] for t in recs.get("recentTracks", [])] + LIKED_IDS[:35]
        pool = [tid for tid in dict.fromkeys(pool) if tid not in exclude]
        random.shuffle(pool)
        return fetch_tracks_by_ids(pool[:count])

    # Track-based wave ("Волна по треку")
    seed_track_obj = None
    if seed_track_id:
        fetched = fetch_tracks_by_ids([str(seed_track_id)])
        if fetched:
            seed_track_obj = fetched[0]
            if not seed_artist_id and seed_track_obj.get("artistIds"):
                seed_artist_id = seed_track_obj["artistIds"][0]
            exclude.add(str(seed_track_id))

    # Universal Genre / Mood / Activity / Language wave -> build directly from SberZvuk's GLOBAL catalog!
    has_explicit_filter = any(v and v != "any" for v in (genre, mood, activity, language))
    if has_explicit_filter and not seed_artist_id and not seed_track_id and mode != "playlist":
        u_artists, u_queries = _pick_universal_seeds(genre=genre, mood=mood, activity=activity, language=language)
        if u_artists or u_queries:
            allow_inst = activity in ("focus", "sleep") or language == "instrumental"
            cat_tracks, _ = resolve_catalog_wave_tracks(u_artists, u_queries, language=language, exclude=exclude, count=count, allow_inst=allow_inst)
            if cat_tracks:
                return cat_tracks

    # 1. Pick seed pool based on playlist or personal likes ("Моя волна")
    if mode == "playlist" and playlist_id:
        pl = c.get_playlist(str(playlist_id))
        if pl and pl.tracks:
            seed_pool_ids = [str(t.id) for t in pl.tracks]
    elif not seed_pool_ids:
        seed_pool_ids = list(LIKED_IDS)

    if mode == "familiar" and mood == "any" and activity == "any" and genre == "any":
        avail = [tid for tid in seed_pool_ids if tid not in exclude]
        random.shuffle(avail)
        return fetch_tracks_by_ids(avail[:count])

    # 2. Gather seed artists
    seed_artist_ids = []
    if seed_artist_id:
        seed_artist_ids.append(str(seed_artist_id))
    else:
        sample_tids = random.sample(seed_pool_ids, min(18, len(seed_pool_ids))) if seed_pool_ids else []
        sample_tracks = fetch_tracks_by_ids(sample_tids)
        for tr in sample_tracks:
            for aid in tr.get("artistIds", []):
                if aid not in seed_artist_ids:
                    seed_artist_ids.append(aid)
        random.shuffle(seed_artist_ids)
        seed_artist_ids = seed_artist_ids[:5]

    discovery_tracks = []
    seen_disc = set(exclude)

    # 3. Expand ONLY via real artists + related artists (zero noisy keyword searches!)
    if seed_artist_ids:
        try:
            artists = c.get_artists(
                seed_artist_ids,
                with_popular_tracks=True,
                tracks_limit=14,
                with_related_artists=True,
                related_artists_limit=10,
            )
            related_ids = []
            for ar in artists or []:
                for tr in (getattr(ar, "popular_tracks", None) or []):
                    tid = str(tr.id)
                    if tid not in seen_disc:
                        seen_disc.add(tid)
                        discovery_tracks.append(tid)
                for rel in (getattr(ar, "related_artists", None) or []):
                    rid = str(rel.id)
                    if rid not in seed_artist_ids and rid not in related_ids:
                        related_ids.append(rid)

            random.shuffle(related_ids)
            if related_ids:
                rel_artists = c.get_artists(
                    related_ids[:7],
                    with_popular_tracks=True,
                    tracks_limit=12,
                )
                for rar in rel_artists or []:
                    for tr in (getattr(rar, "popular_tracks", None) or []):
                        tid = str(tr.id)
                        if tid not in seen_disc:
                            seen_disc.add(tid)
                            discovery_tracks.append(tid)
        except Exception as e:
            print(f"[backend] wave artist expand err: {e}", flush=True)

    unseen_discovery = [tid for tid in discovery_tracks if tid not in LIKED_SET]
    familiar_pool = [tid for tid in seed_pool_ids if tid not in exclude]
    random.shuffle(unseen_discovery)
    random.shuffle(discovery_tracks)
    random.shuffle(familiar_pool)

    final_ids = []
    used = set(exclude)

    def add_ids(src, limit):
        added = 0
        for tid in src:
            if added >= limit:
                break
            if tid not in used:
                used.add(tid)
                final_ids.append(tid)
                added += 1

    if mode == "discovery" or mode == "unfamiliar":
        add_ids(unseen_discovery, int(count * 1.1))
        add_ids(discovery_tracks, count)
        add_ids(familiar_pool, count)
    elif mode == "familiar":
        add_ids(familiar_pool, int(count * 1.1))
        add_ids(discovery_tracks, count)
    elif mode == "popular":
        add_ids(discovery_tracks, int(count * 0.9))
        add_ids(familiar_pool, count)
    else:  # balanced or playlist
        add_ids(unseen_discovery, int(count * 0.65))
        add_ids(familiar_pool, int(count * 0.55))
        add_ids(discovery_tracks, count)

    random.shuffle(final_ids)
    allow_inst = activity in ("focus", "sleep") or language == "instrumental"
    hydrated = fetch_tracks_by_ids(final_ids[: count + 25])
    clean = [tr for tr in hydrated if not is_trash_track(tr, allow_chill_inst=allow_inst) and tr["id"] not in HIDDEN_SET]
    if language and language not in ("any", "instrumental"):
        lang_filtered = [t for t in clean if detect_track_lang(t) == language]
        if len(lang_filtered) >= max(4, count // 3):
            clean = lang_filtered
    result = clean[:count]
    if seed_track_obj and not exclude_ids:
        result = [seed_track_obj] + [t for t in result if t["id"] != seed_track_obj["id"]][: count - 1]
    return result


def parse_semver(ver_str):
    nums = re.findall(r"\d+", str(ver_str or "0"))
    parts = [int(x) for x in nums[:3]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def get_update_repo():
    cfg = load_config()
    repo = (cfg.get("githubRepo") or "").strip()
    if not repo:
        repo = (read_package_meta().get("githubRepo") or "").strip()
    m = re.search(r"github\.com/([^/]+/[^/]+?)(?:\.git|/.*)?$", repo)
    if m:
        repo = m.group(1)
    return repo.strip("/")


def pick_release_asset(release_data):
    assets = release_data.get("assets") or []
    plat = sys.platform
    preferred_exts = (".exe", ".msi", ".zip") if plat == "win32" else (".dmg", ".zip") if plat == "darwin" else (".AppImage", ".deb", ".zip")
    for ext in preferred_exts:
        for a in assets:
            nm = str(a.get("name") or "")
            if nm.lower().endswith(ext.lower()) and a.get("browser_download_url"):
                kind = "zip" if ext.lower() == ".zip" else "installer"
                return a["browser_download_url"], nm, kind
    zipball = release_data.get("zipball_url") or ""
    if zipball:
        tag = str(release_data.get("tag_name") or "latest")
        return zipball, f"zvuk-desktop-{tag}.zip", "zip"
    return "", "", "zip"


def bg_download_update():
    with UPDATE_LOCK:
        url = UPDATE_STATE.get("downloadUrl") or ""
        name = UPDATE_STATE.get("assetName") or "update.zip"
        if not url:
            UPDATE_STATE.update({"state": "error", "error": "Нет ссылки на скачивание обновления"})
            return
        UPDATE_STATE.update({"state": "downloading", "percent": 0, "downloadedMb": 0, "totalMb": 0, "error": ""})

    dst = os.path.join(UPDATES_DIR, os.path.basename(name))
    tmp = dst + ".part"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"ZvukDesktop/{APP_VERSION}", "Accept": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            tot = int(resp.headers.get("Content-Length") or 0)
            comp = 0
            with open(tmp, "wb") as f:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    f.write(chunk)
                    comp += len(chunk)
                    pct = int(round((comp / tot) * 100)) if tot > 0 else min(95, int(comp / (1024 * 200)))
                    UPDATE_STATE.update({
                        "percent": min(100, max(0, pct)),
                        "downloadedMb": round(comp / (1024 * 1024), 2),
                        "totalMb": round(tot / (1024 * 1024), 2) if tot else 0,
                    })
        os.replace(tmp, dst)
        UPDATE_STATE.update({"state": "ready", "percent": 100, "downloadedPath": dst, "error": ""})
    except Exception as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        UPDATE_STATE.update({"state": "error", "error": f"Ошибка загрузки: {e}"})


def fetch_github_release_web(repo):
    """Rate-limit-free fallback via github.com/releases/latest + expanded_assets (avoids 60/hr API 403)."""
    import html as _html
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    req = urllib.request.Request(f"https://github.com/{repo}/releases/latest", headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=10) as r:
        final_url = r.geturl()
        page_html = r.read().decode("utf-8", "ignore")
    if "/releases/tag/" not in final_url:
        return None
    raw_tag = urllib.parse.unquote(final_url.rsplit("/releases/tag/", 1)[-1].split("?")[0].split("#")[0]).strip()
    if not raw_tag:
        return None
    title = raw_tag
    m_title = re.search(r'<h1[^>]*class="[^"]*d-inline[^"]*"[^>]*>(.*?)</h1>', page_html, re.S)
    if m_title:
        title = _html.unescape(re.sub(r"<[^>]+>", "", m_title.group(1))).strip() or raw_tag
    body_text = ""
    m_body = re.search(r'<div[^>]*class="[^"]*markdown-body[^"]*"[^>]*>(.*?)</div>', page_html, re.S)
    if m_body:
        raw_body = re.sub(r"<li[^>]*>", "\n• ", m_body.group(1))
        raw_body = re.sub(r"<(p|br|h[1-6]|div)[^>]*>", "\n", raw_body)
        body_text = _html.unescape(re.sub(r"<[^>]+>", "", raw_body))
        body_text = re.sub(r"\n{3,}", "\n\n", body_text).strip()

    assets = []
    try:
        ea_url = f"https://github.com/{repo}/releases/expanded_assets/{urllib.parse.quote(raw_tag)}"
        req2 = urllib.request.Request(ea_url, headers={"User-Agent": ua, "X-Requested-With": "XMLHttpRequest"})
        with urllib.request.urlopen(req2, timeout=10) as r2:
            ea_html = r2.read().decode("utf-8", "ignore")
        seen = set()
        for rel_href in re.findall(r'href="(/[^/]+/[^/]+/releases/download/[^"]+)"', ea_html):
            if rel_href in seen:
                continue
            seen.add(rel_href)
            fname = urllib.parse.unquote(rel_href.rsplit("/", 1)[-1])
            assets.append({
                "name": fname,
                "browser_download_url": f"https://github.com{rel_href}",
            })
    except Exception:
        pass

    return {
        "tag_name": raw_tag,
        "name": title,
        "body": body_text[:1500],
        "html_url": final_url,
        "assets": assets,
        "zipball_url": f"https://github.com/{repo}/archive/refs/tags/{urllib.parse.quote(raw_tag)}.zip",
    }


def check_github_update(auto_download=False, repo_override=""):
    repo = (repo_override or "").strip() or get_update_repo()
    if repo:
        m = re.search(r"github\.com/([^/]+/[^/]+?)(?:\.git|/.*)?$", repo)
        if m:
            repo = m.group(1)
        repo = repo.strip("/")

    UPDATE_STATE["currentVersion"] = APP_VERSION
    UPDATE_STATE["repo"] = repo
    if not repo or "/" not in repo:
        UPDATE_STATE.update({"state": "not_configured", "error": ""})
        return dict(UPDATE_STATE)

    UPDATE_STATE.update({"state": "checking", "error": ""})
    try:
        rel = None
        api_err = None
        try:
            api_url = f"https://api.github.com/repos/{repo}/releases/latest"
            req = urllib.request.Request(api_url, headers={"User-Agent": f"ZvukDesktop/{APP_VERSION}", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                rel = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as he:
            if he.code == 404:
                UPDATE_STATE.update({"state": "up_to_date", "latestVersion": APP_VERSION, "error": "Релизов пока нет в репозитории"})
                return dict(UPDATE_STATE)
            api_err = he
        except Exception as e:
            api_err = e

        if rel is None:
            try:
                rel = fetch_github_release_web(repo)
            except Exception as web_err:
                if isinstance(api_err, urllib.error.HTTPError):
                    UPDATE_STATE.update({"state": "error", "error": f"GitHub HTTP {api_err.code}"})
                else:
                    UPDATE_STATE.update({"state": "error", "error": f"Не удалось проверить: {web_err}"})
                return dict(UPDATE_STATE)

        if not rel:
            UPDATE_STATE.update({"state": "up_to_date", "latestVersion": APP_VERSION, "error": ""})
            return dict(UPDATE_STATE)

        tag = str(rel.get("tag_name") or "").lstrip("vV").strip()
        if not tag:
            UPDATE_STATE.update({"state": "up_to_date", "latestVersion": APP_VERSION, "error": ""})
            return dict(UPDATE_STATE)
        dl_url, asset_name, asset_kind = pick_release_asset(rel)
        is_newer = parse_semver(tag) > parse_semver(APP_VERSION)
        UPDATE_STATE.update({
            "latestVersion": tag,
            "releaseName": str(rel.get("name") or f"v{tag}"),
            "releaseNotes": str(rel.get("body") or "")[:1500],
            "releaseUrl": str(rel.get("html_url") or f"https://github.com/{repo}/releases"),
            "downloadUrl": dl_url,
            "assetName": asset_name,
            "assetKind": asset_kind,
            "state": "available" if is_newer else "up_to_date",
            "error": "",
        })
        if is_newer and auto_download and dl_url:
            threading.Thread(target=bg_download_update, daemon=True).start()
    except Exception as e:
        UPDATE_STATE.update({"state": "error", "error": f"Не удалось проверить: {e}"})
    return dict(UPDATE_STATE)


def apply_downloaded_update():
    import zipfile
    fp = UPDATE_STATE.get("downloadedPath") or ""
    kind = UPDATE_STATE.get("assetKind") or "zip"
    if not fp or not os.path.isfile(fp):
        return {"ok": False, "error": "Файл обновления не найден"}
    if kind == "installer":
        return {"ok": True, "action": "installer", "path": fp}
    if IS_FROZEN or _IS_ASAR:
        return {"ok": False, "error": "Для установленной версии скачай установщик .exe со страницы релизов"}

    ext_dir = os.path.join(UPDATES_DIR, "extracted")
    if os.path.isdir(ext_dir):
        shutil.rmtree(ext_dir, ignore_errors=True)
    os.makedirs(ext_dir, exist_ok=True)
    with zipfile.ZipFile(fp, "r") as zf:
        zf.extractall(ext_dir)
    entries = os.listdir(ext_dir)
    src_root = os.path.join(ext_dir, entries[0]) if len(entries) == 1 and os.path.isdir(os.path.join(ext_dir, entries[0])) else ext_dir
    protected = {"data", "node_modules", "downloads", ".git"}
    for name in os.listdir(src_root):
        if name in protected:
            continue
        s = os.path.join(src_root, name)
        d = os.path.join(BASE_DIR, name)
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True)
        else:
            shutil.copy2(s, d)
    return {"ok": True, "action": "relaunch"}


def infer_playlist_tags(title, tracks=None):
    low = (title or "").lower()
    tags = []
    seen = set()
    rules = [
        (["груст", "sad", "печал", "melanchol", "депресс"], {"label": "печаль", "mood": "sad"}),
        (["русский рок", "ру рок", "кино", "ария", "киш"], {"label": "русский рок", "genre": "russian_rock", "language": "russian"}),
        (["рэп", "rap", "hip-hop", "хип-хоп", "trap", "трэп"], {"label": "хип-хоп", "genre": "hiphop"}),
        (["фонк", "phonk", "андеграунд", "underground", "мемфис"], {"label": "андеграунд", "genre": "underground"}),
        (["эмо", "emo", "cloud", "клауд"], {"label": "эмо-рэп", "genre": "emo"}),
        (["япон", "japan", "j-pop", "jpop", "anime", "аниме", "tokyo"], {"label": "японский вайб", "language": "japanese", "genre": "jpop"}),
        (["гиперпоп", "hyperpop", "glitch", "глитч"], {"label": "гиперпоп", "genre": "hyperpop"}),
        (["ноч", "night", "dark", "мрак"], {"label": "ночной вайб", "mood": "dark"}),
        (["чилл", "chill", "lofi", "lo-fi", "лоуфай", "спокой", "релакс"], {"label": "чилл", "activity": "chill", "mood": "calm"}),
        (["рок", "rock", "punk", "панк", "пост-панк"], {"label": "рок", "genre": "rock"}),
        (["метал", "metal", "хардкор", "hardcore"], {"label": "метал", "genre": "metal"}),
        (["электро", "techno", "техно", "dnb", "house", "edm", "синтвейв"], {"label": "электроника", "genre": "electronic"}),
        (["поп", "pop", "инди", "indie"], {"label": "инди / поп", "genre": "pop"}),
        (["спорт", "gym", "workout", "энерг", "зал"], {"label": "драйв", "mood": "energetic", "activity": "workout"}),
        (["игр", "game", "gaming", "валорант", "valorant", "катка"], {"label": "для игр", "activity": "gaming"}),
    ]
    for kws, tag_obj in rules:
        if any(k in low for k in kws) and tag_obj["label"] not in seen:
            seen.add(tag_obj["label"])
            tags.append(tag_obj)
    if tracks and len(tags) < 3:
        sample = " ".join((t.get("artists", "") + " " + t.get("title", "")) for t in tracks[:20]).lower()
        if any(w in sample for w in ("$uicideboy$", "bones", "freddie dredd", "ghostemane", "kordhell", "dvrst", "pouya")) and "андеграунд" not in seen:
            seen.add("андеграунд"); tags.append({"label": "андеграунд", "genre": "underground"})
        if any(w in sample for w in ("lil peep", "xxxtentacion", "lil tracy", "juice wrld")) and "эмо-рэп" not in seen:
            seen.add("эмо-рэп"); tags.append({"label": "эмо-рэп", "genre": "emo", "mood": "sad"})
        if any(w in sample for w in ("ария", "кипелов", "король и шут", "кино", "земфира", "сплин", "ддт", "би-2")) and "русский рок" not in seen:
            seen.add("русский рок"); tags.append({"label": "русский рок", "genre": "russian_rock", "language": "russian"})
        if any(w in sample for w in ("metallica", "slipknot", "rammstein", "system of a down", "linkin park", "nirvana")) and "рок" not in seen:
            seen.add("рок"); tags.append({"label": "рок", "genre": "rock"})
        if any(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", t.get("title", "")) for t in tracks[:15]) and "японский вайб" not in seen:
            seen.add("японский вайб"); tags.append({"label": "японский вайб", "language": "japanese", "genre": "jpop"})
        if any(re.search(r"[а-яА-ЯёЁ]", t.get("title", "")) for t in tracks[:15]) and "русский" not in seen:
            seen.add("русский"); tags.append({"label": "русский", "language": "russian"})
    if not tags:
        tags = [{"label": "подборка", "mode": "balanced"}, {"label": "хиты", "genre": "pop"}]
    return tags[:4]


FEED_INITIAL_CACHE = {"ts": 0.0, "items": []}


def build_feed_cards(c, exclude_ids):
    excl_set = set(exclude_ids or [])
    if not excl_set and FEED_INITIAL_CACHE["items"] and (time.time() - FEED_INITIAL_CACHE["ts"] < 300):
        return list(FEED_INITIAL_CACHE["items"])

    from concurrent.futures import ThreadPoolExecutor
    recs = get_home_recommendations(force_refresh=False)

    def _build_mixes():
        out = []
        avail_themes = [th for th in FEED_THEMES if f"feed_{th['slug']}" not in excl_set]
        random.shuffle(avail_themes)
        for th in avail_themes[:2]:
            cid = f"feed_{th['slug']}"
            try:
                trs = build_wave(
                    mode=th.get("mode", "balanced"),
                    mood=th.get("mood", "any"),
                    activity=th.get("activity", "any"),
                    genre=th.get("genre", "any"),
                    language=th.get("language", "any"),
                    count=5,
                )
                if not trs:
                    continue
                slides = [{**t, "previewStart": int((t.get("duration") or 180) * 0.32)} for t in trs[:5]]
                out.append({
                    "id": cid, "cardType": "mix", "targetId": cid,
                    "title": th["title"], "subtitle": th["subtitle"],
                    "cover": slides[0].get("cover", ""), "tags": th.get("tags", []),
                    "slides": slides, "ctaLabel": "Слушать полностью",
                })
            except Exception:
                pass
        return out

    def _build_artists():
        out = []
        ar_pool = list(recs.get("similarArtists") or []) + list(recs.get("recentArtists") or [])
        avail_ars = [a for a in ar_pool if f"artist_{a['id']}" not in excl_set]
        random.shuffle(avail_ars)
        picked_ars = avail_ars[:2]
        if not picked_ars:
            return out
        try:
            full_ars = c.get_artists([a["id"] for a in picked_ars], with_popular_tracks=True, tracks_limit=6) or []
            ar_meta = {str(a["id"]): a for a in picked_ars}
            all_tids = []
            per_ar = []
            for far in full_ars:
                aid = str(far.id)
                tids = [str(t.id) for t in (getattr(far, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET][:4]
                if tids:
                    all_tids.extend(tids)
                    per_ar.append((far, aid, tids))
            tr_map = {t["id"]: t for t in fetch_tracks_by_ids(all_tids)} if all_tids else {}
            for far, aid, tids in per_ar:
                trs = [tr_map[tid] for tid in tids if tid in tr_map]
                if not trs:
                    continue
                img = ar_meta.get(aid, {}).get("image", "")
                if not img and getattr(far, "image", None):
                    try: img = far.image.get_url(400, 400)
                    except Exception: pass
                if img and any(bad in img.lower() for bad in ("no_image", "placeholder", "default", "empty")):
                    img = ""
                because = ar_meta.get(aid, {}).get("because", "")
                slides = [{**t, "previewStart": int((t.get("duration") or 180) * 0.32)} for t in trs[:4]]
                out.append({
                    "id": f"artist_{aid}", "cardType": "artist", "targetId": aid,
                    "title": far.title or ar_meta.get(aid, {}).get("title", "Артист"),
                    "subtitle": f"Похож на {because}" if because else "Артист · по твоему вкусу",
                    "cover": img or slides[0].get("cover", ""),
                    "tags": infer_playlist_tags(far.title or "", trs)[:3],
                    "slides": slides, "ctaLabel": "Слушать полностью",
                })
        except Exception as e:
            print(f"[backend] feed artists err: {e}", flush=True)
        return out

    def _build_releases():
        out = []
        rel_pool = list(recs.get("newReleases") or [])
        avail_rels = [r for r in rel_pool if f"rel_{r['id']}" not in excl_set]
        random.shuffle(avail_rels)
        picked_rels = avail_rels[:2]
        if not picked_rels:
            return out
        try:
            full_rels = c.get_releases([str(r["id"]) for r in picked_rels]) or []
            r_meta = {str(r["id"]): r for r in picked_rels}
            all_tids = []
            per_rel = []
            for rel in full_rels:
                rid = str(rel.id)
                tids = [str(t.id) for t in (getattr(rel, "tracks", None) or [])[:4]]
                if tids:
                    all_tids.extend(tids)
                    per_rel.append((rel, rid, tids))
            tr_map = {t["id"]: t for t in fetch_tracks_by_ids(all_tids)} if all_tids else {}
            for rel, rid, tids in per_rel:
                trs = [tr_map[tid] for tid in tids if tid in tr_map]
                if not trs:
                    continue
                rm = r_meta.get(rid, {})
                r_img = rm.get("image", "")
                if not r_img and getattr(rel, "image", None):
                    try: r_img = rel.image.get_url(400, 400)
                    except Exception: pass
                year = str(getattr(rel, "date", "") or "")[:4]
                art_str = ", ".join(a.title for a in (rel.artists or [])) or rm.get("artists", "")
                slides = [{**t, "previewStart": int((t.get("duration") or 180) * 0.32)} for t in trs[:4]]
                out.append({
                    "id": f"rel_{rid}", "cardType": "release", "targetId": rid,
                    "title": rel.title or rm.get("title", "Релиз"),
                    "subtitle": f"{year} · {art_str}".strip(" ·"),
                    "cover": r_img or slides[0].get("cover", ""),
                    "tags": infer_playlist_tags(f"{rel.title} {art_str}", trs)[:2],
                    "slides": slides, "ctaLabel": "Слушать полностью",
                })
        except Exception:
            pass
        return out

    cards = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        f1 = ex.submit(_build_mixes)
        f2 = ex.submit(_build_artists)
        f3 = ex.submit(_build_releases)
        for fut in (f1, f2, f3):
            try:
                cards.extend(fut.result(timeout=12))
            except Exception:
                pass

    if len(cards) < 4:
        trs = build_wave(mode="discovery", exclude_ids=list(excl_set), count=12)
        for i in range(0, len(trs), 4):
            chunk = trs[i : i + 4]
            if not chunk:
                continue
            lead = chunk[0]
            aid = (lead.get("artistIds") or [""])[0]
            slides = [{**t, "previewStart": int((t.get("duration") or 180) * 0.32)} for t in chunk]
            cards.append({
                "id": f"disc_{lead['id']}", "cardType": "wave", "targetId": lead["id"],
                "seedArtistId": aid, "title": f"Волна · {lead['artists'].split(',')[0]}",
                "subtitle": "Подобрано под твой вкус", "cover": lead.get("cover", ""),
                "tags": infer_playlist_tags(lead.get("title", ""), chunk)[:3],
                "slides": slides, "ctaLabel": "Слушать волну",
            })

    random.shuffle(cards)
    if not excl_set and cards:
        FEED_INITIAL_CACHE["ts"] = time.time()
        FEED_INITIAL_CACHE["items"] = list(cards)
    return cards


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path.startswith("/downloads/"):
            fn = os.path.basename(path[len("/downloads/") :])
            fpath = os.path.join(DOWNLOADS_DIR, fn)
            if os.path.isfile(fpath):
                mime, _ = mimetypes.guess_type(fpath)
                fsize = os.path.getsize(fpath)
                rng = self.headers.get("Range")
                start, end = 0, fsize - 1
                status = 200
                if rng and rng.startswith("bytes="):
                    parts = rng[6:].split("-")
                    if parts[0]:
                        start = int(parts[0])
                    if len(parts) > 1 and parts[1]:
                        end = min(int(parts[1]), fsize - 1)
                    status = 206
                length = end - start + 1
                self.send_response(status)
                self.send_header("Content-Type", mime or "audio/flac")
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{fsize}")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                with open(fpath, "rb") as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = f.read(min(65536, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)
                return
            self._send_json(404, {"error": "file not found"})
            return

        if path.startswith("/covers/"):
            fn = os.path.basename(path[len("/covers/") :])
            fpath = os.path.join(COVERS_DIR, fn)
            if os.path.isfile(fpath):
                mime, _ = mimetypes.guess_type(fpath)
                with open(fpath, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", mime or "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
                return
            self._send_json(404, {"error": "cover not found"})
            return

        if path == "/api/health":
            self._send_json(200, {"ok": True, "authorized": get_client() is not None})
            return

        if path == "/api/logout":
            global CLIENT, LIKED_IDS, LIKED_SET, HIDDEN_IDS, HIDDEN_SET, LIKED_ARTIST_SET, LIKED_RELEASE_SET
            with STATE_LOCK:
                cfg = load_config()
                cfg["token"] = ""
                save_config(cfg)
                CLIENT = None
                LIKED_IDS, LIKED_SET = [], set()
                HIDDEN_IDS, HIDDEN_SET = [], set()
                LIKED_ARTIST_SET, LIKED_RELEASE_SET = set(), set()
                USER_PLAYLIST_CACHE.clear()
                PLAYLIST_META_CACHE.clear()
                COLLECTION_CACHE["data"] = None
                ARTIST_PAGE_CACHE.clear()
                RELEASE_PAGE_CACHE.clear()
                SEARCH_CACHE.clear()
                HOME_RECS_CACHE["data"] = None
                MIX_CACHE.clear()
            self._send_json(200, {"ok": True})
            return

        if path == "/api/config":
            cfg = load_config()
            ai_lbl = get_active_ai_label()
            cfg["aiActive"] = bool(ai_lbl)
            cfg["aiModelLabel"] = ai_lbl
            cfg["hasInstalledModel"] = bool(list_local_gguf_models())
            self._send_json(200, cfg)
            return

        if path == "/api/update/status":
            st = dict(UPDATE_STATE)
            st["currentVersion"] = APP_VERSION
            if not st["repo"]:
                st["repo"] = get_update_repo()
            self._send_json(200, st)
            return

        if path == "/api/ollama/status":
            try:
                import llama_cpp  # noqa: F401
                engine_ok = True
            except Exception:
                engine_ok = False
            models = list_local_gguf_models()
            cfg = load_config()
            active = os.path.basename(resolve_local_model_path(cfg.get("localLlmModel", ""))) if models else ""
            self._send_json(200, {
                "installed": engine_ok,
                "running": engine_ok and bool(models),
                "models": models,
                "recommended": RECOMMENDED_OLLAMA_MODELS,
                "activeModel": active,
                "pull": dict(OLLAMA_PULL_STATE),
            })
            return

        c = get_client()
        if not c:
            self._send_json(401, {"error": "Not authorized. Set Zvuk token in settings."})
            return

        try:
            if path == "/api/collection":
                if COLLECTION_CACHE["data"] and (time.time() - COLLECTION_CACHE["ts"] < 120):
                    self._send_json(200, COLLECTION_CACHE["data"])
                    return
                col = c.get_collection()
                a_ids = [str(a.id) for a in (col.artists or [])] if col else []
                r_ids = [str(r.id) for r in (col.releases or [])] if col else []
                artists = []
                if a_ids:
                    for ar in (c.get_artists(a_ids[:40]) or []):
                        img = ""
                        try:
                            if ar.image:
                                img = ar.image.get_url(300, 300)
                        except Exception:
                            pass
                        artists.append({"id": str(ar.id), "title": ar.title or "Артист", "image": img})
                releases = []
                if r_ids:
                    for rel in (c.get_releases(r_ids[:40]) or []):
                        img = ""
                        try:
                            if rel.image:
                                img = rel.image.get_url(300, 300)
                        except Exception:
                            pass
                        releases.append({
                            "id": str(rel.id),
                            "title": rel.title or "Релиз",
                            "artists": ", ".join(a.title for a in (rel.artists or [])),
                            "date": str(getattr(rel, "date", "") or "")[:4],
                            "image": img,
                        })
                hidden_tracks = fetch_tracks_by_ids(HIDDEN_IDS[:50])
                downloads = load_downloads_index()
                recs = get_home_recommendations()
                recent_trs = recs.get("recentTracks", [])
                flac_pct = round(100 * sum(1 for t in recent_trs if t.get("hasFlac")) / max(1, len(recent_trs)))
                top_artist = recs["recentArtists"][0]["title"] if recs.get("recentArtists") else "—"
                top_artist_id = recs["recentArtists"][0]["id"] if recs.get("recentArtists") else ""
                col_payload = {
                    "artists": artists,
                    "releases": releases,
                    "hiddenTracks": hidden_tracks,
                    "downloads": downloads,
                    "stats": {
                        "likesCount": len(LIKED_IDS),
                        "artistsCount": len(a_ids),
                        "downloadsCount": len(downloads),
                        "hiddenCount": len(HIDDEN_IDS),
                        "flacPercent": flac_pct,
                        "topRecentArtist": top_artist,
                        "topRecentArtistId": top_artist_id,
                    },
                }
                COLLECTION_CACHE["ts"] = time.time()
                COLLECTION_CACHE["data"] = col_payload
                self._send_json(200, col_payload)
                return

            if path == "/api/quick-search":
                q = qs.get("q", [""])[0].strip()
                if len(q) < 2:
                    self._send_json(200, {"tracks": [], "artists": [], "releases": []})
                    return
                res = c.search(q, limit=5, tracks=True, artists=True, releases=True, playlists=False, podcasts=False, episodes=False, profiles=False, books=False)
                tracks = [serialize_track(tr) for tr in ((res.tracks.items if res and res.tracks else []) or [])[:5]]
                artists = []
                for ar in ((res.artists.items if res and res.artists else []) or [])[:4]:
                    img = ""
                    try:
                        if ar.image:
                            img = ar.image.get_url(160, 160)
                    except Exception:
                        pass
                    artists.append({"id": str(ar.id), "title": ar.title, "image": img})
                releases = []
                for rel in ((res.releases.items if res and res.releases else []) or [])[:3]:
                    img = ""
                    try:
                        if rel.image:
                            img = rel.image.get_url(160, 160)
                    except Exception:
                        pass
                    releases.append({"id": str(rel.id), "title": rel.title, "artists": ", ".join(a.title for a in (rel.artists or [])), "image": img})
                self._send_json(200, {"tracks": tracks, "artists": artists, "releases": releases})
                return

            if path == "/api/feed":
                excl_raw = qs.get("exclude", [""])[0]
                excl = [x for x in excl_raw.split(",") if x]
                cards = build_feed_cards(c, excl)
                self._send_json(200, {"items": cards})
                return

            if path == "/api/home-recommendations":
                force = qs.get("refresh", ["0"])[0] == "1"
                self._send_json(200, get_home_recommendations(force_refresh=force))
                return

            if path == "/api/artist-clips":
                name = qs.get("name", [""])[0].strip()
                if not name:
                    self._send_json(200, {"clips": []})
                    return
                ck = name.lower()
                cc = CLIPS_CACHE.get(ck)
                if cc and (time.time() - cc[0] < 1800):
                    self._send_json(200, {"clips": cc[1]})
                    return
                clips = fetch_youtube_clips(name, limit=8)
                if len(CLIPS_CACHE) > 40:
                    CLIPS_CACHE.pop(next(iter(CLIPS_CACHE)), None)
                CLIPS_CACHE[ck] = (time.time(), clips)
                self._send_json(200, {"clips": clips})
                return

            if path == "/api/sync-history":
                hist = c.get_listening_history() or []
                cloud_entries = []
                latest_ts = ""
                for entry in hist:
                    ts_raw = str(entry.get("last_listening_dttm") or "").strip() if isinstance(entry, dict) else ""
                    if not latest_ts and ts_raw:
                        latest_ts = ts_raw
                    mc = entry.get("media_content") if isinstance(entry, dict) else None
                    if not mc or not mc.get("id"):
                        continue
                    tr_obj = serialize_history_track(mc)
                    if tr_obj:
                        tr_obj["playedAt"] = ts_raw or time.strftime("%Y-%m-%dT%H:%M:%S")
                        tr_obj["date"] = _norm_iso_date(tr_obj["playedAt"])
                        tr_obj["source"] = "cloud"
                        cloud_entries.append(tr_obj)
                merged = merge_history_entries(cloud_entries)
                # Refresh liked status dynamically
                for it in merged:
                    it["liked"] = str(it.get("id")) in LIKED_SET
                limit_h = int(qs.get("limit", ["1500"])[0])
                self._send_json(200, {
                    "latestTimestamp": latest_ts or (merged[0]["playedAt"] if merged else ""),
                    "total": len(merged),
                    "tracks": merged[:limit_h],
                })
                return

            if path.startswith("/api/mix/"):
                mix_id = path[len("/api/mix/") :].strip("/")
                force = qs.get("refresh", ["0"])[0] == "1"
                cached = MIX_CACHE.get(mix_id)
                if not force and cached and (time.time() - cached["ts"] < 1800):
                    self._send_json(200, cached["data"])
                    return
                if mix_id.startswith("synth_"):
                    parts = mix_id.split("_")
                    if len(parts) >= 3:
                        a1, a2 = parts[1], parts[2]
                        ars = c.get_artists([a1, a2], with_popular_tracks=True, tracks_limit=40) or []
                        ar_map = {str(a.id): a for a in ars}
                        ar1, ar2 = ar_map.get(a1), ar_map.get(a2)
                        names = [x.title for x in (ar1, ar2) if x and getattr(x, "title", None)]
                        title = f"Синтез: {' × '.join(names)}" if names else "Синтез плейлиста"
                        def _ai(a):
                            try: return a.image.get_url(400, 400) if (a and a.image) else ""
                            except Exception: return ""
                        b1 = [str(t.id) for t in (getattr(ar1, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET] if ar1 else []
                        b2 = [str(t.id) for t in (getattr(ar2, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET] if ar2 else []
                        random.shuffle(b1); random.shuffle(b2)
                        tids, seen_s = [], set()
                        for i in range(max(len(b1), len(b2))):
                            if i < len(b1) and b1[i] not in seen_s: seen_s.add(b1[i]); tids.append(b1[i])
                            if i < len(b2) and b2[i] not in seen_s: seen_s.add(b2[i]); tids.append(b2[i])
                        tracks = fetch_tracks_by_ids(tids[:45])
                        res_obj = {
                            "id": mix_id, "title": title,
                            "subtitle": "Только треки двух выбранных артистов · можно запустить как волну",
                            "cover": _ai(ar1) or (tracks[0].get("cover", "") if tracks else ""),
                            "cover2": _ai(ar2), "artistIds": [a1, a2], "tracks": tracks,
                        }
                        MIX_CACHE[mix_id] = {"ts": time.time(), "data": res_obj}
                        self._send_json(200, res_obj)
                        return
                if mix_id.startswith("feed_"):
                    slug = mix_id[len("feed_") :]
                    th = next((x for x in FEED_THEMES if x["slug"] == slug), None)
                    if th:
                        tracks = build_wave(
                            mode=th.get("mode", "balanced"),
                            mood=th.get("mood", "any"),
                            activity=th.get("activity", "any"),
                            genre=th.get("genre", "any"),
                            language=th.get("language", "any"),
                            count=35,
                        )
                        res_obj = {
                            "id": mix_id,
                            "title": th["title"],
                            "subtitle": th["subtitle"],
                            "cover": tracks[0].get("cover", "") if tracks else "",
                            "tags": th.get("tags", []),
                            "tracks": tracks,
                        }
                        MIX_CACHE[mix_id] = {"ts": time.time(), "data": res_obj}
                        self._send_json(200, res_obj)
                        return
                recs = get_home_recommendations(force_refresh=False)
                meta = None
                for m in (recs.get("dailyMixes") or []) + (recs.get("moodWaves") or []):
                    if m.get("id") == mix_id:
                        meta = m
                        break
                if not meta:
                    self._send_json(404, {"error": "Mix not found"})
                    return
                tracks = build_wave(
                    mode=meta.get("mode", "balanced"),
                    mood=meta.get("mood", "any"),
                    activity=meta.get("activity", "any"),
                    genre=meta.get("genre", "any"),
                    seed_artist_id=meta.get("seedArtistId"),
                    count=35,
                )
                # Ensure the thumbnail cover track is track #1 so cover ALWAYS matches!
                ctid = meta.get("coverTrackId")
                if ctid and not force:
                    cov_tr = fetch_tracks_by_ids([ctid])
                    if cov_tr:
                        tracks = [cov_tr[0]] + [t for t in tracks if t["id"] != ctid][:34]
                cover = (tracks[0].get("cover", "") if tracks else "") or meta.get("cover", "")
                if cover and HOME_RECS_CACHE.get("data"):
                    for dm in HOME_RECS_CACHE["data"].get("dailyMixes", []):
                        if dm.get("id") == mix_id:
                            dm["cover"] = cover
                res_obj = {
                    "id": mix_id,
                    "title": meta.get("title", "Персональный микс"),
                    "subtitle": meta.get("subtitle", ""),
                    "cover": cover,
                    "tags": infer_playlist_tags(meta.get("title", ""), tracks),
                    "tracks": tracks,
                }
                MIX_CACHE[mix_id] = {"ts": time.time(), "data": res_obj}
                self._send_json(200, res_obj)
                return

            if path == "/api/recent-artists":
                self._send_json(200, {"artists": get_recent_artists(14)})
                return

            if path == "/api/profile":
                prof = c.get_profile()
                pr = getattr(prof, "result", prof) if prof else None
                avatar = ""
                try:
                    img_obj = getattr(pr, "image", None)
                    if img_obj:
                        src = getattr(img_obj, "src", "") if not isinstance(img_obj, dict) else img_obj.get("src", "")
                        if src:
                            src = src.replace("{size}", "300x300")
                            avatar = f"https://zvuk.com{src}" if src.startswith("/") else src
                except Exception:
                    pass
                self._send_json(200, {
                    "id": str(getattr(pr, "id", "") or ""),
                    "name": (getattr(pr, "name", None) or getattr(pr, "username", None) or "Пользователь") if pr else "Пользователь",
                    "username": str(getattr(pr, "username", "") or ""),
                    "email": str(getattr(pr, "email", "") or ""),
                    "phone": str(getattr(pr, "phone", "") or ""),
                    "avatar": avatar,
                    "registered": getattr(pr, "registered", None),
                    "allowExplicit": bool(getattr(pr, "allow_explicit", True)),
                    "isActive": bool(getattr(pr, "is_active", True)),
                    "isRegistered": bool(getattr(pr, "is_registered", False) or getattr(pr, "name", None) or getattr(pr, "email", None) or getattr(pr, "phone", None)),
                    "likesCount": len(LIKED_IDS),
                    "artistsCount": len(LIKED_ARTIST_SET),
                    "releasesCount": len(LIKED_RELEASE_SET),
                })
                return

            if path == "/api/playlists":
                col = c.get_collection()
                pids = [str(p.id) for p in (col.playlists or [])] if col else []
                pls = c.get_playlists(pids) if pids else []
                out = []
                for pl in pls:
                    pid = str(pl.id)
                    tids = [str(t.id) for t in (pl.tracks or [])]
                    USER_PLAYLIST_CACHE[(pl.title or "").strip().lower()] = (pid, tids)
                    PLAYLIST_META_CACHE[pid] = (time.time(), pl.title or "Плейлист", tids)
                    custom = get_custom_cover_url(pid)
                    default_cover = ""
                    if not custom:
                        try:
                            if pl.image:
                                default_cover = pl.image.get_url(400, 400)
                        except Exception:
                            pass
                        if not default_cover and tids:
                            first = fetch_tracks_by_ids([tids[0]])
                            if first:
                                default_cover = first[0].get("cover", "")
                    out.append({
                        "id": pid,
                        "title": pl.title or "Плейлист",
                        "trackCount": len(tids),
                        "cover": custom or default_cover,
                        "hasCustomCover": bool(custom),
                    })
                self._send_json(200, {
                    "likesCount": len(LIKED_IDS),
                    "likesCover": get_custom_cover_url("likes"),
                    "playlists": out,
                })
                return

            if path == "/api/likes":
                offset = int(qs.get("offset", ["0"])[0])
                limit = int(qs.get("limit", ["100"])[0])
                if qs.get("refresh", ["0"])[0] == "1" or not LIKED_IDS:
                    refresh_likes_index()
                tracks = fetch_tracks_by_ids(LIKED_IDS[offset : offset + limit])
                self._send_json(200, {
                    "total": len(LIKED_IDS),
                    "offset": offset,
                    "cover": get_custom_cover_url("likes"),
                    "tracks": tracks,
                })
                return

            if path.startswith("/api/playlist/"):
                pid = path[len("/api/playlist/") :].strip("/")
                offset = int(qs.get("offset", ["0"])[0])
                limit = int(qs.get("limit", ["80"])[0])
                cached_pl = PLAYLIST_META_CACHE.get(pid)
                if cached_pl and (time.time() - cached_pl[0] < 300):
                    pl_title, tids = cached_pl[1], cached_pl[2]
                else:
                    pl = c.get_playlist(pid)
                    if not pl:
                        self._send_json(404, {"error": "Playlist not found"})
                        return
                    pl_title = pl.title or "Плейлист"
                    tids = [str(t.id) for t in (pl.tracks or [])]
                    PLAYLIST_META_CACHE[pid] = (time.time(), pl_title, tids)
                tracks = fetch_tracks_by_ids(tids[offset : offset + limit])
                custom = get_custom_cover_url(pid)
                cover = custom or (tracks[0].get("cover", "") if tracks else "")
                # Snapshot very first original order so user can always revert
                if tids:
                    ensure_playlist_original(pid, tids)
                orig_map = load_playlist_originals()
                has_orig = bool(orig_map.get(pid, {}).get("trackIds"))
                self._send_json(200, {
                    "id": pid,
                    "title": pl_title,
                    "total": len(tids),
                    "offset": offset,
                    "cover": cover,
                    "hasCustomCover": bool(custom),
                    "hasOriginalOrder": has_orig,
                    "tags": infer_playlist_tags(pl_title, tracks),
                    "tracks": tracks,
                })
                return

            if path.startswith("/api/audio/"):
                tid = path[len("/api/audio/") :].strip("/")
                q_str = (qs.get("quality", [load_config().get("quality", "flac")])[0]).lower()
                cache_key = (tid, q_str)
                cached = STREAM_URL_CACHE.get(cache_key)
                if cached and (time.time() - cached[0] < 480):
                    url, used_q = cached[1], cached[2]
                else:
                    q_order = {
                        "flac": [Quality.FLAC, Quality.HIGH, Quality.MID],
                        "high": [Quality.HIGH, Quality.MID],
                        "mid": [Quality.MID, Quality.HIGH],
                    }.get(q_str, [Quality.FLAC, Quality.HIGH, Quality.MID])
                    url, used_q = None, q_str
                    for q in q_order:
                        try:
                            u = c.get_stream_url(tid, q)
                            if u:
                                url, used_q = u, q.value
                                break
                        except Exception:
                            continue
                    if not url:
                        self._send_json(404, {"error": "Stream unavailable"})
                        return
                    STREAM_URL_CACHE[cache_key] = (time.time(), url, used_q)

                req_headers = {"User-Agent": "Mozilla/5.0"}
                rng = self.headers.get("Range")
                if rng:
                    req_headers["Range"] = rng
                up_req = urllib.request.Request(url, headers=req_headers)
                with urllib.request.urlopen(up_req, timeout=20) as up_res:
                    self.send_response(up_res.status)
                    for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                        val = up_res.headers.get(h)
                        if val:
                            self.send_header(h, val)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("X-Zvuk-Quality", used_q)
                    self.end_headers()
                    try:
                        while True:
                            chunk = up_res.read(65536)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        pass
                return

            if path.startswith("/api/stream/"):
                tid = path[len("/api/stream/") :].strip("/")
                q_str = (qs.get("quality", [load_config().get("quality", "flac")])[0]).lower()
                q_order = {
                    "flac": [Quality.FLAC, Quality.HIGH, Quality.MID],
                    "high": [Quality.HIGH, Quality.MID],
                    "mid": [Quality.MID, Quality.HIGH],
                }.get(q_str, [Quality.FLAC, Quality.HIGH, Quality.MID])

                url = None
                used_q = q_str
                for q in q_order:
                    try:
                        u = c.get_stream_url(tid, q)
                        if u:
                            url = u
                            used_q = q.value
                            break
                    except Exception:
                        continue
                if not url:
                    self._send_json(404, {"error": "Stream unavailable"})
                    return
                self._send_json(200, {"url": url, "quality": used_q})
                return

            if path.startswith("/api/lyrics/"):
                tid = path[len("/api/lyrics/") :].strip("/")
                try:
                    lyr = c.get_lyrics(tid)
                    raw = getattr(lyr, "lyrics", "") if lyr else ""
                    ltype = getattr(lyr, "type", "") if lyr else ""
                    self._send_json(200, parse_lrc(raw, ltype))
                except Exception:
                    self._send_json(200, {"type": "none", "lines": [], "raw": ""})
                return

            if path == "/api/flac-tracks":
                recs = get_home_recommendations()
                pool = [t for t in recs.get("recentTracks", []) if t.get("hasFlac")]
                seen_f = set(t["id"] for t in pool)
                liked_batch = fetch_tracks_by_ids(LIKED_IDS[:120])
                for t in liked_batch:
                    if t.get("hasFlac") and t["id"] not in seen_f:
                        seen_f.add(t["id"])
                        pool.append(t)
                self._send_json(200, {"tracks": pool[:100]})
                return

            if path == "/api/search":
                q = qs.get("q", [""])[0].strip()
                if not q:
                    self._send_json(200, {"tracks": [], "artists": [], "releases": [], "playlists": [], "cursors": {}, "totals": {}})
                    return
                qk = q.lower()
                sc = SEARCH_CACHE.get(qk)
                if sc and (time.time() - sc[0] < 120):
                    self._send_json(200, sc[1])
                    return
                res = c.search(
                    q, limit=25, tracks=True, artists=True, releases=True,
                    playlists=True, podcasts=False, episodes=False, profiles=False, books=False,
                )
                def _page_meta(sr):
                    pg = getattr(sr, "page", None) if sr else None
                    cur = getattr(pg, "cursor", None) if pg else None
                    tot = getattr(pg, "total", None) if pg else None
                    return (str(cur) if cur else ""), (int(tot) if tot is not None else None)

                tracks = [serialize_track(tr) for tr in ((res.tracks.items if res and res.tracks else []) or [])]
                artists = []
                for ar in ((res.artists.items if res and res.artists else []) or []):
                    img = ""
                    try:
                        if ar.image:
                            img = ar.image.get_url(300, 300)
                    except Exception:
                        pass
                    artists.append({"id": str(ar.id), "title": ar.title, "image": img})
                releases = []
                for rel in ((res.releases.items if res and res.releases else []) or []):
                    img = ""
                    try:
                        if rel.image:
                            img = rel.image.get_url(300, 300)
                    except Exception:
                        pass
                    r_art = ", ".join(a.title for a in (rel.artists or []))
                    releases.append({"id": str(rel.id), "title": rel.title, "artists": r_art, "image": img})
                playlists = []
                for pl in ((res.playlists.items if res and res.playlists else []) or []):
                    p_img = ""
                    try:
                        if pl.image:
                            p_img = pl.image.get_url(300, 300)
                    except Exception:
                        pass
                    playlists.append({
                        "id": str(pl.id),
                        "title": pl.title or "Плейлист",
                        "trackCount": len(getattr(pl, "tracks", None) or []),
                        "cover": p_img,
                    })
                tc, tt = _page_meta(res.tracks if res else None)
                ac, at = _page_meta(res.artists if res else None)
                rc, rt = _page_meta(res.releases if res else None)
                pc, pt = _page_meta(res.playlists if res else None)
                s_payload = {
                    "tracks": tracks,
                    "artists": artists,
                    "releases": releases,
                    "playlists": playlists,
                    "cursors": {"tracks": tc, "artists": ac, "releases": rc, "playlists": pc},
                    "totals": {"tracks": tt, "artists": at, "releases": rt, "playlists": pt},
                }
                if len(SEARCH_CACHE) > 30:
                    SEARCH_CACHE.pop(next(iter(SEARCH_CACHE)), None)
                SEARCH_CACHE[qk] = (time.time(), s_payload)
                self._send_json(200, s_payload)
                return

            if path == "/api/search/more":
                q = qs.get("q", [""])[0].strip()
                kind = qs.get("kind", ["tracks"])[0].strip().lower()
                cursor = qs.get("cursor", [""])[0].strip() or None
                limit_m = min(50, max(10, int(qs.get("limit", ["30"])[0])))
                if not q or kind not in ("tracks", "artists", "releases", "playlists"):
                    self._send_json(400, {"error": "Invalid search parameters"})
                    return
                kwargs = {
                    "limit": limit_m,
                    "tracks": kind == "tracks",
                    "artists": kind == "artists",
                    "releases": kind == "releases",
                    "playlists": kind == "playlists",
                    "podcasts": False, "episodes": False, "profiles": False, "books": False,
                }
                if cursor:
                    cursor_param = {
                        "tracks": "track_cursor",
                        "artists": "artist_cursor",
                        "releases": "release_cursor",
                        "playlists": "playlist_cursor",
                    }[kind]
                    kwargs[cursor_param] = cursor
                res = c.search(q, **kwargs)
                sr = getattr(res, kind, None) if res else None
                pg = getattr(sr, "page", None) if sr else None
                next_cur = str(getattr(pg, "cursor", "") or "") if pg else ""
                tot = getattr(pg, "total", None) if pg else None
                raw_items = (sr.items if sr else []) or []
                items = []
                if kind == "tracks":
                    items = [serialize_track(tr) for tr in raw_items]
                elif kind == "artists":
                    for ar in raw_items:
                        img = ""
                        try:
                            if ar.image:
                                img = ar.image.get_url(300, 300)
                        except Exception:
                            pass
                        items.append({"id": str(ar.id), "title": ar.title, "image": img})
                elif kind == "releases":
                    for rel in raw_items:
                        img = ""
                        try:
                            if rel.image:
                                img = rel.image.get_url(300, 300)
                        except Exception:
                            pass
                        r_art = ", ".join(a.title for a in (rel.artists or []))
                        items.append({"id": str(rel.id), "title": rel.title, "artists": r_art, "image": img})
                elif kind == "playlists":
                    for pl in raw_items:
                        p_img = ""
                        try:
                            if pl.image:
                                p_img = pl.image.get_url(300, 300)
                        except Exception:
                            pass
                        items.append({
                            "id": str(pl.id),
                            "title": pl.title or "Плейлист",
                            "trackCount": len(getattr(pl, "tracks", None) or []),
                            "cover": p_img,
                        })
                self._send_json(200, {
                    "kind": kind,
                    "items": items,
                    "cursor": next_cur if next_cur != (cursor or "") else "",
                    "total": int(tot) if tot is not None else None,
                    "hasMore": bool(next_cur and next_cur != (cursor or "") and len(items) > 0),
                })
                return

            if path.startswith("/api/track-info/"):
                tid = path[len("/api/track-info/") :].strip("/")
                full_trs = c.get_full_track(tid, with_artists=True, with_releases=True) or []
                tr = full_trs[0] if full_trs else None
                if not tr:
                    self._send_json(404, {"error": "Track not found"})
                    return
                rel = getattr(tr, "release", None)
                rel_date = str(getattr(rel, "date", "") or "")[:10] if rel else ""
                rel_type = str(getattr(getattr(rel, "type", None), "value", getattr(rel, "type", "")) or "") if rel else ""
                credits = getattr(tr, "credits", "") or ""
                artists_list = getattr(tr, "artists", None) or []
                primary_ar = artists_list[0] if artists_list else None
                ar_bio = ""
                ar_img = ""
                ar_name = primary_ar.title if primary_ar else ""
                ar_id = str(primary_ar.id) if primary_ar else ""
                similar_tracks = []
                related_artists = []
                facts = []
                if ar_id:
                    try:
                        full_ar = c.get_artist(ar_id, with_description=True, with_popular_tracks=True, tracks_limit=15, with_releases=True, releases_limit=12, with_related_artists=True, related_artists_limit=8)
                        if full_ar:
                            ar_bio = (getattr(full_ar, "description", "") or "").strip()
                            if full_ar.image:
                                ar_img = full_ar.image.get_url(300, 300)
                            pop_t = fetch_tracks_by_ids([str(t.id) for t in (getattr(full_ar, "popular_tracks", None) or []) if str(t.id) != str(tr.id)])
                            similar_tracks = pop_t[:6]
                            rels = []
                            for rl in (getattr(full_ar, "releases", None) or []):
                                rels.append({"id": str(rl.id), "title": rl.title, "date": str(getattr(rl, "date", "") or "")[:4]})
                            for ra in (getattr(full_ar, "related_artists", None) or []):
                                ra_img = ""
                                try:
                                    if ra.image:
                                        ra_img = ra.image.get_url(200, 200)
                                except Exception:
                                    pass
                                related_artists.append({"id": str(ra.id), "title": ra.title, "image": ra_img})
                            facts = build_artist_facts(full_ar, pop_t, rels, related_artists, skip_ai=True)
                    except Exception:
                        pass
                # Build track-specific dynamic facts first so every track feels unique!
                track_facts = []
                if rel and getattr(rel, "title", None):
                    track_facts.append({
                        "text": f"Трек «{tr.title}» вышел в составе релиза «{rel.title}»{(' (' + rel_date[:4] + ')') if rel_date else ''}.",
                        "source": "Об этом треке",
                        "action": {"type": "open_release", "label": f"Открыть «{rel.title}»", "id": str(rel.id)},
                        "secondaryAction": {"type": "wave_track", "label": "◉ Волна по треку", "id": str(tr.id), "title": tr.title or ""},
                    })
                if len(artists_list) > 1:
                    other_a = artists_list[1]
                    track_facts.append({
                        "text": f"«{tr.title}» — совместная работа {ar_name} и {other_a.title}.",
                        "source": "Коллаборация",
                        "action": {"type": "open_artist", "label": f"Перейти к {other_a.title}", "id": str(other_a.id)},
                    })
                combined_facts = track_facts + facts[:3]
                self._send_json(200, {
                    "id": str(tr.id),
                    "title": tr.title or "",
                    "album": rel.title if rel else "",
                    "releaseId": str(rel.id) if rel and getattr(rel, "id", None) else "",
                    "releaseDate": rel_date,
                    "releaseType": rel_type,
                    "credits": credits,
                    "hasFlac": bool(getattr(tr, "has_flac", False)),
                    "explicit": bool(getattr(tr, "explicit", False)),
                    "artistId": ar_id,
                    "artistName": ar_name,
                    "artistsList": [{"id": str(a.id), "title": a.title} for a in artists_list if getattr(a, "id", None) and getattr(a, "title", None)],
                    "artistImage": ar_img,
                    "artistBio": ar_bio,
                    "artistLiked": ar_id in LIKED_ARTIST_SET,
                    "similarTracks": similar_tracks,
                    "relatedArtists": related_artists,
                    "facts": combined_facts,
                    "hasAiEngine": bool(get_active_ai_label()),
                })
                return

            if path.startswith("/api/artist/"):
                aid = path[len("/api/artist/") :].strip("/")
                ac = ARTIST_PAGE_CACHE.get(aid)
                if ac and (time.time() - ac[0] < 300):
                    data_copy = dict(ac[1])
                    data_copy["liked"] = aid in LIKED_ARTIST_SET
                    self._send_json(200, data_copy)
                    return
                ar = c.get_artist(aid, with_description=True, with_popular_tracks=True, tracks_limit=100, with_releases=True, releases_limit=100, with_related_artists=True, related_artists_limit=12)
                if not ar:
                    self._send_json(404, {"error": "Artist not found"})
                    return
                img = ""
                try:
                    if ar.image:
                        img = ar.image.get_url(400, 400)
                except Exception:
                    pass
                pop_tracks = fetch_tracks_by_ids([str(t.id) for t in (getattr(ar, "popular_tracks", None) or [])])
                releases = []
                for rel in (getattr(ar, "releases", None) or []):
                    r_img = ""
                    try:
                        if rel.image:
                            r_img = rel.image.get_url(300, 300)
                    except Exception:
                        pass
                    rtype = str(getattr(getattr(rel, "type", None), "value", getattr(rel, "type", "")) or "").lower()
                    releases.append({
                        "id": str(rel.id),
                        "title": rel.title,
                        "date": str(getattr(rel, "date", "") or "")[:4],
                        "type": rtype,
                        "image": r_img,
                    })
                related = []
                for ra in (getattr(ar, "related_artists", None) or []):
                    ra_img = ""
                    try:
                        if ra.image:
                            ra_img = ra.image.get_url(200, 200)
                    except Exception:
                        pass
                    related.append({"id": str(ra.id), "title": ra.title, "image": ra_img})
                facts = build_artist_facts(ar, pop_tracks, releases, related, skip_ai=True)
                ar_payload = {
                    "id": str(ar.id),
                    "title": ar.title,
                    "image": img,
                    "liked": str(ar.id) in LIKED_ARTIST_SET,
                    "description": (getattr(ar, "description", "") or "").strip(),
                    "facts": facts,
                    "tracks": pop_tracks,
                    "releases": releases,
                    "related": related,
                }
                if len(ARTIST_PAGE_CACHE) > 40:
                    ARTIST_PAGE_CACHE.pop(next(iter(ARTIST_PAGE_CACHE)), None)
                ARTIST_PAGE_CACHE[aid] = (time.time(), ar_payload)
                self._send_json(200, ar_payload)
                return

            if path.startswith("/api/release/"):
                rid = path[len("/api/release/") :].strip("/")
                rc = RELEASE_PAGE_CACHE.get(rid)
                if rc and (time.time() - rc[0] < 600):
                    data_copy = dict(rc[1])
                    data_copy["liked"] = rid in LIKED_RELEASE_SET
                    self._send_json(200, data_copy)
                    return
                rel = c.get_release(rid)
                if not rel:
                    self._send_json(404, {"error": "Release not found"})
                    return
                img = ""
                try:
                    if rel.image:
                        img = rel.image.get_url(400, 400)
                except Exception:
                    pass
                tracks = fetch_tracks_by_ids([str(t.id) for t in (rel.tracks or [])])
                rel_payload = {
                    "id": str(rel.id),
                    "title": rel.title,
                    "artists": ", ".join(a.title for a in (rel.artists or [])),
                    "artistsList": [{"id": str(a.id), "title": a.title} for a in (rel.artists or []) if getattr(a, "id", None) and getattr(a, "title", None)],
                    "date": str(getattr(rel, "date", "") or "")[:4],
                    "cover": img,
                    "liked": str(rel.id) in LIKED_RELEASE_SET,
                    "tracks": tracks,
                }
                if len(RELEASE_PAGE_CACHE) > 60:
                    RELEASE_PAGE_CACHE.pop(next(iter(RELEASE_PAGE_CACHE)), None)
                RELEASE_PAGE_CACHE[rid] = (time.time(), rel_payload)
                self._send_json(200, rel_payload)
                return

            self._send_json(404, {"error": "Not found"})
        except Exception as e:
            print(f"[backend] GET {path} error: {e}", flush=True)
            self._send_json(500, {"error": str(e)})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._read_body()

        if path == "/api/logout":
            global CLIENT, LIKED_IDS, LIKED_SET, HIDDEN_IDS, HIDDEN_SET, LIKED_ARTIST_SET, LIKED_RELEASE_SET
            with STATE_LOCK:
                cfg = load_config()
                cfg["token"] = ""
                save_config(cfg)
                CLIENT = None
                LIKED_IDS, LIKED_SET = [], set()
                HIDDEN_IDS, HIDDEN_SET = [], set()
                LIKED_ARTIST_SET, LIKED_RELEASE_SET = set(), set()
                USER_PLAYLIST_CACHE.clear()
                PLAYLIST_META_CACHE.clear()
                COLLECTION_CACHE["data"] = None
                ARTIST_PAGE_CACHE.clear()
                RELEASE_PAGE_CACHE.clear()
                SEARCH_CACHE.clear()
                HOME_RECS_CACHE["data"] = None
                MIX_CACHE.clear()
            self._send_json(200, {"ok": True})
            return

        if path == "/api/update/check":
            auto_dl = bool(body.get("autoDownload", False))
            repo_ov = str(body.get("repo") or "").strip()
            if repo_ov:
                cfg = load_config()
                cfg["githubRepo"] = repo_ov
                save_config(cfg)
            st = check_github_update(auto_download=auto_dl, repo_override=repo_ov)
            self._send_json(200, st)
            return

        if path == "/api/update/download":
            if UPDATE_STATE.get("state") != "downloading":
                threading.Thread(target=bg_download_update, daemon=True).start()
            self._send_json(200, dict(UPDATE_STATE))
            return

        if path == "/api/update/apply":
            res = apply_downloaded_update()
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/api/config":
            cfg = load_config()
            new_tok = str(body.get("token", "")).strip() if "token" in body else cfg.get("token", "")
            token_changed = "token" in body and new_tok != (cfg.get("token") or "").strip()
            if token_changed and new_tok:
                try:
                    test_c = Client(new_tok).init()
                    pr = test_c.get_profile()
                    pr_res = getattr(pr, "result", pr)
                    is_reg = bool(getattr(pr_res, "is_registered", False))
                    has_ident = bool(getattr(pr_res, "name", None) or getattr(pr_res, "email", None) or getattr(pr_res, "phone", None))
                    if not is_reg and not has_ident:
                        self._send_json(400, {
                            "error": "Это гостевой (анонимный) токен — вход в Сбер ID не выполнен. Сначала войди на zvuk.com через Сбер ID, затем обнови zvuk.com/api/tiny/profile (где is_registered: true) или используй кнопку «Войти через Сбер ID»."
                        })
                        return
                except Exception as e:
                    self._send_json(400, {"error": f"Неверный токен: {e}"})
                    return
            for k in ("token", "quality", "volume", "discordRpc", "discordLyrics", "discordClientId", "minimizeToTray", "autoContinueWave", "eq", "customEqPresets", "localLlmUrl", "localLlmModel", "aiProvider", "aiApiKey", "aiSynthesis", "theme", "crossfadeSec", "githubRepo", "autoDownloadUpdates", "welcomeSeen", "hideExplicit"):
                if k in body:
                    cfg[k] = new_tok if k == "token" else body[k]
            save_config(cfg)
            if token_changed:
                with STATE_LOCK:
                    USER_PLAYLIST_CACHE.clear()
                    PLAYLIST_META_CACHE.clear()
                    COLLECTION_CACHE["data"] = None
                    ARTIST_PAGE_CACHE.clear()
                    RELEASE_PAGE_CACHE.clear()
                    SEARCH_CACHE.clear()
                    HOME_RECS_CACHE["data"] = None
                    MIX_CACHE.clear()
                try:
                    init_client(cfg["token"])
                except Exception as e:
                    self._send_json(400, {"error": f"Invalid token: {e}"})
                    return
            out_cfg = dict(cfg)
            ai_lbl = get_active_ai_label()
            out_cfg["aiActive"] = bool(ai_lbl)
            out_cfg["aiModelLabel"] = ai_lbl
            out_cfg["hasInstalledModel"] = bool(list_local_gguf_models())
            self._send_json(200, {"ok": True, "config": out_cfg})
            return

        if path == "/api/cover":
            key = str(body.get("id", "")).strip()
            src_path = body.get("filePath", "")
            remove = bool(body.get("remove", False))
            cmap = load_covers_map()
            if remove:
                old = cmap.pop(key, None)
                if old:
                    old_p = os.path.join(COVERS_DIR, old)
                    if os.path.exists(old_p):
                        os.remove(old_p)
                save_covers_map(cmap)
                self._send_json(200, {"ok": True, "cover": None})
                return
            if not key or not src_path or not os.path.isfile(src_path):
                self._send_json(400, {"error": "Invalid file path"})
                return
            ext = os.path.splitext(src_path)[1].lower() or ".jpg"
            if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                ext = ".jpg"
            dest_name = f"{key}{ext}"
            shutil.copy2(src_path, os.path.join(COVERS_DIR, dest_name))
            cmap[key] = dest_name
            save_covers_map(cmap)
            self._send_json(200, {"ok": True, "cover": get_custom_cover_url(key)})
            return

        c = get_client()
        if not c:
            self._send_json(401, {"error": "Not authorized"})
            return

        try:
            if path == "/api/like":
                tid = str(body.get("trackId", ""))
                ok = c.like_track(tid)
                if ok:
                    with STATE_LOCK:
                        if tid in LIKED_IDS:
                            LIKED_IDS.remove(tid)
                        LIKED_IDS.insert(0, tid)
                        LIKED_SET.add(tid)
                        if tid in TRACK_CACHE:
                            TRACK_CACHE[tid]["liked"] = True
                self._send_json(200, {"ok": bool(ok), "liked": True})
                return

            if path == "/api/unlike":
                tid = str(body.get("trackId", ""))
                ok = c.unlike_track(tid)
                if ok:
                    with STATE_LOCK:
                        if tid in LIKED_IDS:
                            LIKED_IDS.remove(tid)
                        LIKED_SET.discard(tid)
                        if tid in TRACK_CACHE:
                            TRACK_CACHE[tid]["liked"] = False
                self._send_json(200, {"ok": bool(ok), "liked": False})
                return

            if path == "/api/hide":
                tid = str(body.get("trackId", ""))
                ok = c.hide_track(tid)
                if ok:
                    with STATE_LOCK:
                        if tid not in HIDDEN_SET:
                            HIDDEN_IDS.insert(0, tid)
                            HIDDEN_SET.add(tid)
                            COLLECTION_CACHE["data"] = None
                self._send_json(200, {"ok": bool(ok)})
                return

            if path == "/api/unhide":
                tid = str(body.get("trackId", ""))
                ok = c.unhide_track(tid)
                if ok:
                    with STATE_LOCK:
                        if tid in HIDDEN_IDS:
                            HIDDEN_IDS.remove(tid)
                        HIDDEN_SET.discard(tid)
                        COLLECTION_CACHE["data"] = None
                self._send_json(200, {"ok": bool(ok)})
                return

            if path == "/api/artist/like":
                aid = str(body.get("artistId", ""))
                liked = bool(body.get("liked", True))
                ok = c.like_artist(aid) if liked else c.unlike_artist(aid)
                if ok:
                    if liked:
                        LIKED_ARTIST_SET.add(aid)
                    else:
                        LIKED_ARTIST_SET.discard(aid)
                    COLLECTION_CACHE["data"] = None
                self._send_json(200, {"ok": bool(ok), "liked": liked})
                return

            if path == "/api/release/like":
                rid = str(body.get("releaseId", ""))
                liked = bool(body.get("liked", True))
                ok = c.like_release(rid) if liked else c.unlike_release(rid)
                if ok:
                    if liked:
                        LIKED_RELEASE_SET.add(rid)
                    else:
                        LIKED_RELEASE_SET.discard(rid)
                    COLLECTION_CACHE["data"] = None
                self._send_json(200, {"ok": bool(ok), "liked": liked})
                return

            if path == "/api/synthesis":
                a1 = str(body.get("artist1Id", ""))
                a2 = str(body.get("artist2Id", ""))
                if not a1 or not a2:
                    self._send_json(400, {"error": "Select 2 artists"})
                    return
                ars = c.get_artists([a1, a2], with_popular_tracks=True, tracks_limit=40, with_related_artists=True, related_artists_limit=8) or []
                ar_map = {str(a.id): a for a in ars}
                ar1, ar2 = ar_map.get(a1), ar_map.get(a2)
                names = [x.title for x in (ar1, ar2) if x and getattr(x, "title", None)]
                title = f"Синтез: {' × '.join(names)}" if names else "Синтез плейлиста"

                def _ar_img(a):
                    try:
                        return a.image.get_url(400, 400) if (a and a.image) else ""
                    except Exception:
                        return ""

                cover1 = _ar_img(ar1)
                cover2 = _ar_img(ar2)
                cfg_s = load_config()
                use_ai_synth = bool(cfg_s.get("aiSynthesis", True)) and bool(get_active_ai_label()) and len(names) == 2

                b1 = [str(t.id) for t in (getattr(ar1, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET] if ar1 else []
                b2 = [str(t.id) for t in (getattr(ar2, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET] if ar2 else []
                bridge_tids = []
                ai_vibe_desc = ""
                ai_lbl_s = get_active_ai_label() if use_ai_synth else ""

                if use_ai_synth:
                    rel1_names = [a.title for a in (getattr(ar1, "related_artists", None) or []) if getattr(a, "title", None)] if ar1 else []
                    rel2_names = [a.title for a in (getattr(ar2, "related_artists", None) or []) if getattr(a, "title", None)] if ar2 else []
                    rel1_set = {x.lower(): x for x in rel1_names}
                    rel2_set = {x.lower(): x for x in rel2_names}
                    mutual_rel = [rel1_set[k] for k in rel1_set if k in rel2_set]

                    synth_prompt = (
                        "Ты музыкальный диджей и эксперт по сведению треков. "
                        f'Синтезируй музыкальную волну из двух артистов: «{names[0]}» × «{names[1]}».\n'
                        "Подбери 5-6 реальных артистов-мостиков для плавных переходов между ними, коротко опиши общее звучание и стиль сведения.\n"
                        "Ответь СТРОГО одним JSON-объектом без пояснений:"
                    )
                    try:
                        stxt = call_ai_text(synth_prompt, timeout=22, max_tokens=130, temperature=0.2)
                        sm = re.search(r"\{.*\}", stxt or "", re.S)
                        ai_br = []
                        if sm:
                            sobj = json.loads(sm.group(0))
                            ai_vibe_desc = str(sobj.get("vibe") or "").strip()
                            ai_br = [str(x).strip() for x in (sobj.get("bridge_artists") or []) if not _is_placeholder_artist(str(x))][:6]
                        # Combine real SberZvuk mutual related artists + AI bridge artists + balanced related peers
                        br_names = list(dict.fromkeys(mutual_rel[:4] + ai_br[:4] + rel1_names[:2] + rel2_names[:2]))
                        br_names = [x for x in br_names if x.lower() not in (names[0].lower(), names[1].lower())][:6]
                        if br_names:
                            br_trs, _ = resolve_catalog_wave_tracks(artist_names=br_names, exclude=list(HIDDEN_SET), count=18)
                            bridge_tids = [t["id"] for t in br_trs if t["id"] not in set(b1) and t["id"] not in set(b2)]
                    except Exception as e:
                        print(f"[backend] ai synthesis err: {e}", flush=True)

                # Smooth Sonic Flow ordering helper: uses DJ acoustic telemetry (energy/bpm/intro/outro) when cached
                af_map_s = body.get("audioFeatures") if isinstance(body.get("audioFeatures"), dict) else {}

                def _flow_order_tracks(t_list):
                    dark_kw = ("sleep", "night", "dark", "shadow", "dead", "rain", "sad", "tears", "lonely", "ghost", "rest", "slow", "interlude", "outro", "ноч", "сон", "тих", "дожд", "груст")
                    hype_kw = ("kill", "murder", "blood", "hell", "rage", "riot", "war", "die", "storm", "burn", "hard", "phonk", "speed", "огонь", "шторм", "быстр")
                    def _score(tr):
                        af = af_map_s.get(str(tr.get("id") or ""))
                        if isinstance(af, dict) and af.get("energy") is not None:
                            en = float(af.get("energy", 50))
                            br = float(af.get("brightness", 50))
                            bpm = float(af.get("bpm", 115))
                            return en * 0.65 + br * 0.2 + min(180.0, max(60.0, bpm)) * 0.15
                        bl = (tr.get("title", "") + " " + tr.get("album", "")).lower()
                        sc = 50.0
                        if any(w in bl for w in dark_kw): sc -= 22.0
                        if any(w in bl for w in hype_kw): sc += 22.0
                        dur = tr.get("duration") or 160
                        if dur < 120: sc += 8.0
                        elif dur > 220: sc -= 8.0
                        return sc
                    return sorted(t_list, key=_score)

                t1 = _flow_order_tracks(fetch_tracks_by_ids(b1[:22]))
                t2 = _flow_order_tracks(fetch_tracks_by_ids(b2[:22]))
                tb = _flow_order_tracks(fetch_tracks_by_ids(bridge_tids[:16])) if bridge_tids else []

                # Interleave with smooth transitions: A -> (bridge) -> B -> (bridge) -> A
                tracks = []
                seen_s = set()
                def _push(tr):
                    if tr and tr["id"] not in seen_s and not is_trash_track(tr):
                        seen_s.add(tr["id"])
                        tracks.append(tr)

                max_len = max(len(t1), len(t2), len(tb))
                bi = 0
                for i in range(max_len):
                    if i < len(t1): _push(t1[i])
                    if tb and bi < len(tb) and i % 2 == 0:
                        _push(tb[bi]); bi += 1
                    if i < len(t2): _push(t2[i])
                    if tb and bi < len(tb) and i % 2 == 1:
                        _push(tb[bi]); bi += 1
                tracks = tracks[:48]
                mix_id = f"synth_{a1}_{a2}"
                subtitle = (
                    f"✦ {ai_lbl_s} · {ai_vibe_desc}" if (ai_vibe_desc and ai_lbl_s)
                    else (f"✦ ИИ-синтез с плавными переходами ({ai_lbl_s})" if (use_ai_synth and tb) else "Только треки двух выбранных артистов · плавный порядок")
                )
                res_obj = {
                    "id": mix_id,
                    "title": title,
                    "subtitle": subtitle,
                    "cover": cover1 or (tracks[0].get("cover", "") if tracks else ""),
                    "cover2": cover2,
                    "artistIds": [a1, a2],
                    "tracks": tracks,
                    "aiUsed": bool(use_ai_synth and (tb or ai_vibe_desc)),
                }
                MIX_CACHE[mix_id] = {"ts": time.time(), "data": res_obj}
                self._send_json(200, res_obj)
                return

            if path == "/api/download":
                tid = str(body.get("trackId", ""))
                q_str = (body.get("quality") or load_config().get("quality", "flac")).lower()
                trs = fetch_tracks_by_ids([tid])
                if not trs:
                    self._send_json(404, {"error": "Track not found"})
                    return
                tr = trs[0]
                q_order = {
                    "flac": [Quality.FLAC, Quality.HIGH, Quality.MID],
                    "high": [Quality.HIGH, Quality.MID],
                    "mid": [Quality.MID, Quality.HIGH],
                }.get(q_str, [Quality.FLAC, Quality.HIGH, Quality.MID])
                url, used_q = None, q_str
                for q in q_order:
                    try:
                        u = c.get_stream_url(tid, q)
                        if u:
                            url, used_q = u, q.value
                            break
                    except Exception:
                        continue
                if not url:
                    self._send_json(404, {"error": "Stream unavailable"})
                    return
                ext = ".flac" if used_q == "flac" else ".mp3"
                safe_name = re.sub(r'[\\/:*?"<>|]+', "_", f"{tr['artists']} - {tr['title']}")[:110].strip()
                fn = f"{safe_name} [{tid}]{ext}"
                dest = os.path.join(DOWNLOADS_DIR, fn)
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60) as up_r, open(dest, "wb") as out_f:
                    shutil.copyfileobj(up_r, out_f)
                idx = [x for x in load_downloads_index() if x.get("id") != tid]
                entry = {**tr, "fileName": fn, "quality": used_q, "localUrl": f"http://127.0.0.1:{PORT}/downloads/{fn}"}
                idx.insert(0, entry)
                save_downloads_index(idx)
                COLLECTION_CACHE["data"] = None
                self._send_json(200, {"ok": True, "fileName": fn, "quality": used_q, "path": dest})
                return

            if path == "/api/artist-more-facts":
                aid = str(body.get("artistId", ""))
                existing = body.get("existing", []) or []
                # 1. Instant return from pre-generated AI facts queue if ready!
                pref = FACTS_PREFETCH_CACHE.get(aid) or []
                if pref:
                    fresh_ai = [f for f in pref if not _is_duplicate_fact(f["text"], existing)]
                    FACTS_PREFETCH_CACHE[aid] = []
                    if fresh_ai:
                        self._send_json(200, {"facts": fresh_ai[:2]})
                        return

                # Reuse cached artist payload if available (saves 0.8-1.5s network round-trip!)
                cached_ar = ARTIST_PAGE_CACHE.get(aid)
                if cached_ar and (time.time() - cached_ar[0] < 600):
                    cp = cached_ar[1]
                    ar_title = cp.get("title", "")
                    ar_bio = cp.get("description", "")
                    pop_tracks = cp.get("tracks") or []
                    rels = cp.get("releases") or []
                    related = cp.get("related") or []
                else:
                    ar = c.get_artist(aid, with_description=True, with_popular_tracks=True, tracks_limit=15, with_releases=True, releases_limit=20, with_related_artists=True, related_artists_limit=8)
                    if not ar:
                        self._send_json(404, {"error": "Artist not found"})
                        return
                    ar_title = ar.title
                    ar_bio = getattr(ar, "description", "") or ""
                    pop_tracks = fetch_tracks_by_ids([str(t.id) for t in (getattr(ar, "popular_tracks", None) or [])])
                    rels = [
                        {
                            "id": str(r.id),
                            "title": r.title,
                            "date": str(getattr(r, "date", "") or "")[:4],
                            "type": str(getattr(getattr(r, "type", None), "value", getattr(r, "type", "")) or "").lower(),
                        }
                        for r in (getattr(ar, "releases", None) or [])
                    ]
                    related = [{"id": str(ra.id), "title": ra.title} for ra in (getattr(ar, "related_artists", None) or [])]

                # 2. Fast Wiki + Zvuk discography facts + silent background AI prefetch for next click!
                instant_facts = mine_instant_more_facts(ar_title, ar_bio, pop_tracks, rels, related, existing)
                if instant_facts:
                    threading.Thread(
                        target=bg_prefetch_artist_facts,
                        args=(aid, ar_title, ar_bio, pop_tracks, rels, related, existing + [f["text"] for f in instant_facts]),
                        daemon=True,
                    ).start()
                    self._send_json(200, {"facts": instant_facts})
                    return

                # 3. Fallback to live AI generation once all instant Wiki/catalog facts are shown
                model_lbl = get_active_ai_label() or "ИИ"
                llm_items = call_local_llm_facts(
                    ar_title, ar_bio,
                    [t["title"] for t in pop_tracks[:6]], [r["title"] for r in rels[:6]],
                    [ra["title"] for ra in related[:6]], exclude_texts=existing,
                )
                out = []
                for item in llm_items:
                    txt = (item.get("text") or "").strip()
                    if not txt:
                        continue
                    action = None
                    mt = (item.get("mentionTrack") or "").lower()
                    ma = (item.get("mentionArtist") or "").lower()
                    if mt:
                        for tr in pop_tracks:
                            if mt in tr["title"].lower():
                                action = {"type": "play_track", "label": f"▶ Включить «{tr['title']}»", "track": tr}
                                break
                    if not action and ma:
                        for ra in related:
                            if ma in ra["title"].lower():
                                action = {"type": "open_artist", "label": f"Перейти к {ra['title']}", "id": ra["id"]}
                                break
                    out.append({"text": txt, "source": f"✦ ИИ · {model_lbl}", "action": action})
                self._send_json(200, {"facts": out})
                return

            if path == "/api/unlike-many":
                tids = [str(x) for x in (body.get("trackIds") or []) if x]
                removed = 0
                for tid in tids:
                    try:
                        if c.unlike_track(tid):
                            removed += 1
                            with STATE_LOCK:
                                if tid in LIKED_IDS: LIKED_IDS.remove(tid)
                                LIKED_SET.discard(tid)
                                if tid in TRACK_CACHE: TRACK_CACHE[tid]["liked"] = False
                    except Exception:
                        pass
                self._send_json(200, {"ok": True, "removed": removed})
                return

            if path == "/api/likes/reorder":
                # Reorders top prefix of Likes on SberZvuk servers by re-liking tracks in reverse order!
                prefix_ids = [str(x) for x in (body.get("prefixIds") or []) if x]
                if not prefix_ids:
                    self._send_json(400, {"error": "Empty prefixIds"})
                    return
                if len(prefix_ids) > 35:
                    self._send_json(400, {"error": "Слишком глубокая позиция (максимум 35 треков сверху)"})
                    return
                for tid in reversed(prefix_ids):
                    try:
                        c.unlike_track(tid)
                    except Exception:
                        pass
                    time.sleep(0.16)
                    try:
                        c.like_track(tid)
                    except Exception:
                        pass
                    time.sleep(0.16)
                with STATE_LOCK:
                    p_set = set(prefix_ids)
                    LIKED_IDS[:] = prefix_ids + [x for x in LIKED_IDS if x not in p_set]
                    LIKED_SET.update(prefix_ids)
                self._send_json(200, {"ok": True, "reordered": len(prefix_ids)})
                return

            if path == "/api/ai/test":
                txt = call_ai_text("Ответь одним словом: Работает!", timeout=20, max_tokens=16, temperature=0.1)
                self._send_json(200, {"ok": bool(txt), "reply": txt.strip()[:80], "model": get_active_ai_label()})
                return

            if path == "/api/ai/unload":
                freed = unload_local_llm_now()
                self._send_json(200, {"ok": True, "freed": freed})
                return

            if path == "/api/lyrics-explain":
                artist_nm = (body.get("artist") or "").strip()
                track_nm = (body.get("title") or "").strip()
                excerpt = (body.get("lyrics") or "").strip()[:550]
                if not excerpt or not get_active_ai_label():
                    self._send_json(400, {"error": "AI model or lyrics unavailable"})
                    return
                prompt = (
                    f"Проанализируй КОНКРЕТНЫЙ фрагмент текста песни {artist_nm} — «{track_nm}» "
                    f"и в 2 коротких предложениях на русском объясни, о чём именно эти строки и какое у них настроение. "
                    f"Опирайся ТОЛЬКО на слова ниже, НЕ придумывай инструменты (гитары, рок и т.д.), которых нет в тексте:\n«{excerpt}»"
                )
                reply = call_ai_text(prompt, timeout=25, max_tokens=150, temperature=0.3)
                self._send_json(200, {"ok": bool(reply), "explanation": reply, "model": get_active_ai_label()})
                return

            if path == "/api/ollama/install":
                self._send_json(200, {"ok": True})
                return

            if path == "/api/ollama/pull":
                model = (body.get("model") or "").strip()
                if not model:
                    self._send_json(400, {"error": "Empty model name"})
                    return
                if not OLLAMA_PULL_STATE["active"]:
                    threading.Thread(target=bg_pull_gguf_model, args=(model,), daemon=True).start()
                self._send_json(200, {"ok": True})
                return

            if path == "/api/ollama/delete":
                global LOCAL_LLM, LOCAL_LLM_NAME
                model = (body.get("model") or "").strip()
                if not model:
                    self._send_json(400, {"error": "Empty model name"})
                    return
                fp = os.path.join(MODELS_DIR, os.path.basename(model))
                with LLM_LOCK:
                    if LOCAL_LLM_NAME == fp:
                        LOCAL_LLM = None
                        LOCAL_LLM_NAME = ""
                if os.path.isfile(fp):
                    os.remove(fp)
                cfg = load_config()
                if cfg.get("localLlmModel") == model:
                    rem = list_local_gguf_models()
                    cfg["localLlmModel"] = rem[0]["name"] if rem else ""
                    save_config(cfg)
                self._send_json(200, {"ok": True})
                return

            if path == "/api/prompt-wave":
                prompt_text = (body.get("prompt") or "").strip()
                if not prompt_text:
                    self._send_json(400, {"error": "Empty prompt"})
                    return
                parsed = parse_prompt_to_wave_params(prompt_text)
                mode = parsed["mode"]
                mood = parsed["mood"]
                activity = parsed["activity"]
                genre = parsed["genre"]
                language = parsed["language"]
                ai_parsed = parsed["aiParsed"]
                ai_artists = list(parsed["artists"] or [])
                ai_queries = list(parsed["queries"] or [])

                # Blend universal seeds for matched genre/mood/activity alongside LLM artists so we always have iconic catalog hits!
                u_a, u_q = _pick_universal_seeds(genre=genre, mood=mood, activity=activity, language=language)
                if not ai_artists:
                    ai_artists = u_a
                elif u_a:
                    # Keep LLM's top picks first, supplement with iconic universal seeds of the same genre
                    ai_artists = list(dict.fromkeys(ai_artists + u_a[:4]))[:8]
                ai_queries = list(dict.fromkeys([prompt_text] + ai_queries[:1] + u_q[:2]))

                allow_inst = activity in ("focus", "sleep") or language == "instrumental"
                want = int(body.get("count", 25))
                tracks, resolved_aids = resolve_catalog_wave_tracks(
                    artist_names=ai_artists,
                    queries=ai_queries,
                    language=language,
                    exclude=body.get("excludeIds", []),
                    count=want,
                    allow_inst=allow_inst,
                )
                if len(tracks) < 6:
                    extra = build_wave(
                        mode=mode, mood=mood, activity=activity, genre=genre, language=language,
                        exclude_ids=list(body.get("excludeIds", [])) + [t["id"] for t in tracks],
                        count=want - len(tracks),
                    )
                    seen_p = {t["id"] for t in tracks}
                    tracks.extend([t for t in extra if t["id"] not in seen_p])
                ai_used = get_active_ai_label() if ai_parsed else ""
                self._send_json(200, {
                    "prompt": prompt_text,
                    "aiModel": ai_used,
                    "params": {
                        "mode": "catalog_wave" if (resolved_aids or ai_queries) else mode,
                        "mood": mood,
                        "activity": activity,
                        "genre": genre,
                        "language": language,
                        "seedArtistIds": resolved_aids,
                        "seedQueries": ai_queries[:3],
                    },
                    "tracks": tracks[:want],
                })
                return

            if path == "/api/wave":
                tracks = build_wave(
                    mode=body.get("mode", "balanced"),
                    mood=body.get("mood", "any"),
                    activity=body.get("activity", "any"),
                    genre=body.get("genre", "any"),
                    language=body.get("language", "any"),
                    era=body.get("era", "any"),
                    playlist_id=body.get("playlistId"),
                    seed_artist_id=body.get("seedArtistId"),
                    seed_artist_ids_multi=body.get("seedArtistIds"),
                    seed_track_id=body.get("seedTrackId"),
                    seed_queries=body.get("seedQueries"),
                    exclude_ids=body.get("excludeIds", []),
                    count=int(body.get("count", 25)),
                )
                self._send_json(200, {"tracks": tracks})
                return

            if path == "/api/playlist/create":
                name = (body.get("name") or "").strip()
                if not name:
                    self._send_json(400, {"error": "Empty name"})
                    return
                pid = str(c.create_playlist(name, []))
                self._send_json(200, {"ok": True, "id": pid, "title": name})
                return

            if path == "/api/playlist/add":
                pid = str(body.get("playlistId", ""))
                tids = body.get("trackIds")
                if not tids:
                    single = str(body.get("trackId", ""))
                    tids = [single] if single else []
                tids = [str(x) for x in tids if x]
                pl = c.get_playlist(pid)
                ids = [str(t.id) for t in (pl.tracks or [])] if pl else []
                existing = set(ids)
                to_add = [t for t in tids if t not in existing]
                if to_add:
                    ids = to_add + ids
                    c.update_playlist(pid, ids)
                    PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": True, "added": len(to_add), "count": len(ids)})
                return

            if path == "/api/playlist/remove":
                pid = str(body.get("playlistId", ""))
                tids = body.get("trackIds")
                if not tids:
                    single = str(body.get("trackId", ""))
                    tids = [single] if single else []
                remove_set = set(str(x) for x in tids if x)
                pl = c.get_playlist(pid)
                ids = [str(t.id) for t in (pl.tracks or []) if str(t.id) not in remove_set] if pl else []
                c.update_playlist(pid, ids)
                PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": True, "removed": len(remove_set), "count": len(ids)})
                return

            if path == "/api/playlist/reorder":
                pid = str(body.get("playlistId", ""))
                new_ids = [str(x) for x in (body.get("trackIds") or [])]
                if not pid or not new_ids:
                    self._send_json(400, {"error": "Invalid playlistId or trackIds"})
                    return
                # Snapshot original server order before first modification
                try:
                    cached_pl = PLAYLIST_META_CACHE.get(pid)
                    if cached_pl and cached_pl[2]:
                        ensure_playlist_original(pid, cached_pl[2])
                    else:
                        pl_cur = c.get_playlist(pid)
                        if pl_cur and pl_cur.tracks:
                            ensure_playlist_original(pid, [str(t.id) for t in pl_cur.tracks])
                except Exception:
                    pass
                ok = c.update_playlist(pid, new_ids)
                PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": bool(ok), "count": len(new_ids)})
                return

            if path == "/api/playlist/restore-original":
                pid = str(body.get("playlistId", ""))
                orig_map = load_playlist_originals()
                orig_ids = list(orig_map.get(pid, {}).get("trackIds") or [])
                if not pid or not orig_ids:
                    self._send_json(404, {"error": "Исходный порядок для этого плейлиста не найден"})
                    return
                pl = c.get_playlist(pid)
                if not pl or not pl.tracks:
                    self._send_json(404, {"error": "Playlist not found"})
                    return
                cur_ids = [str(t.id) for t in pl.tracks]
                cur_set = set(cur_ids)
                restored = [tid for tid in orig_ids if tid in cur_set]
                restored_set = set(restored)
                # Keep any tracks added after the original snapshot at the end
                restored.extend([tid for tid in cur_ids if tid not in restored_set])
                if not body.get("preview", False):
                    c.update_playlist(pid, restored)
                    PLAYLIST_META_CACHE.pop(pid, None)
                tracks_out = fetch_tracks_by_ids(restored)
                self._send_json(200, {"ok": True, "count": len(restored), "orderedIds": restored, "tracks": tracks_out})
                return

            if path == "/api/history/record":
                tr = body.get("track")
                if isinstance(tr, dict) and tr.get("id"):
                    tr = dict(tr)
                    tr.setdefault("playedAt", time.strftime("%Y-%m-%dT%H:%M:%S"))
                    tr["date"] = _norm_iso_date(tr["playedAt"])
                    tr["source"] = "pc"
                    merge_history_entries([tr])
                self._send_json(200, {"ok": True})
                return

            if path == "/api/history/import":
                items = body.get("tracks") or []
                if isinstance(items, list) and items:
                    merge_history_entries(items)
                self._send_json(200, {"ok": True})
                return

            if path == "/api/tag-playlist":
                label = str(body.get("label") or "").strip()
                if not label:
                    self._send_json(400, {"error": "Empty tag"})
                    return
                seed_tracks = body.get("seedTracks") or []
                tracks_out = []
                seen_ids = set()
                # 1. Include clicked track / playlist context tracks at the top
                for st in seed_tracks[:6]:
                    if isinstance(st, dict) and st.get("id") and str(st["id"]) not in seen_ids:
                        seen_ids.add(str(st["id"]))
                        tracks_out.append(st)
                # 2. Fetch wave tracks matching tag mood/genre/activity/language/mode
                try:
                    w_tracks = build_wave(
                        mode=body.get("mode") or "balanced",
                        mood=body.get("mood") or "any",
                        activity=body.get("activity") or "any",
                        genre=body.get("genre") or "any",
                        language=body.get("language") or "any",
                        count=24,
                    ) or []
                    for tr in w_tracks:
                        tid = str(tr.get("id") or "")
                        if tid and tid not in seen_ids and tid not in HIDDEN_SET:
                            seen_ids.add(tid)
                            tracks_out.append(tr)
                except Exception:
                    pass
                # 3. Also pull matching tracks from Zvuk search for the tag label
                try:
                    sr = c.search(
                        label, limit=20, tracks=True, artists=False, releases=False,
                        playlists=False, podcasts=False, episodes=False, profiles=False, books=False,
                    )
                    for raw_tr in ((sr.tracks.items if sr and sr.tracks else []) or []):
                        tr = serialize_track(raw_tr)
                        tid = str(tr.get("id") or "")
                        if tid and tid not in seen_ids and tid not in HIDDEN_SET:
                            seen_ids.add(tid)
                            tracks_out.append(tr)
                except Exception:
                    pass
                cover = tracks_out[0].get("cover", "") if tracks_out else ""
                seed_title = str(body.get("seedTitle") or "").strip()
                sub = f"Подборка по тегу «{label}»" + (f" · включая «{seed_title}»" if seed_title else "")
                self._send_json(200, {
                    "label": label,
                    "title": f"#{label}",
                    "subtitle": sub,
                    "cover": cover,
                    "tracks": tracks_out[:45],
                    "searchQuery": label,
                    "tag": {
                        "label": label,
                        "mode": body.get("mode") or "balanced",
                        "mood": body.get("mood") or "any",
                        "activity": body.get("activity") or "any",
                        "genre": body.get("genre") or "any",
                        "language": body.get("language") or "any",
                    },
                })
                return

            if path == "/api/playlist/rename":
                pid = str(body.get("playlistId", ""))
                name = (body.get("name") or "").strip()
                ok = c.rename_playlist(pid, name)
                PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": bool(ok)})
                return

            if path == "/api/playlist/delete":
                pid = str(body.get("playlistId", ""))
                ok = c.delete_playlist(pid)
                PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": bool(ok)})
                return

            if path == "/api/playlist/public":
                pid = str(body.get("playlistId", ""))
                is_pub = bool(body.get("isPublic", True))
                ok = c.set_playlist_public(pid, is_pub)
                self._send_json(200, {"ok": bool(ok), "isPublic": is_pub})
                return

            if path == "/api/playlist/copy":
                pid = str(body.get("playlistId", ""))
                pl = c.get_playlist(pid)
                if not pl:
                    self._send_json(404, {"error": "Playlist not found"})
                    return
                new_title = f"{pl.title or 'Плейлист'} (копия)"
                tids = [str(t.id) for t in (pl.tracks or [])]
                new_pid = str(c.create_playlist(new_title, tids))
                self._send_json(200, {"ok": True, "id": new_pid, "title": new_title, "count": len(tids)})
                return

            if path == "/api/playlist/like":
                pid = str(body.get("playlistId", ""))
                liked = bool(body.get("liked", True))
                ok = c.like_playlist(pid) if liked else c.unlike_playlist(pid)
                self._send_json(200, {"ok": bool(ok), "liked": liked})
                return

            if path == "/api/playlist/sort-vibe":
                pid = str(body.get("playlistId", ""))
                pl = c.get_playlist(pid)
                if not pl or not pl.tracks:
                    self._send_json(404, {"error": "Playlist empty or not found"})
                    return
                tids = [str(t.id) for t in pl.tracks]
                tracks = fetch_tracks_by_ids(tids)
                audio_features = body.get("audioFeatures") if isinstance(body.get("audioFeatures"), dict) else {}
                has_acoustic = sum(
                    1 for t in tracks
                    if isinstance(audio_features.get(t["id"]), dict)
                    and audio_features[t["id"]].get("energy") is not None
                ) >= 2

                # Try active AI engine (Zvuk-AI / local GGUF / Gemini / OpenAI) for acoustic vibe/flow sorting (<= 45 tracks)
                ordered_ids = None
                ai_used_sort = False
                active_ai_lbl = get_active_ai_label()
                if active_ai_lbl and len(tracks) <= 45:
                    def _fmt_track_line(t):
                        af = audio_features.get(t["id"])
                        if isinstance(af, dict) and af.get("energy") is not None:
                            en = int(round(float(af.get("energy", 50))))
                            br = int(round(float(af.get("brightness", 50))))
                            bpm = int(round(float(af.get("bpm", 115))))
                            ie = int(round(float(af.get("introEnergy", en))))
                            oe = int(round(float(af.get("outroEnergy", en))))
                            return f"{t['id']}: {t['artists']} - {t['title']} [energy={en}, bright={br}, bpm={bpm}, intro={ie}, outro={oe}]"
                        return f"{t['id']}: {t['artists']} - {t['title']}"

                    listing = "\n".join(_fmt_track_line(t) for t in tracks)
                    if has_acoustic:
                        prompt = (
                            "Отсортируй этот плейлист по вайбу, акустическим параметрам (energy, bright, bpm, intro, outro) "
                            "и плавности переходов от трека к треку (outro предыдущего близко к intro следующего; "
                            "мягкое начало -> нарастание -> пик -> спокойный финал). "
                            "Верни СТРОГО JSON-массив всех track_id без пояснений.\n" + listing
                        )
                    else:
                        prompt = (
                            "Отсортируй этот плейлист по вайбу, инструменталу и плавности переходов от трека к треку "
                            "(мягкое начало -> нарастание -> пик -> спокойный финал). "
                            "Верни СТРОГО JSON-массив всех track_id без пояснений.\n" + listing
                        )
                    try:
                        txt = call_ai_text(prompt, timeout=38, max_tokens=520, temperature=0.18)
                        m = re.search(r"\[.*\]", txt or "", re.S)
                        if m:
                            arr = [str(x) for x in json.loads(m.group(0))]
                            valid_set = set(tids)
                            clean = []
                            seen_c = set()
                            for x in arr:
                                if x in valid_set and x not in seen_c:
                                    seen_c.add(x)
                                    clean.append(x)
                            missing = [x for x in tids if x not in seen_c]
                            if len(clean) >= max(2, len(tids) // 2):
                                ordered_ids = clean + missing
                                ai_used_sort = True
                    except Exception as e:
                        print(f"[backend] llm vibe sort err: {e}", flush=True)

                # Built-in Sonic Flow algorithm: acoustic DJ-telemetry chaining (outroEnergy -> introEnergy + BPM/brightness)
                if not ordered_ids:
                    dark_kw = ("sleep", "night", "dark", "shadow", "dead", "rain", "sad", "tears", "lonely", "ghost", "rest", "slow", "interlude", "outro", "ноч", "сон", "тих", "дожд", "груст")
                    hype_kw = ("kill", "murder", "blood", "hell", "rage", "riot", "war", "die", "fuck", "shit", "storm", "burn", "hard", "phonk", "speed")
                    def _tr_vec(t):
                        af = audio_features.get(t["id"])
                        if isinstance(af, dict) and af.get("energy") is not None:
                            en = float(af.get("energy", 50))
                            br = float(af.get("brightness", 50))
                            bpm = float(af.get("bpm", 115))
                            ie = float(af.get("introEnergy", en))
                            oe = float(af.get("outroEnergy", en))
                            return en, br, bpm, ie, oe
                        blob = (t.get("title", "") + " " + t.get("album", "")).lower()
                        s = 50.0
                        if any(w in blob for w in dark_kw):
                            s -= 25.0
                        if any(w in blob for w in hype_kw):
                            s += 25.0
                        dur = t.get("duration") or 150
                        if dur < 115:
                            s += 10.0
                        elif dur > 210:
                            s -= 10.0
                        return s, 50.0, 115.0, s, s

                    if has_acoustic and len(tracks) >= 3:
                        vecs = {t["id"]: _tr_vec(t) for t in tracks}
                        # Start with a smooth mid-low energy intro track, chain greedily along a natural arc (ramp -> peak -> cool down)
                        n_tr = len(tracks)
                        rem = list(tracks)
                        rem.sort(key=lambda t: (vecs[t["id"]][3] * 0.6 + vecs[t["id"]][0] * 0.4))
                        # Pick calm-to-mid opener (around 20th percentile)
                        start_idx = min(len(rem) - 1, max(0, len(rem) // 5))
                        chain = [rem.pop(start_idx)]
                        min_en = min(v[0] for v in vecs.values())
                        max_en = max(v[0] for v in vecs.values())
                        span_en = max(10.0, max_en - min_en)
                        for step in range(1, n_tr):
                            prev = chain[-1]
                            p_en, p_br, p_bpm, _p_ie, p_oe = vecs[prev["id"]]
                            # Desired energy curve: smooth bell peaking around 65% of playlist
                            prog = step / max(1, n_tr - 1)
                            arc = math.sin(math.pi * min(1.0, max(0.05, prog * 0.92 + 0.04)))
                            target_en = min_en + span_en * (0.25 + 0.72 * arc)
                            best_i = 0
                            best_cost = 1e9
                            for idx, cand in enumerate(rem):
                                c_en, c_br, c_bpm, c_ie, _c_oe = vecs[cand["id"]]
                                # Transition smoothness: outro of prev -> intro of next + BPM proximity + timbre + target arc
                                bpm_diff = min(abs(p_bpm - c_bpm), abs(p_bpm - c_bpm * 2), abs(p_bpm * 2 - c_bpm))
                                cost = (
                                    abs(p_oe - c_ie) * 1.15
                                    + abs(c_en - target_en) * 0.85
                                    + abs(p_br - c_br) * 0.45
                                    + min(45.0, bpm_diff) * 0.7
                                )
                                if prev.get("album") and prev.get("album") == cand.get("album"):
                                    cost -= 4.0
                                if cost < best_cost:
                                    best_cost = cost
                                    best_i = idx
                            chain.append(rem.pop(best_i))
                        ordered_ids = [t["id"] for t in chain]
                    else:
                        scored = sorted(tracks, key=lambda t: (_tr_vec(t)[0], t.get("releaseDate", ""), t.get("album", ""), t.get("artists", "")))
                        asc = scored[0::2]
                        desc = list(reversed(scored[1::2]))
                        ordered_ids = [t["id"] for t in (asc + desc)]

                preview_only = bool(body.get("preview", False))
                ensure_playlist_original(pid, tids)
                by_id = {t["id"]: t for t in tracks}
                ordered_tracks = [by_id[tid] for tid in ordered_ids if tid in by_id]
                if not preview_only:
                    c.update_playlist(pid, ordered_ids)
                    PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {
                    "ok": True,
                    "preview": preview_only,
                    "count": len(ordered_ids),
                    "orderedIds": ordered_ids,
                    "tracks": ordered_tracks,
                    "aiUsed": ai_used_sort,
                    "acousticUsed": has_acoustic,
                    "aiModel": active_ai_lbl if ai_used_sort else "",
                })
                return

            if path == "/api/dj-transition":
                # Acoustic + optional AI DJ transition advisor between two tracks
                t1 = body.get("fromTrack") or {}
                t2 = body.get("toTrack") or {}
                f1 = body.get("fromFeatures") or {}
                f2 = body.get("toFeatures") or {}
                dur1 = float(f1.get("duration") or t1.get("duration") or 180)
                dur2 = float(f2.get("duration") or t2.get("duration") or 180)
                outro1 = float(f1.get("outroSec") or max(12.0, dur1 - 12.0))
                drop2 = float(f2.get("dropSec") or 0.0)
                en1 = int(round(float(f1.get("outroEnergy", f1.get("energy", 55)))))
                en2 = int(round(float(f2.get("introEnergy", f2.get("energy", 55)))))
                bpm1 = int(round(float(f1.get("bpm", 118))))
                bpm2 = int(round(float(f2.get("bpm", 118))))
                # Fast deterministic acoustic plan as default/fallback
                bpm_delta = abs(bpm1 - bpm2)
                en_delta = abs(en1 - en2)
                if bpm_delta <= 8 and en_delta <= 18:
                    style, xfade = "beatmatch_blend", 8.0
                elif en2 - en1 >= 22:
                    style, xfade = "drop_cut", 4.5
                elif en1 - en2 >= 22:
                    style, xfade = "echo_fade", 9.0
                else:
                    style, xfade = "smooth_crossfade", 6.5
                plan = {
                    "outroCutSec": round(outro1, 1),
                    "introEntrySec": round(drop2, 1),
                    "crossfadeSec": xfade,
                    "style": style,
                    "aiUsed": False,
                }
                if body.get("useAi") and get_active_ai_label():
                    dj_prompt = (
                        "Ты диджей. Подбери оптимальный плавный переход между двумя треками по их акустическим параметрам.\n"
                        f"Трек A: {t1.get('artists', '')} - {t1.get('title', '')} "
                        f"[dur={int(dur1)}s, energy={int(round(float(f1.get('energy', 55))))}, bpm={bpm1}, outro={en1}, outroSec={round(outro1, 1)}]\n"
                        f"Трек B: {t2.get('artists', '')} - {t2.get('title', '')} "
                        f"[dur={int(dur2)}s, energy={int(round(float(f2.get('energy', 55))))}, bpm={bpm2}, intro={en2}, dropSec={round(drop2, 1)}]\n"
                        "Ответь СТРОГО одним JSON-объектом без пояснений:"
                    )
                    try:
                        dtxt = call_ai_text(dj_prompt, timeout=12, max_tokens=90, temperature=0.15)
                        dm = re.search(r"\{.*\}", dtxt or "", re.S)
                        if dm:
                            dobj = json.loads(dm.group(0))
                            if isinstance(dobj.get("crossfadeSec"), (int, float)):
                                plan["crossfadeSec"] = max(2.5, min(14.0, round(float(dobj["crossfadeSec"]), 1)))
                            if isinstance(dobj.get("outroCutSec"), (int, float)):
                                plan["outroCutSec"] = max(10.0, min(dur1 - 3.0, round(float(dobj["outroCutSec"]), 1)))
                            if isinstance(dobj.get("introEntrySec"), (int, float)):
                                plan["introEntrySec"] = max(0.0, min(dur2 * 0.35, round(float(dobj["introEntrySec"]), 1)))
                            if dobj.get("style"):
                                plan["style"] = str(dobj["style"])
                            if dobj.get("note"):
                                plan["note"] = str(dobj["note"])
                            plan["aiUsed"] = True
                    except Exception:
                        pass
                self._send_json(200, plan)
                return

            self._send_json(404, {"error": "Not found"})
        except Exception as e:
            print(f"[backend] POST {path} error: {e}", flush=True)
            self._send_json(500, {"error": str(e)})


def main():
    print(f"[backend] Starting Zvuk Desktop API on http://127.0.0.1:{PORT}", flush=True)
    try:
        init_client()
        print(f"[backend] Authorized! Liked tracks indexed: {len(LIKED_IDS)}", flush=True)
    except Exception as e:
        print(f"[backend] Init warning: {e}", flush=True)

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
