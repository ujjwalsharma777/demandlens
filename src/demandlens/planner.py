"""Direct daily forecasts. Index t is the first unknown sales day."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from xgboost import XGBRegressor
from threadpoolctl import threadpool_limits

H = 30
NAMES = ['Last week', 'Four-week average', 'Random Forest', 'XGBoost', 'Histogram boosting']
GROUPS = {
    'Day of the week': ['weekday', 'weekend'],
    'Time of year': ['sin', 'cos'],
    'Recent sales': ['last7', 'last28', 'previous28', 'spread', 'zero_days'],
    'Sales on matching weekdays': ['same_day', 'same_day_avg'],
    'Days ahead': ['ahead'],
}


@dataclass
class Plan:
    method: str
    forecast: np.ndarray
    scores: pd.DataFrame
    drivers: dict
    errors: np.ndarray
    actual: np.ndarray
    predictions: np.ndarray
    test_dates: pd.DatetimeIndex


def design(y, dates, origins):
    start = np.repeat(origins, H)
    step = np.tile(np.arange(H), len(origins))
    target = start + step
    dow = dates.dayofweek.to_numpy()[target]
    angle = 2 * np.pi * dates.dayofyear.to_numpy()[target] / 365.25
    sums = np.r_[0, y.cumsum()]
    def mean(offset, n):
        return (sums[start-offset] - sums[start-offset-n]) / n
    last = start - 7 + step % 7
    history = np.lib.stride_tricks.sliding_window_view(y, 28)[origins-28]
    return pd.DataFrame({
        'weekday': dow, 'weekend': (dow >= 5).astype(int),
        'sin': np.sin(angle), 'cos': np.cos(angle), 'ahead': step+1,
        'last7': mean(0, 7), 'last28': mean(0, 28), 'previous28': mean(28, 28),
        'spread': np.repeat(history.std(axis=1), H),
        'zero_days': np.repeat((history == 0).sum(axis=1), H),
        'same_day': y[last], 'same_day_avg': sum(y[last-7*i] for i in range(4))/4,
    })


def fit(y, dates, cutoff, only=None):
    methods = {
        'Last week': lambda x: x.same_day.to_numpy(),
        'Four-week average': lambda x: x.same_day_avg.to_numpy(),
    }
    origins = np.arange(cutoff-H, max(55, cutoff-760), -3)
    x = design(y, dates, origins)
    target = y[origins[:,None]+np.arange(H)].ravel()
    for name, estimator in zip(NAMES[2:], [
        RandomForestRegressor(n_estimators=48, max_depth=8, min_samples_leaf=12, n_jobs=1, random_state=17),
        XGBRegressor(n_estimators=75, max_depth=4, learning_rate=.06, n_jobs=1, random_state=17),
        HistGradientBoostingRegressor(max_iter=75, max_leaf_nodes=12, early_stopping=False, random_state=17),
    ]):
        if only is None or name == only:
            methods[name] = estimator.fit(x, target).predict
    return methods


def predict(fn, x):
    return np.maximum(0, fn(x)).reshape(-1, H)


def importance(fn, x, actual):
    """Average extra daily absolute error after disrupting each feature group."""
    rng = np.random.default_rng(17)
    original = np.abs(actual-predict(fn,x)).mean()
    result = {}
    for name, cols in GROUPS.items():
        changes = []
        for _ in range(4):
            mixed = x.copy()
            mixed[cols] = x[cols].to_numpy()[rng.permutation(len(x))]
            changes.append(np.abs(actual-predict(fn,mixed)).mean()-original)
        result[name] = float(np.mean(changes))
    return dict(sorted(result.items(), key=lambda pair: -pair[1]))


def plan(frame):
    frame = frame.sort_values('date')
    y = frame.units.to_numpy(dtype=float)
    n = len(y)
    if n < 300 or not np.isfinite(y).all() or (y < 0).any():
        raise ValueError('Use at least 300 days of non-negative sales.')
    dates = pd.date_range(frame.date.iloc[0], periods=n+H)
    if not dates[:n].equals(pd.DatetimeIndex(frame.date)):
        raise ValueError('Please check for skipped or repeated dates.')
    with threadpool_limits(limits=1):
        split = n-180
        methods = fit(y, dates, split)
        def window(origins):
            return design(y, dates, origins), y[origins[:,None]+np.arange(H)]
        vx, vy = window(np.arange(split, split+61))
        tx, ty = window(np.arange(n-90, n, H))
        validation = {name: predict(fn,vx) for name,fn in methods.items()}
        losses = {name: float(np.abs(vy-p).mean()) for name,p in validation.items()}
        best = min(losses, key=losses.get)
        drivers = importance(methods[best], vx, vy)
        test = {name: predict(fn,tx) for name,fn in methods.items()}
        rows = []
        for name,p in test.items():
            delta = p-ty
            rows.append(dict(model=name, selected=name==best, validation_mae=losses[name],
                             test_mae=np.abs(delta).mean(), test_rmse=np.sqrt((delta**2).mean()),
                             test_bias=delta.mean(), test_30d_total_mae=np.abs(delta.sum(axis=1)).mean(),
                             test_wape=np.abs(delta).sum()/ty.sum() if ty.sum() else np.nan))
        final = fit(y, dates, n, best)[best]
        future = predict(final, design(y,dates,np.array([n])))[0]
    return Plan(best, future, pd.DataFrame(rows), drivers, vy-validation[best],
                ty.ravel(), test[best].ravel(), dates[n-90:n])


def stock(plan, days, percentile, on_hand, incoming):
    expected = plan.forecast[:days].sum()
    misses = plan.errors[:,:days].sum(axis=1)
    buffer = max(0, int(np.ceil(np.quantile(misses, percentile, method='higher'))))
    target = int(np.ceil(expected)) + buffer
    return target, buffer, max(0, target-on_hand-incoming)
