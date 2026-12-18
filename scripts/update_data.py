#!/usr/bin/env python3
"""eKhaya Area Hub data updater.

Runs on a schedule (GitHub Actions, see .github/workflows/update-data.yml).
For every area in areas.json it collects:
  - news headlines from Google News RSS (headline, source, date, link only)
  - research records from OpenAlex
  - a 7-day weather forecast from Open-Meteo
and writes data/<area id>.json, which the app reads from its own website.
This avoids the browser limits that stop a web page reading news feeds directly.

Only the Python standard library is used, so nothing needs installing.
"""
import email.utils
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UA = "Mozilla/5.0 (compatible; eKhayaAreaHub/2.0; +https://github.com)"
PAUSE = 3          # seconds between calls, to stay polite to each service
KEEP_DAYS = 60     # drop headlines older than this
MAX_NEWS = 150
MAX_RESEARCH = 60


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


# ---------------- news ----------------
def parse_rss(xml_bytes, query, area_name):
    items = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)].strip()
        elif not source and " - " in title:
            title, source = title.rsplit(" - ", 1)
        date = ""
        pub = it.findtext("pubDate")
        if pub:
            try:
                date = email.utils.parsedate_to_datetime(pub).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                date = ""
        if title and link.startswith(("http://", "https://")):
            items.append({"title": title, "url": link, "source": source, "date": date,
                          "kind": "News", "query": query, "area": area_name})
    return items


def fetch_news(area):
    found, errors = [], []
    for q in area.get("news", []):
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": '"%s"' % q, "hl": "en-ZW", "gl": "ZW", "ceid": "ZW:en"})
        try:
            found += parse_rss(get(url), q, area["name"])
        except Exception as e:  # keep going; old headlines are kept below
            errors.append("news '%s': %s" % (q, e))
        time.sleep(PAUSE)
    return found, errors


def merge_news(old, new):
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    seen, out = set(), []
    for it in new + old:
        key = norm(it.get("title"))
        if not key or key in seen:
            continue
        try:
            if it.get("date") and datetime.strptime(it["date"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) < cutoff:
                continue
        except ValueError:
            pass
        seen.add(key)
        out.append(it)
    out.sort(key=lambda x: x.get("date") or "", reverse=True)
    return out[:MAX_NEWS]


# ---------------- research ----------------
def fetch_research(area):
    found, errors, seen = [], [], set()
    for q in area.get("research", []):
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode({
            "filter": "title_and_abstract.search:" + q, "per-page": 25, "sort": "publication_year:desc",
            "select": "id,title,publication_year,doi,primary_location,authorships,cited_by_count,open_access"})
        try:
            data = json.loads(get(url))
            for w in data.get("results", []):
                if not w.get("title") or w["id"] in seen:
                    continue
                seen.add(w["id"])
                loc = (w.get("primary_location") or {}).get("source") or {}
                found.append({
                    "title": w["title"],
                    "url": w.get("doi") or w["id"],
                    "authors": ", ".join(a["author"]["display_name"] for a in (w.get("authorships") or [])[:3]),
                    "venue": loc.get("display_name") or "",
                    "year": w.get("publication_year"),
                    "cited": w.get("cited_by_count") or 0,
                    "open": bool((w.get("open_access") or {}).get("is_oa")),
                    "kind": "Research", "query": q, "area": area["name"]})
        except Exception as e:
            errors.append("research '%s': %s" % (q, e))
        time.sleep(PAUSE)
    found.sort(key=lambda x: (x.get("year") or 0, x.get("cited") or 0), reverse=True)
    return found[:MAX_RESEARCH], errors


# ---------------- weather ----------------
WEATHER_FIELDS = (
    "current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m"
    "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
    "wind_speed_10m_max,sunrise,sunset&timezone=Africa%2FHarare&forecast_days=7")


def fetch_weather(area):
    url = "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&%s" % (area["lat"], area["lon"], WEATHER_FIELDS)
    try:
        return json.loads(get(url)), []
    except Exception as e:
        return None, ["weather: %s" % e]


def main():
    with open(os.path.join(ROOT, "areas.json"), encoding="utf-8") as f:
        areas = json.load(f)["areas"]
    os.makedirs(DATA, exist_ok=True)
    index = []
    for area in areas:
        path = os.path.join(DATA, area["id"] + ".json")
        old = {}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    old = json.load(f)
            except Exception:
                old = {}
        news, e1 = fetch_news(area)
        research, e2 = fetch_research(area)
        weather, e3 = fetch_weather(area)
        out = {
            "area": area["id"],
            "name": area["name"],
            "updated": now_iso(),
            "news": merge_news(old.get("news", []), news),
            "newsUpdated": now_iso() if news else old.get("newsUpdated"),
            "research": research or old.get("research", []),
            "researchUpdated": now_iso() if research else old.get("researchUpdated"),
            "weather": weather or old.get("weather"),
            "weatherUpdated": now_iso() if weather else old.get("weatherUpdated"),
            "errors": e1 + e2 + e3,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        index.append({"id": area["id"], "name": area["name"], "updated": out["updated"],
                      "news": len(out["news"]), "research": len(out["research"]), "errors": len(out["errors"])})
        print("%s: %d headlines, %d research, weather %s, %d problems" % (
            area["name"], len(out["news"]), len(out["research"]), "ok" if weather else "kept old", len(out["errors"])))
        for e in out["errors"]:
            print("   ", e)
    with open(os.path.join(DATA, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": now_iso(), "areas": index}, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
