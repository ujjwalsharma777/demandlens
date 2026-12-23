# DemandLens | Sales and purchase planning for Indian shops

A local dashboard for a shop owner. Estimate how much to sell, when stock could run low and how much an order may cost in rupees. Choose **Kirana shop demo** or **My sales file**. The demo contains 3,595 fictional daily records across five packaged goods. Its rates are examples.

## Windows setup

Open PowerShell in the extracted project folder with Python 3.12 installed. Run the first two lines once. The last line starts the app.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open [DemandLens](http://127.0.0.1:8501). Keep the terminal open. Ctrl+C stops the app.

## Owner controls

All tools are available in the local session. Anyone with access to the running dashboard can use them. Use a private Windows account. No separate sign-in or employee permissions are built in. Your uploaded data and edits are session-based. Download plans before clearing your session. Switching products resets stock and price edits.

1. Select **My sales file**. Upload a CSV up to 20 MB. See [sample sales](data/sample_sales.csv). Use date, product or sku, and units. Optional price and cost are selling and purchase rates per unit in INR. Dates default to DD/MM/YYYY. Timestamps use Indian Standard Time.
2. Review the import summary. The app combines sales on the same day for each product, excludes invalid rows, negative returns and invoices beginning CANCELLED. Remove identical lines only if the export repeats them by mistake. Each product needs a span of 300 calendar days. Only count a missing date as zero if you know no sales occurred. For loose products use a consistent whole unit such as grams throughout.
3. Choose the product, time to delivery, days between orders, stock on hand and incoming units. Supply or change both rates. The forecast starts after the final recorded date.
4. **Sales & stock** shows expected units, sales value at the entered selling price, and possible shortages. **Plan my order** allows a manual quantity and exports your purchase estimate. The app never sends an order. No tax, delivery charges or supplier discounts are calculated separately.
5. **How close were we?** compares estimates to actual sales. **Why this estimate?** shows which sales patterns helped predict demand. Download cleaned sales, daily forecasts, purchase plans, historical predictions and method scores.

## How the forecast works

Python and pandas prepare the file. Streamlit provides the controls and Plotly draws the charts. Scikit-learn and XGBoost provide Random Forest, histogram gradient boosting and XGBoost. They compete with repeating last week and averaging the last four matching weekdays.

For each product, the last 180 days are reserved. Earlier sales train the candidates using calendar and historical sales patterns. The first 90 reserved days provide 61 overlapping 30-day forecasts for selection. The lowest average daily absolute error wins. The last 90 days provide three separate 30-day comparisons. The winner is then trained on all available sales. Shuffling groups of inputs measures their influence on earlier forecasts. This does not establish cause.

Stock covers delivery time plus the interval between orders, up to 30 days. Spare units are based on the 75th, 90th or 95th percentile of earlier shortfalls over that period. Incoming stock is treated as available immediately. Check delivery timing before ordering. Unrecorded demand during stockouts, changing prices, festivals and promotions can affect results.

Run `python benchmark.py` in the activated environment to reproduce the [method comparison](reports/models.csv) and [daily estimates](reports/daily.csv). The sample comparison covers 450 daily predictions and has no real-store validation. To run batch forecasts, install with `python -m pip install -e .` and run `python -m demandlens.train data/sample_sales.csv` from the activated environment.

## Optional Docker setup

```sh
docker build -t demandlens .
docker run --rm -p 127.0.0.1:8501:8501 demandlens
```

Keep the service local unless an authenticated gateway is configured. Only the example data should be included in a shared project archive.

Code is licensed under the [MIT license](LICENSE).
