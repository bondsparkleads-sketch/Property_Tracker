"""Centurion Verified-Comparables Deal Finder. Run: streamlit run app.py.
Uses only user-supplied/authorised listing and registered-sale data. No unauthorised scraping.
"""
import io
import json
import math
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title='Centurion Property Deal Finder', page_icon='🏡', layout='wide')
DB = Path('centurion_deals.sqlite3')  # Set to a persistent mounted disk in production.
LISTING_COLS = ['area','source','source_id','url','suburb','property_type','address_label','floor_m2','erf_m2',
                'beds','baths','asking_price','observed_date','condition','status','rent_pm','levy_pm','rates_pm']
SOLD_COLS = ['area','sale_id','source','registration_date','suburb','property_type','floor_m2','erf_m2',
             'beds','sale_price','arms_length','address_label']
CATS = ['House','Townhouse','Apartment','Duplex','Cluster','Other residential']

st.markdown('''<style>.block-container{max-width:1450px;padding-top:1.4rem}
[data-testid="stMetric"]{border:1px solid #699a9c55;padding:12px;border-radius:12px}
</style>''',unsafe_allow_html=True)


def connection():
    c = sqlite3.connect(DB, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c


def query(sql, args=()):
    with connection() as c:
        return pd.read_sql_query(sql,c,params=args)


def setup():
    with connection() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS listings(
          id TEXT PRIMARY KEY,source TEXT NOT NULL,source_id TEXT NOT NULL,url TEXT,
          suburb TEXT NOT NULL,property_type TEXT NOT NULL,address_label TEXT,
          floor_m2 REAL,erf_m2 REAL,beds INTEGER,baths REAL,condition TEXT,status TEXT,
          rent_pm REAL,levy_pm REAL,rates_pm REAL,updated_at TEXT);
        CREATE TABLE IF NOT EXISTS price_observations(
          id TEXT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
          observed_date TEXT NOT NULL,asking_price REAL NOT NULL CHECK(asking_price>0),
          PRIMARY KEY(id,observed_date));
        CREATE TABLE IF NOT EXISTS sold_comps(
          sale_id TEXT PRIMARY KEY,source TEXT,registration_date TEXT,
          suburb TEXT NOT NULL,property_type TEXT NOT NULL,floor_m2 REAL,erf_m2 REAL,
          beds INTEGER,sale_price REAL,arms_length INTEGER,address_label TEXT);
        CREATE INDEX IF NOT EXISTS idx_prices_id_date ON price_observations(id,observed_date);
        CREATE INDEX IF NOT EXISTS idx_comps_local ON sold_comps(suburb,property_type,registration_date);
        ''')


def cash(v):
    return 'N/A' if v is None or not math.isfinite(float(v)) else f'R{float(v):,.0f}'


def finite(value,name,allow_zero=False):
    n=float(value)
    if not math.isfinite(n) or (n<0 if allow_zero else n<=0):
        raise ValueError(name+' must be '+('non-negative' if allow_zero else 'positive'))
    return n


def iso(d):return date.fromisoformat(str(d)[:10]).isoformat()


def na(v):return v is None or (isinstance(v,float) and math.isnan(v)) or str(v).strip()==''


def optional_num(v,field,integer=False):
    if na(v):return None
    n=finite(v,field,allow_zero=True)
    if integer and not n.is_integer():raise ValueError(field+' must be whole number')
    return int(n) if integer else n


def img_type(v):
    v=str(v).strip().title()
    if v not in CATS:raise ValueError('Unsupported property type: '+v)
    return v


def validate_listing(r):
    if str(r.get('area','')).strip().casefold()!='centurion':raise ValueError('only explicitly labelled Centurion listings are accepted')
    source=str(r['source']).strip();code=str(r['source_id']).strip()
    if not source or not code:raise ValueError('source and source_id are required')
    suburb=' '.join(str(r['suburb']).strip().split())
    if not suburb:raise ValueError('suburb is required')
    d=iso(r['observed_date'])
    if d>date.today().isoformat():raise ValueError('future observation date')
    status=str(r.get('status','Active')).strip().title() or 'Active'
    if status not in ('Active','Pending','Sold','Withdrawn'):raise ValueError('status must be Active, Pending, Sold or Withdrawn')
    url=str(r.get('url','')).strip()
    if url and urlparse(url).scheme!='https':raise ValueError('URL must be HTTPS')
    row=dict(id=source.casefold()+'::'+code,source=source,source_id=code,url=url,
       suburb=suburb,property_type=img_type(r['property_type']),
       address_label=str(r.get('address_label','')).strip(),
       floor_m2=optional_num(r.get('floor_m2'),'floor_m2'),
       erf_m2=optional_num(r.get('erf_m2'),'erf_m2'),
       beds=optional_num(r.get('beds'),'beds',True),baths=optional_num(r.get('baths'),'baths'),
       condition=str(r.get('condition','Unknown')).strip() or 'Unknown',status=status,
       rent_pm=optional_num(r.get('rent_pm'),'rent_pm'),
       levy_pm=optional_num(r.get('levy_pm'),'levy_pm'),
       rates_pm=optional_num(r.get('rates_pm'),'rates_pm'),
       updated_at=d,asking_price=finite(r['asking_price'],'asking_price'))
    if row['floor_m2'] is None:raise ValueError('floor_m2 required for comparable matching')
    return row


def import_listings(frame):
    missing=set(LISTING_COLS)-set(frame.columns)
    if missing:raise ValueError('Missing listing columns: '+', '.join(sorted(missing)))
    items=[]
    for ix,r in frame.fillna('').iterrows():
        try:items.append(validate_listing(r.to_dict()))
        except Exception as e:raise ValueError(f'Listings CSV row {ix+2}: {e}') from e
    with connection() as c:
        for r in items:
            cols=[x for x in r if x!='asking_price']
            c.execute('''INSERT INTO listings('''+','.join(cols)+''') VALUES ('''+','.join('?'*len(cols))+''')
             ON CONFLICT(id) DO UPDATE SET source=excluded.source,source_id=excluded.source_id,
             url=excluded.url,suburb=excluded.suburb,property_type=excluded.property_type,
             address_label=excluded.address_label,floor_m2=excluded.floor_m2,erf_m2=excluded.erf_m2,
             beds=excluded.beds,baths=excluded.baths,condition=excluded.condition,status=excluded.status,
             rent_pm=excluded.rent_pm,levy_pm=excluded.levy_pm,rates_pm=excluded.rates_pm,
             updated_at=CASE WHEN excluded.updated_at>=COALESCE(listings.updated_at,'')
               THEN excluded.updated_at ELSE listings.updated_at END''',[r[x] for x in cols])
            # Same-day provider snapshots are upserted. A genuine earlier drop remains in history.
            c.execute('''INSERT INTO price_observations(id,observed_date,asking_price)
               VALUES (?,?,?) ON CONFLICT(id,observed_date) DO UPDATE SET asking_price=excluded.asking_price''',
               (r['id'],r['updated_at'],r['asking_price']))
    return len(items)


def import_sold(frame):
    missing=set(SOLD_COLS)-set(frame.columns)
    if missing:raise ValueError('Missing sold columns: '+', '.join(sorted(missing)))
    payload=[]
    for ix,r in frame.fillna('').iterrows():
        try:
            d=r.to_dict();day=iso(d['registration_date'])
            if str(d.get('area','')).strip().casefold()!='centurion':raise ValueError('only Centurion sold comparables are accepted')
            if day>date.today().isoformat():raise ValueError('future registration date')
            status=str(d['arms_length']).strip().lower()
            if status not in ('yes','no'):raise ValueError('arms_length needs yes or no')
            payload.append((str(d['sale_id']).strip(),str(d['source']).strip(),day,
                str(d['suburb']).strip(),img_type(d['property_type']),
                finite(d['floor_m2'],'floor_m2'),optional_num(d.get('erf_m2'),'erf_m2'),
                optional_num(d.get('beds'),'beds',True),finite(d['sale_price'],'sale_price'),
                1 if status=='yes' else 0,str(d.get('address_label','')).strip()))
            if not payload[-1][0] or not payload[-1][1] or not payload[-1][3]:raise ValueError('sale_id,source,suburb required')
        except Exception as e:raise ValueError(f'Sold CSV row {ix+2}: {e}') from e
    with connection() as c:
        c.executemany('''INSERT OR REPLACE INTO sold_comps
          (sale_id,source,registration_date,suburb,property_type,floor_m2,erf_m2,beds,
          sale_price,arms_length,address_label) VALUES (?,?,?,?,?,?,?,?,?,?,?)''',payload)
    return len(payload)


def authorised_feed(url,token):
    """OPTIONAL authorised JSON endpoint; never scrape portal HTML.
    Expected response JSON: {"listings":[{...LISTING_COLS...}, ...]}.
    """
    from ipaddress import ip_address
    from socket import getaddrinfo
    p=urlparse(url)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):
        raise ValueError('Use an authorised HTTPS address on port 443')
    # Reject localhost, private, reserved and cloud metadata endpoints, including DNS resolutions.
    for result in getaddrinfo(p.hostname,443):
        ip=ip_address(result[4][0])
        if not ip.is_global:raise ValueError('Private/internal feed hosts are not permitted')
    response=requests.get(url,headers={'Authorization':'Bearer '+token} if token else {},
                          timeout=15,allow_redirects=False)
    response.raise_for_status()
    result=response.json()
    if not isinstance(result,dict) or not isinstance(result.get('listings'),list):
        raise ValueError('Expected JSON object containing a listings array')
    return pd.DataFrame(result['listings'])


def latest_listings():
    return query('''SELECT l.*,p.asking_price,p.observed_date FROM listings l
             JOIN price_observations p ON p.id=l.id WHERE p.observed_date=
             (SELECT MAX(t.observed_date) FROM price_observations t WHERE t.id=l.id)''')


def price_changes(listing_id):
    d=query('SELECT observed_date,asking_price FROM price_observations WHERE id=? ORDER BY observed_date',(listing_id,))
    if d.empty:return None
    prices=d.asking_price.to_numpy(dtype=float)
    drops=[(d.iloc[i].observed_date,float(prices[i-1]-prices[i])) for i in range(1,len(d)) if prices[i]<prices[i-1]]
    return dict(first=float(prices[0]),current=float(prices[-1]),count=len(drops),
        total_drop=float(prices[0]-prices[-1]),gross_reductions=sum(amount for _,amount in drops),
        events=drops,d=d)


def comps_for(item,size_tolerance=.20,erf_tolerance=.35):
    joined=query('SELECT * FROM sold_comps')
    if joined.empty:return joined
    days_ago=date.today()-timedelta(days=365)
    df=joined[(pd.to_datetime(joined.registration_date)>=pd.Timestamp(days_ago)) &
          (pd.to_datetime(joined.registration_date)<=pd.Timestamp(date.today())) &
          (joined.arms_length==1)].copy()
    df=df[(df.suburb.str.casefold()==str(item['suburb']).casefold()) &
          (df.property_type.str.casefold()==str(item['property_type']).casefold())]
    size=float(item['floor_m2'])
    df=df[(df.floor_m2>=size*(1-size_tolerance))&(df.floor_m2<=size*(1+size_tolerance))]
    if pd.notna(item.get('beds')):
        df=df[df.beds.notna() & ((df.beds-item['beds']).abs()<=1)]
    if pd.notna(item.get('erf_m2')) and item['erf_m2']>0 and item['property_type']=='House':
        lower=item['erf_m2']*(1-erf_tolerance);upper=item['erf_m2']*(1+erf_tolerance)
        df=df[df.erf_m2.notna() & df.erf_m2.between(lower,upper)]
    df=df.copy()
    if len(df):df['Price per floor m²']=df.sale_price/df.floor_m2
    return df.sort_values('registration_date',ascending=False)


def valuation(item,tolerance=.20):
    comps=comps_for(item,tolerance)
    if len(comps)<3:return None,comps
    # Comparable m2 adjustments are explicit; percentile range guards uneven local transactions.
    prices=comps['Price per floor m²'].to_numpy(dtype=float)*float(item['floor_m2'])
    median=float(np.median(prices));low=float(np.percentile(prices,25));high=float(np.percentile(prices,75))
    spread=(high-low)/median if median else float('inf')
    confidence='Higher' if len(comps)>=6 and spread<=.20 else 'Indicative'
    return dict(median=median,low=low,high=high,comps=len(comps),spread=spread,
                confidence=confidence,discount=1-float(item['asking_price'])/median,
                conservative_discount=1-float(item['asking_price'])/low),comps


def sars_transfer_duty(base):
    # SARS 2026/27 effective 1 April 2026; check subsequent tax-year rules before offering.
    v=max(0,float(base))
    if v<=1210000:return 0.
    if v<=1663800:return (v-1210000)*.03
    if v<=2329300:return 13614+(v-1663800)*.06
    if v<=2994800:return 53544+(v-2329300)*.08
    if v<=13310000:return 106784+(v-2994800)*.11
    return 1241456+(v-13310000)*.13


def scenario(item,assessment,repair,fees,buffer,return_target,debt_pct,interest,years,other_month,vat_sale):
    if not assessment:return None
    median=assessment['median'];low=assessment['low'];ask=float(item['asking_price'])
    cap_discount=low*.70
    # Transaction duty is a cautious estimate; duty may be based on the higher fair market value.
    duty=0.0 if vat_sale else sars_transfer_duty(max(low,ask))
    costs=repair+fees+buffer+duty
    cap_equity=max(0.,low*(1-return_target)-costs)
    walkaway=max(0.,min(cap_discount,cap_equity,ask))
    starting=min(walkaway*.93,ask*.88)
    # Not offers unless 3 genuine comps and positive purchase capacity.
    purchase=walkaway
    financed=purchase*debt_pct
    m_rate=interest/12
    terms=12*years
    repayment=financed*(m_rate/(1-(1+m_rate)**(-terms))) if m_rate>0 else (financed/terms if terms else 0)
    rent=float(item['rent_pm']) if pd.notna(item['rent_pm']) else None
    holding=sum(float(item[k]) if pd.notna(item[k]) else 0 for k in ('levy_pm','rates_pm'))+other_month
    net_month=rent-holding-repayment if rent is not None else None
    return dict(opening=starting,walkaway=walkaway,duty=duty,extra_costs=costs,
             margin=(low-purchase-costs)/low if low else 0,repayment=repayment,
             net_month=net_month,required_cash=purchase*(1-debt_pct)+costs,
             passing_discount=ask<=.70*median,conservative_pass=ask<=.70*low)


setup()
st.title('🏡 Centurion Property Deal Finder')
st.caption('Verified sales-based valuation • tracked asking-price cuts • defensible negotiations • 30% below fair market')
st.warning('This application does not claim to find every online property automatically. It ingests authorised listing feeds/CSV exports and registered-sale data. Estimated values are not formal valuations.')
with st.sidebar:
    st.subheader('Investment rules')
    st.metric('Minimum discount', '30%')
    size_tol=st.slider('Comparable floor-size tolerance',.05,.35,.20,.05)
    repair=st.number_input('Repairs/renovations (R)',min_value=0.,value=75000.,step=5000.)
    legal=st.number_input('Conveyancing, bond and other fees (R)',min_value=0.,value=45000.,step=5000.)
    reserve=st.number_input('Contingency reserve (R)',min_value=0.,value=30000.,step=5000.)
    safety_margin=st.slider('Minimum conservative value cushion after costs (%)',0,30,12,1)/100
    st.divider()
    st.subheader('Rental feasibility')
    deposit=st.slider('Debt funding (%)',0,100,75,5)/100
    rate=st.number_input('Annual bond rate (%)',0.,30.,10.5,.25)/100
    term_years=st.slider('Loan term (years)',5,30,20,5)
    outgoings=st.number_input('Other monthly costs + vacancy allowance (R)',min_value=0.,value=1500.)
    vat=st.checkbox('VAT transaction rather than transfer duty (verify)',value=False)

pages=st.tabs(['🎯 Deals & offers','🏘️ Comparable sales','📉 Price reductions','📥 Sources & imports','🧾 Methodology'])

with pages[3]:
    st.subheader('1. Listing inventory')
    st.write('Upload a CSV from an authorised property feed, agent export or your own observations. Keep the same source + source_id across imports so price cuts can be measured.')
    st.download_button('Download listings CSV template',','.join(LISTING_COLS)+'\n','centurion_listings_template.csv','text/csv')
    upload=st.file_uploader('Listing CSV',type='csv',key='listings_upload')
    if upload is not None and st.button('Import listing snapshots'):
        try:st.success(f'{import_listings(pd.read_csv(upload,dtype=str).fillna(""))} observations imported')
        except Exception as e:st.error(str(e))
    st.subheader('2. Verified SOLD transactions')
    st.write('Use actual transaction amounts and registration dates from a reputable deeds/transaction source, not advertised asking prices. Exclude non-arm’s-length sales.')
    st.download_button('Download sold-comps CSV template',','.join(SOLD_COLS)+'\n','centurion_sold_comps_template.csv','text/csv')
    comps_upload=st.file_uploader('Sold properties CSV',type='csv',key='sold_upload')
    if comps_upload is not None and st.button('Import registered sales'):
        try:st.success(f'{import_sold(pd.read_csv(comps_upload,dtype=str).fillna(""))} sale records imported')
        except Exception as e:st.error(str(e))
    with st.expander('3. Optional licensed property API / JSON URL'):
        st.caption('Use only a provider endpoint for which you hold access rights. JSON must contain a listings array with the CSV listing fields. No Property24/estate agency scraping or bypassing access controls.')
        feed_url=st.text_input('Authorised HTTPS JSON feed URL')
        token=st.text_input('Provider API bearer token (if needed)',type='password')
        rights=st.checkbox('I confirm I have permission to retrieve and store this feed')
        if st.button('Fetch authorised feed once'):
            try:
                if not rights:raise ValueError('Authorisation confirmation required')
                listing_frame=authorised_feed(feed_url,token)
                st.success(f'Imported {import_listings(listing_frame)} authorised listing snapshots')
            except Exception as e:st.error(str(e))
    st.write('**Currently stored:**',len(query('SELECT id FROM listings')),'listings and',len(query('SELECT sale_id FROM sold_comps')),'registered-sale comparables.')

listings=latest_listings()
if not listings.empty:
    listings=listings[(listings.status=='Active') & listings.suburb.notna()].copy()
    listings=listings.sort_values('asking_price')
analyses=[]
for _,row in listings.iterrows():
    item=row.to_dict()
    estimate,comps=valuation(item,size_tol)
    change=price_changes(item['id'])
    offer=scenario(item,estimate,repair,legal,reserve,safety_margin,deposit,rate,term_years,outgoings,vat)
    analyses.append(dict(id=item['id'],suburb=item['suburb'],address=item['address_label'],type=item['property_type'],
       listing=item['asking_price'],market_value=estimate['median'] if estimate else None,
       conservative=estimate['low'] if estimate else None,
       discount=estimate['discount'] if estimate else None,
       comps=len(comps),cuts=change['count'] if change else 0,
       reduction=change['gross_reductions'] if change else 0,
       qualifying=bool(offer and offer['conservative_pass']),offer=offer,listing_item=item))
analysis_df=pd.DataFrame([{k:v for k,v in a.items() if k not in ('offer','listing_item')} for a in analyses])

with pages[0]:
    if not analyses:st.info('Import Centurion listings and registered-sale comparables first. A deal is not marked qualified without at least 3 recent matched sales.')
    else:
        passing=[a for a in analyses if a['qualifying']]
        x,y,z=st.columns(3)
        x.metric('Listings loaded',len(analyses))
        y.metric('🟢 ≥30% under conservative estimate',len(passing))
        z.metric('Missing / thin comps',sum(a['market_value'] is None for a in analyses))
        show=st.radio('Show',('Qualified only','All Centurion listings'),horizontal=True)
        displayed=analysis_df[analysis_df.qualifying] if show=='Qualified only' else analysis_df
        st.dataframe(displayed.style.format({'listing':cash,'market_value':cash,'conservative':cash,
                                             'discount':lambda x:'N/A' if pd.isna(x) else f'{100*x:.1f}%',
                                             'reduction':cash},na_rep='N/A'),use_container_width=True,hide_index=True)
        st.download_button('Export scored deals CSV',analysis_df.to_csv(index=False),'centurion_deal_analysis.csv','text/csv')
        chosen=st.selectbox('Choose a property for investment and negotiation plan',[a['id'] for a in analyses],
                            format_func=lambda s:next(f"{a['suburb']} | {a['address'] or a['id']} | {cash(a['listing'])}" for a in analyses if a['id']==s))
        a=next(record for record in analyses if record['id']==chosen)
        item=a['listing_item'];val,matched=valuation(item,size_tol);offer=a['offer']
        if val:
            k1,k2,k3,k4=st.columns(4)
            k1.metric('Asking price',cash(item['asking_price']))
            k2.metric('Median matched value',cash(val['median']))
            k3.metric('Conservative Q1 estimate',cash(val['low']))
            k4.metric('Discount to median','%.1f%%'%(100*val['discount']))
            st.markdown(f"**Evidence:** {len(matched)} registered comparables in the last 365 days, exact suburb/type, floor area ±{size_tol*100:.0f}%, bedrooms ±1; houses are additionally matched on erf size (±35% if available). Confidence: **{val['confidence']}**; interquartile spread: {100*val['spread']:.1f}%.")
            st.write('**30%-below-value threshold:**',cash(val['median']*.70),'(median) |',cash(val['low']*.70),'(conservative lower-quarter estimate)')
            if a['qualifying']:st.success('🟢 Passes 30% below conservative estimated value.')
            else:st.warning('Not a 30%-below-conservative-value deal at the current asking price.')
            st.subheader('Offer engineering: a practical, credible proposal')
            st.metric('Suggested opening offer',cash(offer['opening']))
            st.metric('Maximum model purchase price',cash(offer['walkaway']))
            st.caption('Caps reflect ≥30% under conservative comparables and a separate cushion after repairs, duty and fees. They are NOT a guaranteed accepted price.')
            t1,t2,t3=st.columns(3)
            t1.metric('Estimated transfer duty',cash(offer['duty']))
            t2.metric('Cash required including costs',cash(offer['required_cash']))
            t3.metric('Monthly surplus (if rent supplied)',cash(offer['net_month']))
            st.markdown('''**Constructive terms to make the offer attractive without misleading anyone**
- Attach proof of funds or bond pre-approval.
- Offer a straightforward deposit into the conveyancer’s trust account, not a payment to the seller.
- Offer a conveyancing timeline the seller can genuinely accommodate, subject to legal and bank milestones.
- Limit contingencies to essentials such as finance, title, municipal debt verification and a professional inspection.
- If the seller needs time to relocate, discuss a documented occupation arrangement with agreed occupational rent.
- Present three verified comparable sales and an itemised repair budget. Explain why your price is fair rather than trying to pressure the seller.''')
            st.code(f'''Subject: Offer to purchase – {item['address_label'] or item['suburb']}
I have reviewed comparable registered sales in the area and the property's condition.
My proposed purchase price is {cash(offer['opening'])}, subject to a satisfactory inspection,
verification of title and municipal accounts, and confirmation of finance if applicable.
I can provide proof of funds or bond pre-approval and work with your preferred
practical transfer timeline. I am happy to agree clear written dates and conditions.
''',language='text')
        else:
            st.error('Cannot estimate a defensible market value. Need at least 3 verified same-suburb/type/size sales registered within the past year. No offer is recommended.')

with pages[1]:
    st.subheader('Actual registered sales: last 365 days')
    d=query('SELECT * FROM sold_comps ORDER BY registration_date DESC')
    if d.empty:st.info('Load the paid/authorised deeds or verified sold-price export in Sources & imports.')
    else:
        st.dataframe(d,use_container_width=True,hide_index=True)
        st.caption('Transfers may lag property sale agreements. Check the dates and confirm transactions were arm’s length.')
    if analyses:
        selected=st.selectbox('Detailed comparable audit',[a['id'] for a in analyses],key='comps_property')
        rec=next(a for a in analyses if a['id']==selected)
        matched=comps_for(rec['listing_item'],size_tol)
        st.dataframe(matched,use_container_width=True,hide_index=True)

with pages[2]:
    st.subheader('Every observed asking-price change')
    if not analyses:st.info('Import repeated listing snapshots with the same source and source_id.')
    else:
        records=[]
        for a in analyses:
            history=price_changes(a['id'])
            records.append(dict(Property=a['address'] or a['id'],Suburb=a['suburb'],
                Original=history['first'],Latest=history['current'],Number_of_cuts=history['count'],
                Total_reductions=history['gross_reductions'],Net_change=history['total_drop']))
        st.dataframe(pd.DataFrame(records).style.format({'Original':cash,'Latest':cash,'Total_reductions':cash,'Net_change':cash}),
                     use_container_width=True,hide_index=True)
        key=st.selectbox('Full price history',[a['id'] for a in analyses],key='reductions_property')
        ph=price_changes(key)
        chart=ph['d'].copy();chart['observed_date']=pd.to_datetime(chart['observed_date'])
        st.line_chart(chart.set_index('observed_date').rename(columns={'asking_price':'Asking price (R)'}))
        st.write(f"**{ph['count']} recorded reductions**; gross price cuts {cash(ph['gross_reductions'])}; net fall since first observation {cash(ph['total_drop'])}.")
        st.dataframe(pd.DataFrame(ph['events'],columns=['Reduction date','Amount cut (R)']),hide_index=True)

with pages[4]:
    st.markdown('''### Appraisal safeguards
1. **Actual sale prices**: In South Africa, deeds registration data records transfer prices. A list-price average is not a sold-price comparable.
2. **Recency**: Registered transfers within 365 days, not necessarily signed-sale agreements in that interval.
3. **Similar size**: Same suburb and property type, 20% default floor-area band, bedroom tolerance ±1; erf-area matched for houses where supplied.
4. **Value**: Median area-adjusted sale prices, plus the lower-quartile conservative value. A minimum of three matches is mandatory.
5. **Screen**: Asking price ≤70% of the *conservative* value. Do not equate a vendor's asking price with a market valuation.
6. **Price reductions**: Snapshot observations show only the cuts captured since you started monitoring. Earlier changes cannot be reconstructed without legitimate historical source data.
7. **Negotiation**: A suggested starting number and transparent maximum are supported by costs and comparables. No price or acceptance guarantee.
8. **Costs**: Transfer duty uses the statutory 2026/27 brackets for an estimate, calculated on a cautious market-value proxy. Verify VAT status, fair value and duty with a conveyancer.
9. **Scope**: Only verified Centurion area-labelled records from permitted sources are ingested. A paid authorised listing API improves coverage but the app cannot assert it has all Centurion properties.
''')
    st.markdown('**Research links:** [DeedsWEB](https://deedsweb.deeds.gov.za/deedsweb/welcome.jsp) • [Centurion property trends](https://www.property24.com/centurion/property-trends/3) • [SARS transfer duty](https://www.sars.gov.za/tax-rates/transfer-duty/)')
    st.caption('Keep this SQLite database on durable storage and protect property/contact data. Do not commit API access keys to GitHub.')
