import os
import sqlite3
import streamlit as st
import pandas as pd
from daily_scanner import init_db, upsert_listing, run_full_scan, generate_daily_report, SUBURBS, DB

st.set_page_config(page_title="Pretoria Property Engine", layout="wide")
init_db()
ran_now, last_scan = run_full_scan(force=False)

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

st.sidebar.header("Daily Auto-Scanner")
st.sidebar.caption(f"Last Daily Scan: **{last_scan}**")
if st.sidebar.button("Force Search Now"):
    with st.spinner("Scanning Pretoria suburbs..."):
        _, last_scan = run_full_scan(force=True)
    st.sidebar.success(f"Updated at {last_scan}!")

if st.sidebar.button("Load Sample Deals"):
    samples = [
        {"id": "PTA-101", "title": "2 Bed Townhouse Fixer", "suburb": "Centurion", "url": "https://property24.com",
         "curr_p": 840000, "mkt_v": 1150000, "rent": 10500, "rates": 650, "levies": 1350, "reno": 65000, "arv": 1280000, "arv_rent": 12200},
        {"id": "PTA-102", "title": "3 Bed Duplex w/ Loft", "suburb": "Annlin", "url": "https://property24.com",
         "curr_p": 890000, "mkt_v": 1220000, "rent": 11200, "rates": 720, "levies": 1400, "reno": 80000, "arv": 1380000, "arv_rent": 13500},
        {"id": "PTA-103", "title": "2 Bed Distressed Flat", "suburb": "Faerie Glen", "url": "https://property24.com",
         "curr_p": 810000, "mkt_v": 1100000, "rent": 10200, "rates": 600, "levies": 1450, "reno": 50000, "arv": 1200000, "arv_rent": 11500},
        {"id": "PTA-104", "title": "3 Bed House + Flatlet", "suburb": "Valhalla", "url": "https://property24.com",
         "curr_p": 950000, "mkt_v": 1300000, "rent": 12500, "rates": 780, "levies": 0, "reno": 110000, "arv": 1550000, "arv_rent": 15500}
    ]
    for s in samples:
        upsert_listing(s)
    generate_daily_report()
    st.sidebar.success("Samples loaded!")

st.sidebar.header("Parameters")
rate = st.sidebar.number_input("Bond Rate (%)", 7.0, 16.0, 11.25, 0.25)
yrs = st.sidebar.selectbox("Term (Years)", [20, 25, 30], 0)
profit = st.sidebar.number_input("Target Profit (R/mo)", value=1000, step=250)
mgmt = st.sidebar.slider("Maint/Mgmt (%)", 0, 15, 5)
ltv = st.sidebar.slider("Refi LTV (%)", 70, 90, 80)
strict = st.sidebar.checkbox("Strict Rules (<75% BMV, >12% Gross, >=10% Net)", True)
subs = st.sidebar.multiselect("Suburbs", SUBURBS, default=SUBURBS)
prange = st.sidebar.slider("Price Range (R)", 500000, 1500000, (800000, 1000000), 25000)

st.title("Pretoria BMV Property & BRRRR Engine")
t1, t2, t3 = st.tabs(["Deal Pipeline", "Daily Search Report & Links", "Add / Backup CSV"])

with t2:
    if not os.path.exists("daily_report.md"):
        generate_daily_report()
    with open("daily_report.md", "r", encoding="utf-8") as f:
        st.markdown(f.read())
    st.download_button("Download Daily Report (.md)", open("daily_report.md", "rb"), file_name="pretoria_daily_report.md")

with t3:
    st.subheader("Restore / Upload CSV Backup")
    up_csv = st.file_uploader("Upload saved CSV backup", type="csv")
    if up_csv is not None:
        cdf = pd.read_csv(up_csv)
        for _, r in cdf.iterrows():
            upsert_listing(r.to_dict())
        generate_daily_report()
        st.success(f"Restored {len(cdf)} listings!")

    st.subheader("Add or Update Single Property")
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
                upsert_listing({"id": lid.strip(), "title": title, "suburb": sub, "url": url, "curr_p": cp,
                                "mkt_v": mv, "rent": rent, "rates": rates, "levies": levies, "reno": reno, "arv": arv, "arv_rent": arv_r})
                generate_daily_report()
                st.success("Saved!")

with t1:
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query("SELECT * FROM props", conn)
    conn.close()
    if df.empty:
        st.info("Click 'Force Search Now', 'Load Sample Deals', or upload a CSV in Tab 3.")
        st.stop()

    st.download_button("Download Full Database Backup (CSV)", df.to_csv(index=False).encode("utf-8"), "pretoria_deals_backup.csv", "text/csv")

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
                      "Rent/Price %", "Gross Yield %", "Net Yield %", "0% Cashflow", "10% Cashflow", "Offer 0% Dep", "Cash Out", "url"]],
                 column_config={"url": st.column_config.LinkColumn("Listing Link")}, use_container_width=True)

    sel = st.selectbox("Select Property for Deal Report:", fdf["id"].tolist())
    d = fdf[fdf["id"] == sel].iloc[0]
    st.markdown(f"""
### Deal Report: {d['title']} ({d['suburb']}) — [Open Listing]({d['url']})
* **Price Drop:** {"YES (-R " + f"{d['drop_amt']:,.0f})" if d['dropped'] else "None recorded"}
* **Target Offer for +R{profit:,.0f}/mo (0% Deposit):** **R {d['Offer 0% Dep']:,.0f}**
* **Target Offer for +R{profit:,.0f}/mo (10% Deposit):** **R {d['Offer 10% Dep']:,.0f}**
* **Rent Needed at Asking Price (0% Dep):** **R {d['0% Req Rent']:,.0f}/mo** (Current Cashflow: R {d['0% Cashflow']:,.0f}/mo)
* **Rent Needed at Asking Price (10% Dep):** **R {d['10% Req Rent']:,.0f}/mo** (Current Cashflow: R {d['10% Cashflow']:,.0f}/mo)
* **BRRRR Cash-Out Potential ({ltv}% LTV on R {d['arv']:,.0f} ARV):** **R {d['Cash Out']:,.0f}**
""")
