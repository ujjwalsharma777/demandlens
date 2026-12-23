"""DemandLens owner dashboard."""
from pathlib import Path
import sys


import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
from demandlens.imports import calendar, read_csv
from demandlens.planner import plan, stock

st.set_page_config(page_title="DemandLens | Sales planner", page_icon="📦", layout="wide")
st.markdown("""<style>
.block-container{padding-top:3.8rem;max-width:1490px}
[data-testid="stMetric"]{background:white;border:1px solid #dce4ee;border-radius:14px;padding:15px}
[data-testid="stMetricValue"]{font-size:1.85rem;letter-spacing:-.04em;font-weight:650}
[data-testid="stSidebar"]{border-right:1px solid #d8e3ec}
h1,h2,h3{letter-spacing:-.035em}
.eyebrow{color:#067267;font-weight:700;font-size:12px;letter-spacing:2px}
.order{background:#12354a;color:white;padding:20px 24px;border-radius:15px;margin:4px 0 10px}
.order strong{font-size:1.55rem;display:block;letter-spacing:-.02em}
.order span{color:#cde7ec}
</style>""", unsafe_allow_html=True)


def rupees(amount):
    if amount is None:
        return 'Enter price'
    whole, fraction = f'{amount:.2f}'.split('.')
    groups = [whole[-3:]]
    rest = whole[:-3]
    while rest:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    return '₹' + ','.join(groups) + ('.'+fraction if fraction!='00' else '')


def load_sales():
    choice = st.selectbox('Sales history', ['Kirana shop demo','My sales file'])
    if choice == 'Kirana shop demo':
        st.caption('Fictional Indian shop • Sample prices in rupees')
        blob = (ROOT/'data'/'sample_sales.csv').read_bytes()
        st.download_button('Get sample sales CSV',blob,'sample_sales.csv','text/csv')
        return read_csv(blob), True
    file = st.file_uploader('Upload sales', type='csv', key='sales_'+str(st.session_state.get('upload_number',0)))
    st.caption('Use date, product and units. A product code (sku) is optional. Use DD/MM/YYYY. Optional price and cost are rupees per unit.')
    st.download_button('Download example CSV', (ROOT/'data'/'sample_sales.csv').read_bytes(),
                       'sample_sales.csv','text/csv')
    if not file:
        return None, False
    dayfirst = st.checkbox('Read 03/04 as 3 April',value=True)
    dedup = st.checkbox('Remove identical rows', help='Leave off if separate sales can look identical.')
    token = (file.file_id,dayfirst,dedup)
    cached = st.session_state.get('cleaned')
    if (st.session_state.get('input_id') != token or cached is None
            or not {'price', 'cost'}.issubset(cached[0].columns)):
        st.session_state.cleaned = read_csv(file.getvalue(), dayfirst, dedup)
        st.session_state.input_id = token
    return st.session_state.cleaned, False


def plot(lines, future=None):
    fig = go.Figure()
    for name, x, y, color in lines:
        fig.add_scatter(x=x, y=y, name=name, mode='lines', line=dict(color=color,width=2.3),
                        hovertemplate='%{y:,.1f} units<extra>'+name+'</extra>')
    if future is not None:
        fig.add_vrect(x0=future[0],x1=future[-1],fillcolor='#0c9884',opacity=.07,line_width=0)
    fig.update_layout(height=315,margin=dict(l=0,r=8,t=5,b=4),hovermode='x unified',
                      legend=dict(orientation='h',y=1.15),paper_bgcolor='rgba(0,0,0,0)',
                      plot_bgcolor='rgba(0,0,0,0)',yaxis=dict(rangemode='tozero',gridcolor='#dce4eb',title='Units'),
                      xaxis=dict(showgrid=False,tickformat='%d %b'))
    st.plotly_chart(fig,width='stretch',config={'displayModeBar':False},theme=None)


with st.sidebar:
    st.markdown('<div class="eyebrow">DEMANDLENS</div>',unsafe_allow_html=True)
    st.header('Owner dashboard')
    st.caption('India  •  ₹ INR  •  IST')
    if st.button('Clear session and start over'):
        next_upload = st.session_state.get('upload_number',0)+1
        st.session_state.clear()
        st.session_state.upload_number = next_upload
        st.rerun()
    try:
        loaded, demo = load_sales()
    except (ValueError, UnicodeError, pd.errors.ParserError, OverflowError) as error:
        st.error(str(error))
        st.stop()

if loaded is None:
    st.title('Plan your next order')
    st.write('Upload a CSV in the sidebar. Use at least 300 days of sales per product. Include days with no sales.')
    st.dataframe(pd.read_csv(ROOT/'data'/'sample_sales.csv').head(6),hide_index=True)
    st.info('Each row can be one sale or one daily total. Use units sold, not money received. Exclude customer details.')
    st.stop()

daily, notes = loaded
names = daily.groupby('sku')['product'].last().to_dict()
with st.sidebar:
    sku = st.selectbox('Product',list(names),format_func=lambda s: f'{names[s]} · {s}' if names[s]!=s else s)
    st.download_button('Download cleaned sales',daily.to_csv(index=False,date_format='%d/%m/%Y').encode('utf-8-sig'),'cleaned_sales.csv','text/csv')
    st.divider()
    horizon = st.select_slider('Show sales for', [7,14,21,30], value=14,format_func=lambda x:f'{x} days')
    lead = st.slider('Days until delivery',1,29,7)
    review = st.selectbox('Days between orders',range(1,31-lead),index=min(6,29-lead),
                          help='Delivery time and the order interval together can cover up to 30 days.')
    context = (demo, st.session_state.get('input_id'),sku,str(daily.date.max()),str(daily['product'].iloc[0]))
    if context != st.session_state.get('context'):
        st.session_state.context = context
        for k in ['shelf','incoming','gaps','confirmed','result','retail','purchase','manual','order']:
            st.session_state.pop(k,None)
    on_hand = st.number_input('Units in stock',min_value=0,value=30 if demo else None,step=1,key='shelf')
    incoming = st.number_input('Units arriving before delivery',min_value=0,value=0,step=1,key='incoming')
    levels = {'Small':.75,'Standard':.9,'Extra':.95}
    level = st.selectbox('Spare stock',list(levels),index=1)
    def latest(col):
        if col not in daily.columns:
            return None
        vals = daily.loc[daily.sku==sku,col].dropna()
        return float(vals.iloc[-1]) if len(vals) else None
    with st.expander('Prices per unit (₹)', expanded=True):
        price = st.number_input('Selling price (₹)',min_value=0.,value=latest('price'),key='retail')
        cost = st.number_input('Purchase cost (₹)',min_value=0.,value=latest('cost'),key='purchase')
        st.caption('Defaults use the latest available rates. Change them for this plan.')
    if demo:
        st.caption('Stock amounts are examples. Adjust them to try different orders.')

try:
    history,gaps = calendar(daily,sku)
except ValueError as e:
    st.error(str(e))
    st.stop()
end = history.date.iloc[-1]
future = pd.date_range(end+pd.Timedelta(days=1),periods=horizon)
st.markdown('<div class="eyebrow">'+('KIRANA SHOP · FICTIONAL EXAMPLE' if demo else 'YOUR SALES')+'</div>',unsafe_allow_html=True)
st.title(str(names[sku]))
st.caption(f'Sales through {end:%d %b %Y}   •   Planning for {future[0]:%d %b} – {future[-1]:%d %b %Y}   •   {len(history):,} days of history')
if not demo:
    with st.expander('How we prepared your sales file',expanded=bool(notes['Invalid rows skipped'] or notes['Exact repeats found'])):
        st.dataframe(pd.DataFrame(notes.items(),columns=['Whole file','Rows']),hide_index=True)
        st.write('We add sales for the same product and day. Blank or invalid quantities, fractions of a unit, returns and invoices starting with CANCELLED are excluded. Check repeated rows before relying on the totals.')
        st.dataframe(daily[daily.sku==sku].tail(5),hide_index=True)
    if notes['Invalid rows skipped'] and not st.checkbox('I reviewed the skipped rows and want to continue',key='confirmed'):
        st.stop()
    if end < daily.date.max() or (pd.Timestamp.now(tz='Asia/Kolkata').tz_localize(None).normalize()-end).days > 7:
        st.warning(f'This history ends on {end:%d %b %Y}. The plan starts the next day. Add recent sales before placing an order today.')
    if end > pd.Timestamp.now(tz='Asia/Kolkata').tz_localize(None).normalize():
        st.warning('This file contains future sales dates. Check the date format before using the plan.')
if len(history)<300:
    st.error(f'This product covers {len(history)} days. Add {300-len(history)} more days of history to compare forecasts.')
    st.stop()
if gaps and not st.checkbox(f'Count the {gaps} missing days as zero sales',key='gaps'):
    st.info('If sales went unrecorded on these dates, complete the file before continuing.')
    st.stop()
if history.units.tail(90).eq(0).mean()>.6:
    st.warning('This product rarely sells. A single large order can change the forecast considerably.')
if 'result' not in st.session_state:
    with st.spinner('Comparing five ways to predict your sales…'):
        st.session_state.result = plan(history)
p = st.session_state.result
cover = lead+review
target,buffer,needed = stock(p,cover,levels[level],on_hand or 0,incoming)
expected = p.forecast[:horizon].sum()
previous = history.units.tail(horizon).sum()
miss = float(np.abs(p.actual-p.predictions).mean())
headline = 'Enter your stock to see the order estimate' if on_hand is None else (
    f'Consider ordering {needed:,} units' if needed else 'No new order suggested')
st.markdown(f'<div class="order"><strong>{headline}</strong><span>Allow for {target-buffer:,} units of sales over {cover} days plus {buffer:,} spare units.</span></div>',unsafe_allow_html=True)
a,b,c = st.columns(3)
a.metric(f'Expected sales · {horizon} days',f'{expected:,.0f} units')
b.metric(f'Last {horizon} days sold',f'{previous:,.0f} units')
c.metric('Average daily prediction error',f'{miss:,.1f} units',help='How far off the estimates were each day, on average, over the last 90 days.')
sales, order, accuracy, why = st.tabs(['Sales & stock','Plan my order','How close were we?','Why this estimate?'])
with order:
    st.subheader('Your purchase plan')
    if on_hand is None:
        st.info('Enter units in stock in the sidebar to get a suggested order.')
    else:
        st.write(f'Stock target **{target:,}** − in stock **{on_hand:,}** − arriving **{incoming:,}**. Suggested order **{needed:,} units**.')
    manual = st.checkbox('Choose my own quantity',value=on_hand is None,key='manual')
    quantity = st.number_input('Units to order',min_value=0,value=needed if on_hand is not None else 0,key='order') if manual else (needed if on_hand is not None else None)
    if quantity is not None:
        st.metric('Estimated purchase cost',rupees(cost*quantity) if cost is not None else 'Enter purchase cost')
        st.caption('This is a planning estimate. Downloading the file does not send an order to a supplier.')
        summary = pd.DataFrame([dict(product=names[sku],sku=sku,plan_start=future[0].strftime('%d/%m/%Y'),
            delivery_days=lead,days_between_orders=review,available=on_hand,incoming=incoming,spare_units=buffer,
            stock_target=target,suggested_units=needed if on_hand is not None else None,chosen_units=quantity,
            unit_cost_inr=cost,total_cost_inr=round(quantity*cost,2) if cost is not None else None)])
        st.download_button('Download purchase plan',summary.to_csv(index=False).encode('utf-8-sig'),'purchase_plan.csv','text/csv')
with sales:
    st.subheader('Daily sales outlook')
    if price is not None:
        st.write(f'Estimated sales value for {horizon} days **{rupees(expected*price)}** at {rupees(price)} per unit. This is before expenses.')
    else:
        st.caption('Add your selling price in the sidebar to see the sales value in rupees.')
    recent=history.tail(42)
    plot([('Sold',recent.date,recent.units,'#59748e'),('Expected',future,p.forecast[:horizon],'#008474')],future)
    if on_hand is not None:
        st.write(f'You have **{on_hand:,}** units and **{incoming:,}** on the way. The stock target is **{target:,}** units.')
        shortage = np.flatnonzero(p.forecast[:lead].cumsum()>on_hand+incoming)
        if shortage.size:
            first = end+pd.Timedelta(days=int(shortage[0])+1)
            st.warning(f'Stock may run out by {first:%d %b}. Check whether you can arrange an earlier delivery.')
        st.caption('The target covers delivery time plus the time between orders. A regular order arriving at the end of that wait cannot prevent an earlier shortage. Incoming units are counted as available from day one.')
    export = pd.DataFrame({'date':future,'expected_units':p.forecast[:horizon].round(2)})
    if price is not None:
        export['expected_sales_inr'] = (p.forecast[:horizon]*price).round(2)
    st.download_button('Download daily estimates',export.to_csv(index=False,date_format='%d/%m/%Y'),'sales_forecast.csv','text/csv')
with accuracy:
    st.subheader('The last 90 days')
    baseline=p.scores.iloc[0].test_mae
    st.write(f'The forecast missed by **{miss:,.1f} units per day** on average. Repeating the previous week missed by **{baseline:,.1f} units per day**.')
    st.write(f'Actual sales totaled **{p.actual.sum():,.0f} units**. The forecast totaled **{p.predictions.sum():,.0f} units**.')
    plot([('Sold',p.test_dates,p.actual,'#59748e'),('Predicted',p.test_dates,p.predictions,'#008474')])
    st.caption('We picked a method using earlier sales, then predicted three 30-day periods. Each prediction only used sales already known at the start of that period.')
    details = pd.DataFrame(dict(date=p.test_dates,sold=p.actual,predicted=p.predictions.round(2)))
    st.download_button('Download past predictions',details.to_csv(index=False,date_format='%d/%m/%Y'),'past_predictions.csv','text/csv')
    st.download_button('Download technical comparison',p.scores.to_csv(index=False),'model_comparison.csv','text/csv')
with why:
    st.subheader('What shaped the forecast')
    if p.method == 'Last week':
        st.write('The estimate repeats the last seven days of sales, matching each weekday.')
    elif p.method == 'Four-week average':
        st.write('Each day uses the average of the last four matching weekdays. For example, Monday uses the last four Mondays.')
    else:
        st.write('The chosen method looks for patterns in recent sales and the calendar.')
    st.write('We changed one group of clues at a time in earlier forecasts. A longer bar means the estimate became less accurate without that information.')
    positive = {k:v for k,v in p.drivers.items() if v>0.001}
    if positive:
        st.dataframe(pd.DataFrame(positive.items(),columns=['Clue','Extra daily error']),hide_index=True,
            column_config={'Extra daily error':st.column_config.ProgressColumn('Extra units missed per day',min_value=0., max_value=float(max(positive.values())),format='%.2f')})
    else:
        st.write('No single clue clearly helped on the earlier dates.')
    st.caption('These patterns do not establish cause. Prices, promotions, holidays and lost sales during stockouts are not included.')
    st.subheader('How we choose spare stock')
    st.write(f'We looked at 61 earlier forecasts for {cover} days. The {level.lower()} setting uses enough extra stock to cover the shortfall in about {levels[level]:.0%} of those examples. Some dates overlap, so future results can differ.')

