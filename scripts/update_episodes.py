"""Robot de Chingoneando: agrega solos los episodios nuevos a episodes.json.

Lee el feed de Spotify (anchor.fm) y el feed de YouTube del canal.
Si encuentra un episodio con número que todavía no está en la lista,
lo agrega con título, invitado, fecha, categoría, resumen, link de Spotify,
link directo de YouTube y miniatura de YouTube.
"""
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

RSS = "https://anchor.fm/s/e35533fc/podcast/rss"
YT_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id=UCUqvPxCuhPrFIJ1tE3WLRNg"
FILE = Path(__file__).resolve().parent.parent / "episodes.json"
TMM_FILE = Path(__file__).resolve().parent.parent / "tmm.json"
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
MEDIA = "{http://search.yahoo.com/mrss/}"
TMM_RE = re.compile(r"(2|two|dos)\s*minut[eo]s?\s*monday", re.I)

# Palabras que deciden la categoría (se revisan en este orden).
CATS = [
    ("enigmas", ["enigma", "misterio", "monstruo", "paranormal", "leyenda", "fantasma", "mitolog", "alien", "extraterrestre", "conspira", "cuántic"]),
    ("migra", ["migra", "inmigra", "emigra", "dejar tu país", "canadá sin", "extranjero", "lejos de casa", "papeles", "visa"]),
    ("emprender", ["emprend", "negocio", "marca personal", "viral", "ventas", "empresa", "taquería", "barber"]),
    ("cultura", ["música", "musica", "fútbol", "futbol", "mundial", "cultura", "tradici", "maya", "rap", "arte", "comedia", "salsa", "cine"]),
    ("mente", []),  # por defecto
]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 chingoneando-bot"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def summary(desc, limit=200):
    text = clean(desc)
    out = ""
    for s in re.split(r"(?<=[.!?])\s+", text):
        if out and len(out) + len(s) + 1 > limit:
            break
        out = (out + " " + s).strip()
        if len(out) >= 90:
            break
    if len(out) > limit:
        out = out[:limit].rsplit(" ", 1)[0] + "…"
    return out


def category(text):
    t = text.lower()
    for cat, words in CATS:
        if any(w in t for w in words):
            return cat
    return "mente"


def youtube_map():
    """número de episodio -> (link, miniatura), solo videos largos con '#N' en el título."""
    found = {}
    try:
        root = ET.fromstring(get(YT_FEED))
    except Exception as e:  # si YouTube falla, seguimos sin video
        print("YouTube feed no disponible:", e)
        return found
    for entry in root.findall(f"{ATOM}entry"):
        title = entry.findtext(f"{ATOM}title") or ""
        vid = entry.findtext(f"{YT}videoId")
        link = entry.find(f"{ATOM}link").get("href", "")
        if not vid or "/shorts/" in link or "#podcastclips" in title.lower() or "#shorts" in title.lower():
            continue
        m = re.search(r"#\s?(\d{2,3})\b", title)
        if m and int(m.group(1)) not in found:
            found[int(m.group(1))] = (f"https://www.youtube.com/watch?v={vid}", f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg")
    return found


def update_tmm():
    """Two Minutes Monday: videos completos (no Shorts) con '2 Minutes Monday' en el título."""
    from datetime import datetime, timedelta
    try:
        root = ET.fromstring(get(YT_FEED))
    except Exception as e:
        print("YouTube feed no disponible (TMM):", e)
        return
    items = json.loads(TMM_FILE.read_text(encoding="utf8")) if TMM_FILE.exists() else []
    known = {i["yt"].split("v=")[-1]: i for i in items}
    found = []
    for entry in root.findall(f"{ATOM}entry"):
        title = entry.findtext(f"{ATOM}title") or ""
        vid = entry.findtext(f"{YT}videoId")
        link = entry.find(f"{ATOM}link").get("href", "")
        if not vid or "/shorts/" in link or not TMM_RE.search(title):
            continue
        pub = datetime.fromisoformat((entry.findtext(f"{ATOM}published") or "").replace("Z", "+00:00"))
        date = (pub - timedelta(hours=5)).strftime("%Y-%m-%d")  # hora de Toronto
        group = entry.find(f"{MEDIA}group")
        desc = group.findtext(f"{MEDIA}description") if group is not None else ""
        found.append((pub, vid, title, date, desc))
    changed = False
    for pub, vid, title, date, desc in sorted(found):
        clean_title = re.sub(r"\s*[|\-–]\s*(2|two|dos)\s*minut[eo]s?\s*monday.*$", "", title, flags=re.I).strip()
        clean_title = re.sub(r"#\S+", "", clean_title).strip() or title
        if vid in known:
            it = known[vid]
            if not it.get("sum") and desc:
                it["sum"] = summary(desc, 260)
                changed = True
            continue
        n = max([i["n"] for i in items], default=0) + 1
        it = {"n": n, "title": clean_title, "date": date,
              "yt": f"https://www.youtube.com/watch?v={vid}",
              "thumb": f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
              "sum": summary(desc, 260) if desc else ""}
        items.append(it); known[vid] = it; changed = True
        print(f"2 Minutes Monday #{n}: {clean_title}")
    if changed:
        items.sort(key=lambda i: i["n"], reverse=True)
        TMM_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    else:
        print("Two Minutes Monday sin cambios.")


def main():
    update_tmm()
    eps = json.loads(FILE.read_text(encoding="utf8"))
    have = {e["n"]: e for e in eps}
    newest = max(have) if have else 0  # solo se agregan episodios más nuevos que este
    root = ET.fromstring(get(RSS))
    yt = youtube_map()
    changed = False

    for item in root.iter("item"):
        num = item.findtext(f"{ITUNES}episode")
        title = clean(item.findtext("title"))
        if not num:
            m = re.match(r"#\s?(\d+)", title)
            num = m.group(1) if m else None
        if not num:
            continue
        n = int(num)

        if n in have:
            # Si ya existe pero le falta el video, lo completamos cuando YouTube lo tenga.
            e = have[n]
            if n in yt and not e.get("yt"):
                e["yt"] = yt[n][0]
                if not e.get("thumb"):
                    e["thumb"] = yt[n][1]
                changed = True
                print(f"#{n}: agregado link de YouTube")
            continue
        if n <= newest:
            continue  # episodio viejo que no está en la página: se deja fuera a propósito

        name = re.sub(r"^#\s?\d+\s*[-–:|]?\s*", "", title)
        parts = [p.strip() for p in name.split("|")]
        ep_title = parts[0]
        guest = parts[1] if len(parts) > 1 else "Eric con C"
        desc = item.findtext("description") or item.findtext(f"{ITUNES}summary") or ""
        date = parsedate_to_datetime(item.findtext("pubDate")).strftime("%Y-%m-%d")
        new = {
            "n": n,
            "title": ep_title,
            "guest": guest,
            "date": date,
            "cat": category(f"{name} {clean(desc)}"),
            "sum": summary(desc),
            "spotify": (item.findtext("link") or "").strip(),
            "yt": yt.get(n, ("", ""))[0],
            "thumb": yt.get(n, ("", ""))[1],
        }
        eps.append(new)
        have[n] = new
        changed = True
        print(f"#{n} nuevo: {ep_title} ({guest}) [{new['cat']}]")

    if changed:
        eps.sort(key=lambda e: e["n"], reverse=True)
        FILE.write_text(json.dumps(eps, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    else:
        print("Sin episodios nuevos.")


if __name__ == "__main__":
    main()
