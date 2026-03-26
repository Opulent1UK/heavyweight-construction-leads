"""Email and phone enrichment: domain guessing, website scraping, pattern generation."""

import re
import time
from bs4 import BeautifulSoup
from .utils import safe_get

# Common suffixes to strip from company names
_STRIP_SUFFIXES = re.compile(
    r"\b(ltd|limited|plc|llp|inc|& co|group|holdings|services|uk)\b",
    re.IGNORECASE,
)

# Email regex
_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

# UK phone regex
_PHONE_RE = re.compile(
    r"(?:\+44[\s\-]?\(?\d{1,4}\)?[\s\-]?\d{3,4}[\s\-]?\d{3,4})"
    r"|(?:0\d{2,4}[\s\-]?\d{3,4}[\s\-]?\d{3,4})"
)

# Domains to ignore (framework artifacts, not real contacts)
_JUNK_DOMAINS = {
    "example.com", "sentry.io", "wixpress.com", "wordpress.com",
    "w3.org", "schema.org", "googleapis.com", "google.com",
    "facebook.com", "twitter.com", "jquery.com", "cloudflare.com",
}

# Subpages to scrape for contact info
_CONTACT_PATHS = ["/contact", "/contact-us", "/about", "/about-us"]


def guess_domains(company_name):
    """Generate candidate domains from a company name."""
    clean = _STRIP_SUFFIXES.sub("", company_name.lower())
    clean = re.sub(r"[^a-z0-9\s]", "", clean).strip()
    words = clean.split()
    if not words:
        return []

    joined = "".join(words)
    hyphenated = "-".join(words)
    candidates = [
        f"{joined}.co.uk",
        f"{hyphenated}.co.uk",
        f"{joined}.com",
        f"{hyphenated}.com",
    ]
    return candidates


def verify_domain(domain, session):
    """Check if a domain has a live website. Returns URL or None."""
    for scheme in ["https", "http"]:
        url = f"{scheme}://{domain}"
        try:
            resp = session.head(url, timeout=5, allow_redirects=True)
            if resp.status_code < 400:
                return resp.url  # may have redirected
        except Exception:
            continue
    return None


def _fetch_page(session, url, timeout=8):
    """Fetch page HTML, return text or empty string."""
    try:
        resp = session.get(url, timeout=timeout)
        if resp.status_code < 400:
            return resp.text
    except Exception:
        pass
    return ""


def _clean_email(email):
    """Validate and clean an email address."""
    email = email.lower().strip().rstrip(".")
    domain = email.split("@")[-1] if "@" in email else ""
    if domain in _JUNK_DOMAINS:
        return None
    if email.endswith((".png", ".jpg", ".gif", ".svg", ".css", ".js")):
        return None
    if len(email) > 80 or len(email) < 6:
        return None
    return email


def scrape_emails_from_website(base_url, session):
    """Scrape emails from a website's homepage and contact pages."""
    emails = set()

    # Pages to check
    urls = [base_url]
    for path in _CONTACT_PATHS:
        urls.append(base_url.rstrip("/") + path)

    for url in urls:
        html = _fetch_page(session, url)
        if not html:
            continue

        soup = BeautifulSoup(html, "html.parser")

        # Extract from mailto: links first (highest quality)
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if href.startswith("mailto:"):
                raw = href.replace("mailto:", "").split("?")[0]
                cleaned = _clean_email(raw)
                if cleaned:
                    emails.add(cleaned)

        # Handle common obfuscation
        text = html
        text = re.sub(r"\s*\[at\]\s*", "@", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*\(at\)\s*", "@", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*\[dot\]\s*", ".", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*\(dot\)\s*", ".", text, flags=re.IGNORECASE)

        # Regex extraction
        for match in _EMAIL_RE.findall(text):
            cleaned = _clean_email(match)
            if cleaned:
                emails.add(cleaned)

    return list(emails)


def scrape_phones_from_website(base_url, session):
    """Scrape UK phone numbers from a website."""
    phones = set()

    urls = [base_url]
    for path in _CONTACT_PATHS:
        urls.append(base_url.rstrip("/") + path)

    for url in urls:
        html = _fetch_page(session, url)
        if not html:
            continue

        soup = BeautifulSoup(html, "html.parser")

        # tel: links
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if href.startswith("tel:"):
                phone = href.replace("tel:", "").strip()
                if len(phone) >= 10:
                    phones.add(phone)

        # Regex
        for match in _PHONE_RE.findall(html):
            cleaned = re.sub(r"[\s\-]", "", match)
            if len(cleaned) >= 10:
                phones.add(match.strip())

    return list(phones)


def generate_email_patterns(officers, domain):
    """Generate likely email addresses from officer names and domain."""
    patterns = []
    for officer in officers:
        fn = officer["forename"].lower()
        sn = officer["surname"].lower()
        patterns.extend([
            f"{fn}@{domain}",
            f"{fn}.{sn}@{domain}",
            f"{fn[0]}.{sn}@{domain}",
            f"{fn[0]}{sn}@{domain}",
        ])

    # Generic patterns
    for prefix in ["info", "enquiries", "contact", "sales", "office", "admin"]:
        patterns.append(f"{prefix}@{domain}")

    return list(dict.fromkeys(patterns))  # dedupe preserving order


def hunter_lookup(api_key, domain, session):
    """Look up emails via Hunter.io API (optional). Returns list of emails."""
    if not api_key:
        return []
    url = "https://api.hunter.io/v2/domain-search"
    params = {"domain": domain, "api_key": api_key}
    try:
        resp = session.get(url, params=params, timeout=10)
        if resp.status_code == 200:
            data = resp.json().get("data", {})
            return [e["value"] for e in data.get("emails", []) if e.get("value")]
    except Exception:
        pass
    return []


def enrich_company(company, officers, session, rate_limiter=None,
                   hunter_key=None, scrape_delay=1.0, status_callback=None):
    """Run full enrichment for a single company.

    Returns dict with: domain, emails_scraped, emails_guessed, emails_verified, phones, directors
    """
    name = company.get("company_name", "")
    result = {
        "domain": "",
        "website": "",
        "emails_scraped": "",
        "emails_guessed": "",
        "emails_verified": "",
        "phones": "",
        "directors": "; ".join(f"{o['forename']} {o['surname']}" for o in officers),
    }

    # Step 1: Find a working domain
    candidates = guess_domains(name)
    verified_url = None
    domain = None

    for candidate in candidates:
        verified_url = verify_domain(candidate, session)
        if verified_url:
            domain = candidate
            break

    if not domain:
        # Still generate guessed emails with first candidate
        if candidates:
            result["emails_guessed"] = "; ".join(generate_email_patterns(officers, candidates[0]))
        return result

    result["domain"] = domain
    result["website"] = verified_url

    # Step 2: Scrape website
    scraped_emails = scrape_emails_from_website(verified_url, session)
    result["emails_scraped"] = "; ".join(scraped_emails)

    phones = scrape_phones_from_website(verified_url, session)
    result["phones"] = "; ".join(phones)

    # Step 3: Generate email patterns from officer names
    guessed = generate_email_patterns(officers, domain)
    # Remove any that were already found by scraping
    guessed = [e for e in guessed if e not in scraped_emails]
    result["emails_guessed"] = "; ".join(guessed)

    # Step 4: Hunter.io (optional)
    if hunter_key:
        verified = hunter_lookup(hunter_key, domain, session)
        result["emails_verified"] = "; ".join(verified)

    time.sleep(scrape_delay)
    return result
