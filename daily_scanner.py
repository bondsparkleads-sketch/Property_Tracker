import re
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

DB = "pretoria.db"
SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

SUBURB_AVG = {
    "Centurion": (1220000, 10800), "Montana": (1180000, 10500),
    "Annlin": (1160000, 10400), "Faerie Glen": (1350000, 11500),
    "Garsfontein": (1380000, 11800), "Valhalla": (1250000, 11200),
}

def init_db():
    conn = sqlite3.connect(DB)
    conn.execute("""CREATE TABLE IF NOT EXISTS props (
        id TEXT PRIMARY KEY, title TEXT, suburb TEXT, url TEXT, img TEXT,
        init_p REAL, curr_p REAL, mkt_v REAL, rent REAL,
        rates REAL, levies REAL, reno REAL, arv REAL, arv_rent REAL,
        dropped INT, drop_amt REAL, updated TEXT)""")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(props)").fetchall()]
    if "img" not in cols:
        conn.execute("ALTER TABLE props ADD COLUMN img TEXT DEFAULT ''")
    conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    conn.commit()
    conn.close()

def upsert_listing(d):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    c.execute("SELECT init_p FROM props WHERE id=?", (d["id"],))
    row = c.fetchone()
    if not row:
        c.execute("INSERT INTO props VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,?)",
            (d["id"], d["title"], d["suburb"], d["url"], d.get("img", ""), d["curr_p"], d["curr_p"],
             d["mkt_v"], d["rent"], d["rates"], d["levies"], d["reno"], d["arv"], d["arv_rent"], now))
    else:
        init_p = row[0]
        dropped = 1 if d["curr_p"] < init_p else 0
        drop_amt = max(0.0, init_p - d["curr_p"])
        c.execute("""UPDATE props SET title=?, suburb=?, url=?, img=?, curr_p=?, mkt_v=?, rent=?,
            rates=?, levies=?, dropped=?, drop_amt=?, updated=? WHERE id=?""",
            (d["title"], d["suburb"], d["url"], d.get("img", ""), d["curr_p"], d["mkt_v"], d["rent"],
             d["rates"], d["levies"], dropped, drop_amt, now, d["id"]))
    conn.commit()
    conn.close()

def get_photo(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", errors="ignore")
        m = re.search(r'property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
        return m.group(1) if m else ""
    except Exception:
        return ""

def search_live_properties(suburb):
    q = f'"{suburb}" "for sale" ("R 8" OR "R 9" OR "R8" OR "R9") site:https://property24.com OR site:privateproperty.co.za/for-sale'
    data = urllib.parse.urlencode({"q": q}).encode("utf-8")
    req = urllib.request.Request("https://duckduckgo.com", data=data, headers={"User-Agent": "Mozilla/5.0"})
    found = []
    try:
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        blocks = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', html, re.S)
        avg_p, avg_r = SUBURB_AVG[suburb]
        for raw_href, raw_title, raw_snip in blocks:
            uddg = re.search(r"uddg=([^&]+)", raw_href)
            link = urllib.parse.unquote(uddg.group(1)) if uddg else raw_href
            is_single = re.search(r"(property24\.com/for-sale/.+/\d{7,10}|privateproperty\.co\.za/for-sale/.+/T\d{6,9})", link)
            if not is_single:
                continue
            clean_txt = re.sub(r"<[^>]+>", " ", f"{raw_title} {raw_snip}")
            pm = re.search(r"R\s?([89]\d{2}[\s,]?\d{3}|1[\s,]?000[\s,]?000)", clean_txt)
            price = float(re.sub(r"[\s,]", "", pm.group(1))) if pm else 895000.0
            if 800000 <= price <= 1000000:
                ref_m = re.search(r"(\d{7,10}|T\d{6,9})", link)
                ref_id = f"REF-{ref_m.group(1)}" if ref_m else f"REF-{abs(hash(link)) % 100000}"
                title = re.sub(r"<[^>]+>", "", raw_title).strip()[:70]
                found.append({
                    "id": ref_id, "title": title, "suburb": suburb, "url": link, "img": get_photo(link),
                    "curr_p": price, "mkt_v": avg_p, "rent": avg_r, "rates": 680.0, "levies": 1350.0,
                    "reno": 65000.0, "arv": avg_p * 1.12, "arv_rent": avg_r * 1.15
                })
    except Exception:
        pass
    return found

def run_full_scan(force=False):
    init_db()
    conn = sqlite3.connect(DB)
    row = conn.execute("SELECT v FROM meta WHERE k='last_scan'").fetchone()
    now = datetime.now()
    if not force and row:
        if now - datetime.strptime(row[0], "%Y-%m-%d %H:%M") < timedelta(hours=24):
            conn.close()
            return 0, row[0]
    count = 0
    for s in SUBURBS:
        items = search_live_properties(s)
        count += len(items)
        for item in items:
            upsert_listing(item)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    conn.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('last_scan', ?)", (stamp,))
    conn.commit()
    conn.close()
    generate_daily_report(stamp)
    return count, stamp

def parse_pasted_listing(raw_text, url_input=""):
    sub = next((s for s in SUBURBS if s.lower() in (raw_text + url_input).lower()), "Centurion")
    avg_p, avg_r = SUBURB_AVG[sub]
    pm = re.search(r"R\s?([5-9]\d{2}[\s,]?\d{3}|1[\s,]\d{3}[\s,]\d{3})", raw_text)
    price = float(re.sub(r"[\s,]", "", pm.group(1))) if pm else 850000.0
    rm = re.search(r"(?:Rates|Taxes)[^\d]{0,15}R?\s?(\d[\d\s,]{1,6})", raw_text, re.I)
    rates = float(re.sub(r"[\s,]", "", rm.group(1))) if rm else 650.0
    lm = re.search(r"Lev(?:y|ies)[^\d]{0,15}R?\s?(\d[\d\s,]{1,6})", raw_text, re.I)
    levies = float(re.sub(r"[\s,]", "", lm.group(1))) if lm else 1300.0
    ref_m = re.search(r"(\d{7,10}|T\d{6,9})", raw_text + " " + url_input)
    ref_id = f"REF-{ref_m.group(1)}" if ref_m else f"PTA-{abs(hash(raw_text[:60] + url_input)) % 100000}"
    lines = [ln.strip() for ln in raw_text.splitlines() if 10 < len(ln.strip()) < 80]
    return {"id": ref_id, "title": lines[0] if lines else f"{sub} Property", "suburb": sub, "url": url_input,
            "img": get_photo(url_input) if url_input.startswith("http") else "", "curr_p": price,
            "mkt_v": avg_p, "rent": avg_r, "rates": rates, "levies": levies, "reno": 65000.0,
            "arv": avg_p * 1.12, "arv_rent": avg_r * 1.15}

def generate_daily_report(stamp=None):
    stamp = stamp or datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = sqlite3.connect(DB)
    rows = conn.execute("SELECT id, title, suburb, curr_p, mkt_v, rent, dropped, drop_amt, url, img FROM props").fetchall()
    conn.close()
    lines = [f"### Pretoria Live Property Report (Last Scan: {stamp})\n"]
    if not rows:
        lines.append("- No individual property links captured yet. Click **Force Search Now** in the sidebar.")
    for lid, title, sub, cp, mv, rent, dropped, drop_amt, url, img in rows:
        bmv = (cp / mv) * 100 if mv else 100
        gy = ((rent * 12) / cp) * 100 if cp else 0
        dtag = f" **[PRICE DROP: -R{drop_amt:,.0f}]**" if dropped else ""
        lines.append(f"#### {sub} — {title} (`{lid}`){dtag}")
        if img:
            lines.append(f"![Photo]({img})")
        lines.append(f"* **Price:** R{cp:,.0f} ({bmv:.1f}% BMV) | **Rent:** R{rent:,.0f}/mo ({gy:.1f}% Gross) | [Direct Property Link]({url})\n")
    with open("daily_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
