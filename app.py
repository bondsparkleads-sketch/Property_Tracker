import sqlite3
from datetime import datetime
import streamlit as st
import pandas as pd

st.set_page_config(page_title="Pretoria BMV Property Engine", layout="wide")
DB_NAME = "pretoria_properties.db"
SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS properties (
        listing_id TEXT PRIMARY KEY, title TEXT, suburb TEXT, url TEXT,
        initial_price REAL, current_price REAL, market_value REAL,
        est_rent REAL, rates REAL, levies REAL, reno_cost REAL DEFAULT 0,
        arv REAL DEFAULT 0, arv_rent REAL DEFAULT 0,
        price_dropped INTEGER DEFAULT 0, drop_amount REAL DEFAULT 0, last_updated TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS price_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id TEXT, price REAL, recorded_date TEXT)""")
    conn.commit()
    conn.close()

def upsert_property(d):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("SELECT initial_price, current_price FROM properties WHERE listing_id = ?", (d["listing_id"],))
    row = c.fetchone()
    reno = d.get("reno_cost", 0.0)
    arv = d.get("arv", d["market_value"])
    arv_rent = d.get("arv_rent", d["est_rent"])
    if row is None:
        c.execute("""INSERT INTO properties VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,?)""",
                  (d["listing_id"], d["title"], d["suburb"], d["url"], d["current_price"],
                   d["current_price"], d["market_value"], d["est_rent"], d["rates"],
                   d["levies"], reno, arv, arv_rent, now))
        c.execute("INSERT INTO price_history (listing_id, price, recorded_date) VALUES (?,?,?)",
                  (d["listing_id"], d["current_price"], now))
    else:
        init_p, old_p = row
        new_p = d["current_price"]
        dropped = 1 if new_p < init_p else 0
        drop_amt = max(0.0, init_p - new_p)
        c.execute("""UPDATE properties SET title=?, suburb=?, url=?, current_price=?,
            market_value=?, est_rent=?, rates=?, levies=?, reno_cost=?, arv=?, arv_rent=?,
            price_dropped=?, drop_amount=?, last_updated=? WHERE listing_id=?""",
            (d["title"], d["suburb"], d["url"], new_p, d["market_value"], d["est_rent"],
             d["rates"], d["levies"], reno, arv, arv_rent, dropped, drop_amt, now, d["listing_id"]))
        if new_p != old_p:
            c.execute("INSERT INTO price_history (listing_id, price, recorded_date) VALUES (?,?,?)",
                      (d["listing_id"], new_p, now))
    conn.commit()
    conn.close()

def load_df():
    conn = sqlite3.connect(DB_NAME)
    df = pd.read_sql_query("SELECT * FROM properties", conn)
    conn.close()
    return df

def bond_pmt(p, rate, yrs=20):
    if p <= 0:
        return 0.0
    r = (rate / 100.0) / 12.0
    n = yrs * 12
    return p * (r * (1 + r) ** n) / ((1 + r) ** n - 1)

def max_loan(pmt, rate, yrs=20):
    if pmt <= 0:
        return 0.0
    r = (rate / 100.0) / 12.0
    n = yrs * 12
    return pmt * ((1 + r) ** n - 1) / (r * (1 + r) ** n)

def sa_closing_costs(price, bond):
    duty = 0.0 if price <= 1100000 else (price - 1100000) * 0.03
    t_att = 24500.0 if price <= 1000000 else 28500.0
    b_att = 0.0 if bond <= 0 else (23500.0 if bond <= 1000000 else 27500.0)
    return duty + t_att + b_att

def analyze(row, rate, yrs, profit, mgmt, ltv):
    p, mv, rent = row["current_price"], row["market_value"], row["est_rent"]
    rates, levies = row["rates"], row["levies"]
    reno = row["reno_cost"]
    arv = row["arv"] if row["arv"] > 0 else mv
    arv_rent = row["arv_rent"] if row["arv_rent"] > 0 else rent

    bmv = (p / mv) * 100 if mv > 0 else 100.0
    r2p = (rent / p) * 100 if p > 0 else 0.0
    gy = ((rent * 12) / p) * 100 if p > 0 else 0.0
    opex = rates + levies + (rent * mgmt / 100.0)
    net_ann = (rent - opex) * 12
    ny = (net_ann / p) * 100 if p > 0 else 0.0

    b0 = bond_pmt(p, rate, yrs)
    cf0 = rent - opex - b0
    req0 = b0 + opex + profit

    b10 = bond_pmt(p * 0.9, rate, yrs)
    cf10 = rent - opex - b10
    req10 = b10 + opex + profit

    eng0 = max_loan(rent - opex - profit, rate, yrs)
    eng10 = eng0 / 0.9 if eng0 > 0 else 0.0

    close0 = sa_closing_costs(p, p)
    refi_bond = arv * (ltv / 100.0)
    cash_out = refi_bond - p - reno - close0
    post_cf = arv_rent - (rates + levies + arv_rent * mgmt / 100.0) - bond_pmt(refi_bond, rate, yrs)

    return pd.Series({
        "BMV %": round(bmv, 1), "Rent-to-Price %": round(r2p, 2),
        "Gross Yield %": round(gy, 2), "Net Yield %": round(ny, 2),
        "OpEx (R)": round(opex, 0), "Closing Costs (R)": round(close0, 0),
        "0% Dep Bond (R)": round(b0, 0), "0% Dep Cashflow (R)": round(cf0, 0),
        "0% Dep Req Rent (R)": round(req0, 0), "10% Dep Bond (R)": round(b10, 0),
        "10% Dep Cashflow (R)": round(cf10, 0), "10% Dep Req Rent (R)": round(req10, 0),
        "Target Offer 0% (R)": round(eng0, 0), "Target Offer 10% (R)": round(eng10, 0),
        "Net Cash Out (R)": round(cash_out, 0), "Post-Refi CF (R)": round(post_cf, 0)
    })

init_db()
st.sidebar.header("Deal Parameters")
rate = st.sidebar.number_input("Bond Rate (%)", 7.0, 16.0, 11.25, 0.25)
yrs = st.sidebar.selectbox("Bond Term (Years)", [20, 25, 30], 0)
profit = st.sidebar.number_input("Target Monthly Profit (R)", value=1000, step=250)
mgmt = st.sidebar.slider("Maint/Vacancy/Mgmt (%)", 0, 15, 5)
ltv = st.sidebar.slider("Refinance LTV (%)", 70, 90, 80)

st.sidebar.header("Filters")
strict = st.sidebar.checkbox("Enforce Strict Rules (<75% BMV, >12% Gross, >=10% Net)", True)
subs = st.sidebar.multiselect("Suburbs", SUBURBS, default=SUBURBS)
prange = st.sidebar.slider("Price Range (R)", 500000, 1500000, (800000, 1000000), 25000)

if st.sidebar.button("Load Sample Pretoria Deals"):
    samples = [
        {"listing_id": "PTA-101", "title": "2 Bed Townhouse Fixer", "suburb": "Centurion", "url": "https://example.com",
         "current_price": 840000, "market_value": 1150000, "est_rent": 10500, "rates": 650, "levies": 1350, "reno_cost": 65000, "arv": 1280000, "arv_rent": 12200},
        {"listing_id": "PTA-102", "title": "3 Bed Duplex w/ Loft", "suburb": "Annlin", "url": "https://example.com",
         "current_price": 890000, "market_value": 1220000, "est_rent": 11200, "rates": 720, "levies": 1400, "reno_cost": 80000, "arv": 1380000, "arv_rent": 13500},
        {"listing_id": "PTA-103", "title": "2 Bed Distressed Flat", "suburb": "Faerie Glen", "url": "https://example.com",
         "current_price": 810000, "market_value": 1100000, "est_rent": 10200, "rates": 600, "levies": 1450, "reno_cost": 50000, "arv": 1200000, "arv_rent": 11500},
        {"listing_id": "PTA-104", "title": "3 Bed House + Flatlet", "suburb": "Valhalla", "url": "https://example.com",
         "current_price": 950000, "market_value": 1300000, "est_rent": 12500, "rates": 780, "levies": 0, "reno_cost": 110000, "arv": 1550000, "arv_rent": 15500}
    ]
    for s in samples:
        upsert_property(s)
    st.sidebar.success("Samples loaded!")

st.title("Pretoria BMV Property & BRRRR Deal Engine")
t1, t2, t3 = st.tabs(["Deal Pipeline & Report", "Add / Update Listing", "CSV Upload"])

with t2:
    with st.form("add_form"):
        c1, c2, c3 = st.columns(3)
        lid = c1.text_input("Listing ID (re-use ID with lower price to log drop)")
        title = c2.text_input("Property Title")
        sub = c3.selectbox("Suburb", SUBURBS)
        c4, c5, c6 = st.columns(3)
        cp = c4.number_input("Asking Price (R)", 100000, 5000000, 850000, 10000)
        mv = c5.number_input("Market Value (R)", 100000, 5000000, 1180000, 10000)
        rent = c6.number_input("Expected Monthly Rent (R)", 1000, 100000, 10500, 250)
        c7, c8, c9 = st.columns(3)
        rates = c7.number_input("Rates (R/mo)", 0, 10000, 650, 50)
        levies = c8.number_input("Levies (R/mo)", 0, 10000, 1300, 50)
        url = c9.text_input("URL", "https://")
        b1, b2, b3 = st.columns(3)
        reno = b1.number_input("Reno Cost (R)", 0, 2000000, 60000, 5000)
        arv = b2.number_input("After-Repair Value (R)", 0, 5000000, 1280000, 10000)
        arv_rent = b3.number_input("Post-Reno Rent (R)", 0, 100000, 12200, 250)
        if st.form_submit_button("Save Property"):
            if lid:
                upsert_property({"listing_id": lid.strip(), "title": title, "suburb": sub, "url": url,
                    "current_price": cp, "market_value": mv, "est_rent": rent, "rates": rates,
                    "levies": levies, "reno_cost": reno, "arv": arv, "arv_rent": arv_rent})
                st.success(f"Saved {lid}!")

with t3:
    up = st.file_uploader("Upload CSV", type="csv")
    if up is not None:
        cdf = pd.read_csv(up)
        for _, r in cdf.iterrows():
            upsert_property(r.to_dict())
        st.success(f"Imported {len(cdf)} rows!")

with t1:
    df = load_df()
    if df.empty:
        st.info("Click 'Load Sample Pretoria Deals' in the sidebar or add a property in Tab 2.")
    else:
        st.download_button("Download CSV Backup", df.to_csv(index=False).encode("utf-8"), "pretoria_backup.csv", "text/csv")
        m = df.apply(analyze, axis=1, rate=rate, yrs=yrs, profit=profit, mgmt=mgmt, ltv=ltv)
        fdf = pd.concat([df, m], axis=1)
        fdf = fdf[(fdf["suburb"].isin(subs)) & (fdf["current_price"] >= prange[0]) & (fdf["current_price"] <= prange[1])]
        if strict:
            fdf = fdf[(fdf["BMV %"] < 75.0) & (fdf["rates"] <= 800) & (fdf["levies"] <= 1500) &
                      (fdf["est_rent"] >= 10000) & (fdf["Gross Yield %"] > 12.0) &
                      (fdf["Net Yield %"] >= 10.0) & (fdf["Rent-to-Price %"] >= 1.0)]
        st.subheader(f"Matching Properties: {len(fdf)}")
        if fdf.empty:
