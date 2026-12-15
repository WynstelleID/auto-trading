"""Strategies turn prices into a target position: 1 = hold the coin, 0 = hold IDR.

A strategy may only use data up to and including the current candle's close.
"""

import pandas as pd


def sma_cross(close: pd.Series, fast: int = 20, slow: int = 50) -> pd.Series:
    """Hold the coin while the fast moving average is above the slow one."""
    return (close.rolling(fast).mean() > close.rolling(slow).mean()).astype(int)
