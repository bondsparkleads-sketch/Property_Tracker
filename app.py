import os
import sqlite3
import streamlit as st
import pandas as pd
from daily_scanner import init_db, upsert_listing, run_full_scan, get_last_scan, parse_pasted_listing, generate_daily_report, SUBURBS, SUBURB_PROOF, PORTAL_LINKS, DB

st.set_page_config(page_title="Pretoria Live Property Engine", layout="wide")
init_db()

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

st.sidebar.header("Live Property Scanner")
default_key = st.secrets.get("TAVILY_API_KEY", "") if hasattr(st, "secrets") else ""
tavily_key = st.sidebar.text_input("Tavily API Key (Free at https://tavily.com)", value=default_key, type="password")
last_scan = get_last_scan()
st.sidebar.caption(f"Last Scan: **{last_scan}**")

if st.sidebar.button("Force Search Now"):
    with st.spinner("Searching active Pretoria listings..."):
        found, last_scan = run_full_scan(force=True, api_key=tavily_key)
    st.sidebar.success(f"Scan done ({last_scan})! Found {found} listings.")

st.sidebar.header("Direct Portal Links (R800k–R1m)")
for s, (p24, pp) in PORTAL_LINKS.items():
    st.sidebar.markdown(f"**{s}:** [P24]({p24}) | [PrivateProp]({pp})")

st.sidebar.header("Parameters")
rate = st.sidebar.number_input("Bond Rate (%)", 7.0, 16.0, 11.25, 0.25)
yrs = st.sidebar.selectbox("Term (Years)", [20, 25, 30], 0)
profit = st.sidebar.number_input("Target Profit (R/mo)", value=1000, step=250)
mgmt = st.sidebar.slider("Maint/Mgmt (%)", 0, 15, 5)
ltv = st.sidebar.slider("Refi LTV (%)", 70, 90, 80)
strict = st.sidebar.checkbox("Strict Rules (<75% BMV, >12% Gross, >=10% Net)", True)
subs = st.sidebar.multiselect("Suburbs", SUBURBS, default=SUBURBS)
prange = st.sidebar.slider("Price Range (R)", 500000, 1500000, (800000, 1000000), 25000)

st.title("Pretoria Live BMV Property & BRRRR Engine")
t1, t2, t3 = st.tabs(["Deal Pipeline", "Daily Report & Links", "Smart Paste & Manage"])

with t2:
    generate_daily_report()
    with open("daily_report.md", "r", encoding="utf-8") as f:
        st.markdown(f.read())
    st.download_button("Download Report (.md)", open("daily_report.md", "rb"), file_name="pretoria_deal_report.md")

with t3:
    st.subheader("1-Paste Live Listing Extractor (From P24 / Private Property)")
    paste_url = st.text_input("Direct Property URL")
    paste_txt = st.text_area("Paste Full Listing Page Text (Ctrl+A, Ctrl+C)", height=90)
    if st.button("Auto-Extract & Save"):
        if paste_txt.strip():
            parsed = parse_pasted_listing(paste_txt, paste_url.strip())
            upsert_listing(parsed)
            generate_daily_report()
            st.success(f"Saved `{parsed['id']}` ({parsed['suburb']}) at R{parsed['curr_p']:,.0f}!")

    st.divider()
    with st.form("f1"):
        c1, c2, c3 = st.columns(3)
        lid = c1.text_input("Reference ID (e.g. REF-1149283)")
        title = c2.text_input("Property Title")
        sub = c3.selectbox("Suburb", SUBURBS)
        c4, c5, c6 = st.columns(3)
        cp = c4.number_input("Asking Price (R)", 100000, 5000000, 850000, 10000)
        mv = c5.number_input("Market Value (R)", 100000, 5000000, 1180000, 10000)
        rent = c6.number_input("Expected Rent (R/mo)", 1000, 100000, 10500, 250)
        c7, c8, c9 = st.columns(3)
        rates = c7.number_input("Rates (R/mo)", 0, 10000, 650, 50)
        levies = c8.number_input("Levies (R/mo)", 0, 10000, 1300, 50)
        url = c9.text_input("Direct Property URL", "https://")
        b1, b2, b3 = st.columns(3)
        reno = b1.number_input("Reno Cost (R)", 0, 2000000, 60000, 5000)
        arv = b2.number_input("After-Repair Value (R)", 0, 5000000, 1280000, 10000)
        arv_r = b3.number_input("Post-Reno Rent (R)", 0, 100000, 12200, 250)
        img_url = st.text_input("Photo Image URL (optional)", "")
        if st.form_submit_button("Save / Update"):
            if lid:
                upsert_listing({"id": lid.strip(), "title": title, "suburb": sub, "url": url, "img": img_url,
                                "curr_p": cp, "mkt_v": mv, "rent": rent, "rates": rates, "levies": levies,
                                "reno": reno, "arv": arv, "arv_rent": arv_r})
                generate_daily_report()
                st.success("Saved!")

    st.divider()
    conn = sqlite3.connect(DB)
    existing_ids = [r[0] for r in conn.execute("SELECT id FROM props").fetchall()]
    if existing_ids:
        del_id = st.selectbox("Delete Listing:", existing_ids)
        if st.button("Delete Selected"):
            conn.execute("DELETE FROM props WHERE id=?", (del_id,))
            conn.commit()
            generate_daily_report()
            st.warning(f"Deleted `{del_id}`!")
    conn.close()

    up_csv = st.file_uploader("Restore CSV Backup", type="csv")
    if up_csv is not None:
        cdf = pd.read_csv(up_csv)
        for _, r in cdf.iterrows():
            upsert_listing(r.to_dict())
        st.success(f"Restored {len(cdf)} listings!")

with t1:
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query("SELECT * FROM props", conn)
    conn.close()
    if df.empty:
        st.info("Get a free Tavily API key at https://tavily.com to auto-scan, OR click any P24/PrivateProp link in the sidebar and paste a listing into Tab 3.")
        st.stop()

    st.download_button("Download CSV Backup", df.to_csv(index=False).encode("utf-8"), "pretoria_live_backup.csv", "text/csv")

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

    st.subheader(f"Qualifying Deals: {len(fdf)} (Total Tracked: {len(df)})")
    if fdf.empty:
        st.warning("No tracked listings meet ALL strict rules yet. Uncheck 'Strict Rules' in sidebar to view all tracked deals.")
        st.stop()

    st.dataframe(fdf[["img", "id", "suburb", "title", "curr_p", "BMV %", "dropped", "drop_amt", "rent",
                      "Rent/Price %", "Gross Yield %", "Net Yield %", "0% Cashflow", "10% Cashflow", "Offer 0% Dep", "Cash Out", "url"]],
                 column_config={"img": st.column_config.ImageColumn("Photo"), "url": st.column_config.LinkColumn("Active Link")}, use_container_width=True)

    sel = st.selectbox("Select Property Reference for Deal Report & Proof:", fdf["id"].tolist())
    d = fdf[fdf["id"] == sel].iloc[0]
    proof_url = SUBURB_PROOF.get(d["suburb"], "https://property24.com")
    equity_rand = d["mkt_v"] - d["curr_p"]
    discount_pct = round(100.0 - d["BMV %"], 1)
    drop_txt = f"YES (-R {d['drop_amt']:,.0f})" if d["dropped"] else "None recorded"

    if d["img"]:
        st.image(d["img"], width=420, caption=f"{d['title']} | Ref: {d['id']}")

    st.subheader(f"Deal Report & Verifiable Proof: {d['title']} | Ref: {d['id']} ({d['suburb']})")
    st.markdown("**1. Step-by-Step Below Market Value (BMV) Calculation**")
    st.markdown(f"* **Comparable Suburb Market Value (`M`):** R {d['mkt_v']:,.0f} | **Asking Price (`P`):** R {d['curr_p']:,.0f}")
    st.markdown(f"* **Step A — Instant Equity Discount:** `R {d['mkt_v']:,.0f} - R {d['curr_p']:,.0f}` = **R {equity_rand:,.0f}**")
    st.markdown(f"* **Step B — Price as % of Market Value:** `(R {d['curr_p']:,.0f} ÷ R {d['mkt_v']:,.0f}) × 100` = **{d['BMV %']}%** *(Rule: `< 75.0%`)*")
    st.markdown(f"* **Step C — Total Discount Below Market Value:** `100% - {d['BMV %']}%` = **{discount_pct}% Below Market Value**")
    st.markdown("**2. Verifiable Proof & Source Links**")
    st.markdown(f"* [Open Active Property Listing ({d['id']})]({d['url']}) | [Verify {d['suburb']} Suburb Comps & Trends]({proof_url}) | [City of Tshwane Valuation Roll](https://e-tshwane.co.za)")
    st.markdown("**3. Deal Engineering & Cash-Flow Structure**")
    st.markdown(f"* **Price Drop:** {drop_txt} | **BRRRR Cash-Out ({ltv}% LTV on R {d['arv']:,.0f} ARV):** **R {d['Cash Out']:,.0f}**")
    st.markdown(f"* **0% Deposit:** Offer **R {d['Offer 0% Dep']:,.0f}** for +R{profit:,.0f}/mo | Rent needed at asking: **R {d['0% Req Rent']:,.0f}/mo** (Current CF: R {d['0% Cashflow']:,.0f}/mo)")
    st.markdown(f"* **10% Deposit:** Offer **R {d['Offer 10% Dep']:,.0f}** for +R{profit:,.0f}/mo | Rent needed at asking: **R {d['10% Req Rent']:,.0f}/mo** (Current CF: R {d['10% Cashflow']:,.0f}/mo)")
# END
