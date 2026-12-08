import sqlite3
from datetime import datetime
import streamlit as st
import pandas as pd

st.set_page_config(page_title="Pretoria Property Engine", layout="wide")
DB = "pretoria.db"
SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

def run_sql(q, params=(), fetch=False):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute(q, params)
    res = c.fetchall() if fetch else None
    conn.commit()
    conn.close()
    return res

run_sql("""CREATE TABLE IF NOT EXISTS props (
    id TEXT PRIMARY KEY, title TEXT, suburb TEXT, url TEXT,
    init_p REAL, curr_p REAL, mkt_v REAL, rent REAL,
    rates REAL, levies REAL, reno REAL, arv REAL, arv_rent REAL,
    dropped INT, drop_amt REAL, updated TEXT)""")

def save_prop(d):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = run_sql("SELECT init_p FROM props WHERE id=?", (d["id"],), True)
    if not rows:
        run_sql("INSERT INTO props VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,?)",
            (d["id"], d["title"], d["suburb"], d["url"], d["curr_p"], d["curr_p"],
             d["mkt_v"], d["rent"], d["rates"], d["levies"], d["reno"], d["arv"], d["arv_rent"], now))
    else:
        init_p = rows[0][0]
        dropped = 1 if d["curr_p"] < init_p else 0
        drop_amt = max(0.0, init_p - d["curr_p"])
        run_sql("""UPDATE props SET title=?, suburb=?, url=?, curr_p=?, mkt_v=?, rent=?,
            rates=?, levies=?, reno=?, arv=?, arv_rent=?, dropped=?, drop_amt=?, updated=? WHERE id=?""",
            (d["title"], d["suburb"], d["url"], d["curr_p"], d["mkt_v"], d["rent"],
             d["rates"], d["levies"], d["reno"], d["arv"], d["arv_rent"], dropped, drop_amt, now, d["id"]))

def bond(p, r, y=20):
    if p <= 0:
        return 0.0
    m = (r / 100.0) / 12.0
    n = y * 12
    return p * (m * (1 + m) ** n) / ((1 + m) ** n - 1)

def max_loan(pmt, r, y=20):
    if pmt <= 0:
        return 0.0
    m = (r / 100.0) / 12.0
    n = y * 12
    return pmt * ((1 + m) ** n - 1) / (m * (1 + m) ** n)

st.sidebar.header("Parameters")
rate = st.sidebar.number_input("Bond Rate (%)", 7.0, 16.0, 11.25, 0.25)
yrs = st.sidebar.selectbox("Term (Years)", [20, 25, 30], 0)
profit = st.sidebar.number_input("Target Profit (R/mo)", value=1000, step=250)
mgmt = st.sidebar.slider("Maint/Mgmt (%)", 0, 15, 5)
ltv = st.sidebar.slider("Refi LTV (%)", 70, 90, 80)
strict = st.sidebar.checkbox("Strict Rules (<75% BMV, >12% Gross, >=10% Net)", True)
subs = st.sidebar.multiselect("Suburbs", SUBURBS, default=SUBURBS)
prange = st.sidebar.slider("Price Range (R)", 500000, 1500000, (800000, 1000000), 25000)

if st.sidebar.button("Load Sample Deals"):
    samples = [
        {"id": "PTA-101", "title": "2 Bed Townhouse Fixer", "suburb": "Centurion", "url": "https://example.com",
         "curr_p": 840000, "mkt_v": 1150000, "rent": 10500, "rates": 650, "levies": 1350, "reno": 65000, "arv": 1280000, "arv_rent": 12200},
        {"id": "PTA-102", "title": "3 Bed Duplex w/ Loft", "suburb": "Annlin", "url": "https://example.com",
         "curr_p": 890000, "mkt_v": 1220000, "rent": 11200, "rates": 720, "levies": 1400, "reno": 80000, "arv": 1380000, "arv_rent": 13500},
        {"id": "PTA-103", "title": "2 Bed Distressed Flat", "suburb": "Faerie Glen", "url": "https://example.com",
         "curr_p": 810000, "mkt_v": 1100000, "rent": 10200, "rates": 600, "levies": 1450, "reno": 50000, "arv": 1200000, "arv_rent": 11500},
        {"id": "PTA-104", "title": "3 Bed House + Flatlet", "suburb": "Valhalla", "url": "https://example.com",
         "curr_p": 950000, "mkt_v": 1300000, "rent": 12500, "rates": 780, "levies": 0, "reno": 110000, "arv": 1550000, "arv_rent": 15500}
    ]
    for s in samples:
        save_prop(s)
    st.sidebar.success("Loaded!")

st.title("Pretoria BMV Property & BRRRR Engine")
t1, t2 = st.tabs(["Deal Pipeline", "Add / Update Listing"])

with t2:
    with st.form("f1"):
        c1, c2, c3 = st.columns(3)
        lid = c1.text_input("Listing ID")
        title = c2.text_input("Title")
        sub = c3.selectbox("Suburb", SUBURBS)
        c4, c5, c6 = st.columns(3)
        cp = c4.number_input("Asking Price (R)", 100000, 5000000, 850000, 10000)
        mv = c5.number_input("Market Value (R)", 100000, 5000000, 1180000, 10000)
        rent = c6.number_input("Monthly Rent (R)", 1000, 100000, 10500, 250)
        c7, c8, c9 = st.columns(3)
        rates = c7.number_input("Rates (R/mo)", 0, 10000, 650, 50)
        levies = c8.number_input("Levies (R/mo)", 0, 10000, 1300, 50)
        url = c9.text_input("URL", "https://")
        b1, b2, b3 = st.columns(3)
        reno = b1.number_input("Reno Cost (R)", 0, 2000000, 60000, 5000)
        arv = b2.number_input("After-Repair Value (R)", 0, 5000000, 1280000, 10000)
        arv_r = b3.number_input("Post-Reno Rent (R)", 0, 100000, 12200, 250)
        if st.form_submit_button("Save"):
            if lid:
                save_prop({"id": lid.strip(), "title": title, "suburb": sub, "url": url, "curr_p": cp,
                           "mkt_v": mv, "rent": rent, "rates": rates, "levies": levies, "reno": reno, "arv": arv, "arv_rent": arv_r})
                st.success("Saved!")

with t1:
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query("SELECT * FROM props", conn)
    conn.close()
    if df.empty:
        st.info("Click 'Load Sample Deals' in the left sidebar to begin.")
        st.stop()

    df["BMV %"] = (df["curr_p"] / df["mkt_v"] * 100).round(1)
    df["Rent/Price %"] = (df["rent"] / df["curr_p"] * 100).round(2)
    df["Gross Yield %"] = (df["rent"] * 12 / df["curr_p"] * 100).round(2)
    opex = df["rates"] + df["levies"] + (df["rent"] * mgmt / 100.0)
    df["Net Yield %"] = ((df["rent"] - opex) * 12 / df["curr_p"] * 100).round(2)
    df["0% Bond"] = df["curr_p"].apply(lambda x: round(bond(x, rate, yrs), 0))
    df["0% Cashflow"] = (df["rent"] - opex - df["0% Bond"]).round(0)
    df["0% Req Rent"] = (df["0% Bond"] + opex + profit).round(0)
    df["10% Bond"] = (df["curr_p"] * 0.9).apply(lambda x: round(bond(x, rate, yrs), 0))
    df["10% Cashflow"] = (df["rent"] - opex - df["10% Bond"]).round(0)
    df["10% Req Rent"] = (df["10% Bond"] + opex + profit).round(0)
    df["Offer 0% Dep"] = (df["rent"] - opex - profit).apply(lambda x: round(max_loan(x, rate, yrs), 0))
    df["Offer 10% Dep"] = (df["Offer 0% Dep"] / 0.9).round(0)
    close_cost = df["curr_p"].apply(lambda x: (0 if x <= 1100000 else (x - 1100000) * 0.03) + 48000)
    df["Cash Out"] = ((df["arv"] * ltv / 100.0) - df["curr_p"] - df["reno"] - close_cost).round(0)

    fdf = df[(df["suburb"].isin(subs)) & (df["curr_p"].between(prange[0], prange[1]))]
    if strict:
        fdf = fdf[(fdf["BMV %"] < 75) & (fdf["rates"] <= 800) & (fdf["levies"] <= 1500) &
                  (fdf["rent"] >= 10000) & (fdf["Gross Yield %"] > 12) &
                  (fdf["Net Yield %"] >= 10) & (fdf["Rent/Price %"] >= 1.0)]

    st.subheader(f"Qualifying Deals: {len(fdf)}")
    if fdf.empty:
        st.warning("No deals match all strict rules. Uncheck 'Strict Rules' in sidebar to see near-misses.")
        st.stop()

    st.dataframe(fdf[["id", "suburb", "title", "curr_p", "BMV %", "dropped", "drop_amt", "rent",
                      "Rent/Price %", "Gross Yield %", "Net Yield %", "0% Cashflow", "10% Cashflow", "Offer 0% Dep", "Cash Out"]], use_container_width=True)

    sel = st.selectbox("Select Property for Deal Report:", fdf["id"].tolist())
    d = fdf[fdf["id"] == sel].iloc[0]
    st.markdown(f"""
### Deal Report: {d['title']} ({d['suburb']})
* **Price Drop:** {"YES (-R " + f"{d['drop_amt']:,.0f})" if d['dropped'] else "None recorded"}
* **Target Offer for +R{profit:,.0f}/mo (0% Deposit):** **R {d['Offer 0% Dep']:,.0f}**
* **Target Offer for +R{profit:,.0f}/mo (10% Deposit):** **R {d['Offer 10% Dep']:,.0f}**
* **Rent Needed at Asking Price (0% Dep):** **R {d['0% Req Rent']:,.0f}/mo** (Current Cashflow: R {d['0% Cashflow']:,.0f}/mo)
* **Rent Needed at Asking Price (10% Dep):** **R {d['10% Req Rent']:,.0f}/mo** (Current Cashflow: R {d['10% Cashflow']:,.0f}/mo)
* **BRRRR Cash-Out Potential ({ltv}% LTV on R {d['arv']:,.0f} ARV):** **R {d['Cash Out']:,.0f}**
""")
