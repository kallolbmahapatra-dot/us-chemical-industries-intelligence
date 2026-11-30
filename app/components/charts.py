"""Charts (Altair/Vega-Lite) following the CII data-viz rules.

* One hue for magnitude: ranked bars and lines use the validated chart blue; context and non-highlighted marks use
  a neutral gray. No dual axes, no rainbow, no generated hues (status colours are reserved for status chips).
* Thin marks: bars at most 20 px with a 4 px rounded data end, lines 2 px, end markers at least 8 px with a 2 px
  surface ring; hairline solid gridlines.
* Text uses the text inks, never a series colour. Values are labelled at the bar tip / line end only.
* Every chart ships with a table view (``chart_with_table``) so no value is available only visually.
* Charts plot values the backend computed. This module converts decimal strings to floats for drawing only.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal

import altair as alt
import pandas as pd
import streamlit as st

SERIES = "#257de0"
GRAY = "#b8bfc9"
INK = "#14202e"
MUTED = "#566477"
GRID = "#e3e7ed"
AXIS = "#c2c2c2"
SURFACE = "#ffffff"
FONT = "Inter, system-ui, sans-serif"


def _style(chart: alt.Chart | alt.LayerChart, *, height: int) -> alt.Chart | alt.LayerChart:
    return (
        chart.properties(height=height, background=SURFACE)
        .configure_view(strokeWidth=0)
        .configure_axis(
            gridColor=GRID, gridWidth=1, domainColor=AXIS, tickColor=AXIS, labelColor=MUTED, titleColor=MUTED,
            labelFont=FONT, titleFont=FONT, labelFontSize=11, titleFontSize=11, titleFontWeight=600,
        )
        .configure_title(font=FONT, color=INK, fontSize=13, fontWeight=600, anchor="start", offset=10)
        .configure_legend(labelColor=MUTED, titleColor=MUTED, labelFont=FONT)
    )


def to_float(value: str | None) -> float | None:
    """Drawing only: the value was computed by the backend."""
    return float(Decimal(value)) if value is not None else None


def _value_axis(fmt: str | None) -> alt.Axis:
    if not fmt:
        return alt.Axis()
    return alt.Axis(labelExpr=f"replace(format(datum.value, '{fmt}'), 'G', 'B')")


def column_chart(df: pd.DataFrame, x: str, y: str, *, title: str, y_title: str, height: int = 230) -> alt.Chart:
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:O", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{y}:Q", title=y_title, scale=alt.Scale(zero=True, nice=True)),
        tooltip=[alt.Tooltip(f"{x}:O", title="Day"), alt.Tooltip(f"{y}:Q", title=y_title, format=",")],
    )
    bars = base.mark_bar(size=20, cornerRadiusEnd=4, color=SERIES)
    labels = base.mark_text(dy=-8, color=INK, fontSize=11, font=FONT).encode(text=alt.Text(f"{y}:Q", format=","))
    return _style((bars + labels).properties(title=title), height=height)


def ranked_bars(
    df: pd.DataFrame,
    label: str,
    value: str,
    *,
    title: str,
    value_title: str,
    value_format: str = ",.2f",
    axis_format: str | None = None,
    text_col: str | None = None,
    highlight: Sequence[str] = (),
    height: int | None = None,
) -> alt.Chart:
    """Horizontal ranked bars (largest first), one hue; ``highlight`` labels keep the blue, the rest turn gray.

    ``text_col`` names a column of pre-formatted tip labels (formatting done by the caller); ``axis_format`` is a
    d3 format for the value axis (SI prefixes are rewritten G->B so billions read naturally)."""
    height = height or max(120, 30 * len(df) + 40)
    color = (
        alt.condition(alt.FieldOneOfPredicate(field=label, oneOf=list(highlight)), alt.value(SERIES), alt.value(GRAY))
        if highlight
        else alt.value(SERIES)
    )
    base = alt.Chart(df).encode(
        y=alt.Y(f"{label}:N", sort="-x", title=None, axis=alt.Axis(labelLimit=260)),
        x=alt.X(f"{value}:Q", title=value_title, scale=alt.Scale(zero=True, nice=True), axis=_value_axis(axis_format)),
        tooltip=[alt.Tooltip(f"{label}:N", title="Issuer"), alt.Tooltip(f"{text_col or value}:{'N' if text_col else 'Q'}", title=value_title)],
    )
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(color=color)
    text_enc = alt.Text(f"{text_col}:N") if text_col else alt.Text(f"{value}:Q", format=value_format)
    text = base.mark_text(align="left", dx=6, color=INK, fontSize=11, font=FONT).encode(text=text_enc)
    return _style((bars + text).properties(title=title), height=height)


def line_series(
    df: pd.DataFrame,
    x: str,
    y: str,
    *,
    title: str,
    y_title: str,
    value_format: str = ",.2f",
    axis_format: str | None = None,
    text_col: str | None = None,
    height: int = 220,
) -> alt.Chart:
    """One metric over time: a 2 px line, 8 px+ markers with a surface ring, the end value labelled."""
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:O", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{y}:Q", title=y_title, scale=alt.Scale(zero=False, nice=True), axis=_value_axis(axis_format)),
        tooltip=[alt.Tooltip(f"{x}:O", title="Period"), alt.Tooltip(f"{text_col or y}:{'N' if text_col else 'Q'}", title=y_title)],
    )
    line = base.mark_line(strokeWidth=2, color=SERIES, strokeJoin="round", strokeCap="round")
    dots = base.mark_point(filled=True, size=72, color=SERIES, stroke=SURFACE, strokeWidth=2, opacity=1)
    last = df.dropna(subset=[y]).tail(1)
    end = (
        alt.Chart(last)
        .mark_text(align="left", dx=10, color=INK, fontSize=11, font=FONT, fontWeight=600)
        .encode(x=alt.X(f"{x}:O"), y=alt.Y(f"{y}:Q"), text=alt.Text(f"{text_col}:N") if text_col else alt.Text(f"{y}:Q", format=value_format))
    )
    return _style((line + dots + end).properties(title=title), height=height)


def extremes_caption(
    label: str, df: pd.DataFrame, *, name_col: str, value_col: str, clean: Callable[[str], str] = str
) -> str:
    """Highest and lowest names for a chart caption; a tie is said as a tie, never as one name twice."""
    top, bottom = df[value_col].max(), df[value_col].min()
    if top == bottom:
        return f"{label}: all issuers report the same value. As reported by the backend."
    highest = ", ".join(clean(name) for name in df.loc[df[value_col] == top, name_col])
    lowest = ", ".join(clean(name) for name in df.loc[df[value_col] == bottom, name_col])
    return f"{label}: highest {highest}, lowest {lowest}. As reported by the backend."


def chart_with_table(chart: alt.Chart | alt.LayerChart, table: pd.DataFrame, *, caption: str, key: str) -> None:
    """The chart plus a table view and a one-line text summary, so values are never only visual."""
    st.altair_chart(chart, width="stretch", key=f"{key}-chart")
    st.caption(caption)
    with st.expander("Table view", icon=":material/table:"):
        st.dataframe(table, hide_index=True, width="stretch", key=f"{key}-table")
