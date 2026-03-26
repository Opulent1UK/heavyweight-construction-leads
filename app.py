"""Heavyweight Construction Leads — UK Construction Lead Generation Tool."""

import streamlit as st
import pandas as pd
from pipeline import run_pipeline
from pipeline.companies_house import CONSTRUCTION_SIC_CODES
from pipeline.filters import SIZE_FILTERS

# --- Page config ---
st.set_page_config(
    page_title="Heavyweight Construction Leads",
    page_icon="🏗️",
    layout="wide",
)

# --- Sidebar: API Keys & Settings ---
with st.sidebar:
    st.title("Heavyweight Construction Leads")
    st.caption("UK Construction Lead Generation")

    st.header("API Keys")

    # Check for keys in secrets first, fall back to input
    default_ch = st.secrets.get("CH_API_KEY", "") if hasattr(st, "secrets") else ""
    default_hunter = st.secrets.get("HUNTER_API_KEY", "") if hasattr(st, "secrets") else ""

    ch_api_key = st.text_input(
        "Companies House API Key *",
        value=default_ch,
        type="password",
        help="Free at developer.companieshouse.gov.uk — required",
    )

    hunter_api_key = st.text_input(
        "Hunter.io API Key",
        value=default_hunter,
        type="password",
        help="Optional — free 25 lookups/month at hunter.io",
    )

    st.divider()
    st.header("Settings")

    scrape_delay = st.slider(
        "Delay between website scrapes (seconds)",
        min_value=0.5,
        max_value=5.0,
        value=1.0,
        step=0.5,
        help="Higher = slower but less likely to be blocked",
    )

    st.divider()
    st.markdown(
        """
        **How to get keys:**
        1. **Companies House** (required): Register at
           [developer.companieshouse.gov.uk](https://developer.companieshouse.gov.uk)
           — completely free
        2. **Hunter.io** (optional): Sign up at
           [hunter.io](https://hunter.io) — free 25 searches/month

        **Rate limits:**
        - Companies House: 600 requests / 5 min
        - Website scraping: controlled by delay slider
        """
    )

# --- Main area ---
st.header("Search Configuration")

col1, col2 = st.columns(2)

with col1:
    # SIC code selection
    sic_options = {f"{code} — {desc}": code for code, desc in CONSTRUCTION_SIC_CODES.items()}
    selected_sic_labels = st.multiselect(
        "Construction SIC Codes",
        options=list(sic_options.keys()),
        default=list(sic_options.keys()),
        help="Select which types of construction companies to search for",
    )
    selected_sic_codes = [sic_options[label] for label in selected_sic_labels]

with col2:
    size_filter = st.selectbox(
        "Minimum Company Size",
        options=list(SIZE_FILTERS.keys()),
        index=1,  # Default: Small and above
        help="Based on Companies House accounts type (proxy for turnover)",
    )

    max_results = st.slider(
        "Maximum companies to search",
        min_value=50,
        max_value=2000,
        value=200,
        step=50,
        help="More results = longer runtime due to rate limits",
    )

st.info(
    "**Note:** Companies House doesn't publish exact turnover figures. "
    "Size filtering uses the accounts type filed (micro/small/medium/full) "
    "as a proxy for turnover bands.",
    icon="ℹ️",
)

# --- Run Pipeline ---
st.divider()

if "results_df" not in st.session_state:
    st.session_state.results_df = None

run_disabled = not ch_api_key or not selected_sic_codes

if run_disabled:
    if not ch_api_key:
        st.warning("Enter your Companies House API key in the sidebar to get started.")
    if not selected_sic_codes:
        st.warning("Select at least one SIC code.")

if st.button("Run Pipeline", type="primary", disabled=run_disabled, use_container_width=True):
    progress_bar = st.progress(0.0)
    status_text = st.empty()

    def progress_callback(pct, msg):
        progress_bar.progress(min(pct, 1.0))
        status_text.text(msg)

    with st.spinner("Running lead generation pipeline..."):
        try:
            df = run_pipeline(
                api_key=ch_api_key,
                sic_codes=selected_sic_codes,
                exclude_types=SIZE_FILTERS[size_filter],
                hunter_key=hunter_api_key if hunter_api_key else None,
                max_results=max_results,
                scrape_delay=scrape_delay,
                progress_callback=progress_callback,
            )
            st.session_state.results_df = df
            progress_bar.progress(1.0)
            status_text.text("Pipeline complete!")
        except Exception as e:
            st.error(f"Pipeline error: {e}")
            st.session_state.results_df = None

# --- Results ---
if st.session_state.results_df is not None:
    df = st.session_state.results_df

    if df.empty:
        st.warning("No results found. Try broadening your search criteria.")
    else:
        st.divider()
        st.header("Results")

        # Summary stats
        col_a, col_b, col_c, col_d = st.columns(4)
        total = len(df)
        with_scraped = df["Emails (Scraped)"].astype(bool).sum()
        with_any_email = (
            df["Emails (Scraped)"].astype(bool)
            | df["Emails (Guessed)"].astype(bool)
            | df["Emails (Verified)"].astype(bool)
        ).sum()
        with_phone = df["Phones"].astype(bool).sum()

        col_a.metric("Total Leads", total)
        col_b.metric("With Scraped Emails", with_scraped)
        col_c.metric("With Any Email", with_any_email)
        col_d.metric("With Phone", with_phone)

        # Interactive table
        st.dataframe(
            df,
            use_container_width=True,
            height=500,
            column_config={
                "Company Number": st.column_config.TextColumn("Co. Number"),
                "Website": st.column_config.LinkColumn("Website"),
            },
        )

        # Download buttons
        st.subheader("Download")
        dl_col1, dl_col2 = st.columns(2)

        with dl_col1:
            csv_full = df.to_csv(index=False)
            st.download_button(
                "Download Full CSV (all emails)",
                data=csv_full,
                file_name="construction_leads_full.csv",
                mime="text/csv",
                use_container_width=True,
            )

        with dl_col2:
            # Scraped/verified only (higher confidence)
            cols_confident = [
                "Company Name", "Company Number", "Size Category", "Address",
                "Directors", "Domain", "Website", "Emails (Scraped)",
                "Emails (Verified)", "Phones",
            ]
            csv_confident = df[cols_confident].to_csv(index=False)
            st.download_button(
                "Download High-Confidence CSV (scraped + verified only)",
                data=csv_confident,
                file_name="construction_leads_confident.csv",
                mime="text/csv",
                use_container_width=True,
            )
