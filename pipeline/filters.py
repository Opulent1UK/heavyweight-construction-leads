"""Size and status filtering for company results."""

SIZE_TYPE_INFO = {
    "micro-entity": {"label": "Micro (turnover < £1M)", "order": 0},
    "dormant": {"label": "Dormant", "order": -1},
    "small": {"label": "Small (turnover < £15M)", "order": 1},
    "total-exemption-small": {"label": "Small (turnover < £15M)", "order": 1},
    "medium": {"label": "Medium (turnover < £54M)", "order": 2},
    "full": {"label": "Large (turnover £54M+)", "order": 3},
    "total-exemption-full": {"label": "Large (turnover £54M+)", "order": 3},
    "unknown": {"label": "Unknown (not yet filed)", "order": -1},
}

# Filter presets for the UI
SIZE_FILTERS = {
    "All sizes": set(),  # exclude nothing
    "Small and above (est. £1M+ turnover)": {"micro-entity", "dormant", "unknown"},
    "Medium and above (est. £15M+ turnover)": {"micro-entity", "dormant", "unknown", "small", "total-exemption-small"},
    "Large only (est. £54M+ turnover)": {"micro-entity", "dormant", "unknown", "small", "total-exemption-small", "medium"},
}


def get_size_label(accounts_type):
    """Convert accounts type to human-readable size label."""
    info = SIZE_TYPE_INFO.get(accounts_type, SIZE_TYPE_INFO["unknown"])
    return info["label"]


def filter_by_size(companies, exclude_types):
    """Filter companies by accounts type. Returns filtered list."""
    if not exclude_types:
        return companies
    return [c for c in companies if c.get("accounts_type", "unknown") not in exclude_types]
