import re
import sqlite3
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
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

def extract_og_image(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="ignore")
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
        if not m:
            m = re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', html, re.I)
        return m.group(1) if m else ""
    except Exception:
        return ""

def fetch_live_suburb(suburb):
    q = urllib.parse.quote(f'"{suburb}" "for sale" ("R 8" OR "R 9" OR "R8" OR "R9") (site:property24.com OR site:privateproperty.co.za)')
    rss_url = f"https://bing.com{q}&format=rss"
    req = urllib.request.Request(rss_url, headers={"User-Agent": "Mozilla/5.0"})
    found = []
    try:
        xml_data = urllib.request.urlopen(req, timeout=15).read()
        root = ET.fromstring(xml_data)
        avg_p, avg_r = SUBURB_AVG[suburb]
        for item in root.findall(".//item")[:8]:
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            desc = item.findtext("description") or ""
            blob = f"{title} {desc}"
            pm = re.search(r"R\s?([89]\d{2}[\s,]?\d{3}|1[\s,]?000[\s,]?000)", blob)
            if pm and ("property24.com" in link or "privateproperty.co.za" in link):
                price = float(re.sub(r"[\s,]", "", pm.group(1)))
                if 800000 <= price <= 1000000:
                    ref_m = re.search(r"(\d{6,10}|T\d{6,9})", link)
                    ref_id = f"REF-{ref_m.group(1)}" if ref_m else f"REF-{abs(hash(link)) % 1000000}"
                    img = extract_og_image(link)
                    found.append({
                        "id": ref_id, "title": title[:75], "suburb": suburb, "url": link, "img": img,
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
            return False, row[0]
    for s in SUBURBS:
        for item in fetch_live_suburb(s):
            upsert_listing(item)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    conn.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('last_scan', ?)", (stamp,))
    conn.commit()
    conn.close()
    generate_daily_report(stamp)
    return True, stamp

def generate_daily_report(stamp=None):
    stamp = stamp or datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = sqlite3.connect(DB)
    rows = conn.execute("SELECT id, title, suburb, curr_p, mkt_v, rent, dropped, drop_amt, url, img FROM props").fetchall()
    conn.close()
    lines = [f"### Live Daily Pretoria Property Report (Scanned: {stamp})\n"]
    if not rows:
        lines.append("- No live listings captured yet. Click **Force Live Search Now** in the sidebar to run a live web scan.")
    for lid, title, sub, cp, mv, rent, dropped, drop_amt, url, img in rows:
        bmv = (cp / mv) * 100 if mv else 100
        gy = ((rent * 12) / cp) * 100 if cp else 0
        dtag = f" **[PRICE DROP: -R{drop_amt:,.0f}]**" if dropped else ""
        lines.append(f"#### {sub} — {title} (`{lid}`){dtag}")
        if img:
            lines.append(f"![Property Photo]({img})")
        lines.append(f"* **Price:** R{cp:,.0f} ({bmv:.1f}% BMV) | **Est. Rent:** R{rent:,.0f}/mo ({gy:.1f}% Gross Yield)")
        lines.append(f"* **Reference ID:** `{lid}` | **Source Link:** [Open Live Listing]({url})\n")
    with open("daily_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
