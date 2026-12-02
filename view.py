"""Rendering layer for the Olist sales dashboard.

Every function receives finished values and draws them. There is no file
reading, no aggregation and no business arithmetic in this module.
"""

from __future__ import annotations

import html
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ACCENT = "#5B3FD1"
ACCENT_SOFT = "#6D4AFF"

STATE_NAMES = {
    "AC": "Acre",
    "AL": "Alagoas",
    "AP": "Amapá",
    "AM": "Amazonas",
    "BA": "Bahia",
    "CE": "Ceará",
    "DF": "Distrito Federal",
    "ES": "Espírito Santo",
    "GO": "Goiás",
    "MA": "Maranhão",
    "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul",
    "MG": "Minas Gerais",
    "PA": "Pará",
    "PB": "Paraíba",
    "PR": "Paraná",
    "PE": "Pernambuco",
    "PI": "Piauí",
    "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul",
    "RO": "Rondônia",
    "RR": "Roraima",
    "SC": "Santa Catarina",
    "SP": "São Paulo",
    "SE": "Sergipe",
    "TO": "Tocantins",
}

CITY_NAMES = {
    "sao paulo": "São Paulo",
    "rio de janeiro": "Rio de Janeiro",
    "belo horizonte": "Belo Horizonte",
    "brasilia": "Brasília",
    "salvador": "Salvador",
    "curitiba": "Curitiba",
    "fortaleza": "Fortaleza",
    "recife": "Recife",
    "porto alegre": "Porto Alegre",
    "goiania": "Goiânia",
    "belem": "Belém",
    "manaus": "Manaus",
    "campinas": "Campinas",
    "guarulhos": "Guarulhos",
    "sao bernardo do campo": "São Bernardo do Campo",
    "santo andre": "Santo André",
    "osasco": "Osasco",
    "niteroi": "Niterói",
    "florianopolis": "Florianópolis",
    "vitoria": "Vitória",
    "natal": "Natal",
    "campo grande": "Campo Grande",
    "cuiaba": "Cuiabá",
    "joao pessoa": "João Pessoa",
    "teresina": "Teresina",
    "sao luis": "São Luís",
    "maceio": "Maceió",
    "uberlandia": "Uberlândia",
    "londrina": "Londrina",
    "joinville": "Joinville",
    "ribeirao preto": "Ribeirão Preto",
    "caxias do sul": "Caxias do Sul",
    "feira de santana": "Feira de Santana",
    "juiz de fora": "Juiz de Fora",
    "sorocaba": "Sorocaba",
}

ICONS = {
    "cart": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="20" r="1.3"/><circle cx="18" cy="20" r="1.3"/><path d="M2.6 3.6h2.2l2.3 10.9h10.6l2.3-8.3H6.1"/></svg>',
    "receipt": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2.6h12v18.8l-3-1.9-3 1.9-3-1.9-3 1.9z"/><path d="M9 8h6M9 12h6"/></svg>',
    "users": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M15.5 20.5v-1.6a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1.6"/><circle cx="8.8" cy="7.1" r="3.5"/><path d="M22 20.5v-1.6a4 4 0 0 0-3-3.9"/><path d="M16.2 3.8a4 4 0 0 1 0 7.4"/></svg>',
    "chart": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 20.4h18"/><path d="M5.6 16.4l4.4-4.8 3.4 2.8 5-6.8"/><path d="M18.4 7.6h2.8v2.8"/></svg>',
}


# --------------------------------------------------------------------------------------
# Formatting
# --------------------------------------------------------------------------------------


def state_name(code: str) -> str:
    """Portuguese state name for a two-letter code."""
    return STATE_NAMES.get(code, code)


def pretty_city(name: str) -> str:
    """Readable city name with common Portuguese accents restored."""
    key = str(name).strip().lower()
    if key in CITY_NAMES:
        return CITY_NAMES[key]
    parts = key.split()
    small_words = {"de", "da", "do", "das", "dos", "e"}
    words = [
        word.capitalize() if index == 0 or word not in small_words else word
        for index, word in enumerate(parts)
    ]
    return " ".join(words)


def category_label(name: str) -> str:
    """Human label for a product category key."""
    return name.replace("_", " ").title()


def pretty_date(value: date) -> str:
    return f"{value.day} {value:%b %Y}"


def range_label(start: date, end: date) -> str:
    if start == end:
        return pretty_date(start)
    if start.year == end.year:
        return f"{start.day} {start:%b} – {end.day} {end:%b %Y}"
    return f"{pretty_date(start)} – {pretty_date(end)}"


def money(value: float | None, decimals: int = 0) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"R$ {value:,.{decimals}f}"


def compact_money(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "—"
    if abs(value) >= 1_000_000:
        return f"R$ {value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"R$ {value / 1_000:.1f}k"
    return f"R$ {value:,.0f}"


def count(value: int | float | None) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.0f}"


def day_count(value: int) -> str:
    return f"{value:,} day" if value == 1 else f"{value:,} days"


def delta_chip(value: float | None) -> str:
    if value is None or pd.isna(value):
        return '<span class="chip flat">n/a</span>'
    if value > 0:
        css, arrow = "up", "▲"
    elif value < 0:
        css, arrow = "down", "▼"
    else:
        css, arrow = "flat", ""
    label = f"{arrow} {abs(value):.1f}%"
    if abs(value) >= 1000:
        label = f"{arrow} {abs(value):,.0f}%"
    return f'<span class="chip {css}">{label}</span>'


def star_rating(value: float | None) -> str:
    """Gold star overlay at the nearest half, plus the exact average."""
    if value is None or pd.isna(value):
        return '<span class="seller-score">n/a</span>'
    rounded = int(float(value) * 2 + 0.5) / 2
    width = rounded / 5 * 100
    return (
        f'<span class="stars" role="img" aria-label="{float(value):.1f} out of 5">'
        f'<span class="stars-fill" style="width:{width:.0f}%">★★★★★</span></span>'
        f'<span class="seller-score">{float(value):.2f}</span>'
    )


def _seller_change_chip(
    change: float | None, previous_revenue: float, has_comparison: bool
) -> str:
    """Chip for seller revenue change; new sellers and missing windows differ."""
    if not has_comparison:
        return '<span class="chip flat">n/a</span>'
    if previous_revenue <= 0 or change is None or pd.isna(change):
        return '<span class="chip up">new</span>'
    return delta_chip(change)


def _seller_late_share(value: float | None) -> str:
    """Share of delivered orders after the promise; zero is green, late red."""
    if value is None or pd.isna(value):
        return '<b class="muted">n/a</b>'
    percent = float(value) * 100
    if percent <= 0:
        return '<b class="good">0.0%</b>'
    return f'<b class="bad">{percent:.1f}%</b>'


def sparkline(values: pd.Series, gradient_id: str, color: str = ACCENT_SOFT) -> str:
    """Smooth inline SVG sparkline scaled to its own minimum and maximum."""
    points = [float(value) for value in values if pd.notna(value)]
    if len(points) < 2 or max(points) == min(points):
        return ""
    width, height, pad = 132, 46, 4
    low, high = min(points), max(points)
    step = (width - 2 * pad) / (len(points) - 1)
    coords = [
        (pad + index * step, height - pad - (value - low) / (high - low) * (height - 2 * pad))
        for index, value in enumerate(points)
    ]

    line = f"M {coords[0][0]:.1f},{coords[0][1]:.1f}"
    for index in range(len(coords) - 1):
        p0 = coords[index - 1] if index > 0 else coords[index]
        p1, p2 = coords[index], coords[index + 1]
        p3 = coords[index + 2] if index + 2 < len(coords) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        line += f" C {c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"

    area = line + f" L {coords[-1][0]:.1f},{height} L {coords[0][0]:.1f},{height} Z"
    return f"""
    <svg class="spark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="{gradient_id}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="{color}" stop-opacity="0.38"/>
          <stop offset="100%" stop-color="{color}" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <path d="{area}" fill="url(#{gradient_id})"></path>
      <path d="{line}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round"
            stroke-linejoin="round"></path>
    </svg>
    """


# --------------------------------------------------------------------------------------
# Styles and page chrome
# --------------------------------------------------------------------------------------

CSS = """.stApp {
        background:
            radial-gradient(1000px 520px at 10% -12%, rgba(124, 92, 255, 0.10), transparent 62%),
            radial-gradient(820px 460px at 94% -8%, rgba(14, 165, 233, 0.07), transparent 58%),
            #F4F5FA;
    }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbar"] { display: none; }
    #MainMenu, footer { visibility: hidden; }

    /* ---------- page header ---------- */
    .page-head {
        display: flex; align-items: flex-end; justify-content: space-between;
        gap: 16px; flex-wrap: wrap; margin: 4px 0 16px;
    }
    .page-eyebrow {
        margin: 0 0 6px; font-size: 11px; letter-spacing: 0.18em;
        text-transform: uppercase; color: #8A91AA; font-weight: 600;
    }
    .page-title {
        margin: 0; font-family: 'Plus Jakarta Sans', sans-serif; font-size: 30px;
        font-weight: 800; letter-spacing: -0.03em; color: #171C33; line-height: 1.1;
    }
    .page-pill {
        font-size: 12px; color: #4B3A9E; padding: 7px 13px;
        border: 1px solid #E1D9FF; border-radius: 999px;
        background: #F5F1FF; white-space: nowrap;
    }

    /* ---------- section heads ---------- */
    .section-head { margin: 30px 0 14px; }
    .section-eyebrow {
        margin: 0; font-size: 10px; letter-spacing: 0.16em;
        text-transform: uppercase; color: #5B3FD1; font-weight: 700;
    }
    .section-sub {
        margin: 3px 0 0; font-size: 12px; color: #8A91AA;
    }
    .section-rule { margin-top: 10px; border-top: 1px solid #E6E9F4; }

    /* ---------- cards ---------- */
    .st-key-filter_bar, .st-key-panel_sales, .st-key-panel_products,
    .st-key-panel_growth, .st-key-panel_locations, .st-key-panel_map,
    .st-key-panel_sellers {
        background: #FFFFFF;
        border: 1px solid #E6E9F4;
        border-radius: 20px;
        padding: 18px 22px 20px;
        box-shadow: 0 22px 48px -40px rgba(23, 28, 51, 0.55);
    }
    .st-key-filter_bar { margin-bottom: 18px; }
    .st-key-filter_bar label p {
        color: #6B7392 !important; font-size: 12px !important; font-weight: 500 !important;
    }
    .st-key-filter_bar [data-testid="stPopoverButton"] {
        width: 100%; min-height: 40px; justify-content: space-between;
        padding: 0 14px; background: #FFFFFF;
        border: 1px solid #E2E5F0; border-radius: 12px; color: #171C33;
    }
    .st-key-filter_bar [data-testid="stPopoverButton"]:hover {
        border-color: #C9BBFF; color: #171C33;
    }
    .st-key-filter_bar [data-testid="stPopoverButton"] p {
        font-size: 14px; font-weight: 400; color: #171C33;
    }
    .st-key-panel_products { container-type: inline-size; }
    .st-key-category_panel { margin-top: 4px; }

    /* ---------- KPI cards ---------- */
    .kpi-grid {
        display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 16px; margin-bottom: 20px;
    }
    .kpi {
        position: relative; overflow: hidden; padding: 18px 20px 12px;
        border-radius: 20px; background: #FFFFFF;
        border: 1px solid #E6E9F4;
        box-shadow: 0 20px 44px -38px rgba(23, 28, 51, 0.5);
    }
    .kpi:after {
        content: ""; position: absolute; inset: 0 0 auto 0; height: 2px;
        background: linear-gradient(90deg, transparent, #7C5CFF, transparent);
    }
    .kpi-head {
        display: flex; align-items: center; gap: 9px;
        font-size: 12.5px; font-weight: 500; color: #6B7392;
    }
    .kpi-icon {
        display: grid; place-items: center; width: 28px; height: 28px;
        border-radius: 9px; color: #5B3FD1;
        background: #F1EEFF;
        border: 1px solid #E4DDFF;
    }
    .kpi-icon svg { width: 16px; height: 16px; }
    .kpi-value {
        margin: 12px 0 2px; font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 30px; font-weight: 800; letter-spacing: -0.03em; color: #171C33;
        line-height: 1.1;
    }
    .kpi-foot { display: flex; align-items: center; gap: 7px; min-height: 22px; }
    .spark { width: 100%; height: 42px; margin-top: 6px; display: block; opacity: 0.95; }

    /* ---------- chips ---------- */
    .chip {
        display: inline-flex; align-items: center; gap: 4px;
        padding: 3px 8px; border-radius: 999px;
        font-size: 11px; font-weight: 600; letter-spacing: 0.01em;
    }
    .chip.up { color: #0E9F6E; background: #E7F7F0; }
    .chip.down { color: #D6455D; background: #FDECEF; }
    .chip.flat { color: #6B7392; background: #F0F2F8; }
    .chip-note, .muted { color: #8A91AA; font-size: 11.5px; font-weight: 500; }

    /* ---------- panel internals ---------- */
    .panel-head {
        display: flex; align-items: flex-start; justify-content: space-between;
        gap: 12px; margin-bottom: 10px;
    }
    .panel-title {
        margin: 0; font-family: 'Plus Jakarta Sans', sans-serif; font-size: 16px;
        font-weight: 700; letter-spacing: -0.01em; color: #171C33;
    }
    .panel-sub { margin: 3px 0 0; font-size: 11.5px; color: #8A91AA; }
    .pill {
        padding: 4px 10px; border-radius: 999px; font-size: 10.5px;
        letter-spacing: 0.08em; text-transform: uppercase; color: #5B3FD1;
        background: #F3F0FF;
        border: 1px solid #E6DEFF; white-space: nowrap;
    }
    .ranking-table { display: flex; flex-direction: column; margin-top: 6px; }
    .ranking-head, .ranking-row {
        display: grid; grid-template-columns: minmax(0, 2.1fr) 0.9fr 0.7fr;
        gap: 8px; align-items: center;
    }
    .ranking-head {
        padding: 2px 0 6px; border-bottom: 1px solid #EEF0F7;
        font-size: 9px; letter-spacing: 0.1em; text-transform: uppercase;
        color: #9AA2BD;
    }
    .ranking-head span:not(:first-child) { text-align: right; }
    .ranking-row { padding: 9px 0 3px; }
    .ranking-entity { display: flex; align-items: center; gap: 7px; min-width: 0; }
    .ranking-rank {
        flex: none; width: 15px; font-size: 9.5px; color: #9AA2BD;
        font-variant-numeric: tabular-nums;
    }
    .ranking-title {
        font-size: 12.5px; font-weight: 600; color: #232A45;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .ranking-sales {
        font-size: 11.5px; font-weight: 600; color: #171C33; text-align: right;
        white-space: nowrap; font-variant-numeric: tabular-nums;
    }
    .ranking-change { text-align: right; }
    .ranking-change .chip { font-size: 9.5px; padding: 2px 5px; }
    .ranking-table .bar { margin: 6px 0 9px 22px; }

    /* ---------- product table ---------- */
    .product-table { display: flex; flex-direction: column; margin-top: 6px; }
    .product-head, .product-row {
        display: grid; grid-template-columns: minmax(0, 2.2fr) 0.8fr 0.72fr 0.4fr;
        gap: 8px; align-items: center;
    }
    .product-head {
        padding: 2px 0 6px; border-bottom: 1px solid #EEF0F7;
        font-size: 9px; letter-spacing: 0.1em; text-transform: uppercase;
        color: #9AA2BD;
    }
    .product-head span:not(:first-child) { text-align: right; }
    .product-row { padding: 9px 0; border-bottom: 1px solid #F1F3F8; }
    .product-row:last-child { border-bottom: none; }
    .product-cell { display: flex; align-items: center; gap: 7px; min-width: 0; }
    .product-rank {
        flex: none; width: 15px; font-size: 9.5px; color: #9AA2BD;
        font-variant-numeric: tabular-nums;
    }
    .product-text { min-width: 0; }
    .product-id {
        font-size: 9px; font-weight: 600; color: #232A45;
        line-height: 1.25; word-break: break-all; overflow-wrap: anywhere;
        font-variant-numeric: tabular-nums; letter-spacing: -0.015em;
    }
    .product-category {
        margin-top: 2px; font-size: 8.5px; color: #8A91AA;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .product-sales {
        font-size: 11px; font-weight: 600; color: #171C33; text-align: right;
        white-space: nowrap; font-variant-numeric: tabular-nums;
    }
    .product-change { text-align: right; }
    .product-change .chip { font-size: 9px; padding: 2px 4px; }
    .product-rating {
        font-size: 11px; font-weight: 600; color: #171C33; text-align: right;
        font-variant-numeric: tabular-nums;
    }

    .bar {
        height: 5px; margin: 8px 0 0 29px; border-radius: 999px;
        background: #EEF0F7; overflow: hidden;
    }
    .bar > span {
        display: block; height: 100%; border-radius: 999px;
        background: linear-gradient(90deg, #5B3FD1, #8B5CF6);
    }
    .bar > span.neg { background: linear-gradient(90deg, #E11D48, #FB7185); }
    .empty { padding: 26px 4px; text-align: center; font-size: 12.5px; color: #8A91AA; }
    .card-note { margin-top: 12px; font-size: 11.5px; color: #6B7392; line-height: 1.5; }

    /* ---------- seller summary ---------- */
    .seller-summary {
        display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px; margin: 4px 0 14px;
    }
    .seller-stat {
        padding: 12px 14px; border-radius: 14px;
        background: #F8F7FF; border: 1px solid #ECE7FF;
    }
    .seller-stat span {
        font-size: 10.5px; letter-spacing: 0.12em; text-transform: uppercase;
        color: #8A91AA;
    }
    .seller-stat b {
        display: block; margin-top: 5px; font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 22px; font-weight: 800; letter-spacing: -0.02em; color: #171C33;
    }
    .seller-stat b.good { color: #0E9F6E; }
    .seller-stat b.bad { color: #D6455D; }
    .seller-stat small { display: block; margin-top: 3px; font-size: 10.5px; color: #8A91AA; }
    .seller-scope {
        margin: 0 0 8px; font-size: 10.5px; letter-spacing: 0.12em;
        text-transform: uppercase; color: #9AA2BD;
    }
    /* ---------- seller table ---------- */
    .band-title {
        margin: 12px 0 0; font-size: 9.5px; letter-spacing: 0.1em;
        text-transform: uppercase; color: #9AA2BD;
    }
    .band-strip {
        display: flex; height: 10px; border-radius: 999px; overflow: hidden;
        margin: 7px 0 8px; background: #F1F3F8;
    }
    .band-seg { height: 100%; }
    .band-legend {
        display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 10.5px;
        color: #6B7392; margin-bottom: 8px;
    }
    .band-legend span { display: inline-flex; align-items: center; gap: 5px; }
    .band-dot { width: 8px; height: 8px; border-radius: 999px; display: inline-block; }
    /* ---------- forecast gap and focus ---------- */
    .gap-card {
        margin: 10px 0 4px; padding: 14px 16px; border-radius: 16px;
        background: #F8F7FF; border: 1px solid #ECE7FF;
    }
    .gap-head {
        font-size: 10.5px; letter-spacing: 0.1em; text-transform: uppercase;
        color: #8A91AA; margin-bottom: 8px;
    }
    .gap-row { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    .gap-row span { display: block; font-size: 10.5px; color: #8A91AA; }
    .gap-row b {
        display: block; margin-top: 3px; font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 18px; font-weight: 800; color: #171C33;
        font-variant-numeric: tabular-nums;
    }
    .gap-row b.bad { color: #D6455D; }
    .gap-note { margin-top: 9px; font-size: 10.5px; color: #8A91AA; line-height: 1.4; }
    .focus-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .focus-col {
        background: #FFFFFF; border: 1px solid #E6E9F4; border-radius: 18px;
        padding: 16px 18px;
    }
    .focus-title { font-size: 13px; font-weight: 700; color: #171C33; margin-bottom: 10px; }
    .focus-head, .focus-row {
        display: grid; grid-template-columns: minmax(0, 1.6fr) 0.9fr 0.8fr;
        gap: 8px; align-items: center;
    }
    .focus-head {
        padding-bottom: 6px; border-bottom: 1px solid #EEF0F7;
        font-size: 9px; letter-spacing: 0.1em; text-transform: uppercase;
        color: #9AA2BD;
    }
    .focus-head span:not(:first-child) { text-align: right; }
    .focus-row { padding: 8px 0; border-bottom: 1px solid #F1F3F8; }
    .focus-row:last-child { border-bottom: none; }
    .focus-name {
        font-size: 12px; font-weight: 600; color: #232A45;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .focus-gmv {
        font-size: 11.5px; text-align: right; color: #171C33;
        font-variant-numeric: tabular-nums;
    }
    .focus-growth { text-align: right; margin-left: auto; }
    .seller-table { display: flex; flex-direction: column; margin-top: 6px; }
    .seller-head, .seller-row {
        display: grid;
        grid-template-columns: minmax(0, 1.5fr) minmax(0, 1.4fr) 0.85fr 0.55fr 1.0fr 0.75fr 0.9fr;
        gap: 10px; align-items: center;
    }
    .seller-head {
        padding: 2px 0 6px; border-bottom: 1px solid #EEF0F7;
        font-size: 9px; letter-spacing: 0.1em; text-transform: uppercase;
        color: #9AA2BD;
    }
    .seller-head span:not(:first-child) { text-align: right; }
    .seller-head span:nth-child(2) { text-align: left; }
    .seller-row { padding: 9px 0; border-bottom: 1px solid #F1F3F8; }
    .seller-row:last-child { border-bottom: none; }
    .seller-name {
        display: flex; align-items: center; gap: 6px;
        font-size: 12px; font-weight: 600; color: #232A45;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .seller-name .band-dot { flex: none; }
    .seller-category {
        font-size: 11.5px; color: #4E566F;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .seller-revenue {
        font-size: 11.5px; font-weight: 600; color: #171C33; text-align: right;
        white-space: nowrap; font-variant-numeric: tabular-nums;
    }
    .seller-share {
        font-size: 11.5px; color: #4E566F; text-align: right;
        font-variant-numeric: tabular-nums;
    }
    .seller-rating {
        display: flex; align-items: center; justify-content: flex-end;
        gap: 6px; white-space: nowrap;
    }
    .seller-change { text-align: right; }
    .seller-change .chip { white-space: nowrap; }
    .seller-delay { text-align: right; white-space: nowrap; }
    .seller-delay b {
        font-size: 11.5px; font-weight: 600; color: #4E566F;
        font-variant-numeric: tabular-nums;
    }
    .seller-delay b.good { color: #0E9F6E; }
    .seller-delay b.bad { color: #D6455D; }
    .seller-delay b.muted { color: #8A91AA; font-weight: 500; }
    .stars {
        position: relative; display: inline-block; font-size: 12px;
        line-height: 1; color: #DBDEEA;
    }
    .stars::before { content: "★★★★★"; }
    .stars-fill {
        position: absolute; left: 0; top: 0; overflow: hidden;
        white-space: nowrap; color: #E9A23B;
    }
    .seller-score {
        font-size: 10.5px; color: #8A91AA; font-variant-numeric: tabular-nums;
    }
    @media (max-width: 900px) {
        .seller-summary { grid-template-columns: 1fr; }
    }

    @media (max-width: 1150px) {
        .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 640px) {
        .kpi-grid { grid-template-columns: 1fr; }
    }"""


def render_styles() -> None:
    st.html(f"<style>{CSS}</style>")


def render_page_header(minimum_date: date, maximum_date: date) -> None:
    st.html(
        f"""
        <div class="page-head">
          <div>
            <p class="page-eyebrow">Olist · commerce intelligence</p>
            <h1 class="page-title">Sales dashboard</h1>
          </div>
          <span class="page-pill">Delivered merchandise · {pretty_date(minimum_date)} – {pretty_date(maximum_date)}</span>
        </div>
        """
    )


def render_panel_header(
    title: str, subtitle: str, pill: str, compact: bool = False
) -> None:
    style = ' style="margin-bottom:2px"' if compact else ""
    pill_html = f'<span class="pill">{pill}</span>' if pill else ""
    st.html(
        f"""
        <div class="panel-head"{style}>
          <div>
            <p class="panel-title">{title}</p>
            <p class="panel-sub">{subtitle}</p>
          </div>
          {pill_html}
        </div>
        """
    )


def render_section_header(title: str, subtitle: str) -> None:
    """Eyebrow, subtitle and rule that split the dashboard into sections."""
    st.html(
        f"""
        <div class="section-head">
          <p class="section-eyebrow">{title}</p>
          <p class="section-sub">{subtitle}</p>
          <div class="section-rule"></div>
        </div>
        """
    )


def render_card_note(text: str) -> None:
    st.html(f'<div class="card-note">{text}</div>')


# --------------------------------------------------------------------------------------
# Hero and KPIs
# --------------------------------------------------------------------------------------


def compact_range_label(start: date, end: date) -> str:
    """Compact date range used by the comparison line."""
    if start == end:
        return pretty_date(start)
    if start.year == end.year and start.month == end.month:
        return f"{start.day}–{end.day} {start:%b %Y}"
    if start.year == end.year:
        return f"{start.day} {start:%b} – {end.day} {end:%b %Y}"
    return f"{pretty_date(start)} – {pretty_date(end)}"


def render_comparison_line(
    sales_start: date, sales_end: date, comparison_start: date, comparison_end: date
) -> None:
    """One plain line with the two resolved windows."""
    st.markdown(
        f"Comparing {compact_range_label(sales_start, sales_end)} to "
        f"{compact_range_label(comparison_start, comparison_end)}"
    )


def render_kpis(bundle: dict) -> None:
    sales = bundle["sales"]
    deltas = bundle["deltas"]
    chart = bundle["chart"]
    cards = [
        ("Total sales", compact_money(sales["gmv"]), delta_chip(deltas["gmv"]), chart["current"], "cart", "#6D4AFF"),
        ("Orders", count(sales["orders"]), delta_chip(deltas["orders"]), chart["current_orders"], "receipt", "#4F46E5"),
        ("Customers", count(sales["customers"]), delta_chip(deltas["customers"]), chart["current_customers"], "users", "#0EA5E9"),
        ("Avg. order value", money(sales["aov"], 2), delta_chip(deltas["aov"]), chart["current_aov"], "chart", "#8B5CF6"),
    ]
    kpi_html = []
    for index, (label, value, delta, values, icon, color) in enumerate(cards):
        kpi_html.append(
            f"""
            <div class="kpi">
              <div class="kpi-head">
                <span class="kpi-icon">{ICONS[icon]}</span>
                <span>{label}</span>
              </div>
              <div class="kpi-value">{value}</div>
              <div class="kpi-foot">{delta}<span class="muted">vs comparison</span></div>
              {sparkline(values, gradient_id=f"spark-{index}", color=color)}
            </div>
            """
        )
    kpi_grid_html = " ".join(
        line.strip() for line in "".join(kpi_html).splitlines()
    )
    st.markdown(f'<div class="kpi-grid">{kpi_grid_html}</div>', unsafe_allow_html=True)

    if not bundle["has_comparison"]:
        st.warning(
            "The comparison period has no delivered orders, so growth and deltas cannot be calculated."
        )


# --------------------------------------------------------------------------------------
# Sales progression and top products
# --------------------------------------------------------------------------------------


def render_sales_panel(bundle: dict) -> None:
    sales_label = range_label(bundle["sales_start"], bundle["sales_end"])
    granularity = bundle["granularity"]
    chart = bundle["chart"]
    with st.container(key="panel_sales"):
        render_panel_header(
            "Sales progression",
            f"Average daily revenue by {granularity} · {sales_label}",
            compact_money(bundle["sales"]["gmv"]),
        )
        st.echarts_chart(
            {
                "grid": {"left": 16, "right": 44, "top": 34, "bottom": 4, "containLabel": True},
                "legend": {
                    "data": ["Current period", "Comparison period"],
                    "top": 0,
                    "right": 0,
                    "itemWidth": 12,
                    "itemHeight": 4,
                    "icon": "roundRect",
                    "textStyle": {"color": "#6B7392", "fontSize": 10.5},
                },
                "tooltip": {
                    "trigger": "axis",
                    "backgroundColor": "#FFFFFF",
                    "borderColor": "#DDD6FE",
                    "borderWidth": 1,
                    "textStyle": {"color": "#171C33", "fontSize": 12},
                    "valueFormatter": "compact",
                },
                "dataset": {"source": chart},
                "xAxis": {
                    "type": "category",
                    "boundaryGap": False,
                    "axisLine": {"lineStyle": {"color": "#E2E5F0"}},
                    "axisTick": {"show": False},
                    "axisLabel": {
                        "color": "#8A91AA",
                        "fontSize": 10.5,
                        "hideOverlap": True,
                        "alignMin": "left",
                        "alignMax": "right",
                    },
                },
                "yAxis": {
                    "type": "value",
                    "splitLine": {"lineStyle": {"color": "#EFF1F7"}},
                    "axisLabel": {"color": "#8A91AA", "fontSize": 10.5, "formatter": "R$ {value}"},
                },
                "series": [
                    {
                        "name": "Current period",
                        "type": "line",
                        "smooth": 0.32,
                        "showSymbol": len(chart) < 4,
                        "symbolSize": 6,
                        "lineStyle": {"width": 2.4, "color": ACCENT},
                        "itemStyle": {"color": ACCENT},
                        "areaStyle": {
                            "color": {
                                "type": "linear",
                                "x": 0,
                                "y": 0,
                                "x2": 0,
                                "y2": 1,
                                "colorStops": [
                                    {"offset": 0, "color": "rgba(91, 63, 209, 0.24)"},
                                    {"offset": 1, "color": "rgba(91, 63, 209, 0.01)"},
                                ],
                            }
                        },
                        "encode": {"x": "label", "y": "current"},
                    },
                    {
                        "name": "Comparison period",
                        "type": "line",
                        "smooth": 0.32,
                        "showSymbol": False,
                        "lineStyle": {"width": 2.0, "color": "#94A3B8", "type": "dashed"},
                        "itemStyle": {"color": "#94A3B8"},
                        "encode": {"x": "label", "y": "comparison"},
                    },
                ],
            },
            height=340,
            alt=f"Average daily revenue by {granularity} for the current and comparison periods from {sales_label}",
        )


def render_product_table(products: pd.DataFrame) -> None:
    if products.empty:
        st.html('<div class="empty">No products match this ranking.</div>')
        return

    rows = []
    for rank, product in enumerate(products.itertuples(), start=1):
        product_id = str(product.product_id)
        category = category_label(product.product_category_english)

        if product.previous_sales == 0 or pd.isna(product.pop):
            change = '<span class="chip up">new</span>'
        else:
            change = delta_chip(product.pop)

        rating = (
            "n/a" if pd.isna(product.avg_rating) else f"{product.avg_rating:.2f}"
        )
        rows.append(
            f"""
            <div class="product-row">
              <div class="product-cell">
                <span class="product-rank">{rank:02d}</span>
                <div class="product-text">
                  <div class="product-id" title="{html.escape(product_id)}">{html.escape(product_id)}</div>
                  <div class="product-category" title="{html.escape(category)}">{html.escape(category)}</div>
                </div>
              </div>
              <div class="product-sales">{money(product.current_sales)}</div>
              <div class="product-change">{change}</div>
              <div class="product-rating">{rating}</div>
            </div>
            """
        )

    st.html(
        '<div class="product-table">'
        '<div class="product-head"><span>Product</span><span>Sales</span><span>PoP %</span><span>Rating</span></div>'
        + "".join(rows)
        + "</div>"
    )


# --------------------------------------------------------------------------------------
# Growth and locations
# --------------------------------------------------------------------------------------


def render_ranking_table(
    rows: pd.DataFrame,
    entity_header: str,
    label_fn,
) -> None:
    if rows.empty:
        st.html('<div class="empty">No rows match this ranking.</div>')
        return

    body = []
    for rank, row in enumerate(rows.itertuples(), start=1):
        if row.previous_sales == 0 or pd.isna(row.pop):
            chip = '<span class="chip up">new</span>'
        else:
            chip = delta_chip(row.pop)
        negative = "neg" if row.sales_change < 0 else ""
        body.append(
            f"""
            <div class="ranking-row">
              <div class="ranking-entity">
                <span class="ranking-rank">{rank:02d}</span>
                <span class="ranking-title">{html.escape(str(label_fn(row)))}</span>
              </div>
              <div class="ranking-sales">{money(row.current_sales)}</div>
              <div class="ranking-change">{chip}</div>
            </div>
            <div class="bar"><span class="{negative}" style="width:{row.fill:.1f}%"></span></div>
            """
        )

    st.html(
        '<div class="ranking-table">'
        f'<div class="ranking-head"><span>{entity_header}</span><span>Sales</span><span>PoP %</span></div>'
        + "".join(body)
        + "</div>"
    )


def render_category_table(categories: pd.DataFrame) -> None:
    render_ranking_table(
        categories,
        "Category",
        lambda row: category_label(row.product_category_english),
    )


def render_location_table(locations: pd.DataFrame, view: str) -> None:
    if view == "States":
        label_fn = lambda row: state_name(str(row.state))
    else:
        label_fn = lambda row: f"{pretty_city(row.city)}, {row.state}"
    render_ranking_table(locations, "Location", label_fn)


# --------------------------------------------------------------------------------------
# Brazil map
# --------------------------------------------------------------------------------------


def render_map(
    map_data: dict,
    geojson: dict,
    map_mode: str,
    location_view: str,
    selected_states: list[str],
) -> None:
    """Bubble map: neutral sales bubbles or green/red change bubbles."""
    points = map_data["points"].copy()
    selected = set(selected_states)
    has_selection = bool(selected)

    # Base outline: every state from the geojson, under the bubbles.
    all_states = [feature["properties"]["sigla"] for feature in geojson["features"]]
    figure = go.Figure(
        go.Choropleth(
            geojson=geojson,
            locations=all_states,
            z=[0] * len(all_states),
            featureidkey="properties.sigla",
            colorscale=[[0.0, "#F1F3F8"], [1.0, "#F1F3F8"]],
            zmin=0,
            zmax=1,
            marker={"line": {"color": "#D8DDEA", "width": 1.0}},
            showscale=False,
            hoverinfo="skip",
        )
    )

    if not points.empty:
        if location_view == "States":
            labels = points["state"].map(lambda code: state_name(str(code)))
        else:
            labels = [
                f"{pretty_city(row.city)}, {row.state}" for row in points.itertuples()
            ]

        pop_labels = [
            "new" if previous_sales == 0 or pd.isna(pop) else f"{pop:+.1f}%"
            for previous_sales, pop in zip(points["previous_sales"], points["pop"])
        ]

        def change_color(change: float, alpha: float) -> str:
            if change > 0:
                return f"rgba(14, 159, 110, {alpha})"
            if change < 0:
                return f"rgba(214, 69, 93, {alpha})"
            return f"rgba(100, 116, 139, {alpha})"

        if has_selection:
            is_selected = points["state"].isin(selected)
            if map_mode == "Sales":
                colors = [
                    "rgba(100, 116, 139, 0.90)" if sel else "rgba(100, 116, 139, 0.22)"
                    for sel in is_selected
                ]
            else:
                colors = [
                    change_color(change, 0.90 if sel else 0.25)
                    for sel, change in zip(is_selected, points["sales_change"])
                ]
        elif map_mode == "Sales":
            colors = ["rgba(100, 116, 139, 0.85)"] * len(points)
        else:
            colors = [
                change_color(change, 0.85)
                for change in points["sales_change"]
            ]

        sizes = points["size_sales"] if map_mode == "Sales" else points["size_change"]
        customdata = [
            [label, sales, pop_label]
            for label, sales, pop_label in zip(
                labels, points["current_sales"], pop_labels
            )
        ]

        figure.add_trace(
            go.Scattergeo(
                lon=points["longitude"],
                lat=points["latitude"],
                mode="markers",
                marker={
                    "size": sizes,
                    "color": colors,
                    "line": {"width": 0.8, "color": "rgba(255, 255, 255, 0.85)"},
                },
                customdata=customdata,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Sales: R$ %{customdata[1]:,.0f}<br>"
                    "PoP: %{customdata[2]}"
                    "<extra></extra>"
                ),
                showlegend=False,
            )
        )

    figure.update_layout(
        height=470,
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        dragmode=False,
        hoverlabel={
            "bgcolor": "#FFFFFF",
            "bordercolor": "#DDD6FE",
            "font": {"color": "#171C33", "family": "Inter, sans-serif", "size": 12},
        },
    )
    figure.update_geos(
        visible=False,
        projection={"type": "mercator"},
        fitbounds="locations",
        bgcolor="rgba(0,0,0,0)",
    )

    level = "state" if location_view == "States" else "city"
    st.plotly_chart(
        figure,
        config={
            "displayModeBar": False,
            "scrollZoom": False,
            "doubleClick": False,
            "displaylogo": False,
        },
        theme=None,
        alt=f"{map_mode} bubbles by Brazilian {level}",
    )

    size_text = "sales" if map_mode == "Sales" else "absolute sales change"
    if location_view == "States":
        scope_text = (
            "Only the filtered states are shown."
            if has_selection
            else "All states are shown; select a region to narrow the map."
        )
    else:
        scope_text = (
            "Only cities in the filtered states are shown."
            if has_selection
            else "All cities are shown; select a region to narrow the map."
        )
    render_card_note(f"Bubble size is {size_text}. {scope_text}")


# --------------------------------------------------------------------------------------
# Sellers
# --------------------------------------------------------------------------------------


BAND_COLORS = {
    "5.0": "#0E9F6E",
    "4.0–4.9": "#5B3FD1",
    "3.0–3.9": "#E0A03C",
    "below 3.0": "#D6455D",
    "unrated": "#94A3B8",
}


def render_seller_bands(bands: dict) -> None:
    """Stacked strip of window GMV by the seller's all-time rating band."""
    rows = [
        row
        for row in bands.get("bands") or []
        if round(row["share"] * 100, 1) > 0
    ]
    if not rows:
        return
    segments = "".join(
        f'<span class="band-seg" style="width:{row["share"] * 100:.2f}%;'
        f'background:{BAND_COLORS[row["label"]]}"></span>'
        for row in rows
    )
    legend = "".join(
        f'<span><i class="band-dot" style="background:{BAND_COLORS[row["label"]]}"></i>'
        f'{row["label"]} {row["share"] * 100:.1f}%</span>'
        for row in rows
    )
    st.html(
        '<p class="band-title">GMV by all-time seller rating</p>'
        f'<div class="band-strip">{segments}</div>'
        f'<div class="band-legend">{legend}</div>'
    )


def render_seller_summary(overall: dict) -> None:
    rating = "n/a" if pd.isna(overall["avg_rating"]) else f"{overall['avg_rating']:.2f} / 5"
    if pd.isna(overall.get("avg_delay_days")):
        promise_class, promise = "", "n/a"
    else:
        days = round(-float(overall["avg_delay_days"]), 1)
        promise_class = "good" if days >= 0 else "bad"
        promise = f"{days:+.1f} days" if days != 0 else "0.0 days"
    late_share = overall.get("late_share")
    if late_share is None or pd.isna(late_share):
        late_class, late = "", "n/a"
    else:
        late_class = "good" if late_share == 0 else "bad"
        late = f"{late_share * 100:.1f}%"
    scope = (
        f"Window totals · {overall['rated_orders']:,} rated orders · "
        f"{overall['sellers']:,} sellers"
    )
    st.html(
        f"""
        <div class="seller-scope">{scope}</div>
        <div class="seller-summary">
          <div class="seller-stat">
            <span>Avg. rating</span><b>{rating}</b><small>one score per order</small>
          </div>
          <div class="seller-stat">
            <span>Avg. vs promise</span><b class="{promise_class}">{promise}</b><small>positive means before the promise</small>
          </div>
          <div class="seller-stat">
            <span>Late orders</span><b class="{late_class}">{late}</b><small>delivered after the promised date</small>
          </div>
        </div>
        """
    )


def render_seller_table(
    sellers: pd.DataFrame, has_comparison: bool, band: str = "all"
) -> None:
    if sellers.empty:
        message = (
            "No sellers in this selection."
            if band == "all"
            else f"No sellers in the {band} band for this selection."
        )
        st.html(f'<div class="empty">{message}</div>')
        return

    rows = []
    for seller in sellers.itertuples():
        category = (
            category_label(seller.product_category_english)
            if isinstance(seller.product_category_english, str)
            and seller.product_category_english
            else "n/a"
        )
        band_label = str(getattr(seller, "band", "unrated"))
        band_dot = (
            f'<i class="band-dot" style="background:{BAND_COLORS.get(band_label, "#94A3B8")}" '
            f'title="All-time rating band: {html.escape(band_label)}"></i>'
        )
        rows.append(
            f"""
            <div class="seller-row">
              <div class="seller-name">{band_dot}{html.escape(str(seller.seller_id)[:10].upper())}…</div>
              <div class="seller-category">{html.escape(category)}</div>
              <div class="seller-revenue">{money(seller.revenue)}</div>
              <div class="seller-share">{seller.share:.2f}%</div>
              <div class="seller-rating">{star_rating(seller.avg_rating)}</div>
              <div class="seller-delay">{_seller_late_share(seller.late_share)}</div>
              <div class="seller-change">{_seller_change_chip(seller.change, seller.previous_revenue, has_comparison)}</div>
            </div>
            """
        )
    st.html(
        '<div class="seller-table">'
        '<div class="seller-head"><span>Seller</span>'
        '<span title="Highest-revenue category within the selected months, regions and categories">'
        "Top category in scope</span>"
        "<span>Revenue</span><span>Share</span>"
        '<span title="Average review score in the selected months">Rating (period)</span>'
        "<span>% late</span><span>Change</span></div>" + "".join(rows) + "</div>"
    )


def render_seller_note() -> None:
    render_card_note(
        "Top category in scope = the seller's highest-revenue category within the "
        "selected months, regions and categories. Rating is for the selected months. "
        "The band dot is the all-time rating with at least 10 reviews. % late = "
        "deliveries after the promised date."
    )

