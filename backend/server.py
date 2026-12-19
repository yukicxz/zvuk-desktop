import json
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
DATA_DIR = os.environ.get("ZVUK_DATA_DIR") or os.path.join(BASE_DIR, "data")
COVERS_DIR = os.path.join(DATA_DIR, "covers")
DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
COVERS_MAP_PATH = os.path.join(DATA_DIR, "covers.json")
DOWNLOADS_INDEX_PATH = os.path.join(DATA_DIR, "downloads.json")
MODELS_DIR = os.path.join(DATA_DIR, "models")
UPDATES_DIR = os.path.join(DATA_DIR, "updates")

os.makedirs(COVERS_DIR, exist_ok=True)
os.makedirs(DOWNLOADS_DIR, exist_ok=True)
os.makedirs(MODELS_DIR, exist_ok=True)
os.makedirs(UPDATES_DIR, exist_ok=True)


def read_package_meta():
    for root in (BASE_DIR, os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        try:
            with open(os.path.join(root, "package.json"), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            continue
    return {"version": "1.0.0", "githubRepo": "yukicxz/zvuk-desktop"}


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
        "name": "qwen2.5-3b-instruct.gguf",
        "size": "1.9 ГБ",
        "desc": "Рекомендуем: лучший баланс скорости, русского языка и знаний о музыке",
        "url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
    },
    {
        "name": "qwen2.5-1.5b-instruct.gguf",
        "size": "1.0 ГБ",
        "desc": "Максимально лёгкая и быстрая, минимум нагрузки на ПК",
        "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
    },
    {
        "name": "qwen2.5-7b-instruct.gguf",
        "size": "4.7 ГБ",
        "desc": "Самая умная и подробная для фактов и сортировки (нужно ~6 ГБ RAM)",
        "url": "https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/main/qwen2.5-7b-instruct-q4_k_m.gguf",
    },
    {
        "name": "gemma-2-2b-it.gguf",
        "size": "1.6 ГБ",
        "desc": "Компактная модель от Google (лёгкая, но по-русски проще Qwen)",
        "url": "https://huggingface.co/bartowski/gemma-2-2b-it-GGUF/resolve/main/gemma-2-2b-it-Q4_K_M.gguf",
    },
]

# Universal vibe playlist keywords (works for any user's playlists across languages!)
VIBE_PLAYLIST_HINTS = {
    "mood:sad": ["sad", "груст", "печал", "депресс", "melanchol", "hate will never win", "aesthetic.", "confused in myself"],
    "mood:dark": ["dark", "мрак", "ноч", "night", "phonk", "фонк", "sesh", "$db$", "s, desu! kills"],
    "mood:nostalgia": ["nostalg", "ностальг", "old", "retro", "ретро", "aesthetic.", "kamakura", "hate will never win"],
    "mood:euphoria": ["euphoria", "эйфор", "happy", "радост", "hyperpop", "kamakura"],
    "mood:dreamy": ["dream", "мечт", "ambient", "lofi", "aesthetic.", "kamakura"],
    "mood:calm": ["calm", "спокой", "chill", "чилл", "relax", "релакс", "aesthetic.", "kamakura"],
    "mood:romantic": ["love", "люб", "романт", "romantic", "aesthetic.", "kamakura", "hate will never win"],
    "mood:aggressive": ["aggr", "агресс", "rage", "gym", "спорт", "hard", "s, desu! kills", "$db$", "sesh"],
    "mood:energetic": ["energy", "энерг", "drive", "драйв", "party", "s, desu! kills", "hyperpop", "$db$"],
    "activity:workout": ["workout", "gym", "спорт", "трен", "зал", "s, desu! kills", "$db$", "sesh"],
    "activity:gaming": ["game", "gaming", "игр", "valorant", "cs", "dota", "s, desu! kills", "hyperpop", "$db$"],
    "activity:party": ["party", "вечер", "туса", "club", "hyperpop", "s, desu! kills"],
    "activity:road": ["road", "car", "дорог", "машин", "drive", "sesh", "$db$", "aesthetic."],
    "activity:walk": ["walk", "прогул", "улиц", "aesthetic.", "sesh", "hate will never win"],
    "activity:chill": ["chill", "чилл", "отдых", "relax", "aesthetic.", "kamakura"],
    "activity:focus": ["focus", "фокус", "work", "работ", "study", "учёб", "aesthetic.", "kamakura"],
    "activity:sleep": ["sleep", "сон", "перед сном", "night", "aesthetic.", "kamakura"],
    "genre:underground": ["phonk", "фонк", "underground", "андеграунд", "sesh", "$db$", "s, desu! kills"],
    "genre:emo": ["emo", "эмо", "cloud", "клауд", "hate will never win", "sesh", "$db$"],
    "genre:hyperpop": ["hyperpop", "гиперпоп", "glitch", "глитч"],
    "genre:jpop": ["japan", "jpop", "j-pop", "anime", "аниме", "япон", "tokyo", "kamakura"],
    "genre:lofi": ["lofi", "lo-fi", "лоуфай", "chill", "aesthetic.", "kamakura"],
    "genre:hiphop": ["rap", "рэп", "hip-hop", "хип-хоп", "trap", "трэп", "$db$", "sesh", "hate will never win"],
    "genre:rock": ["rock", "рок", "post-punk", "пост-панк", "punk", "панк", "hate will never win", "aesthetic."],
    "genre:metal": ["metal", "метал", "hardcore", "хардкор", "s, desu! kills", "$db$"],
    "genre:electronic": ["electro", "электр", "edm", "house", "techno", "dnb", "hyperpop", "s, desu! kills"],
    "genre:pop": ["pop", "поп", "indie", "инди", "kamakura", "hyperpop"],
}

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
    blob = (tr_dict.get("title", "") + " " + tr_dict.get("artists", "")).lower()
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
    obj = {
        "id": tid,
        "title": mc.get("title") or "Без названия",
        "artists": a_names or "Неизвестный исполнитель",
        "artistIds": a_ids,
        "album": rel.get("title", ""),
        "releaseId": str(rel.get("id", "")) if rel.get("id") else "",
        "duration": int(mc.get("duration") or 0),
        "cover": img,
        "hasFlac": bool(mc.get("has_flac", False)),
        "explicit": bool(mc.get("explicit", False)),
        "liked": tid in LIKED_SET,
    }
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
                        "date": str(getattr(rel, "date", "") or "")[:10],
                        "image": r_img,
                    })
        except Exception as e:
            print(f"[backend] recent artists/releases err: {e}", flush=True)

    new_releases.sort(key=lambda x: x.get("date", ""), reverse=True)
    random.shuffle(similar_artists)

    first_artist = recent_artists[0] if recent_artists else None
    second_artist = recent_artists[1] if len(recent_artists) > 1 else None
    daily_mixes = [
        {
            "id": "mix_day",
            "title": "Плейлист дня",
            "subtitle": "Свежий баланс любимых треков и открытий",
            "mode": "balanced",
            "cover": recent_tracks[0]["cover"] if recent_tracks else "",
            "coverTrackId": recent_tracks[0]["id"] if recent_tracks else "",
        },
        {
            "id": "mix_dejavu",
            "title": "Дежавю",
            "subtitle": "Новые треки в твоём вкусе, которых ещё нет в Любимом",
            "mode": "discovery",
            "cover": recent_tracks[1]["cover"] if len(recent_tracks) > 1 else "",
            "coverTrackId": recent_tracks[1]["id"] if len(recent_tracks) > 1 else "",
        },
        {
            "id": "mix_repeat",
            "title": "На повторе",
            "subtitle": "То, что ты слушал и лайкал в последнее время",
            "mode": "repeat",
            "cover": recent_tracks[2]["cover"] if len(recent_tracks) > 2 else "",
            "coverTrackId": recent_tracks[2]["id"] if len(recent_tracks) > 2 else "",
        },
        {
            "id": "mix_forgotten",
            "title": "Забытое любимое",
            "subtitle": "Треки из глубины твоего «Любимого», которые давно не включал",
            "mode": "forgotten",
            "cover": recent_tracks[3]["cover"] if len(recent_tracks) > 3 else "",
            "coverTrackId": recent_tracks[3]["id"] if len(recent_tracks) > 3 else "",
        },
    ]
    if first_artist:
        daily_mixes.append({
            "id": "mix_artist_1",
            "title": f"Похоже на {first_artist['title']}",
            "subtitle": "Волна вокруг твоего недавнего артиста",
            "mode": "balanced",
            "seedArtistId": first_artist["id"],
            "cover": first_artist["image"],
        })
    if second_artist:
        daily_mixes.append({
            "id": "mix_artist_2",
            "title": f"Похоже на {second_artist['title']}",
            "subtitle": "Поток из похожих артистов и треков",
            "mode": "balanced",
            "seedArtistId": second_artist["id"],
            "cover": second_artist["image"],
        })

    mood_waves = [
        {"id": "mw_night", "title": "Ночной чилл", "subtitle": "Спокойные и атмосферные треки", "mood": "calm", "activity": "sleep", "genre": "any"},
        {"id": "mw_drive", "title": "Драйв и энергия", "subtitle": "Бодрый ритм и кач", "mood": "energetic", "activity": "any", "genre": "any"},
        {"id": "mw_sad", "title": "Меланхолия", "subtitle": "Глубокое и грустное настроение", "mood": "sad", "activity": "any", "genre": "any"},
        {"id": "mw_phonk", "title": "Андеграунд и фонк", "subtitle": "Тяжёлый звук из твоей коллекции", "mood": "aggressive", "activity": "gaming", "genre": "underground"},
        {"id": "mw_hyper", "title": "Гиперпоп волна", "subtitle": "Быстрые биты и глитч-вайб", "mood": "any", "activity": "any", "genre": "hyperpop"},
        {"id": "mw_jpop", "title": "Японский вайб", "subtitle": "Аниме, J-Pop и Камакура", "mood": "dreamy", "activity": "any", "genre": "jpop"},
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


def unload_local_llm_if_idle():
    import gc
    global LOCAL_LLM, LOCAL_LLM_NAME
    while True:
        time.sleep(30)
        freed = False
        with LLM_LOCK:
            if LOCAL_LLM is not None and (time.time() - LOCAL_LLM_LAST_USED) > 120:
                LOCAL_LLM = None
                LOCAL_LLM_NAME = ""
                freed = True
        if freed:
            gc.collect()


threading.Thread(target=unload_local_llm_if_idle, daemon=True).start()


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
                LOCAL_LLM = Llama(model_path=fp, n_ctx=1536, n_threads=threads, n_batch=256, n_gpu_layers=-1, verbose=False)
            except Exception:
                LOCAL_LLM = Llama(model_path=fp, n_ctx=1536, n_threads=threads, n_batch=256, n_gpu_layers=0, verbose=False)
            LOCAL_LLM_NAME = fp
        LOCAL_LLM_LAST_USED = time.time()
        kwargs = {
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "repeat_penalty": 1.14,
        }
        if stop:
            kwargs["stop"] = stop
        res = LOCAL_LLM.create_chat_completion(**kwargs)
        LOCAL_LLM_LAST_USED = time.time()
        return ((res.get("choices") or [{}])[0].get("message") or {}).get("content", "")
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
    OLLAMA_PULL_STATE.update({"active": True, "kind": "pull", "model": model_name, "percent": 0, "status": "Подключаюсь к HuggingFace...", "completedMb": 0, "totalMb": 0, "error": ""})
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


def call_local_llm_facts(artist_name, bio, top_tracks, releases, related_names, exclude_texts=None):
    excl_list = [str(x).strip() for x in (exclude_texts or []) if x]
    excl_note = f" Не повторяй: {'; '.join(x[:45] for x in excl_list[:3])}." if excl_list else ""
    prompt = (
        f"Напиши ровно 2 коротких интересных факта на русском про артиста «{artist_name}» "
        f"(по 1 предложению на строку, формат: 1. ... и 2. ...). "
        f"Опирайся только на данные ниже, без фразы 'Знаете ли вы'.{excl_note}\n"
        f"Био: {bio[:240] if bio else '-'}\n"
        f"Треки: {', '.join(top_tracks[:4])}\n"
        f"Релизы: {', '.join(releases[:4])}\n"
        f"Похожие: {', '.join(related_names[:3])}"
    )
    content = call_ai_text(prompt, timeout=40, max_tokens=150, temperature=0.45)
    if not content:
        return []
    excl_norm = {re.sub(r"\W+", "", x.lower())[:36] for x in excl_list}
    out = []
    # Support both numbered lines ("1. ...") AND JSON if cloud LLM replies in JSON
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
            if len(ln) >= 20:
                raw_lines.append(ln)
    for t in raw_lines:
        t = re.sub(r"^(знаете\s+ли\s+вы,?\s*что\s*)", "", t, flags=re.I).strip()
        if len(t) < 18:
            continue
        norm = re.sub(r"\W+", "", t.lower())[:36]
        if norm in excl_norm:
            continue
        excl_norm.add(norm)
        t = t[0].upper() + t[1:]
        t_low = t.lower()
        mention_track = next((tn for tn in top_tracks if tn and tn.lower() in t_low), "")
        mention_artist = next((rn for rn in related_names if rn and rn.lower() in t_low), "")
        out.append({"text": t, "mentionTrack": mention_track, "mentionArtist": mention_artist})
        if len(out) >= 3:
            break
    return out


def fetch_youtube_clips(artist_name, limit=8):
    import urllib.parse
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
        clips = []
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
                clips.append({"videoId": vid, "title": title, "channel": chan, "duration": dur, "thumb": thumb, "thumbnail": thumb, "url": f"https://www.youtube.com/watch?v={vid}"})
                if len(clips) >= limit:
                    return clips
        return clips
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
        "album": tr.release.title if tr.release else "",
        "releaseId": str(tr.release.id) if (tr.release and tr.release.id) else "",
        "releaseDate": rel_date,
        "duration": int(tr.duration or 0),
        "cover": cover,
        "hasFlac": bool(getattr(tr, "has_flac", False)),
        "explicit": bool(getattr(tr, "explicit", False)),
        "liked": tid in LIKED_SET,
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
    missing = [tid for tid in str_ids if tid not in TRACK_CACHE]
    if len(missing) > 50:
        from concurrent.futures import ThreadPoolExecutor
        batches = [missing[i : i + 50] for i in range(0, len(missing), 50)]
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


def mine_instant_more_facts(ar, pop_tracks, rels, related, existing):
    excl_norm = {re.sub(r"\W+", "", str(x).lower())[:34] for x in (existing or []) if x}
    candidates = []

    def _add(text, source, action=None):
        t = (text or "").strip()
        t = re.sub(r"^(знаете\s+ли\s+вы,?\s*что\s*)", "", t, flags=re.I).strip()
        if len(t) < 22:
            return
        norm = re.sub(r"\W+", "", t.lower())[:34]
        if norm in excl_norm:
            return
        excl_norm.add(norm)
        t = t[0].upper() + t[1:]
        candidates.append({"text": t, "source": source, "action": action})

    bio = (getattr(ar, "description", "") or "").strip()
    if bio:
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", bio) if len(s.strip()) > 32]
        for s in sents[2:10]:
            _add(s, "Биография · Звук")

    # Extended Wikipedia sentences (RU + EN)
    wiki_txt = fetch_wiki_summary(ar.title)
    if wiki_txt:
        wsents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", wiki_txt) if len(s.strip()) > 32]
        for s in wsents[:8]:
            _add(s, "Wikipedia")

    # Rich discography & collaboration facts with interactive buttons
    if rels:
        years = sorted(set(r.get("date", "") for r in rels if r.get("date", "").isdigit()))
        if len(years) >= 2:
            oldest = next((r for r in reversed(rels) if r.get("date") == years[0]), rels[-1])
            _add(
                f"Дискография {ar.title} в Звуке охватывает период с {years[0]} по {years[-1]} год — всего доступно {len(rels)} релизов.",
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
            f"Один из самых свежих релизов {ar.title} — «{newest['title']}»" + (f" ({newest['date']} г.)." if newest.get("date") else "."),
            "Свежий релиз",
            {"type": "open_release", "label": f"Открыть «{newest['title']}»", "id": newest["id"]},
        )

    if pop_tracks:
        collabs = [t for t in pop_tracks if "," in (t.get("artists") or "")]
        if collabs:
            ct = collabs[0]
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
                f"{pct}% популярных треков {ar.title} доступны в HiFi FLAC; самый продолжительный хит — «{longest['title']}» ({(longest.get('duration') or 0) // 60}:{(longest.get('duration') or 0) % 60:02d}).",
                "HiFi · Звук",
                {"type": "play_track", "label": f"▶ Включить «{longest['title']}»", "track": longest},
            )
        if len(pop_tracks) >= 3:
            pick = random.choice(pop_tracks[1:min(10, len(pop_tracks))])
            _add(
                f"Трек «{pick['title']}» стабильно держится в топе прослушиваний {ar.title} — отличный старт для персональной волны.",
                "Хит артиста",
                {"type": "wave_track", "label": f"◉ Волна по «{pick['title']}»", "id": pick["id"], "title": pick["title"]},
            )

    if related:
        ra = random.choice(related[:min(6, len(related))])
        _add(
            f"По звучанию и аудитории к {ar.title} особенно близок {ra['title']} — слушатели часто объединяют их в одних плейлистах.",
            "Похожий вайб",
            {"type": "open_artist", "label": f"Перейти к {ra['title']}", "id": ra["id"]},
        )

    return candidates[:3]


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


def parse_prompt_to_wave_params(prompt_text):
    p = (prompt_text or "").strip().lower()
    mood, activity, genre, language, mode = "any", "any", "any", "any", "balanced"
    valid_moods = {"any", "energetic", "calm", "sad", "dark", "romantic", "aggressive", "dreamy", "euphoria", "nostalgia"}
    valid_acts = {"any", "workout", "road", "walk", "focus", "chill", "party", "sleep", "gaming"}
    valid_genres = {"any", "underground", "emo", "hyperpop", "jpop", "lofi", "hiphop", "rock", "metal", "electronic", "pop"}
    valid_langs = {"any", "russian", "foreign", "japanese", "instrumental"}
    valid_modes = {"balanced", "discovery", "familiar", "recent_added", "forgotten"}

    # Fast built-in Russian/English intent pass first (0.1 ms — avoids 20s CPU wait on clear prompts!)
    if any(w in p for w in ("валорант", "valorant", "кс", "cs2", "csgo", "дота", "dota", "катка", "игр", "гейм", "кибер", "шутер", "апекс", "фортнайт")):
        activity, mood, genre = "gaming", "aggressive", "underground"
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
        mood, mode = "nostalgia", "forgotten"

    if any(w in p for w in ("фонк", "phonk", "андеграунд", "underground", "мемфис", "memphis")):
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
    elif any(w in p for w in ("электро", "техно", "драм", "днб", "dnb", "edm", "брейккор")):
        genre = "electronic"
    elif any(w in p for w in ("рэп", "хип-хоп", "хипхоп", "трэп", "rap", "trap")):
        genre = "hiphop"
    elif any(w in p for w in ("поп", "инди", "pop", "indie")):
        genre = "pop"

    if any(w in p for w in ("русск", "на русском", "ру ", "отечеств")):
        language = "russian"
    elif any(w in p for w in ("англ", "иностран", "зарубеж", "english")):
        language = "foreign"
    elif any(w in p for w in ("без слов", "инструментал", "бит", "instrumental")):
        language = "instrumental"

    if any(w in p for w in ("нов", "открыт", "свеж", "незнаком")):
        mode = "discovery"
    elif any(w in p for w in ("любим", "знаком", "мое", "моё")):
        mode = "familiar"

    # If the prompt is creative/free-form (not fully captured by fast rules) OR cloud AI is configured, ask AI!
    cfg_p = (load_config().get("aiProvider") or "builtin").lower()
    matched_signals = sum(1 for v in (mood, activity, genre, language) if v != "any")
    need_llm = bool(p and get_active_ai_label() and (cfg_p in ("gemini", "openai") or matched_signals == 0))
    if need_llm:
        sys_p = (
            f'Music wave for "{prompt_text}". Reply ONLY JSON:\n'
            '{"mood":"any|energetic|calm|sad|dark|romantic|aggressive|dreamy|nostalgia",'
            '"activity":"any|workout|road|walk|focus|chill|party|sleep|gaming",'
            '"genre":"any|underground|emo|hyperpop|jpop|lofi|hiphop|rock|metal|electronic|pop",'
            '"language":"any|russian|foreign|japanese|instrumental",'
            '"mode":"balanced|discovery|familiar|recent_added"}'
        )
        txt = call_ai_text(sys_p, timeout=25, max_tokens=60, temperature=0.1, stop=["}"])
        if txt:
            if "{" in txt and "}" not in txt:
                txt = txt + "}"
            try:
                m = re.search(r"\{.*?\}", txt, re.S)
                if m:
                    obj = json.loads(m.group(0))
                    m_mode = obj.get("mode", mode)
                    m_mood = obj.get("mood", mood)
                    m_act = obj.get("activity", activity)
                    m_gen = obj.get("genre", genre)
                    m_lang = obj.get("language", language)
                    return (
                        m_mode if m_mode in valid_modes else mode,
                        m_mood if m_mood in valid_moods else mood,
                        m_act if m_act in valid_acts else activity,
                        m_gen if m_gen in valid_genres else genre,
                        m_lang if m_lang in valid_langs else language,
                        True,
                    )
            except Exception:
                pass

    return mode, mood, activity, genre, language, False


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
        recs = get_home_recommendations()
        pool = [t["id"] for t in recs.get("recentTracks", []) if t["id"] not in exclude]
        random.shuffle(pool)
        if len(pool) >= count:
            return fetch_tracks_by_ids(pool[:count])
        seed_pool_ids = pool + LIKED_IDS[:25]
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

    # Special "Только треки артиста" mode: 100% tracks by this artist only!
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

    # 1. Pick seed pool based on playlist, mood, activity, or genre
    if mode == "playlist" and playlist_id:
        pl = c.get_playlist(str(playlist_id))
        if pl and pl.tracks:
            seed_pool_ids = [str(t.id) for t in pl.tracks]
    elif not seed_pool_ids:
        # Check if mood/activity/genre matches one of user's own playlists for personalized vibe!
        hint_keys = []
        if genre and genre != "any":
            hint_keys.append(f"genre:{genre}")
        if mood and mood != "any":
            hint_keys.append(f"mood:{mood}")
        if activity and activity != "any":
            hint_keys.append(f"activity:{activity}")

        matched_pl_tracks = []
        for hk in hint_keys:
            for hint_substr in VIBE_PLAYLIST_HINTS.get(hk, []):
                for pl_title, (_pid, tids) in USER_PLAYLIST_CACHE.items():
                    if hint_substr in pl_title:
                        matched_pl_tracks.extend(tids)

        if matched_pl_tracks:
            seed_pool_ids = list(dict.fromkeys(matched_pl_tracks))
        else:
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
        (["груст", "sad", "hate", "печал", "melanchol", "confused"], {"label": "печаль", "mood": "sad"}),
        (["рэп", "rap", "hip-hop", "хип-хоп", "trap", "$db$", "sesh"], {"label": "хип-хоп", "genre": "hiphop"}),
        (["фонк", "phonk", "андеграунд", "underground", "kill", "sesh", "$db$"], {"label": "андеграунд", "genre": "underground"}),
        (["эмо", "emo", "cloud", "lil peep", "hate"], {"label": "эмо-рэп", "genre": "emo"}),
        (["япон", "japan", "kamakura", "anime", "аниме", "tokyo"], {"label": "японский вайб", "language": "japanese", "genre": "jpop"}),
        (["гиперпоп", "hyperpop", "glitch", "глитч"], {"label": "гиперпоп", "genre": "hyperpop"}),
        (["ноч", "night", "dark", "мрак"], {"label": "ночной вайб", "mood": "dark"}),
        (["чилл", "chill", "aesthetic", "lofi", "спокой"], {"label": "чилл", "activity": "chill", "mood": "calm"}),
        (["рок", "rock", "punk", "панк"], {"label": "рок", "genre": "rock"}),
        (["спорт", "gym", "workout", "энерг"], {"label": "драйв", "mood": "energetic", "activity": "workout"}),
    ]
    for kws, tag_obj in rules:
        if any(k in low for k in kws) and tag_obj["label"] not in seen:
            seen.add(tag_obj["label"])
            tags.append(tag_obj)
    if tracks and len(tags) < 3:
        sample = " ".join((t.get("artists", "") + " " + t.get("title", "")) for t in tracks[:15]).lower()
        if any(w in sample for w in ("$uicideboy$", "bones", "freddie", "ghostemane", "shakewell", "pouya")) and "андеграунд" not in seen:
            seen.add("андеграунд"); tags.append({"label": "андеграунд", "genre": "underground"})
        if any(w in sample for w in ("lil peep", "xxxtentacion", "lil tracy", "juice")) and "эмо-рэп" not in seen:
            seen.add("эмо-рэп"); tags.append({"label": "эмо-рэп", "genre": "emo", "mood": "sad"})
        if any(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", t.get("title", "")) for t in tracks[:15]) and "японский вайб" not in seen:
            seen.add("японский вайб"); tags.append({"label": "японский вайб", "language": "japanese"})
        if any(re.search(r"[а-яА-ЯёЁ]", t.get("title", "")) for t in tracks[:15]) and "русский" not in seen:
            seen.add("русский"); tags.append({"label": "русский", "language": "russian"})
    if not tags:
        tags = [{"label": "подборка", "mode": "balanced"}, {"label": "по вкусу", "mode": "familiar"}]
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
            self._send_json(200, load_config())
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
                tracks = []
                seen = set()
                latest_ts = ""
                for entry in hist:
                    if not latest_ts and isinstance(entry, dict) and entry.get("last_listening_dttm"):
                        latest_ts = str(entry.get("last_listening_dttm"))
                    mc = entry.get("media_content") if isinstance(entry, dict) else None
                    if not mc or not mc.get("id"):
                        continue
                    tr_obj = serialize_history_track(mc)
                    if tr_obj and tr_obj["id"] not in seen:
                        seen.add(tr_obj["id"])
                        tracks.append(tr_obj)
                self._send_json(200, {"latestTimestamp": latest_ts, "tracks": tracks[:50]})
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
                self._send_json(200, {
                    "id": pid,
                    "title": pl_title,
                    "total": len(tids),
                    "offset": offset,
                    "cover": cover,
                    "hasCustomCover": bool(custom),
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
                    self._send_json(200, {"tracks": [], "artists": [], "releases": [], "playlists": []})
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
                tracks = [serialize_track(tr) for tr in ((res.tracks.items if res and res.tracks else []) or [])]
                artists = []
                for ar in ((res.artists.items if res and res.artists else []) or [])[:8]:
                    img = ""
                    try:
                        if ar.image:
                            img = ar.image.get_url(300, 300)
                    except Exception:
                        pass
                    artists.append({"id": str(ar.id), "title": ar.title, "image": img})
                releases = []
                for rel in ((res.releases.items if res and res.releases else []) or [])[:8]:
                    img = ""
                    try:
                        if rel.image:
                            img = rel.image.get_url(300, 300)
                    except Exception:
                        pass
                    r_art = ", ".join(a.title for a in (rel.artists or []))
                    releases.append({"id": str(rel.id), "title": rel.title, "artists": r_art, "image": img})
                playlists = []
                for pl in ((res.playlists.items if res and res.playlists else []) or [])[:10]:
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
                s_payload = {"tracks": tracks, "artists": artists, "releases": releases, "playlists": playlists}
                if len(SEARCH_CACHE) > 30:
                    SEARCH_CACHE.pop(next(iter(SEARCH_CACHE)), None)
                SEARCH_CACHE[qk] = (time.time(), s_payload)
                self._send_json(200, s_payload)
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
                            facts = build_artist_facts(full_ar, pop_t, rels, related_artists)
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
                    "artistImage": ar_img,
                    "artistBio": ar_bio,
                    "artistLiked": ar_id in LIKED_ARTIST_SET,
                    "similarTracks": similar_tracks,
                    "relatedArtists": related_artists,
                    "facts": combined_facts,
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
            token_changed = "token" in body and body["token"] != cfg.get("token")
            for k in ("token", "quality", "volume", "discordRpc", "discordClientId", "minimizeToTray", "eq", "localLlmUrl", "localLlmModel", "aiProvider", "aiApiKey", "theme", "crossfadeSec", "githubRepo", "autoDownloadUpdates"):
                if k in body:
                    cfg[k] = body[k]
            save_config(cfg)
            if token_changed:
                try:
                    init_client(cfg["token"])
                except Exception as e:
                    self._send_json(400, {"error": f"Invalid token: {e}"})
                    return
            self._send_json(200, {"ok": True, "config": cfg})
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
                ars = c.get_artists([a1, a2], with_popular_tracks=True, tracks_limit=40) or []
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
                # Strictly interleave tracks from ONLY these 2 artists!
                b1 = [str(t.id) for t in (getattr(ar1, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET] if ar1 else []
                b2 = [str(t.id) for t in (getattr(ar2, "popular_tracks", None) or []) if str(t.id) not in HIDDEN_SET] if ar2 else []
                random.shuffle(b1)
                random.shuffle(b2)
                tids = []
                seen_s = set()
                for i in range(max(len(b1), len(b2))):
                    if i < len(b1) and b1[i] not in seen_s:
                        seen_s.add(b1[i]); tids.append(b1[i])
                    if i < len(b2) and b2[i] not in seen_s:
                        seen_s.add(b2[i]); tids.append(b2[i])
                tracks = fetch_tracks_by_ids(tids[:45])
                mix_id = f"synth_{a1}_{a2}"
                res_obj = {
                    "id": mix_id,
                    "title": title,
                    "subtitle": "Только треки двух выбранных артистов · можно запустить как волну",
                    "cover": cover1 or (tracks[0].get("cover", "") if tracks else ""),
                    "cover2": cover2,
                    "artistIds": [a1, a2],
                    "tracks": tracks,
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
                    excl_n = {re.sub(r"\W+", "", str(x).lower())[:34] for x in existing if x}
                    fresh_ai = [f for f in pref if re.sub(r"\W+", "", f["text"].lower())[:34] not in excl_n]
                    FACTS_PREFETCH_CACHE[aid] = []
                    if fresh_ai:
                        self._send_json(200, {"facts": fresh_ai[:3]})
                        return

                ar = c.get_artist(aid, with_description=True, with_popular_tracks=True, tracks_limit=15, with_releases=True, releases_limit=20, with_related_artists=True, related_artists_limit=8)
                if not ar:
                    self._send_json(404, {"error": "Artist not found"})
                    return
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

                # 2. Fast Wiki + Zvuk discography facts (< 0.8s!) + silent background AI prefetch for next click!
                instant_facts = mine_instant_more_facts(ar, pop_tracks, rels, related, existing)
                if instant_facts:
                    threading.Thread(
                        target=bg_prefetch_artist_facts,
                        args=(aid, ar.title, getattr(ar, "description", "") or "", pop_tracks, rels, related, existing + [f["text"] for f in instant_facts]),
                        daemon=True,
                    ).start()
                    self._send_json(200, {"facts": instant_facts})
                    return

                # 3. Fallback to live AI generation once all instant Wiki/catalog facts are shown
                model_lbl = get_active_ai_label() or "ИИ"
                llm_items = call_local_llm_facts(
                    ar.title, getattr(ar, "description", "") or "",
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
                mode, mood, activity, genre, language, ai_parsed = parse_prompt_to_wave_params(prompt_text)
                p_low = prompt_text.lower()
                # Specific catalog query blending for explicit requests like anime openings, JP vibe, instrumental
                direct_tracks = []
                if any(w in p_low for w in ("опенинг", "opening", "ост ", " ost", "аниме")):
                    anime_artists = ["YOASOBI", "LiSA", "Eve", "TK from Ling tosite sigure", "Kenshi Yonezu", "Ado", "Creepy Nuts", "KANA-BOON"]
                    random.shuffle(anime_artists)
                    for aname in anime_artists[:4]:
                        try:
                            sres = c.search(aname, limit=8, tracks=True, artists=False, releases=False, playlists=False, podcasts=False, episodes=False, profiles=False, books=False)
                            for t in ((sres.tracks.items if sres and sres.tracks else []) or []):
                                tr_s = serialize_track(t)
                                if tr_s["id"] not in HIDDEN_SET and "brainrot" not in tr_s["title"].lower() and "cover" not in tr_s["title"].lower():
                                    direct_tracks.append(tr_s)
                        except Exception:
                            pass
                elif language == "instrumental" or any(w in p_low for w in ("без слов", "инструментал", "instrumental")):
                    for iq in ("lofi instrumental", "chill beats instrumental", "ambient instrumental"):
                        try:
                            sres = c.search(iq, limit=12, tracks=True, artists=False, releases=False, playlists=False, podcasts=False, episodes=False, profiles=False, books=False)
                            for t in ((sres.tracks.items if sres and sres.tracks else []) or []):
                                tr_s = serialize_track(t)
                                if tr_s["id"] not in HIDDEN_SET:
                                    direct_tracks.append(tr_s)
                        except Exception:
                            pass
                elif genre == "jpop" or language == "japanese":
                    if not USER_PLAYLIST_CACHE:
                        refresh_playlist_cache()
                    jp_ids = []
                    for ptitle, (_pid, ptids) in USER_PLAYLIST_CACHE.items():
                        if any(k in ptitle for k in ("kamakura", "jp", "japan", "anime", "япон")):
                            jp_ids.extend(ptids)
                    if jp_ids:
                        random.shuffle(jp_ids)
                        direct_tracks = fetch_tracks_by_ids(jp_ids[:20])

                if len(direct_tracks) >= 12:
                    random.shuffle(direct_tracks)
                    tracks = direct_tracks[: int(body.get("count", 25))]
                else:
                    wave_tracks = build_wave(
                        mode=mode,
                        mood=mood,
                        activity=activity,
                        genre=genre,
                        language=language,
                        exclude_ids=body.get("excludeIds", []),
                        count=int(body.get("count", 25)),
                    )
                    seen_p = set(t["id"] for t in direct_tracks)
                    tracks = direct_tracks + [t for t in wave_tracks if t["id"] not in seen_p]
                    tracks = tracks[: int(body.get("count", 25))]
                ai_used = get_active_ai_label() if ai_parsed else ""
                self._send_json(200, {
                    "prompt": prompt_text,
                    "aiModel": ai_used,
                    "params": {"mode": mode, "mood": mood, "activity": activity, "genre": genre, "language": language},
                    "tracks": tracks,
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
                ok = c.update_playlist(pid, new_ids)
                PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": bool(ok), "count": len(new_ids)})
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

                # Try active AI engine (in-process GGUF / Gemini / OpenAI) for vibe/flow sorting (<= 45 tracks)
                ordered_ids = None
                ai_used_sort = False
                active_ai_lbl = get_active_ai_label()
                if active_ai_lbl and len(tracks) <= 45:
                    listing = "\n".join(f"{t['id']}: {t['artists']} - {t['title']}" for t in tracks)
                    prompt = (
                        "Отсортируй этот плейлист по вайбу, инструменталу и плавности переходов от трека к треку "
                        "(мягкое начало -> нарастание -> пик -> спокойный финал). "
                        "Верни СТРОГО JSON-массив всех track_id без пояснений.\n" + listing
                    )
                    try:
                        txt = call_ai_text(prompt, timeout=35, max_tokens=480, temperature=0.2)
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

                # Built-in Sonic Flow algorithm: smooth transitions by mood keywords, album/era continuity & duration
                if not ordered_ids:
                    dark_kw = ("sleep", "night", "dark", "shadow", "dead", "rain", "sad", "tears", "lonely", "ghost", "rest", "slow", "interlude", "outro")
                    hype_kw = ("kill", "murder", "blood", "hell", "rage", "riot", "war", "die", "fuck", "shit", "storm", "burn", "hard", "phonk", "speed")
                    def vibe_score(t):
                        blob = (t.get("title", "") + " " + t.get("album", "")).lower()
                        s = 50
                        if any(w in blob for w in dark_kw):
                            s -= 25
                        if any(w in blob for w in hype_kw):
                            s += 25
                        dur = t.get("duration") or 150
                        if dur < 115:
                            s += 10
                        elif dur > 210:
                            s -= 10
                        return s

                    scored = sorted(tracks, key=lambda t: (vibe_score(t), t.get("releaseDate", ""), t.get("album", ""), t.get("artists", "")))
                    # Build smooth wave arc (ramp up -> peak -> cool down)
                    asc = scored[0::2]
                    desc = list(reversed(scored[1::2]))
                    ordered_ids = [t["id"] for t in (asc + desc)]

                c.update_playlist(pid, ordered_ids)
                PLAYLIST_META_CACHE.pop(pid, None)
                self._send_json(200, {"ok": True, "count": len(ordered_ids), "aiUsed": ai_used_sort, "aiModel": active_ai_lbl if ai_used_sort else ""})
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
