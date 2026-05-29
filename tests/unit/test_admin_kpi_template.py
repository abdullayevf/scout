from pathlib import Path

from fastapi.templating import Jinja2Templates

TEMPLATES = Jinja2Templates(
    directory=str(Path("apps/api/templates").resolve())
)

_BASE_CTX = dict(
    like_rate=0.5, contact_rate=0.2, mute_rate=0.1, days_to_success=7.0,
)


def _render(pipeline):
    template = TEMPLATES.get_template("admin_kpi.html")
    return template.render(**_BASE_CTX, pipeline=pipeline)


def test_pipeline_section_renders_counts():
    html = _render({
        "funnel": {"pending_enrich": 3, "active": 12, "dead": 4},
        "phone_fill": {"with_phone": 9, "active_total": 12, "pct": 75.0},
        "throughput": {"enriched_1h": 5, "enriched_24h": 40},
        "freshness": {"newest_listing_age_min": 2.0, "last_enrich_age_min": 8.0},
    })
    assert "Pipeline" in html
    assert "12" in html
    assert "75.0%" in html
    assert "40" in html


def test_pipeline_freshness_none_renders_dash():
    html = _render({
        "funnel": {"pending_enrich": 0, "active": 0, "dead": 0},
        "phone_fill": {"with_phone": 0, "active_total": 0, "pct": 0.0},
        "throughput": {"enriched_1h": 0, "enriched_24h": 0},
        "freshness": {"newest_listing_age_min": None, "last_enrich_age_min": None},
    })
    assert "—" in html


def test_phone_fill_zero_pct_flags_warning():
    html = _render({
        "funnel": {"pending_enrich": 0, "active": 10, "dead": 0},
        "phone_fill": {"with_phone": 0, "active_total": 10, "pct": 0.0},
        "throughput": {"enriched_1h": 0, "enriched_24h": 0},
        "freshness": {"newest_listing_age_min": 1.0, "last_enrich_age_min": 1.0},
    })
    assert 'class="badge badge-warn"' in html
    assert 'class="badge badge-ok"' not in html


def test_phone_fill_nonzero_pct_flags_ok():
    html = _render({
        "funnel": {"pending_enrich": 0, "active": 12, "dead": 0},
        "phone_fill": {"with_phone": 9, "active_total": 12, "pct": 75.0},
        "throughput": {"enriched_1h": 0, "enriched_24h": 0},
        "freshness": {"newest_listing_age_min": 1.0, "last_enrich_age_min": 1.0},
    })
    assert 'class="badge badge-ok"' in html
    assert 'class="badge badge-warn"' not in html
