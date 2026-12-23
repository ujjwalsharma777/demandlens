"""Prepare a batch of forecasts with the same selection process as the app."""
from argparse import ArgumentParser
from pathlib import Path

import pandas as pd
from demandlens.imports import read_csv, calendar
from demandlens.planner import plan


def main():
    parser = ArgumentParser()
    parser.add_argument('file', nargs='?', type=Path, default=Path('data/sample_sales.csv'))
    parser.add_argument('--zero-fill', action='store_true')
    args = parser.parse_args()
    data, notes = read_csv(args.file.read_bytes())
    print(notes)
    if notes['Invalid rows skipped']:
        raise ValueError('Review invalid rows before running a batch.')
    forecasts = []
    for code in data.sku.unique():
        history, gaps = calendar(data,code)
        if gaps and not args.zero_fill:
            raise ValueError(f'{code} has {gaps} missing days. Use --zero-fill only for confirmed no-sale days.')
        result = plan(history)
        print(code, result.method)
        forecasts.append(pd.DataFrame(dict(sku=code, date=pd.date_range(history.date.iloc[-1],
                           periods=31)[1:], expected_units=result.forecast)))
    Path('models').mkdir(exist_ok=True)
    pd.concat(forecasts).to_csv('models/forecast.csv',index=False)


if __name__ == '__main__':
    main()
