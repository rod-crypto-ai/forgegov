#!/usr/bin/env python3
"""Shared geometry, theme, and federal-feed ordering regression with isolated fixtures.

These are UI tests, not evidence that live government providers are healthy.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright
from visual_qa_subcontracting import install_api_fixtures

BASE_URL = os.getenv("FORGEGOV_QA_BASE_URL", "http://127.0.0.1:3100").rstrip("/")
OUT = Path(os.getenv("FORGEGOV_QA_ARTIFACT_DIR", "artifacts/visual-qa")) / "experience"
OUT.mkdir(parents=True, exist_ok=True)
SCENARIOS = [("phone", 390, 844), ("tablet", 768, 1024), ("landscape", 1024, 768), ("desktop", 1440, 900), ("wide", 1920, 1080)]


def fulfill(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json", body=json.dumps(payload))


def navigate(page, url, **kwargs):
    """Settle the current document before intentionally replacing it.

    Next link prefetches can start after a UI assertion resolves. A hard goto
    during that fetch makes WebKit report the cancellation as a page error.
    Keep the strict error guard and await the old document's network instead.
    """
    if page.url != "about:blank":
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        page.wait_for_load_state("networkidle")
    return page.goto(url, **kwargs)


def feed(kind):
    row = {"id": 1, "source_id": "qa-opportunity", "title": "SAM controlled opportunity", "agency": "QA Agency", "posted_date": "2026-10-22", "naics_code": "541512"}
    if kind == "awards":
        row = {"id": 2, "source_id": "qa-award", "description": "USAspending controlled award", "recipient_name": "QA Recipient", "obligated_amount": 2000000, "start_date": "2025-10-22"}
    return {"kind": kind, "count": 1, "page": 1, "page_size": 20, "total_pages": 1, "next_page": None, "previous_page": None, "results": [row], "sync": {"status": "partial", "last_completed_at": "2026-10-22T00:00:00Z", "records_seen": 1}}


def install(page, theme):
    install_api_fixtures(page)
    page.route("**/api/settings/preferences/**", lambda r: fulfill(r, {"theme": theme, "density": "comfortable"}))
    page.route("**/api/dashboard/summary/**", lambda r: fulfill(r, {"pursuits": {"total": 0, "by_stage": {}}, "opportunities": {"active": 12, "total": 20}, "awards": {"total": 4}, "tasks": {"open": 0, "overdue": 0}}))
    command = {"metrics": {"weighted_pipeline": 0}, "deadlines": [], "activity": [], "insights": [], "quick_actions": [], "intelligence": {"connectors": {"healthy": 1, "verified": 1, "total": 2, "attention": 1}, "recent_awards_30d": 0, "latest_award_sync_status": "failed", "latest_award_sync": "2026-10-22T00:00:00Z", "federal_activity": {"opportunities": [{"source_id": "qa", "title": "Long opportunity title " * 5, "agency": "QA Agency", "posted_date": "2026-10-22"}], "awards": []}}}
    page.route("**/api/dashboard/command-center/**", lambda r: fulfill(r, command))
    page.route("**/api/integrations/status/**", lambda r: fulfill(r, {"sam_gov": {"configured": True}, "usaspending": {"reachable": False, "stored_awards": 4}, "ai": {"web_search_configured": False}}))
    page.route("**/api/intelligence/recent-federal-activity/**", lambda r: fulfill(r, feed(parse_qs(urlparse(r.request.url).query)["kind"][0])))


def geometry(page):
    return page.evaluate("""() => {
      const root = document.documentElement;
      const control = document.querySelector('.federal-feed-controls');
      const rect = control?.getBoundingClientRect();
      const tab = control?.querySelector('[role=tab]')?.getBoundingClientRect();
      return {overflow: root.scrollWidth - root.clientWidth,
        heading: parseFloat(getComputedStyle(document.querySelector('h1')).fontSize),
        feedInset: rect && tab ? tab.left - rect.left : null,
        panels: [...document.querySelectorAll('.command-center-grid > .command-panel')].map(e => ({height:e.getBoundingClientRect().height, minHeight:getComputedStyle(e).minHeight})),
        surface: getComputedStyle(root).getPropertyValue('--surface').trim(),
        panelColor: document.querySelector('.data-panel, .command-panel') ? getComputedStyle(document.querySelector('.data-panel, .command-panel')).backgroundColor : null};
    }""")


def settings_and_billing_layout(page, evidence_key, theme):
    """Reproduce connected Microsoft controls and long exempt billing copy."""
    from copy import deepcopy
    from visual_qa_billing import SESSION, SUMMARY
    page.route("**/api/auth/me/", lambda r: fulfill(r, SESSION))
    connection = {"provider": "microsoft", "configured": True, "connected": True, "verified": True,
                  "status": "connected", "account_email": "layout.qa@example.invalid", "scopes": [],
                  "default_team_id": "", "default_channel_id": ""}
    page.route("**/api/integrations/microsoft/status/", lambda r: fulfill(r, connection))
    page.route("**/api/integrations/microsoft/teams/", lambda r: fulfill(r, {"results": [{"id": "qa-team", "name": "Pursuit Management and Federal Capture Operations"}]}))
    page.route("**/api/integrations/microsoft/channels/**", lambda r: fulfill(r, {"results": [{"id": "qa-channel", "name": "Pursuits and Cross-Company Capture Coordination"}]}))
    page.route("**/api/auth/csrf/", lambda r: fulfill(r, {"csrfToken": "isolated-layout-qa"}))
    writes = []
    def save_destination(route):
        writes.append(route.request.post_data_json)
        fulfill(route, connection)
    page.route("**/api/integrations/microsoft/defaults/", save_destination)
    summary = deepcopy(SUMMARY)
    summary["subscription"].update(grandfathered=True, access_state="grandfathered")
    summary["billing"].update(checkout_available=False, portal_available=False, checkout_enabled=False, portal_enabled=False)
    page.route("**/api/billing/summary/", lambda r: fulfill(r, summary))
    for density in ("comfortable", "compact"):
        page.route("**/api/settings/preferences/**", lambda r, request=None, *, density=density: fulfill(r, {"theme": theme, "density": density}))
        navigate(page, BASE_URL + "/settings#integrations", wait_until="networkidle")
        save = page.get_by_role("button", name="Save destination", exact=True)
        save.wait_for()
        page.get_by_label("Default Microsoft Team", exact=True).select_option("qa-team")
        page.get_by_label("Default Microsoft channel", exact=True).select_option("qa-channel")
        assert save.is_enabled()
        metrics = page.locator(".microsoft-destination-controls").evaluate("""e=>{
          const b=e.querySelector('button'), r=b.getBoundingClientRect(), s=getComputedStyle(b);
          const range=document.createRange(); range.selectNodeContents(b);
          return {buttonLines:range.getClientRects().length, buttonHeight:r.height,
            buttonWidth:r.width, wordWrap:s.overflowWrap,
            selects:[...e.querySelectorAll('select')].map(x=>({width:x.getBoundingClientRect().width,height:x.getBoundingClientRect().height})),
            controlsTop:e.getBoundingClientRect().top, descriptionBottom:e.parentElement.firstElementChild.getBoundingClientRect().bottom};
        }""")
        assert metrics["buttonLines"] == 1 and metrics["wordWrap"] != "anywhere", metrics
        assert metrics["buttonHeight"] >= 42 and all(x["height"] >= 42 and x["width"] >= 130 for x in metrics["selects"]), metrics
        assert metrics["controlsTop"] - metrics["descriptionBottom"] >= 12, metrics
        assert geometry(page)["overflow"] <= 2
        save.click()
        page.get_by_text("Default Teams destination saved.", exact=True).wait_for()
        assert writes[-1]["default_team_id"] == "qa-team" and writes[-1]["default_channel_id"] == "qa-channel"
        if evidence_key:
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(OUT / f"{evidence_key}-{density}-microsoft.png"), full_page=True)
        navigate(page, BASE_URL + "/billing", wait_until="networkidle")
        page.get_by_text("Grandfathered ForgeGov Access", exact=True).wait_for()
        insets = page.locator(".billing-summary-grid > article, .billing-provider").evaluate_all("""es=>es.map(e=>{
          const s=getComputedStyle(e), r=e.getBoundingClientRect();
          return {padding:Math.min(parseFloat(s.paddingTop),parseFloat(s.paddingRight),parseFloat(s.paddingBottom),parseFloat(s.paddingLeft)),
            inside:[...e.children].every(c=>{const x=c.getBoundingClientRect();return x.left>=r.left+12 && x.right<=r.right-12 && x.top>=r.top+12 && x.bottom<=r.bottom-12})};
        })""")
        assert all(x["padding"] >= 18 and x["inside"] for x in insets), insets
        assert page.locator(".billing-provider > div:first-child > svg").evaluate("e=>e.getBoundingClientRect().width") >= 20
        assert all(page.locator(".billing-section .panel-title-row").evaluate_all("es=>es.map(e=>e.querySelector('svg').getBoundingClientRect().top<=e.getBoundingClientRect().top+4)"))
        assert page.locator(".billing-hero .source-health-pill > span").evaluate("e=>e.getBoundingClientRect().width") >= 9
        assert page.get_by_role("button", name="Start 30-day trial", exact=True).count() == 0
        assert geometry(page)["overflow"] <= 2
        assert page.locator(".beta-feedback-trigger").evaluate("e=>getComputedStyle(e).position") == "static"
        if evidence_key:
            page.screenshot(path=str(OUT / f"{evidence_key}-{density}-billing-exempt.png"), full_page=True)


def capture_workflows(page, evidence_key):
    """Check actual rendered mutations against disposable HTTP fixtures."""
    tasks = []
    writes = []
    page.route("**/api/auth/csrf/**", lambda route: fulfill(route, {"csrfToken": "isolated-ui-qa"}))
    page.route("**/api/tasks/?*", lambda route: fulfill(route, {"results": tasks}))
    def create_task(route):
        body = route.request.post_data_json
        writes.append(body)
        tasks.append({"id": 1, "title": body["title"], "due_at": body["due_at"], "completed": False})
        fulfill(route, tasks[0], 201)
    page.route("**/api/workflow/tasks/", create_task)
    navigate(page, BASE_URL + "/capture/tasks", wait_until="networkidle")
    page.get_by_text("No tasks yet", exact=True).wait_for()
    page.get_by_label("Task title", exact=True).fill("QA capture action")
    page.get_by_label("Due date (your local time)", exact=True).fill("2026-11-02T09:00")
    page.get_by_role("button", name="Add task", exact=True).click()
    page.get_by_text("QA capture action", exact=True).wait_for()
    assert len(writes) == 1
    assert writes[0]["due_at"] == "2026-11-02T00:00:00.000Z", writes
    page.route("**/api/tasks/1/", lambda route: fulfill(route, {"detail": "Controlled task rejection"}, 503))
    page.get_by_role("button", name="Complete: QA capture action", exact=True).click()
    page.get_by_role("alert").filter(has_text="Controlled task rejection").wait_for()
    assert page.get_by_role("button", name="Complete: QA capture action", exact=True).get_attribute("aria-pressed") == "false"
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-task-error.png"), full_page=True)
    page.route("**/api/saved-searches/?*", lambda route: fulfill(route, {"results": []}))
    navigate(page, BASE_URL + "/capture/saved-searches", wait_until="networkidle")
    page.get_by_text("No saved searches yet", exact=True).wait_for()
    assert page.get_by_role("link", name="Find opportunities", exact=True).is_visible()


def pursuit_rooms_and_audit(page, evidence_key):
    pursuits = [{"id": 7, "title": "QA retained pursuit", "stage": "lost", "probability_of_win": 25, "estimated_value": "100000", "due_date": "2026-11-02T00:00:00Z", "next_action": "Review outcome"}]
    page.route("**/api/pursuits/?*", lambda route: fulfill(route, {"results": pursuits}))
    def update_pursuit(route):
        if route.request.post_data_json.get("stage") == "proposal":
            fulfill(route, {"detail": "Controlled pursuit rejection"}, 503)
        else:
            pursuits[0].update(route.request.post_data_json)
            fulfill(route, pursuits[0])
    page.route("**/api/pursuits/7/", update_pursuit)
    navigate(page, BASE_URL + "/capture/pursuits", wait_until="networkidle")
    opener = page.get_by_role("button", name="Open pursuit: QA retained pursuit", exact=True)
    opener.wait_for()
    stage = page.get_by_label("Stage: QA retained pursuit", exact=True)
    assert stage.input_value() == "lost"
    stage.select_option("proposal")
    page.get_by_role("alert").filter(has_text="Controlled pursuit rejection").wait_for()
    assert stage.input_value() == "lost"
    opener.click()
    dialog = page.get_by_role("dialog", name="QA retained pursuit", exact=True)
    dialog.wait_for()
    assert dialog.get_by_label("Due date", exact=True).input_value() == "2026-11-02T09:00"
    dialog.press("Escape")
    dialog.wait_for(state="hidden")
    # Closed outcomes remain recoverable on the board after a successful move.
    stage.select_option("archived")
    page.locator(".kanban-column").filter(has=page.locator("header").filter(has_text="Archived")).get_by_role("button", name="Open pursuit: QA retained pursuit", exact=True).wait_for()
    assert geometry(page)["overflow"] <= 2
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-pursuits.png"), full_page=True)
    rooms = []
    page.route("**/api/project-rooms/?*", lambda route: fulfill(route, {"results": rooms}))
    def create_room(route):
        if route.request.method != "POST":
            fulfill(route, {"results": rooms})
            return
        rooms.append({"id": 9, **route.request.post_data_json, "owner_organization_name": "QA Company", "partners": []})
        fulfill(route, rooms[0], 201)
    page.route("**/api/project-rooms/", create_room)
    navigate(page, BASE_URL + "/project-rooms", wait_until="networkidle")
    page.get_by_text("No Project Rooms yet", exact=True).wait_for()
    page.get_by_label("Room name", exact=True).fill("QA secure room")
    page.get_by_role("button", name="Create Project Room", exact=True).click()
    page.get_by_role("link", name="QA secure room", exact=True).wait_for()
    page.get_by_role("status").filter(has_text="Project Room created.").wait_for()
    if page.locator("html").get_attribute("data-theme") == "dark":
        for selector in (".release-four-summary > div", ".source-health-pill", ".inline-message"):
            colors = page.locator(selector).evaluate_all("es=>es.map(e=>({background:getComputedStyle(e).backgroundColor,color:getComputedStyle(e).color}))")
            assert colors and all(c["background"] != "rgb(255, 255, 255)" and c["background"] != c["color"] for c in colors), {selector: colors}
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-rooms.png"), full_page=True)
    events = [{"id": i, "action": f"security.qa_event_{i}", "object_type": "workspace", "object_id": "1", "actor_name": "QA Owner", "created_at": "2026-10-22T00:00:00Z"} for i in range(26)]
    page.route("**/api/audit-logs/**", lambda route: fulfill(route, events))
    navigate(page, BASE_URL + "/audit-log", wait_until="networkidle")
    page.get_by_text("Page 1 of 2 · 26 loaded events", exact=True).wait_for()
    assert page.locator(".simple-row").count() == 25
    page.get_by_role("button", name="Next", exact=True).click()
    page.get_by_text("security.qa_event_25", exact=True).wait_for()
    assert page.locator(".simple-row").count() == 1
    page.get_by_label("Filter loaded events", exact=True).fill("no-match")
    page.get_by_text("No matching audit events", exact=True).wait_for()
    assert geometry(page)["overflow"] <= 2


def proposal_editing(page, evidence_key):
    notice = "qa-proposal-workflow"
    section = {"id": 1, "key": "technical", "title": "QA technical section", "section_type": "technical", "instructions": "Use evidence", "content": "Saved proposal baseline", "status": "drafting", "owner_id": None, "owner": "", "due_at": None, "sort_order": 1, "approved_at": None, "approved_by": "", "revision_count": 1, "restricted": False, "requirement_links": []}
    second = {**section, "id": 2, "title": "QA management section", "content": "Saved management baseline"}
    counts = {"volumes": 1, "sections": 2, "sections_approved": 0, "requirements": 0, "requirements_closed": 0, "reviews": 0, "reviews_passed": 0, "open_findings": 0}
    payload = {"plan": {"id": 1, "status": "draft", "submission_ready": False, "readiness_score": 0}, "execution": {"members": [], "requirements": [], "counts": {"requirements_total": 0, "requirements_closed": 0, "reviews_total": 0, "reviews_passed": 0, "open_findings": 0}, "amendment_impact": {"changed": False, "changes": []}}, "volumes": [{"id": 1, "key": "technical", "title": "QA technical volume", "instructions": "", "status": "draft", "owner_id": None, "owner": "", "due_at": None, "page_limit": None, "sort_order": 1, "sections": [section, second]}], "library": [], "package_validation": {"ready": False, "blockers": ["Human review required"], "warnings": [], "counts": counts, "checked_at": "2026-10-22T00:00:00Z"}, "permissions": {"can_financial": True, "can_approve": True}, "warning": "QA controlled proposal evidence"}
    detail = {"opportunity": {"title": "QA proposal opportunity", "fullParentPathName": "QA Agency", "solicitationNumber": "QA-PROPOSAL", "type": "Solicitation", "naicsCode": "541512"}, "description": "QA scope", "documents": [], "source_url": "https://sam.gov/", "source_status": "stored", "source_warning": "Showing a saved SAM.gov record; verify live status and deadlines at SAM.gov before acting.", "stored_at": "2026-10-22T00:00:00Z"}
    page.route(f"**/api/live/sam/opportunities/{notice}/", lambda route: fulfill(route, detail))
    for pattern in ("**/api/workflow/opportunity-workspaces/**", "**/api/workflow/opportunities/*/command-summary/**", "**/api/intelligence/opportunities/**"):
        page.route(pattern, lambda route: fulfill(route, {"detail": "No controlled supplemental evidence"}, 404))
    def production(route):
        if route.request.method == "POST":
            fulfill(route, {"detail": "Controlled proposal structure rejection"}, 503)
        else:
            fulfill(route, payload)
    page.route(f"**/api/ai/opportunities/{notice}/proposal-production/", production)
    def save_section(route):
        section.update(route.request.post_data_json)
        section["revision_count"] += 1
        fulfill(route, payload)
    page.route(f"**/api/ai/opportunities/{notice}/proposal-sections/1/", save_section)
    def search_contracts(route):
        params = parse_qs(urlparse(route.request.url).query)
        assert params["q"] == ["maintenance"]
        assert params["agency"] == ["QA Agency"]
        assert params["limit"] == ["25"]
        fulfill(route, {
            "limit": 25,
            "offset": int(params["offset"][0]),
            "total_records": 51,
            "opportunities": [{**detail["opportunity"], "source_id": notice}],
        })

    def save_to_pipeline(route):
        assert route.request.post_data_json == {"source_id": notice}
        fulfill(route, {"id": 1}, 201)

    page.route("**/api/live/sam/opportunities/?*", search_contracts)
    page.route("**/api/auth/csrf/", lambda route: fulfill(route, {"csrfToken": "search-qa"}))
    page.route("**/api/workflow/pipeline-status/?*", lambda route: fulfill(route, {"results": []}))
    page.route("**/api/workflow/opportunity-to-pipeline/", save_to_pipeline)
    navigate(page, BASE_URL + "/opportunities/federal-contracts?q=maintenance&agency=QA+Agency&limit=25")
    page.get_by_role("button", name="Next", exact=True).click()
    page.get_by_text("Page 2 of 3 · 51 total", exact=True).wait_for()
    page.get_by_role("link", name="Details & files", exact=True).click()
    page.get_by_role("link", name="Original source", exact=True).wait_for()
    page.get_by_role("link", name="Back to search", exact=True).click()
    page.get_by_text("Page 2 of 3 · 51 total", exact=True).wait_for()
    assert page.get_by_label("Agency", exact=True).input_value() == "QA Agency"
    page_size = page.locator("label").filter(has=page.get_by_text("Results per page", exact=True)).locator("select")
    assert page_size.input_value() == "25"
    page.get_by_role("button", name="Add to pipeline", exact=True).click()
    page.get_by_role("link", name="In pipeline", exact=True).wait_for()
    page.get_by_role("link", name="Details & files", exact=True).click()
    page.get_by_role("status").filter(has_text="Saved source record · live status unverified").wait_for()
    assert geometry(page)["overflow"] <= 2
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-saved-source.png"), full_page=True)
    page.get_by_role("tab", name="Proposal", exact=True).click()
    editor = page.get_by_label("Section content", exact=True)
    editor.wait_for()
    page.wait_for_function("document.querySelector('.proposal-section-editor')?.value === 'Saved proposal baseline'")
    editor.fill("Unsaved proposal work must survive")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.get_by_role("button").filter(has_text="QA management section").click()
    assert editor.input_value() == "Unsaved proposal work must survive"
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.get_by_role("tab", name="Overview", exact=True).click()
    assert editor.is_visible() and editor.input_value() == "Unsaved proposal work must survive"
    page.get_by_role("button", name="Save section", exact=True).click()
    page.get_by_role("status").filter(has_text="Section saved and revision recorded.").wait_for()
    assert section["content"] == "Unsaved proposal work must survive"
    page.get_by_role("button").filter(has_text="QA management section").click()
    page.wait_for_function("document.querySelector('.proposal-section-editor')?.value === 'Saved management baseline'")
    page.once("dialog", lambda dialog: dialog.accept("QA additional volume"))
    page.get_by_role("button", name="Add volume", exact=True).click()
    page.get_by_role("status").filter(has_text="Controlled proposal structure rejection").wait_for()
    assert editor.input_value() == "Saved management baseline"
    page.once("dialog", lambda dialog: dialog.accept("QA additional section"))
    page.get_by_role("button", name="Add section to QA technical volume", exact=True).click()
    page.get_by_role("status").filter(has_text="Controlled proposal structure rejection").wait_for()
    assert editor.input_value() == "Saved management baseline"
    assert geometry(page)["overflow"] <= 2
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-proposal.png"), full_page=True)
    plan = {key: 0 for key in ("fringe_percent", "overhead_percent", "ga_percent", "material_handling_percent", "subcontract_handling_percent", "payroll_burden_percent", "target_profit_percent", "minimum_margin_percent", "annual_escalation_percent", "pursuit_cost", "performance_months", "payment_lag_days", "mobilization_cost", "available_working_capital")}
    plan.update({"id": 1, "name": "QA costing", "revision": 1, "status": "draft", "notes": "", "updated_at": "2026-10-22T00:00:00Z"})
    pricing = {"plan": plan, "totals": {"price": 1100, "total_cost": 1000, "profit": 100, "margin_percent": 9.09, "markup_percent": 10, "pursuit_cost": 0}, "items": [], "clins": [], "scenarios": [], "guardrails": [{"severity": "warning", "title": "QA margin evidence", "detail": "Controlled assumptions"}], "prime_sub": {"subcontractors": [], "totals": {}, "cashflow": {}}, "opportunity": {"source_id": notice, "title": "QA proposal opportunity", "solicitation_number": "QA-PROPOSAL", "agency": "QA Agency"}}
    page.route(f"**/api/pricing/opportunities/{notice}/price-to-win/", lambda route: fulfill(route, {"detail": "Controlled missing comparables"}, 503))
    page.route(f"**/api/pricing/opportunities/{notice}/", lambda route: fulfill(route, pricing) if route.request.method == "GET" else fulfill(route, {"detail": "Controlled pricing rejection"}, 503))
    page.get_by_role("tab", name="Pricing", exact=True).click()
    page.get_by_role("heading", name="Pricing Workspace", exact=True).wait_for()
    assert page.locator(".pricing-kpis").get_by_text("$1,100", exact=True).is_visible()
    if page.locator("html").get_attribute("data-theme") == "dark":
        assert page.locator(".pricing-kpis article").first.evaluate("e=>getComputedStyle(e).backgroundColor") != "rgb(255, 255, 255)"
    page.get_by_role("button", name="Cost Build-Up", exact=True).click()
    page.locator(".pricing-form").get_by_label("Name", exact=True).fill("QA labor")
    page.get_by_label("Hours", exact=True).fill("2")
    page.get_by_label("Hourly Cost", exact=True).fill("50")
    page.get_by_role("button", name="Add Cost Item", exact=True).click()
    page.get_by_text("Controlled pricing rejection", exact=True).wait_for()
    assert page.locator(".pricing-kpis").get_by_text("$1,100", exact=True).is_visible()
    assert geometry(page)["overflow"] <= 2
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-pricing.png"), full_page=True)


def room_detail_failures(page, evidence_key):
    """Rejected room mutations retain input and server-confirmed task state."""
    room = {"id": 9, "name": "QA secure room", "description": "Controlled collaboration", "status": "planning", "owner_organization_name": "QA Company", "linked_pipeline_items": [], "opportunity_detail": {"source_id": "sba-subnet:qa-room", "source": "sba-subnet", "title": "QA source-aware room context"}}
    tasks = []
    reject = [True]
    page.route("**/api/project-rooms/9/", lambda route: fulfill(route, room))
    for endpoint in ("comments", "notes", "files", "activity"):
        page.route(f"**/api/project-rooms/9/{endpoint}/", lambda route: fulfill(route, []))
    page.route("**/api/project-rooms/9/access/", lambda route: fulfill(route, {"owner": True, "members": [], "available_members": [], "partners": [], "effective_access": {"can_contribute": True, "can_export": True}}))
    page.route("**/api/network/connections/**", lambda route: fulfill(route, []))
    page.route("**/api/network/project-room-invitations/", lambda route: fulfill(route, []))
    def task_list(route):
        if route.request.method == "GET":
            fulfill(route, tasks)
        elif reject[0]:
            fulfill(route, {"detail": "Controlled room task rejection"}, 503)
        else:
            tasks.append({"id": 1, **route.request.post_data_json})
            fulfill(route, tasks[0], 201)
    page.route("**/api/project-rooms/9/tasks/", task_list)
    page.route("**/api/project-rooms/9/tasks/1/", lambda route: fulfill(route, {"detail": "Controlled room stage rejection"}, 503))
    navigate(page, BASE_URL + "/project-rooms/9", wait_until="networkidle")
    page.get_by_role("heading", name="QA secure room", exact=True).wait_for()
    assert page.get_by_role("link", name="Open opportunity", exact=True).get_attribute("href") == "/opportunities/subcontracting/sba-subnet%3Aqa-room"
    page.get_by_role("button", name="Work & files", exact=True).click()
    badge = page.locator(".privacy-badge.internal")
    assert badge.evaluate("e=>e.getClientRects().length") == 1
    assert page.locator(".room-hero-meta .company-identity-name").evaluate("e=>parseFloat(getComputedStyle(e).borderTopWidth)") == 0
    if page.locator("html").get_attribute("data-theme") == "dark":
        assert all("255, 255, 255" not in color for color in page.locator(".room-hero-meta > span").evaluate_all("es=>es.map(e=>getComputedStyle(e).backgroundColor)"))
    title = page.get_by_placeholder("Add a task", exact=True)
    title.fill("QA retained room task")
    page.get_by_role("button", name="Add task", exact=True).click()
    page.get_by_role("status").filter(has_text="Controlled room task rejection").wait_for()
    assert title.input_value() == "QA retained room task"
    reject[0] = False
    page.get_by_role("button", name="Add task", exact=True).click()
    task = page.locator(".source-card").filter(has=page.get_by_text("QA retained room task", exact=True))
    task.locator("select").select_option("done")
    page.get_by_role("status").filter(has_text="Controlled room stage rejection").wait_for()
    assert task.locator("select").input_value() == "todo"
    spacing = task.evaluate("e=>({titleBottom:e.querySelector('strong').getBoundingClientRect().bottom, metadataTop:e.querySelector('small').getBoundingClientRect().top})")
    assert spacing["metadataTop"] - spacing["titleBottom"] >= 8, spacing
    gap = page.locator(".room-task-board").evaluate("e=>e.querySelector('.kanban-grid').getBoundingClientRect().top-e.querySelector('form').getBoundingClientRect().bottom")
    assert gap >= 16, gap
    assert geometry(page)["overflow"] <= 2
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-room-work-error.png"), full_page=True)
    page.get_by_role("button", name="Overview", exact=True).click()
    page.get_by_role("link", name="ForgeAI", exact=True).click()
    page.get_by_role("heading", name="ForgeAI subcontract analyst", exact=True).wait_for()

    grant = {"opportunity": {"source_id": "grants.gov:123", "title": "QA grant room context"}, "description": "Controlled grant evidence", "documents": [], "source_url": "https://www.grants.gov/search-results-detail/123", "contacts": [], "eligibilities": [], "funding_instruments": [], "funding_categories": [], "alns": []}
    page.route("**/api/live/grants/opportunities/123/", lambda route: fulfill(route, grant))
    page.route("**/api/workflow/opportunity-workspaces/**", lambda route: fulfill(route, {"id": 1, "notes": "", "capture_summary": "", "risks": [], "compliance_items": [], "decision": "undecided"}))
    room["opportunity_detail"] = {"source_id": "grants.gov:123", "source": "grants.gov", "title": "QA grant room context"}
    navigate(page, BASE_URL + "/project-rooms/9", wait_until="networkidle")
    page.get_by_role("heading", name="QA secure room", exact=True).wait_for()
    assert page.get_by_role("link", name="Open opportunity", exact=True).get_attribute("href") == "/opportunities/federal-grants/123"
    page.get_by_role("link", name="ForgeAI", exact=True).click()
    page.get_by_role("heading", name="Analyze this grant", exact=True).wait_for()
    assert page.locator("#grant-ai").is_visible()

    room["opportunity_detail"] = {"source_id": "qa-proposal-workflow", "source": "sam.gov", "title": "QA SAM room context"}
    navigate(page, BASE_URL + "/project-rooms/9", wait_until="networkidle")
    page.get_by_role("heading", name="QA secure room", exact=True).wait_for()
    assert page.get_by_role("link", name="Open opportunity", exact=True).get_attribute("href") == "/opportunities/federal-contracts/qa-proposal-workflow"
    page.get_by_role("link", name="ForgeAI", exact=True).click()
    page.get_by_role("tab", name="Capture Copilot", exact=True).wait_for()
    assert page.get_by_role("tab", name="Capture Copilot", exact=True).get_attribute("aria-selected") == "true"


def sam_award_pages(page, evidence_key):
    requests = []
    def awards(route):
        params = parse_qs(urlparse(route.request.url).query)
        offset = int(params.get("offset", ["0"])[0])
        kind = params["record_type"][0]
        requests.append((kind, offset))
        fulfill(route, {"total_records": 101, "limit": 100, "offset": offset, "results": [{"title": f"QA {kind} {offset}", "recipient_name": "=1+1", "piid": f"PIID-{offset}", "award_type": "IDIQ", "awarding_agency": "QA Agency", "referenced_idv": "QA-PARENT", "date_signed": "2020-10-01", "dollars_obligated": 1000}]})
    page.route("**/api/live/sam/contract-awards/**", awards)
    for kind, path in [("idv", "/awards/federal-idv"), ("vehicles", "/awards/federal-vehicles")]:
        navigate(page, BASE_URL + path, wait_until="networkidle")
        page.get_by_text(f"QA {kind} 0", exact=True).wait_for()
        assert page.get_by_text("Page 1 · 101 source matches", exact=True).is_visible()
        page.locator(".award-record-details summary").click()
        page.get_by_text("QA-PARENT", exact=True).wait_for()
        page.get_by_role("button", name="Next", exact=True).click()
        page.get_by_text(f"QA {kind} 100", exact=True).wait_for()
        page.get_by_text("Page 2 · 101 source matches", exact=True).wait_for()
        assert not page.get_by_role("button", name="Next", exact=True).is_enabled()
        with page.expect_download() as download:
            page.get_by_role("button", name="Export", exact=True).click()
        assert "'=1+1" in Path(download.value.path()).read_text(), "spreadsheet formulas must be neutralized"
        assert geometry(page)["overflow"] <= 2
        if evidence_key:
            page.screenshot(path=str(OUT / f"{evidence_key}-{kind}-awards.png"), full_page=True)
    assert ("idv", 100) in requests and ("vehicles", 0) in requests, requests


def reports_and_company(page, evidence_key):
    def report_response(route):
        query = parse_qs(urlparse(route.request.url).query)
        kind = query["kind"][0]
        current_page = int(query["page"][0])
        rows = [{"awarding_agency": "QA Agency", "recipient_name": "QA Entrant", "recipient_uei": "QAUEI", "first_award": "2026-10-01", "latest_award": "2026-10-20", "award_count": 2, "obligated": 1000000, "recipients": 1, "share_percent": 100}]
        fulfill(route, {"kind": kind, "source": "USAspending.gov", "generated_at": "2026-10-22T00:00:00Z", "coverage_note": "Stored federal award history only, not a live market total.", "count": 26, "page": current_page, "total_pages": 2, "results": rows, "totals": {"records": 2, "obligated": 1000000, "latest_source_update": None}, "sync": {"status": "failed", "last_completed_at": "2026-10-22T00:00:00Z"}})
    page.route("**/api/reports/market/**", report_response)
    for kind, heading in [("funding", "Agency funding distribution"), ("new-entrants", "First observed recipient–agency relationships")]:
        navigate(page, BASE_URL + "/reports/" + kind, wait_until="networkidle")
        page.get_by_role("heading", name=heading, exact=True).wait_for()
        page.locator(".data-table tbody tr").wait_for()
        assert geometry(page)["overflow"] <= 2
        assert page.locator(".pagination-bar").evaluate("e=>getComputedStyle(e).position") != "sticky"
        assert page.get_by_text("Stored federal award history only, not a live market total.", exact=True).is_visible()
        if evidence_key:
            page.screenshot(path=str(OUT / f"{evidence_key}-{kind}.png"), full_page=True)
        page.get_by_role("button", name="Next", exact=True).click()
        page.get_by_text("Page 2 of 2", exact=True).wait_for()
        with page.expect_download() as download:
            page.get_by_role("button", name="Export current page", exact=True).click()
        assert download.value.suggested_filename == kind + "-page-2.csv"
    profile = {key: "" for key in ("organization_name", "uei", "cage_code", "tagline", "description", "website", "city", "state", "country", "contact_email")}
    profile.update({key: [] for key in ("naics_codes", "psc_codes", "capabilities", "certifications", "contract_vehicles", "service_areas")})
    profile.update({"organization_name": "QA Company", "is_public": False, "accepting_partners": False})
    page.route("**/api/network/profile/**", lambda route: fulfill(route, profile))
    for pattern in ("**/api/team/members/**", "**/api/team/invitations/**", "**/api/network/connections/**", "**/api/company/join-requests/**"):
        page.route(pattern, lambda route: fulfill(route, []))
    navigate(page, BASE_URL + "/company", wait_until="networkidle")
    page.locator(".company-hub-form").wait_for()
    inputs = page.locator('.invite-company-form input').evaluate_all("es => es.map(e=>({height:e.getBoundingClientRect().height,radius:parseFloat(getComputedStyle(e).borderRadius)}))")
    assert inputs and all(value["height"] >= 40 and value["radius"] >= 8 for value in inputs), inputs
    if page.locator("html").get_attribute("data-theme") == "dark":
        assert page.locator(".workspace-summary > div").first.evaluate("e=>getComputedStyle(e).backgroundColor") != "rgb(255, 255, 255)"
    page.get_by_text("No employee invitations", exact=True).wait_for()
    assert geometry(page)["overflow"] <= 2
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-company.png"), full_page=True)
    page.route("**/api/intelligence/forecasts/sources/**", lambda route: fulfill(route, {"status": "fallback", "reachable": False, "results": [{"agency": "QA Agency", "forecast_url": "https://www.acquisition.gov/procurement-forecasts", "description": "Official directory reference"}], "warning": "Directory snapshot; source refresh unavailable."}))
    navigate(page, BASE_URL + "/opportunities/federal-forecasts", wait_until="networkidle")
    page.get_by_text("Directory reference", exact=True).wait_for()
    assert page.get_by_text("Active", exact=True).count() == 0
    page.get_by_role("button", name="View source details", exact=False).click()
    page.get_by_text("Directory link, not a live notice", exact=True).wait_for()
    page.get_by_role("button", name="Close forecast source", exact=True).click()
    if evidence_key:
        page.screenshot(path=str(OUT / f"{evidence_key}-forecasts.png"), full_page=True)


def run_case(browser, engine, name, width, height, theme):
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme, timezone_id="Asia/Tokyo", accept_downloads=True)
    page = context.new_page()
    install(page, theme)
    errors = []
    page.on("pageerror", lambda error: errors.append(f"{page.url}: {error}"))
    try:
        navigate(page, BASE_URL + "/", wait_until="networkidle")
        page.locator(".dashboard-federal-preview").wait_for()
        if width <= 900:
            trigger = page.get_by_role("button", name="Open navigation", exact=True)
            trigger.click()
            drawer = page.get_by_role("dialog", name="Workspace navigation", exact=True)
            assert drawer.is_visible()
            assert page.locator(".forge-main").evaluate("element => element.inert")
            page.keyboard.press("Shift+Tab")
            assert page.evaluate("document.querySelector('#workspace-navigation').contains(document.activeElement)")
            page.keyboard.press("Escape")
            assert page.get_by_role("dialog", name="Workspace navigation", exact=True).count() == 0
            assert trigger.evaluate("element => element === document.activeElement")
            assert not page.locator(".forge-main").evaluate("element => element.inert")
        dashboard = geometry(page)
        assert dashboard["overflow"] <= 2, dashboard
        assert dashboard["heading"] <= 36, dashboard
        assert all(p["height"] < 250 for p in dashboard["panels"]), dashboard
        assert dashboard["surface"], "shared surface token is undefined"
        if theme == "dark":
            assert dashboard["panelColor"] != "rgb(255, 255, 255)", dashboard
            backgrounds = page.locator('.workspace-launch-grid > a').evaluate_all("es=>es.map(e=>getComputedStyle(e).backgroundColor)")
            assert "rgb(255, 255, 255)" not in backgrounds, backgrounds
        page.screenshot(path=str(OUT / f"{engine}-{name}-{theme}-dashboard.png"), full_page=True)
        navigate(page, BASE_URL + "/opportunities/recent-federal-activity", wait_until="networkidle")
        page.get_by_role("heading", name="SAM controlled opportunity", exact=True).wait_for()
        metrics = geometry(page)
        assert metrics["overflow"] <= 2, metrics
        assert metrics["feedInset"] >= 14, metrics
        page.screenshot(path=str(OUT / f"{engine}-{name}-{theme}-feed.png"), full_page=True)
        page.get_by_role("tab", name="USAspending awards", exact=True).click()
        page.get_by_role("heading", name="USAspending controlled award", exact=True).wait_for()
        assert page.get_by_text("SAM controlled opportunity", exact=True).count() == 0

        # Hold the older SAM request until the newer USAspending response has rendered.
        pending = []
        def out_of_order(route):
            kind = parse_qs(urlparse(route.request.url).query)["kind"][0]
            if kind == "opportunities":
                pending.append(route)
            else:
                fulfill(route, feed(kind))
        page.route("**/api/intelligence/recent-federal-activity/**", out_of_order)
        with page.expect_request("**/api/intelligence/recent-federal-activity/?kind=opportunities&*"):
            page.get_by_role("tab", name="SAM.gov opportunities", exact=True).click()
        page.get_by_role("tab", name="USAspending awards", exact=True).click()
        page.get_by_role("heading", name="USAspending controlled award", exact=True).wait_for()
        assert pending, "older request was not held"
        for route in pending:
            fulfill(route, feed("opportunities"))
        page.wait_for_timeout(150)
        assert page.get_by_role("heading", name="USAspending controlled award", exact=True).is_visible()
        assert page.get_by_text("SAM controlled opportunity", exact=True).count() == 0

        # Failed source switch must never retain rows or counts from the prior source.
        page.route("**/api/intelligence/recent-federal-activity/**", lambda r: fulfill(r, {"detail": "Controlled source failure"}, 503))
        page.get_by_role("tab", name="SAM.gov opportunities", exact=True).click()
        page.get_by_role("alert").filter(has_text="Controlled source failure").wait_for()
        assert page.locator(".federal-feed-card").count() == 0
        assert page.get_by_text("1 synchronized record", exact=True).count() == 0
        evidence_key = f"{engine}-{name}-{theme}" if engine == "chromium" and name in ("phone", "desktop") else None
        capture_workflows(page, evidence_key)
        reports_and_company(page, evidence_key)
        pursuit_rooms_and_audit(page, evidence_key)
        sam_award_pages(page, evidence_key)
        if name in ("phone", "desktop"):
            proposal_editing(page, evidence_key)
            room_detail_failures(page, evidence_key)
        settings_and_billing_layout(page, evidence_key, theme)
        assert not errors, errors
        return {"passed": True, "dashboard": dashboard, "feed": metrics}
    except Exception as error:
        page.screenshot(path=str(OUT / f"{engine}-{name}-{theme}-failure.png"), full_page=True)
        return {"passed": False, "error": str(error), "page_errors": errors}
    finally:
        context.close()


def main():
    report = {"scope": "isolated UI fixtures; not live provider validation", "cases": {}}
    smoke = "--smoke" in sys.argv
    with sync_playwright() as p:
        for engine in (("chromium",) if smoke else ("chromium", "firefox", "webkit")):
            browser = getattr(p, engine).launch()
            try:
                for name, width, height in SCENARIOS:
                    for theme in ("light", "dark"):
                        if smoke and (name, theme) not in (("phone", "dark"), ("desktop", "light")):
                            continue
                        key = f"{engine}-{name}-{theme}"
                        result = run_case(browser, engine, name, width, height, theme)
                        report["cases"][key] = result
                        print(f"{'PASS' if result['passed'] else 'FAIL'} {key}: {result.get('error', '')}", flush=True)
            finally:
                browser.close()
    report["passed"] = all(case["passed"] for case in report["cases"].values())
    (OUT / "report.json").write_text(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
