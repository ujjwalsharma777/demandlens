"""Rebuild the synthetic kirana benchmark and daily forecast audit trail."""
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from demandlens.imports import read_csv, calendar
from demandlens.planner import plan


def main():
    scores, predictions = [], []
    for market in ['sample_sales']:
        data, _ = read_csv(Path(f'data/{market}.csv').read_bytes())
        for sku in data.sku.unique():
            frame, gaps = calendar(data, sku)
            if gaps:
                raise ValueError('Incomplete benchmark panel')
            p = plan(frame)
            scores.append(p.scores.assign(dataset=market, sku=sku, product=frame['product'].iloc[-1]))
            predictions.append(pd.DataFrame(dict(dataset=market, sku=sku, date=p.test_dates,
                                                units=p.actual, predicted=p.predictions, model=p.method)))
            print(market, sku, p.method, flush=True)
    out = Path('reports')
    out.mkdir(exist_ok=True)
    results = pd.concat(scores)
    results.to_csv(out/'models.csv',index=False)
    pd.concat(predictions).to_csv(out/'daily.csv',index=False)
    print(results.loc[results.selected].groupby('dataset').test_mae.mean())
    print(results.groupby(['dataset','model']).test_mae.mean())


if __name__ == '__main__':
    main()
