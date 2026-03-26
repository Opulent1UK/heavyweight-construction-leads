"""Pipeline orchestrator: runs the full lead generation flow with progress callbacks."""

import pandas as pd
from .utils import RateLimiter, create_session
from .companies_house import search_companies, get_company_profile, get_company_officers
from .filters import filter_by_size, get_size_label
from .enrichment import enrich_company


def run_pipeline(api_key, sic_codes, exclude_types, hunter_key=None,
                 max_results=200, scrape_delay=1.0, progress_callback=None):
    """Run the full lead generation pipeline.

    Args:
        api_key: Companies House API key
        sic_codes: List of SIC code strings to search
        exclude_types: Set of accounts types to exclude (from SIZE_FILTERS)
        hunter_key: Optional Hunter.io API key
        max_results: Max companies to search for
        scrape_delay: Seconds between website scrapes
        progress_callback: callable(percent: float, message: str)

    Returns:
        pandas DataFrame with all lead data
    """
    session = create_session()
    rate_limiter = RateLimiter()

    def update(pct, msg):
        if progress_callback:
            progress_callback(pct, msg)

    # Step 1: Search Companies House
    update(0.0, "Searching Companies House...")
    companies = search_companies(
        api_key, sic_codes, session, rate_limiter,
        max_results=max_results,
        status_callback=lambda msg: update(0.1, msg),
    )

    if not companies:
        update(1.0, "No companies found.")
        return pd.DataFrame()

    update(0.25, f"Found {len(companies)} companies. Fetching profiles...")

    # Step 2: Get profiles (for size/accounts type)
    for i, company in enumerate(companies):
        pct = 0.25 + (0.2 * (i + 1) / len(companies))
        update(pct, f"Fetching profile {i + 1}/{len(companies)}: {company['company_name']}")

        profile = get_company_profile(
            api_key, company["company_number"], session, rate_limiter,
        )
        if profile:
            company["accounts_type"] = profile["accounts_type"]
            if profile["address"]:
                company["address"] = profile["address"]
        else:
            company["accounts_type"] = "unknown"

    # Step 3: Filter by size
    update(0.45, "Filtering by size...")
    filtered = filter_by_size(companies, exclude_types)
    update(0.48, f"{len(filtered)} companies after size filter (from {len(companies)})")

    if not filtered:
        update(1.0, "No companies match your size filter.")
        return pd.DataFrame()

    # Step 4: Get officers (directors)
    update(0.50, "Fetching company directors...")
    company_officers = {}
    for i, company in enumerate(filtered):
        pct = 0.50 + (0.15 * (i + 1) / len(filtered))
        update(pct, f"Officers {i + 1}/{len(filtered)}: {company['company_name']}")

        officers = get_company_officers(
            api_key, company["company_number"], session, rate_limiter,
        )
        company_officers[company["company_number"]] = officers

    # Step 5: Enrich with emails and phones
    update(0.65, "Enriching with emails and phone numbers...")
    rows = []
    for i, company in enumerate(filtered):
        pct = 0.65 + (0.30 * (i + 1) / len(filtered))
        update(pct, f"Enriching {i + 1}/{len(filtered)}: {company['company_name']}")

        officers = company_officers.get(company["company_number"], [])
        enrichment = enrich_company(
            company, officers, session,
            rate_limiter=rate_limiter,
            hunter_key=hunter_key,
            scrape_delay=scrape_delay,
        )

        rows.append({
            "Company Name": company["company_name"],
            "Company Number": company["company_number"],
            "SIC Codes": company.get("sic_codes", ""),
            "Size Category": get_size_label(company.get("accounts_type", "unknown")),
            "Accounts Type": company.get("accounts_type", "unknown"),
            "Address": company.get("address", ""),
            "Directors": enrichment.get("directors", ""),
            "Domain": enrichment.get("domain", ""),
            "Website": enrichment.get("website", ""),
            "Emails (Scraped)": enrichment.get("emails_scraped", ""),
            "Emails (Guessed)": enrichment.get("emails_guessed", ""),
            "Emails (Verified)": enrichment.get("emails_verified", ""),
            "Phones": enrichment.get("phones", ""),
        })

    update(0.98, "Building results...")
    df = pd.DataFrame(rows)
    update(1.0, f"Done! {len(df)} leads generated.")
    return df
