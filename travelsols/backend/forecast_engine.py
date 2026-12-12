"""Conservative rank-index forecasting, NOT booking-volume or fare prediction.

v1 forecasts three sparse simulated snapshots per route with a damped trend. Chronos Bolt
used to be blended in at 10-20%; with three points it added little, so v1 no longer loads a
model. Chronos-2 now powers the v2 surge simulator on years of real daily data.
"""
import logging

import numpy as np

logger = logging.getLogger(__name__)
WINDOWS = {'12w': -12, '8w': -8, '2w': -2}
STATUS = {'status': 'not_used', 'model': None,
          'note': 'v1 uses a damped-trend baseline; Chronos-2 runs in the v2 surge simulator.'}


def forecast_batch(histories):
    """Four weeks from today; missing observations are never zero-filled."""
    results = []
    for history in histories:
        points = sorted((WINDOWS[k], float(v)) for k, v in history.items() if v is not None)
        observation_count = len(points)
        if not points:
            points = [(-2, .5)]
        xs, ys = zip(*points)
        slope = float(np.polyfit(xs, ys, 1)[0]) if len(points) > 1 else 0.0
        slope = float(np.clip(slope * .5, -.025, .025))
        baseline = [float(np.clip(ys[-1] + slope * (1 - .8 ** (w - xs[-1])) / .2, 0, 1)) for w in range(1, 5)]
        widths = [.12 + .025 * i + .04 * (3 - len(points)) for i in range(4)]
        result = {
            'weekly_forecast': [round(v, 4) for v in baseline],
            'forecast_lower': [round(max(0, v - widths[i]), 4) for i, v in enumerate(baseline)],
            'forecast_upper': [round(min(1, v + widths[i]), 4) for i, v in enumerate(baseline)],
            'forecast_method': 'damped_trend', 'forecast_confidence': 'low',
            'observation_count': observation_count, 'forecast_model_weight': 0,
            'forecast_note': 'Sparse simulated rank snapshots; illustrative, not validated booking demand. Bands are heuristic, not calibrated probabilities.',
        }
        observed = [float(history[k]) for k in WINDOWS if history.get(k) is not None]
        change = ((observed[-1] - observed[0]) / max(observed[0], .05) * 100) if len(observed) > 1 else 0
        result.update(momentum_pct=round(change, 1), trend='rising' if change > 3 else 'falling' if change < -3 else 'stable',
                      mean_demand=round(float(np.mean(result['weekly_forecast'])), 4), peak_demand=max(result['weekly_forecast']))
        results.append(result)
    return results
