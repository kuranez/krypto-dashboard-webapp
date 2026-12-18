from typing import Optional, Tuple

import pandas as pd
import panel as pn

from app.config import AppConfig


def create_symbol_selector(options: list, value: str) -> pn.widgets.Select:
    return pn.widgets.Select(
        name="Select Cryptocurrency",
        options=options,
        value=value,
        width=200,
        margin=(5, 10),
    )


def create_period_selector(options: list, value: str) -> pn.widgets.Select:
    return pn.widgets.Select(
        name="Time Period",
        options=options,
        value=value,
        width=150,
        margin=(5, 10),
    )


def create_range_widgets(config: AppConfig) -> Tuple[pn.widgets.IntRangeSlider, pn.pane.Markdown]:
    range_idx = pn.widgets.IntRangeSlider(
        name="",
        start=0,
        end=1,
        value=(0, 1),
        step=1,
        sizing_mode="stretch_width",
        margin=(5, 10),
        disabled=True,
        show_value=False,
    )
    range_label = pn.pane.Markdown(
        "",
        sizing_mode="stretch_width",
        styles={"color": config.primary_text_color, "font-size": "20px"},
        margin=(0, 5),
    )
    return range_idx, range_label


def sync_range_slider_to_period(
    period_df: Optional[pd.DataFrame],
    range_idx: pn.widgets.IntRangeSlider,
    range_label: pn.pane.Markdown,
) -> Optional[Tuple[pd.Timestamp, pd.Timestamp]]:
    """Reset index slider bounds and label to match a filtered period DataFrame."""
    if period_df is not None and not period_df.empty:
        n = len(period_df)
        start_date = period_df.iloc[0]["Date"]
        end_date = period_df.iloc[n - 1]["Date"]
        range_idx.start = 0
        range_idx.end = max(1, n - 1)
        range_idx.value = (0, max(1, n - 1))
        range_idx.disabled = False
        range_label.object = f"#### Selected: {start_date:%Y-%m-%d} → {end_date:%Y-%m-%d}"
        return (start_date, end_date)

    range_idx.start = 0
    range_idx.end = 1
    range_idx.value = (0, 1)
    range_idx.disabled = True
    return None


def resolve_index_range(
    period_df: Optional[pd.DataFrame],
    indices: Tuple[int, int],
) -> Optional[Tuple[pd.Timestamp, pd.Timestamp]]:
    """Convert IntRangeSlider indices into clamped (start_date, end_date)."""
    if period_df is None or period_df.empty:
        return None
    i_start, i_end = indices
    max_idx = len(period_df) - 1
    i_start = max(0, min(i_start, max_idx))
    i_end = max(0, min(i_end, max_idx))
    if i_start > i_end:
        i_start, i_end = i_end, i_start
    return period_df.iloc[i_start]["Date"], period_df.iloc[i_end]["Date"]


def parse_plotly_relayout_dates(data: dict) -> Optional[Tuple[pd.Timestamp, pd.Timestamp]]:
    """Extract (start_date, end_date) from Plotly relayout_data event payload."""
    if not data:
        return None
    start = end = None
    if "xaxis.range[0]" in data and "xaxis.range[1]" in data:
        start = data.get("xaxis.range[0]")
        end = data.get("xaxis.range[1]")
    else:
        rng = data.get("xaxis.range")
        if isinstance(rng, (list, tuple)) and len(rng) == 2:
            start, end = rng
    if not (start and end):
        return None
    try:
        return pd.to_datetime(start).normalize(), pd.to_datetime(end).normalize()
    except Exception:
        return None
