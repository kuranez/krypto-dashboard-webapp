"""
Simple Market Overview Dashboard
Displays cryptocurrency price ticker cards in a responsive Flexbox layout
with configurable time intervals and change metrics.
"""

from typing import Dict, List

import pandas as pd
import panel as pn

from app.base_dashboard import BaseDashboard
from app.config import get_config
from components.helpers import (
    calculate_interval_changes,
    fetch_top_tokens_by_chain,
    format_price,
    load_market_data,
)
from components.ui import create_header, create_summary_box


class SimpleMarketOverviewDashboard(BaseDashboard):
    """Simplified market overview dashboard using Flexbox price ticker cards."""

    display_name = "Simple Market Overview"
    description = "Flexbox price tickers with configurable intervals and price changes"
    version = "1.0"
    author = "kuranez"

    DEFAULT_INTERVALS = ["1M", "3M", "6M", "1Y"]
    ADDITIONAL_INTERVALS = ["1W", "2W", "2Y", "3Y", "5Y", "All_Time"]

    def __init__(self):
        super().__init__()
        self.config = get_config()

        self.available_symbols: List[str] = list(self.config.available_symbols)
        self.selected_symbols: List[str] = list(self.config.available_symbols)

        self.symbol_data: Dict[str, pd.DataFrame] = {}
        self.current_prices: Dict[str, float] = {}

        self._create_widgets()

    def _create_widgets(self):
        """Create control widgets for symbols, intervals, and change display options."""
        self.widgets["symbol_source"] = pn.widgets.RadioButtonGroup(
            name="Symbol Source",
            options=["Config Symbols", "Top Symbols"],
            value="Config Symbols",
            button_type="default",
            margin=(5, 10),
        )

        self.widgets["symbol_filter"] = pn.widgets.MultiChoice(
            name="Symbols",
            options=self.available_symbols,
            value=self.selected_symbols,
            sizing_mode="stretch_width",
            margin=(5, 10),
        )

        self.widgets["core_intervals"] = pn.widgets.CheckBoxGroup(
            name="Core Time Intervals",
            options=self.DEFAULT_INTERVALS,
            value=list(self.DEFAULT_INTERVALS),
            inline=True,
            margin=(5, 10),
        )

        self.widgets["extra_intervals"] = pn.widgets.CheckBoxGroup(
            name="Additional Time Intervals",
            options=self.ADDITIONAL_INTERVALS,
            value=[],
            inline=True,
            margin=(5, 10),
        )

        self.widgets["show_total_change"] = pn.widgets.Checkbox(
            name="Show Total Change ($)",
            value=False,
            margin=(5, 10),
        )
        self.widgets["show_pct_change"] = pn.widgets.Checkbox(
            name="Show Percentage Change (%)",
            value=True,
            margin=(5, 10),
        )

        self.widgets["refresh_button"] = pn.widgets.Button(
            name="Load / Refresh Tickers",
            button_type="primary",
            width=180,
            margin=(5, 10),
        )

        self.widgets["symbol_source"].param.watch(self._on_symbol_source_change, "value")
        self.widgets["symbol_filter"].param.watch(self._on_controls_change, "value")
        self.widgets["core_intervals"].param.watch(self._on_controls_change, "value")
        self.widgets["extra_intervals"].param.watch(self._on_controls_change, "value")
        self.widgets["show_total_change"].param.watch(self._on_controls_change, "value")
        self.widgets["show_pct_change"].param.watch(self._on_controls_change, "value")
        self.widgets["refresh_button"].on_click(self._on_refresh_click)

    def _on_symbol_source_change(self, event):
        """Switch between AppConfig symbols and top 24h volume symbols from helpers."""
        if event.new == "Top Symbols":
            top_symbols = fetch_top_tokens_by_chain(
                chain="USDT", limit=10, exclude_stablecoins=True, strip_suffix=True
            )
            if top_symbols:
                self.available_symbols = sorted(set(self.config.available_symbols) | set(top_symbols))
                self.selected_symbols = top_symbols
                self.widgets["symbol_filter"].options = self.available_symbols
                self._load_data()
            else:
                self.selected_symbols = list(self.config.available_symbols)
        else:
            self.available_symbols = list(self.config.available_symbols)
            self.selected_symbols = list(self.config.available_symbols)
            self.widgets["symbol_filter"].options = self.available_symbols

        self.widgets["symbol_filter"].value = self.selected_symbols
        self._update_display()

    def _on_controls_change(self, event):
        """Re-render ticker boxes when checkboxes or symbol selection change."""
        self.selected_symbols = list(self.widgets["symbol_filter"].value)
        if hasattr(self, "ticker_flexbox"):
            self._update_display()

    def _on_refresh_click(self, event):
        """Handle local refresh button click by refreshing selected symbols in shared store."""
        load_market_data(self.selected_symbols, force_refresh=True)
        self.refresh_data()

    def _load_data(self):
        """Load price and historical data via the shared helpers store."""
        loaded = load_market_data(self.selected_symbols)
        self.symbol_data = loaded
        self.current_prices = {
            sym: float(df["Close"].iloc[-1])
            for sym, df in loaded.items()
            if not df.empty
        }

    def _get_active_intervals(self) -> List[str]:
        """Combine selected core and additional intervals in display order."""
        core = set(self.widgets["core_intervals"].value)
        extra = set(self.widgets["extra_intervals"].value)
        ordered = [k for k in self.DEFAULT_INTERVALS if k in core]
        ordered.extend([k for k in self.ADDITIONAL_INTERVALS if k in extra])
        return ordered

    def _create_price_box(self, symbol: str) -> pn.Column:
        """Build a single Price Box card for a cryptocurrency symbol."""
        accent = self.config.get_crypto_color(symbol, "primary")
        df = self.symbol_data.get(symbol)
        current_price = self.current_prices.get(symbol)

        show_total = self.widgets["show_total_change"].value
        show_pct = self.widgets["show_pct_change"].value
        active_intervals = self._get_active_intervals()

        if df is None or df.empty or current_price is None:
            body_html = (
                f"<div style='display:flex; justify-content:space-between; align-items:center;'>"
                f"<span style='font-size:18px; font-weight:700; color:{self.config.primary_text_color};'>{symbol}</span>"
                f"<span style='font-size:12px; color:{self.config.gray_color};'>Not loaded</span>"
                f"</div>"
                f"<div style='font-size:22px; font-weight:700; margin:8px 0; color:{self.config.secondary_text_color};'>--</div>"
                f"<div style='font-size:12px; color:{self.config.gray_color};'>Click <b>Load Data</b> to fetch price &amp; history.</div>"
            )
            return pn.Column(
                pn.pane.HTML(body_html, sizing_mode="stretch_width"),
                width=270,
                styles={
                    "background": self.config.white_color,
                    "border-top": f"4px solid {accent}",
                    **self.config.styles,
                    "font-size": "14px",
                },
            )

        metrics = calculate_interval_changes(df, ["24h", *active_intervals], current_price=current_price)
        pct_24h = metrics.get("24h", {}).get("change_pct")

        if pct_24h is None:
            badge_color = self.config.gray_color
            badge_text = "24h: N/A"
        else:
            badge_color = self.config.green_color if pct_24h >= 0 else self.config.red_color
            badge_text = f"24h: {pct_24h:+.2f}%"

        rows_html = []
        for interval in active_intervals:
            entry = metrics.get(interval, {})
            ref_price = entry.get("price")
            delta = entry.get("change")
            pct = entry.get("change_pct")

            change_parts = []
            if show_total and delta is not None:
                sign = "+" if delta >= 0 else "-"
                change_parts.append(f"{sign}{format_price(abs(delta))}")
            if show_pct and pct is not None:
                change_parts.append(f"{pct:+.2f}%")

            change_color = (
                self.config.gray_color
                if delta is None
                else (self.config.green_color if delta >= 0 else self.config.red_color)
            )
            change_span = (
                f" <span style='color:{change_color}; font-weight:600;'>({' / '.join(change_parts)})</span>"
                if change_parts
                else ""
            )

            rows_html.append(
                f"<div style='display:flex; justify-content:space-between; padding:4px 0; "
                f"border-bottom:1px solid {self.config.light_gray_color}; font-size:13px;'>"
                f"<span style='color:{self.config.gray_color}; font-weight:600;'>{interval}</span>"
                f"<span><b>{format_price(ref_price)}</b>{change_span}</span>"
                f"</div>"
            )

        card_html = (
            f"<div style='display:flex; justify-content:space-between; align-items:center;'>"
            f"<span style='font-size:18px; font-weight:700; color:{self.config.primary_text_color};'>{symbol}</span>"
            f"<span style='background:{badge_color}; color:white; padding:2px 8px; border-radius:12px; "
            f"font-size:12px; font-weight:600;'>{badge_text}</span>"
            f"</div>"
            f"<div style='font-size:24px; font-weight:700; margin:10px 0 8px 0; color:{self.config.secondary_text_color};'>"
            f"{format_price(current_price)}"
            f"</div>"
            f"<div style='margin-top:6px;'>{''.join(rows_html)}</div>"
        )

        return pn.Column(
            pn.pane.HTML(card_html, sizing_mode="stretch_width"),
            width=280,
            styles={
                "background": self.config.white_color,
                "border-top": f"4px solid {accent}",
                **self.config.styles,
                "font-size": "14px",
            },
        )

    def _update_display(self):
        """Rebuild all price boxes inside the Flexbox container."""
        self.ticker_flexbox.clear()

        if not self.selected_symbols:
            self.ticker_flexbox.append(
                pn.pane.Markdown("Select at least one symbol above to display price tickers.")
            )
            return

        self.ticker_flexbox.extend([self._create_price_box(symbol) for symbol in self.selected_symbols])

    def create_dashboard(self) -> pn.Column:
        """Create and return the dashboard layout."""
        header = create_header(self.display_name, self.config.primary_color)

        summary_box = create_summary_box(
            """
            **Quick Overview:** <br>
            Simplified market overview displaying live price ticker cards in a responsive Flexbox layout.
            Toggle time intervals and total/percentage changes below, then click **Load Data** (top right) or **Load / Refresh Tickers**.
            """,
            self.config.primary_color,
            self.config,
        )

        controls = pn.Column(
            pn.Row(
                self.widgets["symbol_source"],
                self.widgets["refresh_button"],
                sizing_mode="stretch_width",
            ),
            self.widgets["symbol_filter"],
            pn.Row(
                pn.Column(
                    pn.pane.Markdown("**Time Intervals**", margin=(0, 10)),
                    self.widgets["core_intervals"],
                ),
                pn.Column(
                    pn.pane.Markdown("**Change Display**", margin=(0, 10)),
                    self.widgets["show_total_change"],
                    self.widgets["show_pct_change"],
                ),
                sizing_mode="stretch_width",
            ),
            pn.Card(
                self.widgets["extra_intervals"],
                title="Additional Time Intervals",
                collapsed=True,
                sizing_mode="stretch_width",
                margin=(5, 10),
            ),
            sizing_mode="stretch_width",
            styles={
                "background": self.config.light_gray_color,
                "padding": "12px",
                "border-radius": "6px",
            },
        )

        self.ticker_flexbox = pn.FlexBox(
            flex_direction="row",
            flex_wrap="wrap",
            justify_content="flex-start",
            align_items="stretch",
            sizing_mode="stretch_width",
            styles={"gap": "16px", "padding": "10px 0"},
        )

        self._update_display()

        return pn.Column(
            header,
            summary_box,
            pn.layout.Divider(),
            controls,
            pn.layout.Divider(),
            self.ticker_flexbox,
            pn.layout.Divider(),
            self._create_footer_row(),
            sizing_mode="stretch_width",
            margin=(0, 0),
        )

    def refresh_data(self):
        """Refresh ticker data from the shared helpers store and update the Flexbox layout."""
        self._load_data()
        if hasattr(self, "ticker_flexbox"):
            self._update_display()
