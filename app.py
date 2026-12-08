import streamlit as st
import pandas as pd
import numpy as np
from database import init_db, upsert_property, load_all_properties, load_price_history
from sa_costs import calculate_sa_closing_costs, calculate_monthly_bond, max_loan_from_payment

st.set_page_config(page_title="Pretoria BMV Property Deal Engine", layout="wide")
init_db()

TARGET_SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

def analyze_deal(row, interest_rate: float, loan_term: int, target_profit: float, mgmt_fee_pct: float, refi_ltv_pct: float):
    price = row['current_price']
    mkt_val = row['market_value']
    rent = row['est_rent']
    rates = row['rates']
    levies = row['levies']
    reno = row['reno_cost']
    arv = row['arv'] if row['arv'] > 0 else mkt_val
    arv_rent = row['arv_rent'] if row['arv_rent'] > 0 else rent
    
    # 1. Core Ratios
    bmv_pct = (price / mkt_val) * 100 if mkt_val > 0 else 100
    rent_to_price_pct = (rent / price) * 100 if price > 0 else 0
    gross_yield = ((rent * 12) / price) * 100 if price > 0 else 0
    
    monthly_mgmt = rent * (mgmt_fee_pct / 100)
    monthly_opex = rates + levies + monthly_mgmt
    net_annual_rent = (rent - monthly_opex) * 12
    
    # User Formula: Net Yield = Net Annual Rent / Purchase Price (Target >= 10%)
    net_yield = (net_annual_rent / price) * 100 if price > 0 else 0
    max_price_at_10pct_yield = net_annual_rent / 0.10
    
    # 2. Closing Costs
    costs_0 = calculate_sa_closing_costs(price, price)
    costs_10 = calculate_sa_closing_costs(price, price * 0.90)
    
    # 3. 0% Deposit Scenario
    bond_0 = calculate_monthly_bond(price, interest_rate, loan_term)
    cf_0 = rent - monthly_opex - bond_0
    req_rent_0 = bond_0 + monthly_opex + target_profit
    
    # 4. 10% Deposit Scenario
    bond_10 = calculate_monthly_bond(price * 0.90, interest_rate, loan_term)
    cf_10 = rent - monthly_opex - bond_10
    req_rent_10 = bond_10 + monthly_opex + target_profit
    
    # 5. Engineered Offer Price for +R1,000 Monthly Cash Flow
    max_allowable_bond_pmt = rent - monthly_opex - target_profit
    eng_price_0 = max_loan_from_payment(max_allowable_bond_pmt, interest_rate, loan_term)
    eng_price_10 = eng_price_0 / 0.90 if eng_price_0 > 0 else 0.0
    
    # 6. BRRRR / Renovation & Cash-Out Refinance Math
    new_refi_bond = arv * (refi_ltv_pct / 100)
    cash_out_after_reno = new_refi_bond - price - reno - costs_0['total_closing']
    post_refi_bond_pmt = calculate_monthly_bond(new_refi_bond, interest_rate, loan_term)
    post_refi_opex = rates + levies + (arv_rent * (mgmt_fee_pct / 100))
    post_refi_cf = arv_rent - post_refi_opex - post_refi_bond_pmt
    
    return pd.Series({
        "BMV %": round(bmv_pct, 1),
        "Rent-to-Price %": round(rent_to_price_pct, 2),
        "Gross Yield %": round(gross_yield, 2),
        "Net Yield %": round(net_yield, 2),
        "10% Cap Val (R)": round(max_price_at_10pct_yield, 0),
        "Monthly OpEx (R)": round(monthly_opex, 0),
        "Closing Costs 0% (R)": round(costs_0['total_closing'], 0),
        "0% Dep Bond (R)": round(bond_0, 0),
        "0% Dep Cashflow (R)": round(cf_0, 0),
        "0% Dep Req Rent (R)": round(req_rent_0, 0),
        "10% Dep Bond (R)": round(bond_10, 0),
        "10% Dep Cashflow (R)": round(cf_10, 0),
        "10% Dep Req Rent (R)": round(req_rent_10, 0),
        "Target Offer 0% Dep (R)": round(eng_price_0, 0),
        "Target Offer 10% Dep (R)": round(eng_price_10, 0),
        "Refi New Bond (R)": round(new_refi_bond, 0),
        "Net Cash Out (R)": round(cash_out_after_reno, 0),
        "Post-Refi Cashflow (R)": round(post_refi_cf, 0)
    })

# --- SIDEBAR CONTROLS ---
st.sidebar.header("⚙️ Financing & Deal Assumptions")
interest_rate = st.sidebar.number_input("Bond Interest Rate (%)", min_value=7.0, max_value=16.0, value=11.25, step=0.25)
loan_term = st.sidebar.selectbox("Bond Term (Years)", [20, 25, 30], index=0)
target_profit = st.sidebar.number_input("Min Monthly Net Profit (R)", value=1000, step=250)
mgmt_fee_pct = st.sidebar.slider("Maintenance / Vacancy / Mgmt (%)", 0, 15, 5)
refi_ltv_pct = st.sidebar.slider("BRRRR Refinance LTV (%)", 70, 90, 80)

st.sidebar.header("🔍 Strict Criteria Filters")
apply_strict_filters = st.sidebar.checkbox("Enforce All Strict Investment Rules", value=True)
selected_suburbs = st.sidebar.multiselect("Suburbs", TARGET_SUBURBS, default=TARGET_SUBURBS)
price_range = st.sidebar.slider("Asking Price Range (R)", 500000, 1500000, (800000, 1000000), step=25000)

if st.sidebar.button("Load Sample Pretoria Deals"):
    samples = [
        {"listing_id": "PTA-101", "title": "2 Bed Townhouse - Fixer Upper", "suburb": "Centurion", "url": "https://example.com",
         "current_price": 840000, "market_value": 1150000, "est_rent": 10500, "rates": 650, "levies": 1350,
         "reno_cost": 65000, "arv": 1280000, "arv_rent": 12200},
        {"listing_id": "PTA-102", "title": "3 Bed Duplex w/ Loft Potential", "suburb": "Annlin", "url": "https://example.com",
         "current_price": 890000, "market_value": 1220000, "est_rent": 11200, "rates": 720, "levies": 1400,
         "reno_cost": 80000, "arv": 1380000, "arv_rent": 13500},
        {"listing_id": "PTA-103", "title": "2 Bed Flat - Distressed Seller", "suburb": "Faerie Glen", "url": "https://example.com",
         "current_price": 810000, "market_value": 1100000, "est_rent": 10200, "rates": 600, "levies": 1450,
         "reno_cost": 50000, "arv": 1200000, "arv_rent": 11500},
        {"listing_id": "PTA-104", "title": "3 Bed House (Subdivision/Flatlet)", "suburb": "Valhalla", "url": "https://example.com",
         "current_price": 950000, "market_value": 1300000, "est_rent": 12500, "rates": 780, "levies": 0,
         "reno_cost": 110000, "arv": 1550000, "arv_rent": 15500},
    ]
    for s in samples:
        upsert_property(s)
    st.sidebar.success("Sample deals loaded! Re-save any ID with a lower price to see Price Drop tracking.")

# --- MAIN APP ---
st.title("🏢 Pretoria BMV Property & BRRRR Deal Engine")
st.markdown("Tracks **Centurion, Montana, Annlin, Faerie Glen, Garsfontein & Valhalla** for <75% BMV deals, price drops, and cash-out engineering.")

tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Deal Pipeline & Structuring Report",
    "➕ Add / Update Listing",
    "📁 Bulk CSV Upload",
    "🔖 1-Click Browser Extractor"
])

with tab2:
    st.subheader("Log or Update a Property Listing")
    st.caption("Tip: Enter an existing Listing ID with a lower Asking Price to record a Price Drop.")
    with st.form("entry_form"):
        c1, c2, c3 = st.columns(3)
        l_id = c1.text_input("Listing ID (e.g., P24-1149283)")
        title = c2.text_input("Property Title / Complex")
        suburb = c3.selectbox("Suburb", TARGET_SUBURBS)
        
        c4, c5, c6 = st.columns(3)
        curr_price = c4.number_input("Asking Price (R)", min_value=100000, value=850000, step=10000)
        mkt_val = c5.number_input("Current Market Value (R)", min_value=100000, value=1180000, step=10000)
        est_rent = c6.number_input("Current Expected Rent (R)", min_value=1000, value=10500, step=250)
        
        c7, c8, c9 = st.columns(3)
        rates = c7.number_input("Monthly Rates & Taxes (R)", min_value=0, value=650, step=50)
        levies = c8.number_input("Monthly Levies (R)", min_value=0, value=1300, step=50)
        url = c9.text_input("Listing URL", value="https://")
        
        st.markdown("**BRRRR / Value-Add Improvement Estimates (Optional)**")
        b1, b2, b3 = st.columns(3)
        reno_cost = b1.number_input("Est. Renovation Cost (R)", min_value=0, value=60000, step=5000)
        arv = b2.number_input("After-Repair Market Value (ARV) (R)", min_value=0, value=1280000, step=10000)
        arv_rent = b3.number_input("Post-Renovation Monthly Rent (R)", min_value=0, value=12200, step=250)
        
        if st.form_submit_button("Save & Analyze Property"):
            if l_id:
                upsert_property({
                    "listing_id": l_id.strip(), "title": title, "suburb": suburb, "url": url,
                    "current_price": curr_price, "market_value": mkt_val, "est_rent": est_rent,
                    "rates": rates, "levies": levies, "reno_cost": reno_cost, "arv": arv, "arv_rent": arv_rent
                })
                st.success(f"Saved {l_id}!")
            else:
                st.error("Please enter a Listing ID.")

with tab3:
    st.subheader("Bulk Import via CSV")
    st.markdown("Required columns: `listing_id, title, suburb, url, current_price, market_value, est_rent, rates, levies` (Optional: `reno_cost, arv, arv_rent`)")
    uploaded_file = st.file_uploader("Upload CSV", type="csv")
    if uploaded_file is not None:
        csv_df = pd.read_csv(uploaded_file)
        for _, r in csv_df.iterrows():
            upsert_property(r.to_dict())
        st.success(f"Imported {len(csv_df)} properties!")

with tab4:
    st.subheader("🔖 Quick-Capture Browser Bookmarklet")
    st.markdown("""
    Because South African property portals block automated bots, use this **1-Click Bookmarklet** while browsing listings in Chrome/Edge:
    1. Create a new bookmark in your browser bar named **`Grab Pretoria Deal`**.
    2. Paste the JavaScript code below into the **URL** field of the bookmark.
    3. When viewing a property on Property24 or Private Property, click the bookmark—it will copy the page URL, title, and detected price to your clipboard ready to paste into Tab 2.
    """)
    st.code("""javascript:(function(){const txt=document.body.innerText;const priceMatch=txt.match(/R\\s?[0-9\\s]{5,10}/);const price=priceMatch?priceMatch[0].replace(/[^0-9]/g,''):'850000';const info=`URL: ${window.location.href} | Title: ${document.title} | Price: R${price}`;navigator.clipboard.writeText(info);alert('Copied listing info to clipboard:\\n'+info);})();""", language="javascript")

with tab1:
    df = load_all_properties()
    if df.empty:
