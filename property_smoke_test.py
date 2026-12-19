"""Test using synthetic fixtures, not actual Centurion sold properties."""
import ast, io, math, sqlite3, tempfile, os
from datetime import date,timedelta
from pathlib import Path
from urllib.parse import urlparse
import numpy as np
import pandas as pd
src=Path('/mnt/data/app.py').read_text();mod=ast.parse(src)
wanted={'connection','query','setup','cash','finite','iso','na','optional_num','img_type','validate_listing','import_listings','import_sold','latest_listings','price_changes','comps_for','valuation','sars_transfer_duty','scenario'}
code=[]
for node in mod.body:
    if isinstance(node,ast.FunctionDef) and node.name in wanted:code.append(node)
    if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('LISTING_COLS','SOLD_COLS','CATS'):code.append(node)
fd,path=tempfile.mkstemp(suffix='.sqlite');os.close(fd)
ns={'pd':pd,'np':np,'math':math,'sqlite3':sqlite3,'date':date,'timedelta':timedelta,'DB':Path(path),'urlparse':urlparse}
exec(compile(ast.Module(body=code,type_ignores=[]),'smoke','exec'),ns)
ns['setup']()
base={key:'' for key in ns['LISTING_COLS']}
base.update(area='Centurion',source='AuthorisedAgent',source_id='EX-001',url='https://example.org/1',suburb='Eldoraigne',property_type='House',address_label='Synthetic sample',floor_m2='160',erf_m2='480',beds='3',baths='2',asking_price='1000000',observed_date=(date.today()-timedelta(days=7)).isoformat(),status='Active')
assert ns['import_listings'](pd.DataFrame([base]))==1
base['asking_price']='900000';base['observed_date']=date.today().isoformat()
assert ns['import_listings'](pd.DataFrame([base]))==1
ph=ns['price_changes']('authorisedagent::EX-001')
assert ph['count']==1 and ph['gross_reductions']==100000
sales=[]
for n,price in enumerate([1490000,1580000,1630000,1650000]):
 r={key:'' for key in ns['SOLD_COLS']}
 r.update(area='Centurion',sale_id=f'TEST-{n}',source='Synthetic deeds fixture',registration_date=(date.today()-timedelta(days=40+n*25)).isoformat(),suburb='Eldoraigne',property_type='House',floor_m2='160',erf_m2='470',beds='3',sale_price=price,arms_length='yes')
 sales.append(r)
assert ns['import_sold'](pd.DataFrame(sales))==4
rec=ns['latest_listings']().iloc[0].to_dict()
value,comps=ns['valuation'](rec)
assert len(comps)==4
assert value['conservative_discount']>.30
proposal=ns['scenario'](rec,value,75000,40000,30000,.12,.75,.105,20,1500,False)
assert proposal['opening']<=proposal['walkaway'] and proposal['walkaway']<=value['low']*.7
assert ns['sars_transfer_duty'](1500000)==8700
print('SMOKE PASS: observations, individual reductions, sold comps, valuation, duty, offer')
os.unlink(path)
