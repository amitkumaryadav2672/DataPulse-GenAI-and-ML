import math
from typing import Any

import numpy as np
import pandas as pd


def sanitize_json_value(value: Any) -> Any:
    """Recursively convert NumPy/Pandas types and non-finite floats into JSON-safe values."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, dict):
        return {str(k): sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_json_value(item) for item in value]
    if isinstance(value, np.ndarray):
        return [sanitize_json_value(item) for item in value.tolist()]
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (np.floating, float)):
        fval = float(value)
        if math.isnan(fval) or math.isinf(fval):
            return None
        return fval
    if isinstance(value, int):
        return value
    return value
