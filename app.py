import streamlit as st
import pandas as pd
import numpy as np
from database import init_db, upsert_property, load_all_properties

# Page Config
st.set_page_config(page_title="Pretoria BMV Property Deal Analyzer", layout="wide")
init_db()

# Constants & User Criteria
TARGET_SUBURBS = ["Centurion", "Montana", "Annlin", "Faerie Glen", "Garsfontein", "Valhalla"]

def calculate_monthly_bond(principal: float, annual_rate_pct: float, years: int = 20) -> float:
    if principal <= 0:
        return 0.0
    monthly_rate = (annual_rate_pct / 100) / 12
    n_payments = years * 12
    return principal * (monthly_rate * (1 + monthly_rate) ** n_payments) / ((1 + monthly_rate) ** n_payments - 1)

def max_loan_from_payment(monthly_payment: float, annual_rate_pct: float, years: int = 20) -> float:
    if monthly_payment <= 0:
        return 0.0
    monthly_rate = (annual_rate_pct / 100) / 12
    n_payments = years * 12
    return monthly_payment * ((1 + monthly_rate) ** n_payments - 1) / (monthly_rate * (1 + monthly_rate) ** n_payments)

def analyze_deal(row, interest_rate: float, loan_term: int, target_profit: float, mgmt_fee_pct: float):
    price = row['current_price']
    mkt_val = row['market_value']
    rent = row['est_rent']
    rates = row['rates']
    levies = row['levies']
    
    # 1. BMV & Ratio Checks
    bmv_pct = (price / mkt_val) * 100 if mkt_val > 0 else 100
    rent_to_price_pct = (rent / price) * 100 if price > 0 else 0
    
    # 2. Yields
    gross_annual_rent = rent * 12
    gross_yield = (gross_annual_rent / price) * 100 if price > 0 else 0
    
    monthly_mgmt = rent * (mgmt_fee_pct / 100)
    monthly_opex = rates + levies + monthly_mgmt
    net_annual_rent = (rent - monthly_opex) * 12
    
    # User Formula: Net Yield = Net Annual Rent / Purchase Price (Target >= 10%)
    net_yield = (net_annual_rent / price) * 100 if price > 0 else 0
    # Implied Max Purchase Price at 10% Net Yield Cap Rate
    max_price_at_10pct_yield = net_annual_rent / 0.10
    
    # 3. Bond & Cash Flow Scenarios (0% vs 10% Deposit)
    bond_0_dep = calculate_monthly_bond(price, interest_rate, loan_term)
    cf_0_dep = rent - monthly_opex - bond_0_dep
    req_rent_0_dep = bond_0_dep + monthly_opex + target_profit
    
    bond_10_dep = calculate_monthly_bond(price * 0.90, interest_rate, loan_term)
    cf_10_dep = rent - monthly_opex - bond_10_dep
    req_rent_10_dep = bond_10_dep + monthly_opex + target_profit
    
    # 4. Engineered Offer Price for +R1,000 Monthly Cash Flow
    max_allowable_bond_pmt = rent - monthly_opex - target_profit
    engineered_price_0_dep = max_loan_from_payment(max_allowable_bond_pmt, interest_rate, loan_term)
    engineered_price_10_dep = engineered_price_0_dep / 0.90 if engineered_price_0_dep > 0 else 0.0
    
    return pd.Series({
        "BMV %": round(bmv_pct, 1),
        "Rent-to-Price %": round(rent_to_price_pct, 2),
        "Gross Yield %": round(gross_yield, 2),
        "Net Yield %": round(net_yield, 2),
        "10% Cap Val (R)": round(max_price_at_10pct_yield, 0),
        "Monthly OpEx (R)": round(monthly_opex, 0),
        "0% Dep Bond (R)": round(bond_0_dep, 0),
        "0% Dep Cashflow (R)": round(cf_0_dep, 0),
        "0% Dep Req Rent (R)": round(req_rent_0_dep, 0),
        "10% Dep Bond (R)": round(bond_10_dep, 0),
        "10% Dep Cashflow (R)": round(cf_10_dep, 0),
        "10% Dep Req Rent (R)": round(req_rent_10_dep, 0),
        "Target Offer 0% Dep (R)": round(engineered_price_0_dep, 0),
        "Target Offer 10% Dep (R)": round(engineered_price_10_dep, 0),
    })

# --- SIDEBAR: Financing & Filter Parameters ---
st.sidebar.header("⚙️ Deal & Bond Parameters")
interest_rate = st.sidebar.number_input("Bond Interest Rate (%)", min_value=7.0, max_value=16.0, value=11.25, step=0.25)
loan_term = st.sidebar.selectbox("Bond Term (Years)", [20, 25, 30], index=0)
target_profit = st.sidebar.number_input("Min Monthly Net Profit (R)", value=1000, step=250)
mgmt_fee_pct = st.sidebar.slider("Maintenance / Vacancy / Mgmt (%)", 0, 15, 5)

st.sidebar.header("🔍 Strict Criteria Filters")
apply_strict_filters = st.sidebar.checkbox("Enforce All Strict Investment Rules", value=True)
selected_suburbs = st.sidebar.multiselect("Suburbs", TARGET_SUBURBS, default=TARGET_SUBURBS)
price_range = st.sidebar.slider("Asking Price Range (R)", 500000, 1500000, (800000, 1000000), step=25000)

# --- SEED SAMPLE DATA BUTTON (For Instant Testing) ---
if st.sidebar.button("Load Sample Pretoria Deals"):
    samples = [
        {"listing_id": "PTA-101", "title": "2 Bed Townhouse - Fixer Upper", "suburb": "Centurion", "url": "https://example.com",
         "current_price": 840000, "market_value": 1150000, "est_rent": 10500, "rates": 650, "levies": 1350},
        {"listing_id": "PTA-102", "title": "3 Bed Duplex w/ Loft Potential", "suburb": "Annlin", "url": "https://example.com",
         "current_price": 890000, "market_value": 1220000, "est_rent": 11200, "rates": 720, "levies": 1400},
        {"listing_id": "PTA-103", "title": "2 Bed Flat - Distressed Seller", "suburb": "Faerie Glen", "url": "https://example.com",
         "current_price": 810000, "market_value": 1100000, "est_rent": 10200, "rates": 600, "levies": 1450},
        {"listing_id": "PTA-104", "title": "3 Bed House (Subdivision/Flatlet)", "suburb": "Valhalla", "url": "https://example.com",
         "current_price": 950000, "market_value": 1300000, "est_rent": 12500, "rates": 780, "levies": 0},
    ]
    for s in samples:
        upsert_property(s)
    st.sidebar.success("Sample Pretoria deals loaded! Re-click with lower prices to test Price Drop tracking.")

# --- MAIN DASHBOARD ---
st.title("🏢 Pretoria Below-Market-Value (BMV) Property Deal Engine")
st.markdown("Tracks **Centurion, Montana, Annlin, Faerie Glen, Garsfontein & Valhalla** for high-yield BRRRR & cash-flow deals.")

# Tabs for Data Entry vs Deal Analysis
tab1, tab2, tab3 = st.tabs(["📊 Deal Pipeline & Structuring Report", "➕ Add / Update Listing (Track Drops)", "📁 Bulk CSV Upload"])

with tab2:
    st.subheader("Log or Update a Property Listing")
    st.caption("Entering an existing Listing ID with a lower price automatically triggers the Price Drop tracker.")
    with st.form("entry_form"):
        c1, c2, c3 = st.columns(3)
        l_id = c1.text_input("Listing ID (e.g., P24-1149283)")
        title = c2.text_input("Property Title / Street")
        suburb = c3.selectbox("Suburb", TARGET_SUBURBS)
        
        c4, c5, c6 = st.columns(3)
        curr_price = c4.number_input("Asking Price (R)", min_value=100000, value=850000, step=10000)
        mkt_val = c5.number_input("Comparable Market Value (R)", min_value=100000, value=1180000, step=10000)
        est_rent = c6.number_input("Expected Monthly Rent (R)", min_value=1000, value=10500, step=250)
        
        c7, c8, c9 = st.columns(3)
        rates = c7.number_input("Monthly Rates & Taxes (R)", min_value=0, value=650, step=50)
        levies = c8.number_input("Monthly Levies (R)", min_value=0, value=1300, step=50)
        url = c9.text_input("Listing URL", value="https://")
        
        if st.form_submit_button("Save & Analyze Property"):
            if l_id:
                upsert_property({
                    "listing_id": l_id.strip(), "title": title, "suburb": suburb, "url": url,
                    "current_price": curr_price, "market_value": mkt_val, "est_rent": est_rent,
                    "rates": rates, "levies": levies
                })
                st.success(f"Saved {l_id}! Check the Deal Pipeline tab.")
            else:
                st.error("Listing ID is required to track price drops.")

with tab3:
    st.subheader("Upload Scraped / Exported CSV")
    st.markdown("Required columns: `listing_id, title, suburb, url, current_price, market_value, est_rent, rates, levies`")
    uploaded_file = st.file_uploader("Choose CSV", type="csv")
    if uploaded_file is not None:
        csv_df = pd.read_csv(uploaded_file)
        for _, r in csv_df.iterrows():
            upsert_property(r.to_dict())
        st.success(f"Imported and updated {len(csv_df)} properties!")

with tab1:
    df = load_all_properties()
    if df.empty:
        st.info("No properties in database yet. Click **'Load Sample Pretoria Deals'** in the sidebar or add a property.")
    else:
        # Run Financial Engine
        metrics_df = df.apply(
            analyze_deal,
            axis=1,
            interest_rate=interest_rate,
            loan_term=loan_term,
            target_profit=target_profit,
            mgmt_fee_pct=mgmt_fee_pct
        )
        full_df = pd.concat([df, metrics_df], axis=1)
        
        # Apply Suburb & Price Range Filter
        filtered = full_df[
            (full_df['suburb'].isin(selected_suburbs)) &
            (full_df['current_price'] >= price_range[0]) &
            (full_df['current_price'] <= price_range[1])
        ]
        
        # Apply Strict Criteria Checkboxes
        if apply_strict_filters:
            filtered = filtered[
                (filtered['BMV %'] < 75.0) &
                (filtered['rates'] <= 800) &
                (filtered['levies'] <= 1500) &
                (filtered['est_rent'] >= 10000) &
                (filtered['Gross Yield %'] > 12.0) &
                (filtered['Net Yield %'] >= 10.0) &
                (filtered['Rent-to-Price %'] >= 1.0)
            ]
        
        st.subheader(f"Qualifying Deals Found: {len(filtered)}")
        
        if filtered.empty:
            st.warning("No properties meet ALL strict thresholds simultaneously at current interest rates. Uncheck 'Enforce All Strict Investment Rules' in the sidebar to see near-misses and engineered offer prices.")
        else:
            display_cols = [
                "listing_id", "suburb", "title", "current_price", "market_value", "BMV %",
                "price_dropped", "drop_amount", "est_rent", "Rent-to-Price %",
