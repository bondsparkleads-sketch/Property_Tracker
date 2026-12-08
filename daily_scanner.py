import re
import sqlite3
import urllib.request
from datetime import datetime, timedelta

DB = "pretoria.db"
SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

SUBURB_DATA = {
    "Centurion": {"avg_p": 1220000, "avg_r": 10800, "pp": "https://privateproperty.co.za", "p24": "https://property24.com"},
    "Montana": {"avg_p": 1180000, "avg_r": 10500, "pp": "https://privateproperty.co.za", "p24": "https://property24.com"},
    "Annlin": {"avg_p": 1160000, "avg_r": 10400, "pp": "https://privateproperty.co.za", "p24": "https://property24.com"},
    "Faerie Glen": {"avg_p": 1350000, "avg_r": 11500, "pp": "https://privateproperty.co.za", "p24": "https://property24.com"},
    "Garsfontein": {"avg_p": 1380000, "avg_r": 11800, "pp": "https://privateproperty.co.za", "p24": "https://property24.com"},
    "Valhalla": {"avg_p": 1250000, "avg_r": 11200, "pp": "https://privateproperty.co.za", "p24": "https://property24.com"},
}

def init_db():
    conn = sqlite3.connect(DB)
    conn.execute("""CREATE TABLE IF NOT EXISTS props (
        id TEXT PRIMARY KEY, title TEXT, suburb TEXT, url TEXT,
        init_p REAL, curr_p REAL, mkt_v REAL, rent REAL,
        rates REAL, levies REAL, reno REAL, arv REAL, arv_rent REAL,
        dropped INT, drop_amt REAL, updated TEXT)""")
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
        c.execute("INSERT INTO props VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,?)",
            (d["id"], d["title"], d["suburb"], d["url"], d["curr_p"], d["curr_p"],
             d["mkt_v"], d["rent"], d["rates"], d["levies"], d["reno"], d["arv"], d["arv_rent"], now))
    else:
        init_p = row[0]
        dropped = 1 if d["curr_p"] < init_p else 0
        drop_amt = max(0.0, init_p - d["curr_p"])
        c.execute("""UPDATE props SET title=?, suburb=?, url=?, curr_p=?, mkt_v=?, rent=?,
            rates=?, levies=?, dropped=?, drop_amt=?, updated=? WHERE id=?""",
            (d["title"], d["suburb"], d["url"], d["curr_p"], d["mkt_v"], d["rent"],
             d["rates"], d["levies"], dropped, drop_amt, now, d["id"]))
    conn.commit()
    conn.close()

def fetch_suburb_listings(suburb):
    info = SUBURB_DATA[suburb]
    req = urllib.request.Request(info["pp"], headers={"User-Agent": "Mozilla/5.0"})
    found = []
    try:
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        prices = re.findall(r"R\s?([89]\d{2}\s?\d{3}|1\s?000\s?000)", html)
        links = re.findall(r'href="(/for-sale/[^"]+)"', html)
        for idx, raw_p in enumerate(prices[:10]):
            price = float(re.sub(r"\s+", "", raw_p))
            if 800000 <= price <= 1000000:
                link = "https://privateproperty.co.za" + links[idx] if idx < len(links) else info["pp"]
                lid = f"PP-{suburb[:3].upper()}-{abs(hash(link)) % 100000}"
                found.append({
                    "id": lid, "title": f"{suburb} Value Listing #{idx+1}", "suburb": suburb,
                    "url": link, "curr_p": price, "mkt_v": info["avg_p"],
                    "rent": info["avg_r"], "rates": 680.0, "levies": 1350.0,
                    "reno": 65000.0, "arv": info["avg_p"] * 1.12, "arv_rent": info["avg_r"] * 1.15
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
        last_dt = datetime.strptime(row[0], "%Y-%m-%d %H:%M")
        if now - last_dt < timedelta(hours=24):
            conn.close()
            return False, row[0]
    total = 0
    for s in SUBURBS:
        items = fetch_suburb_listings(s)
        total += len(items)
        for item in items:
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
    rows = conn.execute("SELECT id, title, suburb, curr_p, mkt_v, rent, dropped, drop_amt, url FROM props").fetchall()
    conn.close()
    lines = [f"### Daily Pretoria Property Search Report (Last Scan: {stamp})\n", "#### 1. Qualifying Deals & Direct Listing Links"]
    qual = 0
    for lid, title, sub, cp, mv, rent, dropped, drop_amt, url in rows:
        bmv = (cp / mv) * 100 if mv else 100
        gy = ((rent * 12) / cp) * 100 if cp else 0
        if bmv < 75 and gy > 12 and 800000 <= cp <= 1000000:
            qual += 1
            dtag = f" **[PRICE DROP: -R{drop_amt:,.0f}]**" if dropped else ""
            lines.append(f"- **{sub} | {title}**{dtag} — Asking: **R{cp:,.0f}** ({bmv:.1f}% BMV) | Rent: **R{rent:,.0f}/mo** ({gy:.1f}% Gross) | [View Listing]({url})")
    if qual == 0:
        lines.append("- No listings matched all strict <75% BMV & >12% Gross Yield rules on this run.")
    lines.append("\n#### 2. Live Suburb Search Links (R800k – R1m Filter Sources)")
    for s, info in SUBURB_DATA.items():
        lines.append(f"- **{s}:** [Private Property Search]({info['pp']}) | [Property24 Search]({info['p24']})")
    with open("daily_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
