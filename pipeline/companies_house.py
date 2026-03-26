"""Companies House API integration: search, profile, officers."""

import base64
from .utils import safe_get

# All Section F (Construction) SIC codes
CONSTRUCTION_SIC_CODES = {
    "41100": "Development of building projects",
    "41201": "Construction of commercial buildings",
    "41202": "Construction of domestic buildings",
    "42110": "Construction of roads and motorways",
    "42120": "Construction of railways and underground railways",
    "42130": "Construction of bridges and tunnels",
    "42210": "Construction of utility projects for fluids",
    "42220": "Construction of utility projects for electricity/telecoms",
    "42910": "Construction of water projects",
    "42990": "Construction of other civil engineering projects n.e.c.",
    "43110": "Demolition",
    "43120": "Site preparation",
    "43130": "Test drilling and boring",
    "43210": "Electrical installation",
    "43220": "Plumbing, heat and air-conditioning installation",
    "43290": "Other construction installation",
    "43310": "Plastering",
    "43320": "Joinery installation",
    "43330": "Floor and wall covering",
    "43341": "Painting",
    "43342": "Glazing",
    "43390": "Other building completion and finishing",
    "43910": "Roofing activities",
    "43991": "Scaffold erection",
    "43999": "Other specialised construction activities n.e.c.",
}


def _auth_header(api_key):
    """Companies House uses HTTP Basic auth with the API key as username."""
    token = base64.b64encode(f"{api_key}:".encode()).decode()
    return f"Basic {token}"


def search_companies(api_key, sic_codes, session, rate_limiter, max_results=200, status_callback=None):
    """Search Companies House for active companies by SIC codes.

    Returns list of dicts with basic company info.
    """
    url = "https://api.company-information.service.gov.uk/advanced-search/companies"
    auth = (api_key, "")
    results = []
    start = 0
    page_size = 100

    sic_string = ",".join(sic_codes)

    while start < max_results:
        size = min(page_size, max_results - start)
        params = {
            "sic_codes": sic_string,
            "company_status": "active",
            "size": size,
            "start_index": start,
        }
        if status_callback:
            status_callback(f"Searching Companies House... ({start}/{max_results})")

        resp = safe_get(session, url, params=params, auth=auth,
                        rate_limiter=rate_limiter, status_callback=status_callback)
        if not resp:
            break

        data = resp.json()
        items = data.get("items", [])
        if not items:
            break

        for item in items:
            addr = item.get("registered_office_address", {})
            results.append({
                "company_name": item.get("company_name", ""),
                "company_number": item.get("company_number", ""),
                "company_status": item.get("company_status", ""),
                "date_of_creation": item.get("date_of_creation", ""),
                "sic_codes": ", ".join(item.get("sic_codes", [])),
                "address": ", ".join(filter(None, [
                    addr.get("address_line_1", ""),
                    addr.get("locality", ""),
                    addr.get("postal_code", ""),
                ])),
            })

        start += len(items)
        if len(items) < size:
            break

    return results


def get_company_profile(api_key, company_number, session, rate_limiter, status_callback=None):
    """Get full company profile including accounts type (size proxy)."""
    url = f"https://api.company-information.service.gov.uk/company/{company_number}"
    auth = (api_key, "")

    resp = safe_get(session, url, auth=auth, rate_limiter=rate_limiter,
                    status_callback=status_callback)
    if not resp:
        return None

    data = resp.json()
    accounts = data.get("accounts", {})
    last_accounts = accounts.get("last_accounts", {})

    addr = data.get("registered_office_address", {})
    return {
        "accounts_type": last_accounts.get("type", "unknown"),
        "address": ", ".join(filter(None, [
            addr.get("address_line_1", ""),
            addr.get("address_line_2", ""),
            addr.get("locality", ""),
            addr.get("region", ""),
            addr.get("postal_code", ""),
        ])),
    }


def get_company_officers(api_key, company_number, session, rate_limiter, status_callback=None):
    """Get active directors for a company.

    Returns list of dicts with parsed forename/surname.
    CH returns names as 'SURNAME, Forename Middlename'.
    """
    url = f"https://api.company-information.service.gov.uk/company/{company_number}/officers"
    auth = (api_key, "")

    resp = safe_get(session, url, auth=auth, rate_limiter=rate_limiter,
                    status_callback=status_callback)
    if not resp:
        return []

    officers = []
    for item in resp.json().get("items", []):
        if item.get("resigned_on"):
            continue
        if item.get("officer_role", "") not in ("director", "secretary"):
            continue

        name = item.get("name", "")
        # Parse "SURNAME, Forename Middlename"
        if "," in name:
            parts = name.split(",", 1)
            surname = parts[0].strip().title()
            forenames = parts[1].strip().split()
            forename = forenames[0].title() if forenames else ""
        else:
            words = name.split()
            forename = words[0].title() if words else ""
            surname = words[-1].title() if len(words) > 1 else ""

        if forename and surname:
            officers.append({
                "forename": forename,
                "surname": surname,
                "role": item.get("officer_role", ""),
            })

    return officers
