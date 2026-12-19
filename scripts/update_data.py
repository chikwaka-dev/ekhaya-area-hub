#!/usr/bin/env python3
"""eKhaya Area Hub data updater.

Runs on a schedule (GitHub Actions, see .github/workflows/update-data.yml).
For every area in areas.json it collects:
  - news headlines from Google News RSS (headline, source, date, link only)
  - opportunity headlines (jobs, vacancies, tenders, investment, grants) from Google News RSS
  - health alert headlines (outbreaks, Ministry of Health notices) from Google News RSS
  - research records from OpenAlex
  - a 7-day weather forecast from Open-Meteo
  - once a week, schools, clinics and hospitals from OpenStreetMap (Overpass API)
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
UA = "eKhayaAreaHub/2.1 (+https://github.com/chikwaka-dev/ekhaya-area-hub)"
PAUSE = 3          # seconds between calls, to stay polite to each service
KEEP_DAYS = 60     # drop headlines older than this
MAX_NEWS = 150
MAX_RESEARCH = 60
ALERT_DAYS = 45    # keep opportunity and health headlines this long
PLACES_EVERY_DAYS = 7
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
# Places the owner asked not to name in the hub. Matched against place names, case-insensitive.
HIDE_PLACES = re.compile(r"chindenga", re.I)
OPP_WORDS = '(vacancy OR vacancies OR jobs OR hiring OR tender OR tenders OR investment OR investor OR grant OR funding OR scholarship OR "business opportunity")'
HEALTH_WORDS = '(cholera OR malaria OR typhoid OR measles OR mpox OR anthrax OR outbreak OR "health alert" OR vaccination OR immunisation OR bilharzia)'
NATIONAL_HEALTH = ['"Ministry of Health and Child Care" (outbreak OR cholera OR alert OR measles OR mpox OR typhoid)',
                   'Zimbabwe (cholera OR mpox OR measles OR anthrax OR typhoid) outbreak']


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


def fetch_rss_queries(queries, area_name, label, kind="News", area_obj=None):
    """queries: list of (search text sent to Google News, short label kept with each item)."""
    found, errors = [], []
    for raw, q in queries:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": raw, "hl": "en-ZW", "gl": "ZW", "ceid": "ZW:en"})
        try:
            for it in parse_rss(get(url), q, area_name):
                it["kind"] = kind
                if relevant(it, area_obj or {}, kind):
                    found.append(it)
        except Exception as e:  # keep going; old items are kept below
            errors.append("%s '%s': %s" % (label, q, e))
        time.sleep(PAUSE)
    return found, errors


def fetch_news(area):
    return fetch_rss_queries([('"%s"' % q, q) for q in area.get("news", [])], area["name"], "news", "News", area)


def place_names(area):
    return area.get("alertNames") or area.get("news", [area["name"]])[:2]


def fetch_opps(area):
    qs = [('"%s" %s when:60d' % (n, OPP_WORDS), n) for n in place_names(area)]
    return fetch_rss_queries(qs, area["name"], "opportunities", "Opportunity", area)


def fetch_health(area):
    qs = [('"%s" %s when:60d' % (n, HEALTH_WORDS), n) for n in place_names(area)]
    qs += [(q + " when:30d", "Zimbabwe") for q in NATIONAL_HEALTH]
    return fetch_rss_queries(qs, area["name"], "health", "Health", area)


OPP_RE = re.compile(r"vacanc|\bjobs?\b|hiring|recruit|tender|invest|grant|fund|scholarship|bursar|opportunit|business|entrepreneur|loan|employ|market|project|venture|expo|trade|mining|mine\b", re.I)
HEALTH_RE = re.compile(r"cholera|malaria|typhoid|measles|mpox|anthrax|outbreak|health|vaccin|immunis|bilharzia|disease|clinic|hospital|diarrh|covid|polio|rabies|tuberculosis|\bTB\b|\bHIV\b|epidemic|cases", re.I)
ZIM_RE = re.compile(r"zimbabwe|\bzim\b|harare|bulawayo|mashonaland|matabeleland|manicaland|masvingo|midlands|mutare|gweru|\bMoHCC\b", re.I)
ZIM_SOURCES = re.compile(r"^(the )?(herald|newsday|chronicle|sunday mail|zbc|pindula|zimlive|newzimbabwe|new zimbabwe|263chat|nehanda radio|nehanda|zimeye|bulawayo24|h-metro|manica post|techzim|kubatana|zimbabwe independent|the standard|news ?day)( news| online| live)?$|zimbabwe", re.I)
FOREIGN_RE = re.compile(r"kenya|nairobi|\bruto\b|uganda|tanzania|nigeria|ghana|\bcounty\b|wyoming|texas|michigan|india\b|pakistan|brazil|philippines", re.I)
NOT_OPP_RE = re.compile(r"fraud|court|arrest|scam|jailed|convicted|murder", re.I)
GENERIC_PLACE = re.compile(r"^(primary|secondary|high)?\s*(school|clinic|hospital|pharmacy)$", re.I)


def relevant(it, area, kind):
    """Drop headlines that only matched by accident (another country, a namesake, the wrong topic)."""
    title = it.get("title") or ""
    for term in area.get("exclude", []):
        if term.lower() in title.lower():
            return False
    if kind in ("Opportunity", "Health") and FOREIGN_RE.search(title) and not ZIM_RE.search(title):
        return False
    if kind == "Opportunity":
        return bool(OPP_RE.search(title)) and not NOT_OPP_RE.search(title)
    if kind == "Health":
        if not HEALTH_RE.search(title):
            return False
        if it.get("query") == "Zimbabwe":
            return bool(ZIM_RE.search(title) or ZIM_SOURCES.search((it.get("source") or "").strip()))
    return True


def merge_news(old, new, days=KEEP_DAYS):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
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
    "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code,wind_speed_10m"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
    "wind_speed_10m_max,sunrise,sunset&timezone=Africa%2FHarare&forecast_days=7")


def fetch_weather(area):
    url = "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&%s" % (area["lat"], area["lon"], WEATHER_FIELDS)
    try:
        return json.loads(get(url)), []
    except Exception as e:
        return None, ["weather: %s" % e]


# ---------------- markets ----------------
RATE_URL = "https://open.er-api.com/v6/latest/USD"   # free, no key; asks for a link back to exchangerate-api.com
MARKET_TOPICS = [
    ("maize", ['GMB maize price when:180d', 'Zimbabwe maize producer price when:180d', 'Zimbabwe grain prices when:90d'],
     re.compile(r"maize|grain|\bGMB\b|wheat|soya|sorghum|mealie", re.I)),
    ("tobacco", ['Zimbabwe tobacco prices when:180d', 'TIMB tobacco when:180d'],
     re.compile(r"tobacco|TIMB|auction floor", re.I)),
    ("cattle", ['Zimbabwe cattle prices when:180d', 'Zimbabwe beef prices when:180d', 'Zimbabwe livestock auction when:180d'],
     re.compile(r"cattle|beef|livestock|herd|abattoir|goat", re.I)),
    ("zig", ['ZiG exchange rate when:30d', 'Zimbabwe Gold currency rate when:30d', 'RBZ interbank rate when:30d'],
     re.compile(r"\bZiG\b|\bZWG\b|exchange rate|interbank|Zimbabwe Gold|currency", re.I)),
]


MARKET_ZIM = re.compile(r"\bGMB\b|\bTIMB\b|\bZiG\b|\bZWG\b|\bRBZ\b|Grain Marketing Board", re.I)
MARKET_NOT = re.compile(r"crypto|token|market cap|bitcoin|ZIG Finance|Zignaly|Solana|court|sues|lover|thie(f|ves)|stock theft", re.I)
MARKET_NOT_SRC = re.compile(r"tridge|bleap|binance|traders union|wansom", re.I)
MARKET_NEED = re.compile(r"price|pric|market|GMB|TIMB|deliver|payment|paid|pay\b|harvest|surplus|import|export|auction|sale|sell|season|rate|currency|ZiG|cost|levy|tariff|stock|herd|abattoir", re.I)


def market_ok(it, want):
    t, src = it.get("title") or "", (it.get("source") or "").strip()
    if not want.search(t) or MARKET_NOT.search(t) or MARKET_NOT_SRC.search(src) or not MARKET_NEED.search(t):
        return False
    return bool(ZIM_RE.search(t) or MARKET_ZIM.search(t) or ZIM_SOURCES.search(src) or re.search(r"\.zw$|zim", src, re.I))


def fetch_markets(old):
    out = {"updated": now_iso(), "news": {}, "rate": old.get("rate"), "errors": []}
    try:
        j = json.loads(get(RATE_URL))
        zwg = (j.get("rates") or {}).get("ZWG")
        if j.get("result") == "success" and zwg:
            out["rate"] = {"usd_zwg": zwg, "asOf": j.get("time_last_update_utc", ""), "checked": now_iso(),
                           "provider": "ExchangeRate-API", "url": "https://www.exchangerate-api.com"}
    except Exception as e:
        out["errors"].append("rate: %s" % e)
    for key, queries, want in MARKET_TOPICS:
        found, errs = fetch_rss_queries([(q, key) for q in queries], "Zimbabwe", "markets", "Market")
        out["errors"] += errs
        found = [i for i in found if market_ok(i, want)]
        kept = [i for i in (old.get("news") or {}).get(key, []) if market_ok(i, want)]
        out["news"][key] = merge_news(kept, found, 180)[:15]
    return out


# ---------------- places (OpenStreetMap) ----------------
PLACE_FILTER = ('nwr["amenity"~"^(school|college|university|kindergarten|clinic|hospital|doctors|pharmacy)$"]{A};'
                'nwr["healthcare"~"^(clinic|hospital|centre|doctor|pharmacy)$"]{A};')


def overpass(query):
    body = urllib.parse.urlencode({"data": query}).encode()
    headers = {"User-Agent": UA, "Accept": "application/json, */*;q=0.5",
               "Content-Type": "application/x-www-form-urlencoded"}
    last = None
    for url in OVERPASS:   # the main server first, then public mirrors
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except Exception as e:
            last = e
            time.sleep(PAUSE * 5)   # busy servers ask for a break before the next try
    raise last


def classify(tags):
    a, h = tags.get("amenity", ""), tags.get("healthcare", "")
    if a in ("hospital",) or h == "hospital":
        return "health", "Hospital"
    if a in ("clinic", "doctors") or h in ("clinic", "centre", "doctor"):
        return "health", "Clinic"
    if a == "pharmacy" or h == "pharmacy":
        return "health", "Pharmacy"
    if a in ("college", "university"):
        return "schools", "College"
    if a == "kindergarten":
        return "schools", "Pre-school"
    if a == "school":
        lvl = (tags.get("isced:level") or tags.get("school:level") or "").lower()
        nm = (tags.get("name") or "").lower()
        if "secondary" in nm or "high" in nm or "secondary" in lvl or lvl in ("2", "3", "2;3"):
            return "schools", "Secondary"
        if "primary" in nm or "primary" in lvl or lvl == "1":
            return "schools", "Primary"
        return "schools", "School"
    return None, None


def fetch_places(area):
    """Schools, clinics and hospitals inside the district boundary, or within radiusKm of the centre."""
    q_area, used = None, ""
    osm_name = area.get("osmArea")
    out, errors = {"schools": [], "health": []}, []
    data = None
    time.sleep(PAUSE * 3)   # the map servers limit how often one user can ask
    try:
        if osm_name:
            q_area = ('[out:json][timeout:90];area["boundary"="administrative"]["name"~"^%s( District)?$"]->.a;(%s);out center tags;'
                      % (re.escape(osm_name), PLACE_FILTER.format(A="(area.a)")))
            data = overpass(q_area)
            used = "the %s area boundary" % osm_name
        if not data or not data.get("elements"):
            time.sleep(PAUSE)
            r = int(area.get("radiusKm", 20)) * 1000
            data = overpass('[out:json][timeout:90];(%s);out center tags;'
                            % PLACE_FILTER.format(A="(around:%d,%s,%s)" % (r, area["lat"], area["lon"])))
            used = "%d km of %s centre" % (r // 1000, area["name"])
    except Exception as e:
        return None, ["places: %s" % e]
    seen = set()
    for el in data.get("elements", []):
        t = el.get("tags") or {}
        name = (t.get("name") or t.get("name:en") or "").strip()
        if not name or HIDE_PLACES.search(name) or GENERIC_PLACE.match(name):
            continue
        group, kind = classify(t)
        if not group:
            continue
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        key = (group, name.lower())
        if key in seen or lat is None:
            continue
        seen.add(key)
        out[group].append({"name": name, "type": kind, "operator": t.get("operator", "")[:80],
                           "lat": round(lat, 5), "lon": round(lon, 5)})
    for g in out:
        out[g].sort(key=lambda x: (x["type"], x["name"]))
    out["scope"] = used
    out["source"] = "OpenStreetMap contributors (ODbL)"
    return out, errors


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
        opps, e4 = fetch_opps(area)
        health, e5 = fetch_health(area)
        research, e2 = fetch_research(area)
        weather, e3 = fetch_weather(area)
        places, e6 = old.get("places"), []
        stale = True
        try:
            stale = datetime.now(timezone.utc) - datetime.strptime(old.get("placesUpdated") or "", "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc) > timedelta(days=PLACES_EVERY_DAYS)
        except ValueError:
            pass
        if stale or os.environ.get("FORCE_PLACES"):
            got, e6 = fetch_places(area)
            if got and (got["schools"] or got["health"]):
                places = got
                old["placesUpdated"] = now_iso()
        out = {
            "area": area["id"],
            "name": area["name"],
            "updated": now_iso(),
            "news": [i for i in merge_news(old.get("news", []), news) if relevant(i, area, "News")],
            "newsUpdated": now_iso() if news else old.get("newsUpdated"),
            "research": research or old.get("research", []),
            "researchUpdated": now_iso() if research else old.get("researchUpdated"),
            "weather": weather or old.get("weather"),
            "weatherUpdated": now_iso() if weather else old.get("weatherUpdated"),
            "opps": [i for i in merge_news(old.get("opps", []), opps, ALERT_DAYS) if relevant(i, area, "Opportunity")][:80],
            "oppsUpdated": now_iso() if opps or not e4 else old.get("oppsUpdated"),
            "health": [i for i in merge_news(old.get("health", []), health, ALERT_DAYS) if relevant(i, area, "Health")][:80],
            "healthUpdated": now_iso() if health or not e5 else old.get("healthUpdated"),
            "places": places,
            "placesUpdated": old.get("placesUpdated"),
            "errors": e1 + e2 + e3 + e4 + e5 + e6,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        index.append({"id": area["id"], "name": area["name"], "updated": out["updated"],
                      "news": len(out["news"]), "research": len(out["research"]), "opps": len(out["opps"]),
                      "health": len(out["health"]), "errors": len(out["errors"])})
        pl = out["places"] or {}
        print("%s: %d headlines, %d opportunities, %d health, %d research, weather %s, places %d schools/%d health (%s), %d problems" % (
            area["name"], len(out["news"]), len(out["opps"]), len(out["health"]), len(out["research"]),
            "ok" if weather else "kept old", len(pl.get("schools", [])), len(pl.get("health", [])), pl.get("scope", "none"),
            len(out["errors"])))
        for e in out["errors"]:
            print("   ", e)
    mpath = os.path.join(DATA, "markets.json")
    mold = {}
    if os.path.exists(mpath):
        try:
            with open(mpath, encoding="utf-8") as f:
                mold = json.load(f)
        except Exception:
            mold = {}
    markets = fetch_markets(mold)
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(markets, f, ensure_ascii=False, separators=(",", ":"))
    print("Markets: ZiG rate %s, %s headlines, %d problems" % (
        (markets.get("rate") or {}).get("usd_zwg"), {k: len(v) for k, v in markets["news"].items()}, len(markets["errors"])))
    for e in markets["errors"]:
        print("   ", e)
    with open(os.path.join(DATA, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": now_iso(), "areas": index}, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
