"""Import only sales columns, including common point-of-sale headings."""
from io import BytesIO
import re

import numpy as np
import pandas as pd

ALIASES = {
    'date': ['date','billdate','invoicedate','orderdate','salesdate','transactiondate','saledate','timestamp'],
    'sku': ['sku','stockcode','productid','itemid','productcode','itemcode','itemnumber'],
    'product': ['product','description','productname','itemname','item'],
    'units': ['units','quantity','qty','unitssold','quantitysold','salesquantity'],
    'price': ['price','sellingprice','unitprice','sellingpriceinr','rate','mrp'],
    'cost': ['cost','unitcost','purchaseprice','costprice','buyingprice'],
    'invoice': ['invoiceno','invoice','invoicenumber'],
}


def clean(raw, dayfirst=True, dedup=False):
    raw = raw.copy()
    columns = {re.sub('[^a-z0-9]', '', c.lower()):c for c in raw}
    chosen = {}
    for key, names in ALIASES.items():
        match = next((columns[n] for n in names if n in columns), None)
        if match is not None:
            chosen[key] = raw[match].astype('string').str.strip().replace('', pd.NA)
    f = pd.DataFrame(chosen)
    if 'sku' not in f and 'product' in f:
        f['sku'] = f['product']
    if not {'date','sku','units'}.issubset(f):
        raise ValueError('Include date, units and either sku or product. Quantity also works for units.')
    if 'product' not in f:
        f['product'] = f.sku
    f['product'] = f['product'].fillna(f.sku)
    for col in ['price','cost']:
        if col not in f:
            f[col] = np.nan
        else:
            v = pd.to_numeric(f[col].str.replace(r'[₹, ]','',regex=True),errors='coerce').astype(float)
            f[col] = v.where(np.isfinite(v) & (v >= 0))
    duplicates = raw.duplicated()
    if dedup:
        f = f.loc[~duplicates].copy()
    iso = f.date.str.match(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}').fillna(False)
    # Interpret unzoned timestamps as Indian local time.
    local = f.date.str.contains(r'[T ]\d{1,2}:',na=False) & ~f.date.str.contains(r'(?:Z|[+-]\d{2}:?\d{2})$',na=False)
    f.loc[local,'date'] = f.loc[local,'date'] + ' +05:30'
    dates = pd.to_datetime(f.date, format='mixed', errors='coerce', dayfirst=dayfirst, utc=True)
    dates.loc[iso] = pd.to_datetime(f.loc[iso,'date'], format='mixed', errors='coerce', utc=True)
    f['date'] = dates.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
    f['units'] = pd.to_numeric(f.units, errors='coerce').astype(float)
    invalid = f.date.isna() | f.sku.isna() | ~np.isfinite(f.units) | (f.units.abs()>1e9)
    invalid |= (f.units % 1 != 0)
    returns = f.units < 0
    if 'invoice' in f:
        returns |= f.invoice.str.upper().str.startswith('CANCELLED').fillna(False)
    valid = f.loc[~invalid & ~returns].sort_values('date')
    if valid.empty:
        raise ValueError('No valid sales found. Check dates and use whole numbers for units.')
    daily = valid.groupby(['sku','date'],as_index=False).agg(product=('product','last'), units=('units','sum'), price=('price','last'), cost=('cost','last'))
    notes = {'Rows received':len(raw),'Exact repeats found':int(duplicates.sum()),
             'Repeats removed':int(duplicates.sum()) if dedup else 0,
             'Invalid rows skipped':int(invalid.sum()),'Returns or cancellations skipped':int((returns & ~invalid).sum()),
             'Extra sales lines combined':len(valid)-len(daily)}
    return daily[['date','sku','product','units','price','cost']], notes


def read_csv(blob, dayfirst=True, dedup=False):
    return clean(pd.read_csv(BytesIO(blob),dtype=str, keep_default_na=False, sep=None,engine='python'),
                 dayfirst, dedup)


def calendar(daily, sku):
    part = daily.loc[daily.sku==sku].sort_values('date')
    start, end = part.date.min(), part.date.max()
    if (end-start).days > 36525:
        raise ValueError('The dates span more than 100 years. Check the date format.')
    full = part.set_index('date').reindex(pd.date_range(start,end,name='date'))
    gaps = int(full.units.isna().sum())
    full['sku'] = sku
    full['product'] = part['product'].iloc[-1]
    full['units'] = full.units.fillna(0)
    return full.reset_index(), gaps
