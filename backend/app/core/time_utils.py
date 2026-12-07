import pandas as pd

RESAMPLE_FREQ_MAP = {"D": "D", "W": "W", "M": "ME", "Q": "QE", "Y": "YE"}


def format_period_label(ts: pd.Timestamp, freq: str) -> str:
    """Format a period timestamp consistently for workbench charts and forecasts."""
    if freq == "M":
        return ts.strftime("%Y-%m")
    if freq == "Y":
        return ts.strftime("%Y")
    return ts.strftime("%Y-%m-%d")
