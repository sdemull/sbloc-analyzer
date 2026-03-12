import streamlit as st
import pandas as pd
import anthropic
import json
import io

# ─── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="DeMull Financial – SBLOC Analyzer",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Constants ────────────────────────────────────────────────────────────────
ASSET_CLASSES = {
    "equities":   {"label": "Equities",                     "adv_rate": 0.50, "hist_return": 0.100, "benchmark": "S&P 500 (Damodaran)"},
    "mf_etf":     {"label": "Mutual Funds & ETFs",           "adv_rate": 0.50, "hist_return": 0.090, "benchmark": "Blended Equity/Bond Proxy"},
    "bonds":      {"label": "Muni & Corporate Bonds",        "adv_rate": 0.80, "hist_return": 0.046, "benchmark": "Bloomberg U.S. Agg"},
    "ig_bonds":   {"label": "IG Bond Funds / ETFs",          "adv_rate": 0.80, "hist_return": 0.046, "benchmark": "Bloomberg U.S. Agg"},
    "treasuries": {"label": "Treasuries",                    "adv_rate": 0.90, "hist_return": 0.033, "benchmark": "10-Yr Treasury (Damodaran)"},
    "cash":       {"label": "Cash / Money Market",           "adv_rate": 0.95, "hist_return": 0.033, "benchmark": "3-Mo T-Bill (Damodaran)"},
}

RATE_TIERS = [
    {"label": "Under $100K",       "min": 0,        "max": 100_000,   "spread": -0.0025},
    {"label": "$100K – $249,999",  "min": 100_000,  "max": 250_000,   "spread": -0.0025},
    {"label": "$250K – $499,999",  "min": 250_000,  "max": 500_000,   "spread": -0.0050},
    {"label": "$500K – $999,999",  "min": 500_000,  "max": 1_000_000, "spread": -0.0075},
    {"label": "$1,000,000+",       "min": 1_000_000,"max": float("inf"), "spread": -0.0100},
]

# ─── Helpers ──────────────────────────────────────────────────────────────────
def fmt_dollar(n, dec=0):
    if n is None or (isinstance(n, float) and n != n):
        return "—"
    return f"${abs(n):,.{dec}f}"

def fmt_pct(n, dec=2):
    if n is None:
        return "—"
    return f"{n*100:.{dec}f}%"

def fmt_x(n, dec=2):
    if n is None:
        return "—"
    return f"{n:.{dec}f}x"

def get_spread(line_amt):
    for t in RATE_TIERS:
        if t["min"] <= line_amt < t["max"]:
            return t["spread"]
    return -0.0025

def get_ac(key):
    return ASSET_CLASSES.get(key, ASSET_CLASSES["equities"])

# ─── Claude API call: price + classify ────────────────────────────────────────
def fetch_and_classify(ticker: str, api_key: str) -> dict:
    """Single Claude call with web search to get price, name, asset class."""
    client = anthropic.Anthropic(api_key=api_key)
    
    system = """You are a financial data assistant. Search for the current market price of the given ticker symbol, then classify it.
Respond with ONLY a JSON object (no markdown, no explanation):
{"price": <number or null>, "name": "<full security name>", "assetClass": "<one of: equities|mf_etf|bonds|ig_bonds|treasuries|cash>"}

Asset class rules:
- equities: individual stocks, equity ETFs (SPY, QQQ, VTI, VOO, SCHB, etc.)
- mf_etf: actively managed mutual funds, blended/allocation funds
- bonds: individual municipal or corporate bond securities
- ig_bonds: investment grade bond funds/ETFs (BND, AGG, LQD, VCIT, VBTLX, etc.)
- treasuries: US Treasury securities or Treasury ETFs (TLT, IEF, SHY, BIL, SGOV, etc.)
- cash: money market funds, stable value, cash equivalents (VMFXX, SPAXX, FDRXX, etc.)"""

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=200,
        tools=[{"type": "web_search_20250305", "name": "web_search"}],
        system=system,
        messages=[{"role": "user", "content": f"Ticker: {ticker.upper()}\nSearch for the current market price of {ticker.upper()} and return the JSON."}]
    )
    
    text_block = next((b for b in response.content if b.type == "text"), None)
    if not text_block:
        return {"price": None, "name": ticker.upper(), "assetClass": "equities"}
    
    raw = text_block.text.strip().replace("```json", "").replace("```", "").strip()
    data = json.loads(raw)
    
    valid = list(ASSET_CLASSES.keys())
    if data.get("assetClass") not in valid:
        data["assetClass"] = "equities"
    
    return data

def process_position(ticker, shares, basis_per_share, api_key):
    ticker = ticker.strip().upper()
    total_basis = shares * basis_per_share
    
    result = fetch_and_classify(ticker, api_key)
    price = result.get("price")
    name = result.get("name", ticker)
    asset_class = result.get("assetClass", "equities")
    
    ac = get_ac(asset_class)
    mv = price * shares if price else None
    gain = max(0, mv - total_basis) if mv is not None else None
    collateral = mv * ac["adv_rate"] if mv is not None else None
    
    return {
        "ticker": ticker,
        "name": name,
        "shares": shares,
        "basis_per_share": basis_per_share,
        "total_basis": total_basis,
        "price": price,
        "mv": mv,
        "gain": gain,
        "asset_class": asset_class,
        "asset_label": ac["label"],
        "adv_rate": ac["adv_rate"],
        "collateral": collateral,
    }

# ─── CSS ──────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500;600&display=swap');

/* Global */
html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
.stApp { background: #0d1f25; }

/* Header */
.dm-header {
    background: linear-gradient(135deg, #18343f 0%, #0d2630 60%, #091d26 100%);
    border-bottom: 1px solid rgba(56,181,254,0.18);
    padding: 32px 40px 24px;
    margin: -1rem -1rem 0;
    border-radius: 0;
}
.dm-firm { font-family:'DM Serif Display',serif; font-size:12px; letter-spacing:.18em; text-transform:uppercase; color:#38b5fe; margin-bottom:6px; }
.dm-title { font-family:'DM Serif Display',serif; font-size:30px; color:#f0f8ff; line-height:1.2; }
.dm-sub { font-family:'DM Mono',monospace; font-size:12px; color:rgba(226,237,240,0.45); margin-top:6px; }

/* Section headers */
.sec-head {
    font-family:'DM Mono',monospace; font-size:10px; letter-spacing:.2em;
    text-transform:uppercase; color:#38b5fe;
    border-bottom:1px solid rgba(56,181,254,0.15);
    padding-bottom:6px; margin-bottom:16px; margin-top:24px;
}

/* Metric cards */
.metric-row { display:flex; gap:16px; flex-wrap:wrap; margin-bottom:24px; }
.metric-card {
    background:rgba(255,255,255,0.03); border:1px solid rgba(56,181,254,0.12);
    border-radius:6px; padding:18px 20px; flex:1; min-width:160px;
    position:relative; overflow:hidden;
}
.metric-card::before {
    content:''; position:absolute; top:0; left:0; right:0; height:2px;
    background:linear-gradient(90deg,#38b5fe,transparent);
}
.metric-card.hl { border-color:rgba(56,181,254,0.4); background:rgba(56,181,254,0.07); }
.metric-label { font-family:'DM Mono',monospace; font-size:10px; letter-spacing:.14em; text-transform:uppercase; color:rgba(226,237,240,0.4); margin-bottom:8px; }
.metric-value { font-family:'DM Serif Display',serif; font-size:26px; color:#f0f8ff; line-height:1; }
.metric-card.hl .metric-value { color:#38b5fe; }
.metric-sub { font-family:'DM Mono',monospace; font-size:11px; color:rgba(56,181,254,0.7); margin-top:4px; }

/* Pill */
.pill { display:inline-block; padding:2px 8px; border-radius:3px; font-size:10px; font-family:'DM Mono',monospace; letter-spacing:.06em; font-weight:500; }
.pill-blue { background:rgba(56,181,254,0.15); color:#38b5fe; }
.pill-green { background:rgba(60,200,100,0.15); color:#3cc864; }
.pill-amber { background:rgba(255,180,50,0.15); color:#ffb432; }
.pill-red { background:rgba(254,100,100,0.15); color:#fe6464; }

/* Notice */
.notice {
    background:rgba(56,181,254,0.05); border:1px solid rgba(56,181,254,0.15);
    border-radius:4px; padding:12px 16px; font-size:12px;
    color:rgba(226,237,240,0.5); font-family:'DM Mono',monospace;
    line-height:1.6; margin-top:16px;
}
.notice-warn { background:rgba(255,180,50,0.06); border-color:rgba(255,180,50,0.2); color:rgba(255,180,50,0.8); }

/* Sidebar */
[data-testid="stSidebar"] { background:#0f2830 !important; border-right:1px solid rgba(56,181,254,0.1); }
[data-testid="stSidebar"] label { color:rgba(226,237,240,0.6) !important; font-family:'DM Mono',monospace !important; font-size:11px !important; letter-spacing:.06em !important; }
[data-testid="stSidebar"] .stNumberInput input { background:rgba(255,255,255,0.04) !important; border:1px solid rgba(56,181,254,0.2) !important; color:#e2edf0 !important; font-family:'DM Mono',monospace !important; }

/* Tables */
.stDataFrame { font-family:'DM Mono',monospace !important; }
thead tr th { background:#18343f !important; color:#38b5fe !important; font-size:11px !important; }
tbody tr:nth-child(even) { background:rgba(56,181,254,0.025) !important; }

/* Tabs */
.stTabs [data-baseweb="tab-list"] { background:#0f2830; border-bottom:1px solid rgba(56,181,254,0.12); gap:0; }
.stTabs [data-baseweb="tab"] { color:rgba(226,237,240,0.4) !important; font-family:'DM Mono',monospace !important; font-size:11px !important; letter-spacing:.08em !important; text-transform:uppercase !important; padding:12px 20px !important; }
.stTabs [aria-selected="true"] { color:#38b5fe !important; border-bottom:2px solid #38b5fe !important; }

/* Inputs */
.stTextInput input, .stNumberInput input {
    background:rgba(255,255,255,0.04) !important;
    border:1px solid rgba(56,181,254,0.2) !important;
    color:#e2edf0 !important;
    font-family:'DM Mono',monospace !important;
}
.stButton button {
    background:#38b5fe !important; color:#0d1f25 !important;
    font-family:'DM Mono',monospace !important; font-weight:600 !important;
    border:none !important; letter-spacing:.06em !important;
}
.stButton button:hover { background:#5cc3fe !important; }

/* File uploader */
[data-testid="stFileUploadDropzone"] {
    background:rgba(56,181,254,0.04) !important;
    border:1px dashed rgba(56,181,254,0.3) !important;
    border-radius:6px !important;
}
</style>
""", unsafe_allow_html=True)

# ─── Header ───────────────────────────────────────────────────────────────────
st.markdown("""
<div class="dm-header">
  <div class="dm-firm">DeMull Financial</div>
  <div class="dm-title">Bancorp SBLOC Analyzer</div>
  <div class="dm-sub">Securities-Backed Line of Credit · The Bancorp Bank, N.A.</div>
</div>
""", unsafe_allow_html=True)

# ─── Session state ────────────────────────────────────────────────────────────
if "holdings" not in st.session_state:
    st.session_state.holdings = []

# ─── Sidebar: Global Params + API Key ─────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Parameters")
    api_key = st.text_input("Anthropic API Key", type="password", help="Get one free at console.anthropic.com")
    st.markdown("---")
    prime_rate = st.number_input("WSJ Prime Rate (%)", value=7.50, step=0.25, format="%.2f") / 100
    cgr = st.number_input("Cap Gains Tax Rate (%)", value=23.8, step=0.1, format="%.1f") / 100
    draw_override = st.number_input("Draw Amount ($)", value=0, step=5000, help="Leave 0 to use max credit line")
    extra_annual_pmt = st.number_input("Extra Annual Principal Pmt ($)", value=0, step=1000)
    mc_threshold = st.number_input("Maintenance Call Threshold (%)", value=10.0, step=1.0, format="%.1f") / 100
    
    st.markdown("---")
    st.markdown("**Advance Rates** *(editable)*")
    adv_rates = {}
    for key, ac in ASSET_CLASSES.items():
        adv_rates[key] = st.number_input(
            ac["label"], value=ac["adv_rate"] * 100, min_value=0.0, max_value=100.0,
            step=5.0, format="%.0f", key=f"adv_{key}"
        ) / 100

    st.markdown("---")
    st.markdown('<div class="notice">All parameters update all tabs live.</div>', unsafe_allow_html=True)

# ─── Derived globals ──────────────────────────────────────────────────────────
holdings = st.session_state.holdings
total_mv = sum(h["mv"] or 0 for h in holdings)
total_basis = sum(h["total_basis"] for h in holdings)
total_gain = max(0, total_mv - total_basis)
total_collateral = sum((h["mv"] or 0) * adv_rates.get(h["asset_class"], 0.50) for h in holdings)
max_credit_line = total_collateral
weighted_adv = total_collateral / total_mv if total_mv > 0 else 0
total_tax_drag = total_gain * cgr
borrow_amt = draw_override if draw_override > 0 else max_credit_line
spread = get_spread(max_credit_line)
effective_rate = prime_rate + spread
annual_interest = borrow_amt * effective_rate
monthly_interest = annual_interest / 12
prop_gain = (borrow_amt / total_mv * total_gain) if total_mv > 0 else 0
prop_tax_drag = prop_gain * cgr
weighted_return = sum(
    (sum(h["mv"] or 0 for h in holdings if h["asset_class"] == key) * ac["hist_return"])
    for key, ac in ASSET_CLASSES.items()
) / total_mv if total_mv > 0 else 0

# ─── Tabs ─────────────────────────────────────────────────────────────────────
tabs = st.tabs(["📋 Holdings", "🏦 Capacity", "💰 Interest", "⚖️ Sell vs Borrow", "📅 Cash Flow", "📈 Growth Payback"])

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 0 — Holdings
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[0]:
    st.markdown('<div class="sec-head">Add Position</div>', unsafe_allow_html=True)
    
    # ── Manual entry ──
    col1, col2, col3, col4 = st.columns([1.2, 1, 1.2, 1])
    with col1:
        ticker_in = st.text_input("Ticker", placeholder="AAPL", key="ticker_in")
    with col2:
        shares_in = st.number_input("Shares", min_value=0.0, step=1.0, key="shares_in")
    with col3:
        basis_in = st.number_input("Cost Basis / Share ($)", min_value=0.0, step=1.0, format="%.2f", key="basis_in")
    with col4:
        st.markdown("<br>", unsafe_allow_html=True)
        add_btn = st.button("＋ Add Position", use_container_width=True)
    
    if add_btn:
        if not api_key:
            st.error("Enter your Anthropic API key in the sidebar first.")
        elif not ticker_in or shares_in <= 0 or basis_in <= 0:
            st.warning("Fill in all three fields.")
        else:
            with st.spinner(f"Fetching price & classifying {ticker_in.upper()}…"):
                try:
                    h = process_position(ticker_in, shares_in, basis_in, api_key)
                    st.session_state.holdings.append(h)
                    st.success(f"✓ Added {h['ticker']} — {fmt_dollar(h['price'], 2)}/share · {h['asset_label']}")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    # ── File upload ──
    st.markdown('<div class="sec-head">Or Upload Spreadsheet</div>', unsafe_allow_html=True)
    st.markdown('<div class="notice">CSV or Excel with columns: <strong>Ticker · Shares · Cost Basis</strong> (per share)</div>', unsafe_allow_html=True)
    
    uploaded = st.file_uploader("Upload CSV or Excel", type=["csv", "xlsx", "xls"], label_visibility="collapsed")
    
    if uploaded:
        if not api_key:
            st.error("Enter your Anthropic API key in the sidebar first.")
        else:
            try:
                if uploaded.name.endswith(".csv"):
                    df_up = pd.read_csv(uploaded)
                else:
                    df_up = pd.read_excel(uploaded)
                
                # Flexible column matching
                cols = {c.lower().strip(): c for c in df_up.columns}
                ticker_col = next((cols[k] for k in cols if any(x in k for x in ["ticker","symbol"])), df_up.columns[0])
                shares_col = next((cols[k] for k in cols if any(x in k for x in ["share","qty","quantity","unit"])), df_up.columns[1] if len(df_up.columns) > 1 else None)
                basis_col  = next((cols[k] for k in cols if any(x in k for x in ["basis","cost","price"])),  df_up.columns[2] if len(df_up.columns) > 2 else None)
                
                rows = [
                    {
                        "ticker": str(row[ticker_col]).strip().upper(),
                        "shares": float(row[shares_col]),
                        "basis":  float(row[basis_col]),
                    }
                    for _, row in df_up.iterrows()
                    if str(row[ticker_col]).strip() and float(row[shares_col] or 0) > 0
                ]
                
                st.info(f"Found {len(rows)} positions. Processing…")
                prog = st.progress(0)
                new_holdings = []
                for i, r in enumerate(rows):
                    with st.spinner(f"Fetching {r['ticker']} ({i+1}/{len(rows)})…"):
                        try:
                            h = process_position(r["ticker"], r["shares"], r["basis"], api_key)
                            new_holdings.append(h)
                        except Exception as e:
                            st.warning(f"Skipped {r['ticker']}: {e}")
                    prog.progress((i + 1) / len(rows))
                
                st.session_state.holdings.extend(new_holdings)
                st.success(f"✓ Added {len(new_holdings)} positions.")
                st.rerun()
            except Exception as e:
                st.error(f"File error: {e}")

    # ── Holdings table ──
    if holdings:
        st.markdown('<div class="sec-head">Portfolio Holdings</div>', unsafe_allow_html=True)
        
        # Build display df
        rows_disp = []
        for i, h in enumerate(holdings):
            rows_disp.append({
                "#": i,
                "Ticker": h["ticker"],
                "Name": (h["name"] or "")[:30],
                "Shares": f"{h['shares']:,.0f}",
                "Price": fmt_dollar(h["price"], 2),
                "Market Value": fmt_dollar(h["mv"]),
                "Cost Basis": fmt_dollar(h["total_basis"]),
                "Gain": fmt_dollar(h["gain"]),
                "Asset Class": h["asset_label"],
                "Adv. Rate": fmt_pct(adv_rates.get(h["asset_class"], h["adv_rate"]), 0),
                "Collateral": fmt_dollar((h["mv"] or 0) * adv_rates.get(h["asset_class"], h["adv_rate"])),
            })
        
        df_disp = pd.DataFrame(rows_disp).set_index("#")
        st.dataframe(df_disp, use_container_width=True)
        
        # Remove position
        remove_idx = st.number_input("Remove position # (by row index above)", min_value=0, max_value=max(0,len(holdings)-1), step=1, key="remove_idx")
        if st.button("Remove Selected Position"):
            st.session_state.holdings.pop(int(remove_idx))
            st.rerun()
        
        if st.button("🗑 Clear All Holdings"):
            st.session_state.holdings = []
            st.rerun()
        
        # Summary metrics
        st.markdown('<div class="sec-head">Summary</div>', unsafe_allow_html=True)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Market Value", fmt_dollar(total_mv))
        c2.metric("Total Cost Basis", fmt_dollar(total_basis))
        c3.metric("Embedded Gain", fmt_dollar(total_gain))
        c4.metric("Max Credit Line", fmt_dollar(max_credit_line), help="Total collateral value")
    else:
        st.markdown('<div class="notice">No positions yet. Add a ticker above or upload a spreadsheet.</div>', unsafe_allow_html=True)
    
    st.markdown('<div class="notice">Prices fetched live via Anthropic web search. Asset classes auto-classified by AI — review Advance Rates in sidebar. Not financial, legal, or tax advice. Advance rates per The Bancorp Bank, N.A. / Betterment Rate Sheet 2025.</div>', unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — Capacity
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[1]:
    if not holdings:
        st.info("Add holdings in the Holdings tab to see borrowing capacity.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Portfolio Value", fmt_dollar(total_mv))
        c2.metric("Total Collateral", fmt_dollar(total_collateral))
        c3.metric("Weighted Advance Rate", fmt_pct(weighted_adv, 1))
        c4.metric("Maximum Credit Line", fmt_dollar(max_credit_line))
        
        st.markdown('<div class="sec-head">Collateral by Asset Class</div>', unsafe_allow_html=True)
        class_rows = []
        for key, ac in ASSET_CLASSES.items():
            ac_mv = sum(h["mv"] or 0 for h in holdings if h["asset_class"] == key)
            if ac_mv == 0:
                continue
            ac_coll = ac_mv * adv_rates.get(key, ac["adv_rate"])
            class_rows.append({
                "Asset Class": ac["label"],
                "Advance Rate": fmt_pct(adv_rates.get(key, ac["adv_rate"]), 0),
                "Market Value": fmt_dollar(ac_mv),
                "% of Portfolio": fmt_pct(ac_mv / total_mv if total_mv else 0, 1),
                "Collateral Value": fmt_dollar(ac_coll),
            })
        
        if class_rows:
            df_cap = pd.DataFrame(class_rows)
            # Totals row
            df_cap.loc[len(df_cap)] = ["TOTAL / WEIGHTED", fmt_pct(weighted_adv,1), fmt_dollar(total_mv), "100.0%", fmt_dollar(total_collateral)]
            st.dataframe(df_cap, use_container_width=True, hide_index=True)
        
        st.markdown('<div class="sec-head">Individual Positions</div>', unsafe_allow_html=True)
        pos_rows = [{
            "Ticker": h["ticker"],
            "Asset Class": h["asset_label"],
            "Adv. Rate": fmt_pct(adv_rates.get(h["asset_class"], h["adv_rate"]), 0),
            "Market Value": fmt_dollar(h["mv"]),
            "Collateral": fmt_dollar((h["mv"] or 0) * adv_rates.get(h["asset_class"], h["adv_rate"])),
        } for h in holdings]
        st.dataframe(pd.DataFrame(pos_rows), use_container_width=True, hide_index=True)
        
        st.markdown('<div class="notice notice-warn">⚠ The Bancorp may reduce the credit line if collateral declines due to market movements or asset reallocation. Monitor regularly.</div>', unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — Interest
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[2]:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("WSJ Prime Rate", fmt_pct(prime_rate, 2))
    c2.metric("Spread", fmt_pct(spread, 2))
    c3.metric("Effective Rate", fmt_pct(effective_rate, 2), f"Prime {spread*100:+.2f}%")
    c4.metric("Annual Interest", fmt_dollar(annual_interest), f"{fmt_dollar(monthly_interest)} / mo")
    
    st.markdown('<div class="sec-head">Rate Tier Table — The Bancorp Variable Rate</div>', unsafe_allow_html=True)
    active_tier = next((t for t in RATE_TIERS if t["min"] <= max_credit_line < t["max"]), RATE_TIERS[0])
    tier_rows = []
    for i, t in enumerate(RATE_TIERS):
        tier_rows.append({
            "Tier": f"Tier {i+1}",
            "Line Size": t["label"],
            "Spread": fmt_pct(t["spread"], 2),
            "All-In Rate": fmt_pct(prime_rate + t["spread"], 2),
            "Status": "✓ Active" if t is active_tier else "—",
        })
    st.dataframe(pd.DataFrame(tier_rows), use_container_width=True, hide_index=True)
    
    st.markdown('<div class="sec-head">10-Year Interest Projection (Interest-Only)</div>', unsafe_allow_html=True)
    int_rows = []
    for yr in range(1, 11):
        ann = borrow_amt * effective_rate
        int_rows.append({
            "Year": yr,
            "Balance": fmt_dollar(borrow_amt),
            "Annual Rate": fmt_pct(effective_rate, 2),
            "Annual Interest": fmt_dollar(ann),
            "Cumulative Interest": fmt_dollar(ann * yr),
        })
    st.dataframe(pd.DataFrame(int_rows), use_container_width=True, hide_index=True)
    st.markdown('<div class="notice">Source: The Bancorp Bank, N.A. / Betterment Advisor Solutions SBLOC Rate Sheet, 2025. Rates subject to change with WSJ Prime Rate.</div>', unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — Sell vs Borrow
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[3]:
    if not holdings:
        st.info("Add holdings to see the sell vs. borrow comparison.")
    else:
        savings_yr1 = total_tax_drag - annual_interest
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Embedded Gain", fmt_dollar(total_gain))
        c2.metric(f"Tax Drag (Full Portfolio, {cgr*100:.1f}%)", fmt_dollar(total_tax_drag))
        c3.metric("Year 1 SBLOC Interest", fmt_dollar(annual_interest))
        c4.metric("SBLOC Saves (Year 1)", fmt_dollar(abs(savings_yr1)),
                  "vs. selling entire portfolio" if savings_yr1 >= 0 else "SBLOC costs more")
        
        st.markdown('<div class="sec-head">Per-Position Tax Analysis</div>', unsafe_allow_html=True)
        pos_tax = []
        for h in holdings:
            gain = h["gain"] or 0
            tax = gain * cgr
            pct_gain = gain / h["mv"] if h["mv"] else 0
            pos_tax.append({
                "Ticker": h["ticker"],
                "Market Value": fmt_dollar(h["mv"]),
                "Cost Basis": fmt_dollar(h["total_basis"]),
                "Embedded Gain": fmt_dollar(gain),
                "% Gain": fmt_pct(pct_gain, 1),
                f"Tax Drag ({cgr*100:.1f}%)": fmt_dollar(tax),
            })
        total_row = {
            "Ticker": "TOTAL",
            "Market Value": fmt_dollar(total_mv),
            "Cost Basis": fmt_dollar(total_basis),
            "Embedded Gain": fmt_dollar(total_gain),
            "% Gain": fmt_pct(total_gain/total_mv if total_mv else 0, 1),
            f"Tax Drag ({cgr*100:.1f}%)": fmt_dollar(total_tax_drag),
        }
        df_tax = pd.DataFrame(pos_tax + [total_row])
        st.dataframe(df_tax, use_container_width=True, hide_index=True)
        
        st.markdown('<div class="sec-head">Immediate Comparison</div>', unsafe_allow_html=True)
        comp = pd.DataFrame({
            "Metric": ["Amount / Principal","Embedded Gain","Tax / Interest Cost","Effective Cost Rate","Net After Cost"],
            "Sell (Full Portfolio)": [
                fmt_dollar(total_mv), fmt_dollar(total_gain), fmt_dollar(total_tax_drag),
                fmt_pct(total_tax_drag/total_mv if total_mv else 0, 2), fmt_dollar(total_mv - total_tax_drag)
            ],
            "Sell (Prop. Slice)": [
                fmt_dollar(borrow_amt), fmt_dollar(prop_gain), fmt_dollar(prop_tax_drag),
                fmt_pct(prop_tax_drag/borrow_amt if borrow_amt else 0, 2), fmt_dollar(borrow_amt - prop_tax_drag)
            ],
            "SBLOC — Year 1": [
                fmt_dollar(borrow_amt), "N/A", fmt_dollar(annual_interest),
                fmt_pct(effective_rate, 2), fmt_dollar(borrow_amt - annual_interest)
            ],
        })
        st.dataframe(comp, use_container_width=True, hide_index=True)
        
        st.markdown('<div class="sec-head">10-Year Breakeven Analysis</div>', unsafe_allow_html=True)
        be_rows = []
        for yr in range(1, 11):
            cum_int = borrow_amt * effective_rate * yr
            be_rows.append({
                "Year": yr,
                "Cumul. SBLOC Interest": fmt_dollar(cum_int),
                "Tax Drag (Full Sell)": fmt_dollar(total_tax_drag),
                "Tax Drag (Slice)": fmt_dollar(prop_tax_drag),
                "Net Adv. vs Full Sell": fmt_dollar(total_tax_drag - cum_int),
                "Net Adv. vs Slice": fmt_dollar(prop_tax_drag - cum_int),
            })
        st.dataframe(pd.DataFrame(be_rows), use_container_width=True, hide_index=True)
        st.markdown('<div class="notice">Positive Net Advantage = borrowing cheaper than selling at that horizon. Does not include portfolio growth from keeping assets invested (see Growth Payback tab).</div>', unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 4 — Cash Flow
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[4]:
    monthly_rate = effective_rate / 12
    monthly_pmt = extra_annual_pmt / 12
    cushion_amt = total_collateral - borrow_amt
    cushion_pct = cushion_amt / total_collateral if total_collateral > 0 else 0
    utilization = borrow_amt / max_credit_line if max_credit_line > 0 else 0
    
    if cushion_pct > mc_threshold * 1.5:
        status_label = "✓ Healthy"
        status_color = "normal"
    elif cushion_pct > mc_threshold:
        status_label = "⚠ Monitor"
        status_color = "off"
    else:
        status_label = "🔴 Call Risk"
        status_color = "inverse"
    
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Portfolio Collateral", fmt_dollar(total_collateral))
    c2.metric("Outstanding Balance", fmt_dollar(borrow_amt))
    c3.metric("Equity Cushion", fmt_dollar(cushion_amt), fmt_pct(cushion_pct, 1))
    c4.metric("Status", status_label)
    
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Max Credit Line", fmt_dollar(max_credit_line))
    c2.metric("Line Utilization", fmt_pct(utilization, 1))
    c3.metric("Call Threshold", fmt_pct(mc_threshold, 1))
    c4.metric("Portfolio Drop to Call", fmt_dollar(cushion_amt - total_collateral * mc_threshold))
    
    st.markdown('<div class="sec-head">24-Month Payment Schedule</div>', unsafe_allow_html=True)
    st.caption(f"Monthly principal payment: {fmt_dollar(monthly_pmt)} (Extra Annual Pmt ÷ 12). Zero = interest-only.")
    
    sched = []
    bal = borrow_amt
    cum_int = 0
    for mo in range(1, 25):
        beg_bal = bal
        interest = bal * monthly_rate
        principal = min(monthly_pmt, bal)
        cum_int += interest
        bal = max(bal - principal, 0)
        sched.append({
            "Mo.": mo,
            "Beg. Balance": fmt_dollar(beg_bal),
            "Monthly Interest": fmt_dollar(interest),
            "Principal Pmt": fmt_dollar(principal),
            "End Balance": fmt_dollar(bal),
            "Cumul. Interest": fmt_dollar(cum_int),
        })
    st.dataframe(pd.DataFrame(sched), use_container_width=True, hide_index=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 5 — Growth Payback
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[5]:
    if not holdings:
        st.info("Add holdings to see growth payback analysis.")
    else:
        st.markdown('<div class="sec-head">Portfolio Return Assumptions</div>', unsafe_allow_html=True)
        ret_rows = []
        for key, ac in ASSET_CLASSES.items():
            ac_mv = sum(h["mv"] or 0 for h in holdings if h["asset_class"] == key)
            if ac_mv == 0:
                continue
            ret_rows.append({
                "Asset Class": ac["label"],
                "Market Value": fmt_dollar(ac_mv),
                "Historical Return": fmt_pct(ac["hist_return"], 1),
                "Benchmark": ac["benchmark"],
            })
        ret_rows.append({
            "Asset Class": "WEIGHTED PORTFOLIO RETURN",
            "Market Value": fmt_dollar(total_mv),
            "Historical Return": fmt_pct(weighted_return, 2),
            "Benchmark": "Damodaran / NYU, 1928–2024",
        })
        st.dataframe(pd.DataFrame(ret_rows), use_container_width=True, hide_index=True)
        
        st.markdown('<div class="sec-head">3 / 5 / 10-Year Payback Summary</div>', unsafe_allow_html=True)
        proj_cols = st.columns(3)
        for col, n in zip(proj_cols, [3, 5, 10]):
            port_val = total_mv * (1 + weighted_return) ** n
            port_gain = port_val - total_mv
            cum_int = sum(max(borrow_amt - extra_annual_pmt * yr, 0) * effective_rate for yr in range(n))
            net_gain = port_gain - cum_int
            ratio = port_gain / cum_int if cum_int > 0 else 0
            rem_bal = max(borrow_amt - extra_annual_pmt * n, 0)
            with col:
                st.markdown(f"**{n}-Year**")
                st.metric("Portfolio Value", fmt_dollar(port_val))
                st.metric("Portfolio Gain", fmt_dollar(port_gain))
                st.metric("Cumul. Interest", fmt_dollar(cum_int))
                st.metric("Net Gain After Interest", fmt_dollar(net_gain))
                st.metric("Gain / Interest Ratio", fmt_x(ratio))
                st.metric("Remaining Balance", fmt_dollar(rem_bal) if rem_bal > 0 else "✓ Paid Off")
        
        st.markdown('<div class="sec-head">Year-by-Year Detail</div>', unsafe_allow_html=True)
        yr_rows = []
        for yr in range(1, 11):
            port_val = total_mv * (1 + weighted_return) ** yr
            prev_val = total_mv * (1 + weighted_return) ** (yr - 1)
            ann_gain = port_val - prev_val
            bal = max(borrow_amt - extra_annual_pmt * (yr - 1), 0)
            ann_int = bal * effective_rate
            net = ann_gain - ann_int
            cum_gain = port_val - total_mv
            cum_int = sum(max(borrow_amt - extra_annual_pmt * j, 0) * effective_rate for j in range(yr))
            yr_rows.append({
                "Year": yr,
                "Portfolio Value": fmt_dollar(port_val),
                "Annual Gain": fmt_dollar(ann_gain),
                "Annual Interest": fmt_dollar(ann_int),
                "Net Gain vs. Int.": fmt_dollar(net),
                "Cumul. Gain": fmt_dollar(cum_gain),
                "Cumul. Interest": fmt_dollar(cum_int),
            })
        st.dataframe(pd.DataFrame(yr_rows), use_container_width=True, hide_index=True)
        st.markdown('<div class="notice">Historical returns: Aswath Damodaran (NYU Stern), 1928–2024. S&P 500 ~10.0% | Bond Index ~4.6% | T-Bill ~3.3%. Past performance does not guarantee future results. For illustrative purposes only.</div>', unsafe_allow_html=True)
