import re
import sqlite3
import urllib.request
from datetime import datetime

DB = "pretoria.db"
SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

SUBURB_AVG = {
    "Centurion": (1220000, 10800), "Montana": (1180000, 10500),
    "Annlin": (1160000, 10400), "Faerie Glen": (1350000, 11500),
    "Garsfontein": (1380000, 11800), "Valhalla": (1250000, 11200),
}

PORTAL_LINKS = {
    "Centurion": ("https://property24.com", "https://privateproperty.co.za"),
    "Montana": ("https://property24.com", "https://privateproperty.co.za"),
    "Annlin": ("https://property24.com", "https://privateproperty.co.za"),
    "Faerie Glen": ("https://property24.com", "https://privateproperty.co.za"),
    "Garsfontein": ("https://property24.com", "https://privateproperty.co.za"),
    "Valhalla": ("https://property24.com", "https://privateproperty.co.za"),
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

def parse_pasted_listing(raw_text, url_input=""):
    sub = next((s for s in SUBURBS if s.lower() in (raw_text + url_input).lower()), "Centurion")
    avg_p, avg_r = SUBURB_AVG[sub]
    pm = re.search(r"R\s?([5-9]\d{2}[\s,]?\d{3}|1[\s,]\d{3}[\s,]\d{3})", raw_text)
    price = float(re.sub(r"[\s,]", "", pm.group(1))) if pm else 850000.0
    rm = re.search(r"(?:Rates|Taxes)[^\d]{0,15}R?\s?(\d[\d\s,]{1,6})", raw_text, re.I)
    rates = float(re.sub(r"[\s,]", "", rm.group(1))) if rm else 650.0
    lm = re.search(r"Lev(?:y|ies)[^\d]{0,15}R?\s?(\d[\d\s,]{1,6})", raw_text, re.I)
    levies = float(re.sub(r"[\s,]", "", lm.group(1))) if lm else 1300.0
    ref_m = re.search(r"(?:Listing\s*Number|Web\s*Ref|Ref)[:\s#]*([A-Z0-9-]{5,15})", raw_text + " " + url_input, re.I)
    ref_id = ref_m.group(1).upper() if ref_m else f"PTA-{abs(hash(raw_text[:60] + url_input)) % 100000}"
    lines = [ln.strip() for ln in raw_text.splitlines() if 10 < len(ln.strip()) < 80]
    title = lines[0] if lines else f"{sub} Investment Property"
    img = ""
    if url_input.startswith("http"):
        try:
            req = urllib.request.Request(url_input, headers={"User-Agent": "Mozilla/5.0"})
            html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", errors="ignore")
            im = re.search(r'property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
            img = im.group(1) if im else ""
        except Exception:
            pass
    return {"id": ref_id, "title": title, "suburb": sub, "url": url_input or PORTAL_LINKS[sub][0],
            "img": img, "curr_p": price, "mkt_v": avg_p, "rent": avg_r, "rates": rates,
            "levies": levies, "reno": 65000.0, "arv": avg_p * 1.12, "arv_rent": avg_r * 1.15}

def generate_daily_report():
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = sqlite3.connect(DB)
    rows = conn.execute("SELECT id, title, suburb, curr_p, mkt_v, rent, dropped, drop_amt, url, img FROM props").fetchall()
    conn.close()
    lines = [f"### Pretoria Property Deal Report (Generated: {stamp})\n", "#### 1. Tracked Live Listings & References"]
    if not rows:
        lines.append("- No listings saved yet. Use the **Live Suburb Search Links** below, copy any listing page (`Ctrl+A`, `Ctrl+C`), and paste it into **Tab 3 (Smart Import)**.")
    for lid, title, sub, cp, mv, rent, dropped, drop_amt, url, img in rows:
        bmv = (cp / mv) * 100 if mv else 100
        gy = ((rent * 12) / cp) * 100 if cp else 0
        dtag = f" **[PRICE DROP: -R{drop_amt:,.0f}]**" if dropped else ""
        lines.append(f"##### {sub} — {title} (`Ref: {lid}`){dtag}")
        if img:
            lines.append(f"![Property Photo]({img})")
        lines.append(f"* **Price:** R{cp:,.0f} ({bmv:.1f}% BMV) | **Est. Rent:** R{rent:,.0f}/mo ({gy:.1f}% Gross) | [Open Listing]({url})\n")
    lines.append("#### 2. Live Pre-Filtered Pretoria Search Portals (R800k – R1,000,000)")
    for s, (p24, pp) in PORTAL_LINKS.items():
        lines.append(f"- **{s}:** [Property24 (R800k–R1m)]({p24}) | [Private Property (R800k–R1m)]({pp})")
    with open("daily_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
