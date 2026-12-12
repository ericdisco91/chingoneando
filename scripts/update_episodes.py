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
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"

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


def main():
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
