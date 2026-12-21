"""The Interactive Brokers page logic, in a real Chromium, on stand-in pages."""
import json
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "extension"
HOST = "https://www.interactivebrokers.com"
PAGE = "/AccountManagement/AmAuthentication?action=RM_STATEMENTS&service=AM.LOGIN&webaccess=true"
ACCOUNT = "U1234567"
MONTHS = [["September, 2026", "202609"], ["August, 2026", "202608"], ["February, 2024", "202402"]]

# Modelled on PaperPull's stand-in in tests/test_a_statements_list_it_never_read.py:
# the list draws a moment after the page, Run opens the dialog, and the Date
# select shows once Monthly is chosen. Download PDF records what it was asked.
STATEMENTS = """<title>Statements</title>%(notice)s
<h1>Statements <span>%(account)s</span></h1>
<h3>Default Statements</h3>
<div id="list"></div><div id="dlg"></div>
%(other)s
<script>
window.pressed = [];
const MONTHS = %(months)s;
function dialog() {
  document.getElementById('dlg').innerHTML =
    '<div role="dialog" aria-label="Activity Statement">' +
    '<div class="modal-title">Activity Statement</div><form name="statementForm">' +
    '<select id="period"><option>Daily</option><option>Custom Date Range</option>' +
    '<option>Monthly</option><option>Annual</option></select>' +
    '<select id="date" hidden>' + MONTHS.map(m => '<option value="string:' + m[1] + '">' + m[0] + '</option>').join('') + '</select>' +
    '<button type="button" id="pdf">Download PDF</button></form></div>';
  const p = document.getElementById('period'), d = document.getElementById('date');
  p.addEventListener('change', () => { d.hidden = p.value !== 'Monthly'; });
  document.getElementById('pdf').addEventListener('click', () => {
    window.pressed.push(d.value.replace('string:', ''));
    if (window.closesItself) document.getElementById('dlg').innerHTML = '';
  });
}
setTimeout(() => {
  document.getElementById('list').innerHTML =
    '<div class="row"><strong>Monthly Activity Statement</strong> <a href="#" aria-label="Run" id="wrong">x</a></div>' +
    '<div class="row"><strong>Activity Statement</strong> <a href="#" aria-label="Info">i</a> <a href="#" aria-label="Run" id="run">&rarr;</a></div>';
  document.getElementById('run').addEventListener('click', (e) => { e.preventDefault(); window.runs = (window.runs || 0) + 1; dialog(); });
  document.getElementById('wrong').addEventListener('click', (e) => { e.preventDefault(); window.wrongRun = true; });
}, 200);
</script>"""

OTHER_DIALOG = """<div role="dialog" aria-label="MTM Summary"><div class="modal-title">MTM Summary</div>
<form name="mtmForm"><select><option>Daily</option><option>Monthly</option><option>Annual</option></select></form></div>"""


@pytest.fixture(scope="module")
def tab():
    with sync_playwright() as p:
        b = p.chromium.launch()
        t = b.new_page()
        yield t
        b.close()


def load(tab, url, body):
    tab.unroute("**/*")
    tab.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=f"<!doctype html>{body}"))
    tab.goto(url if url.startswith("http") else HOST + url)
    tab.add_script_tag(content=(ROOT / "providers" / "ibkr.page.js").read_text())


def statements(account=ACCOUNT, months=MONTHS, other="", notice=""):
    return STATEMENTS % {"account": account, "months": json.dumps(months), "other": other, "notice": notice}


def read(tab):
    return tab.evaluate("__sweep.readList()")


DOC = "{code: '202608', account: 'U1234567'}"


@pytest.mark.parametrize("url,body", [
    ("/sso/Login", "<p>Sign in</p>"),
    ("/AccountManagement/Expire", "<p>x</p>"),
    ("/AccountManagement/x", "<title>Your Session Has Expired.</title><p>x</p>"),
    ("/portal/", "<input type=password>"),
])
def test_a_sign_in_is_known(tab, url, body):
    load(tab, url, body)
    assert read(tab) == {"state": "signed_out"}


def test_the_expired_page_sends_a_sweeps_own_tab_to_the_real_sign_in_once(tab):
    load(tab, "/AccountManagement/x", "<title>Your Session Has Expired.</title><p>x</p>")
    tab.evaluate("sessionStorage.clear()")
    with tab.expect_navigation():
        assert tab.evaluate("__sweep.readList({walk: true})") == {"state": "signed_out"}
    assert tab.url == HOST + "/sso/Login"
    # Landing on the expired page again within the minute does not send it again.
    load(tab, "/AccountManagement/x", "<title>Your Session Has Expired.</title><p>x</p>")
    assert tab.evaluate("__sweep.readList({walk: true})") == {"state": "signed_out"}
    tab.wait_for_timeout(300)
    assert tab.url.endswith("/AccountManagement/x")


def test_the_expired_page_is_left_alone_in_your_own_tab(tab):
    load(tab, "/AccountManagement/x", "<title>Your Session Has Expired.</title><p>x</p>")
    tab.evaluate("sessionStorage.clear()")
    assert tab.evaluate("__sweep.readList({walk: false})") == {"state": "signed_out"}
    tab.wait_for_timeout(300)
    assert tab.url.endswith("/AccountManagement/x")


def test_the_real_sign_in_page_is_never_left(tab):
    load(tab, "/sso/Login", "<title>Your Session Has Expired.</title><input type=password>")
    tab.evaluate("sessionStorage.clear()")
    assert tab.evaluate("__sweep.readList({walk: true})") == {"state": "signed_out"}
    tab.wait_for_timeout(300)
    assert tab.url == HOST + "/sso/Login"


def test_a_security_check_is_known(tab):
    load(tab, "/sso/Dispatcher", "<p>Open the IBKR notification on your phone</p>")
    assert read(tab) == {"state": "challenge"}


def test_throttling_stops(tab):
    load(tab, "/portal/", "<p>Too many attempts</p>")
    assert read(tab)["state"] == "stopped"


def test_the_portal_in_a_tab_of_yours_asks_to_be_carried_on_in(tab):
    # Signed in, on IBKR's portal: a second sign-in elsewhere would end this
    # one, so the engine takes this tab over rather than open another.
    load(tab, "/portal/", "<h1>Portfolio</h1>")
    assert read(tab)["state"] == "ready"


@pytest.mark.parametrize("host", ["ndcdyn.interactivebrokers.com", "www.interactivebrokers.co.uk"])
def test_the_portal_on_a_regional_server_goes_to_statements_on_that_server(tab, host):
    # After sign-in IBKR moves the tab to a regional server such as ndcdyn.
    # In the sweep's own tab it goes to Statements there, once.
    load(tab, f"https://{host}/portal/?loginType=1#/dashboard", HOME)
    got = tab.evaluate("__sweep.readList({walk: true})")
    assert got == {"state": "walking"}
    tab.wait_for_url(f"https://{host}/AccountManagement/**")
    assert "action=RM_STATEMENTS" in tab.url


PORTAL = "https://cdcdyn.interactivebrokers.com/portal/"
STAMP = "statementSweepToStatements"
WALK = "__sweep.readList({walk: true})"


HOME = "<header><button>Portfolio</button><button>Performance &amp; Reports</button></header><h1>Dashboard</h1>"


def portal(tab, route="#/dashboard", ago=None, body=HOME):
    """The portal at `route`, `ago` ms after the sweep last left for Statements."""
    load(tab, "https://cdcdyn.interactivebrokers.com/blank", "")
    load(tab, PORTAL + route, body)
    tab.evaluate("([k, ago]) => ago === null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, String(Date.now() - ago))", [STAMP, ago])


def test_the_portal_is_left_only_once_it_has_settled(tab):
    # Left the moment it appears, at "#/", IBKR answers Statements with its
    # expired page and signs the person out.
    portal(tab, "#/", body="<p>Loading</p>")
    tab.evaluate(f"window.__done = null; {WALK}.then((r) => {{ window.__done = r; }}); 0")
    tab.wait_for_timeout(1500)
    assert tab.url == PORTAL + "#/" and tab.evaluate("window.__done") is None
    tab.evaluate("(h) => { document.body.innerHTML = h; location.hash = '#/dashboard'; }", HOME)
    tab.wait_for_url("**/AccountManagement/**", timeout=8000)


def later(tab, ms):
    """Moves the page's clock on, so a long wait ends at its next look."""
    tab.evaluate("(ms) => { const now = Date.now.bind(Date); Date.now = () => now() + ms; }", ms)


def test_a_home_page_drawn_at_the_plain_route_is_ready(tab):
    # Live, some servers draw the whole home page and stay at "#/".
    portal(tab, "#/", body=HOME)
    assert tab.evaluate(WALK) == {"state": "walking"}
    tab.wait_for_url("**/AccountManagement/**", timeout=8000)


def test_a_dashboard_route_with_nothing_drawn_is_not_ready(tab):
    portal(tab, body="<p>Loading</p>")
    tab.evaluate(f"{WALK}; 0")
    tab.wait_for_timeout(4500)
    assert tab.url == PORTAL + "#/dashboard"


def test_a_security_dialog_over_a_drawn_home_page_is_a_challenge(tab):
    portal(tab, body=HOME + "<p>" + "Holdings " * 400 + "</p>")
    tab.evaluate(f"window.__done = null; {WALK}.then((r) => {{ window.__done = r; }}); 0")
    tab.wait_for_timeout(500)
    tab.evaluate("document.body.insertAdjacentHTML('beforeend', '<div role=dialog>Verify your identity</div>')")
    tab.wait_for_function("window.__done !== null", timeout=3000)
    assert tab.evaluate("window.__done.state") == "challenge" and tab.url == PORTAL + "#/dashboard"


def test_a_transparent_dialog_asks_nothing(tab):
    portal(tab, body=HOME + "<div style='opacity:0'><div role=dialog>Verify your identity</div></div>" .replace("<div role", "<p>" + "Holdings " * 400 + "</p><div role"))
    assert tab.evaluate(WALK) == {"state": "walking"}


def test_a_menu_still_transparent_is_not_ready(tab):
    portal(tab, body=f"<div id=all style='opacity:0'>{HOME}</div>")
    tab.evaluate(f"{WALK}; 0")
    tab.wait_for_timeout(4000)
    assert tab.url == PORTAL + "#/dashboard"
    tab.evaluate("document.getElementById('all').style.opacity = 1")
    tab.wait_for_url("**/AccountManagement/**", timeout=8000)


def test_a_portal_that_never_settles_is_not_left(tab):
    portal(tab, "#/", body="<p>Loading</p>")
    tab.evaluate(f"window.__done = null; {WALK}.then((r) => {{ window.__done = r; }}); 0")
    tab.wait_for_timeout(300)
    later(tab, 90000)
    tab.wait_for_function("window.__done !== null", timeout=5000)
    got = tab.evaluate("window.__done")
    assert got["state"] == "stopped" and "home page" in got["why"]
    assert tab.url == PORTAL + "#/" and tab.evaluate("(k) => sessionStorage.getItem(k)", STAMP) is None


def test_a_portal_that_goes_back_to_loading_starts_its_settling_again(tab):
    portal(tab)
    tab.evaluate(f"{WALK}; 0")
    tab.wait_for_timeout(1000)
    tab.evaluate("() => { document.body.innerHTML = '<p>Loading</p>'; location.hash = '#/'; }")
    tab.wait_for_timeout(3000)
    assert tab.url == PORTAL + "#/"
    tab.evaluate("(h) => { document.body.innerHTML = h; location.hash = '#/dashboard'; }", HOME)
    tab.wait_for_url("**/AccountManagement/**", timeout=8000)


def test_a_return_to_loading_too_quick_to_see_still_starts_over(tab):
    portal(tab)
    tab.evaluate(f"window.__t0 = Date.now(); {WALK}; 0")
    tab.wait_for_timeout(2000)
    # Away and back within one look.
    tab.evaluate("location.hash = '#/'; location.hash = '#/dashboard'; 0")
    tab.wait_for_timeout(2000)
    assert tab.url == PORTAL + "#/dashboard"
    tab.wait_for_url("**/AccountManagement/**", timeout=8000)


@pytest.mark.parametrize("words,state", [
    ("Open the IBKR notification on your phone", "challenge"), ("Too many attempts", "stopped")])
def test_a_question_asked_while_the_portal_settles_is_not_left(tab, words, state):
    portal(tab)
    tab.evaluate(f"window.__done = null; {WALK}.then((r) => {{ window.__done = r; }}); 0")
    tab.wait_for_timeout(500)
    tab.evaluate("(w) => { document.body.textContent = w; }", words)
    tab.wait_for_function("window.__done !== null", timeout=8000)
    assert tab.evaluate("window.__done.state") == state and tab.url == PORTAL + "#/dashboard"


def test_a_question_on_a_portal_that_never_settles_is_known(tab):
    portal(tab, "#/", body="<p>Loading</p>")
    tab.evaluate(f"window.__done = null; {WALK}.then((r) => {{ window.__done = r; }}); 0")
    tab.wait_for_timeout(300)
    tab.evaluate("document.body.textContent = 'Open the IBKR notification on your phone'")
    later(tab, 90000)
    tab.wait_for_function("window.__done !== null", timeout=5000)
    assert tab.evaluate("window.__done.state") == "challenge"


def test_a_new_sync_in_a_kept_tab_may_go_to_statements_again(tab):
    # The engine first looks at an open tab without walking it.
    portal(tab, ago=90000)
    assert read(tab)["state"] == "ready"
    assert tab.evaluate(WALK) == {"state": "walking"}


def test_statements_once_shown_settles_the_way_there(tab):
    load(tab, "/AccountManagement/x", statements())
    tab.evaluate("(k) => sessionStorage.setItem(k, String(Date.now()))", STAMP)
    assert tab.evaluate(WALK)["state"] == "ok"
    assert tab.evaluate("(k) => sessionStorage.getItem(k)", STAMP) is None


def test_a_statements_page_still_on_its_way_is_waited_for(tab):
    portal(tab, ago=2000)
    assert tab.evaluate(WALK) == {"state": "walking"}
    assert tab.url == PORTAL + "#/dashboard"


@pytest.mark.parametrize("ago", [45000, 90000, 20 * 60000])
def test_a_statements_page_that_never_comes_stops_and_is_not_tried_again(tab, ago):
    portal(tab, ago=ago)
    got = tab.evaluate(WALK)
    assert got["state"] == "stopped" and "did not open Statements" in got["why"]


def test_signing_in_again_lets_it_go_to_statements_again(tab):
    portal(tab, ago=45000)
    load(tab, "https://cdcdyn.interactivebrokers.com/sso/Login", "<input type=password>")
    assert tab.evaluate(WALK) == {"state": "signed_out"}
    load(tab, PORTAL + "#/dashboard", HOME)
    assert tab.evaluate(WALK) == {"state": "walking"}
    tab.wait_for_url("**/AccountManagement/**")


def test_two_reads_of_a_settling_portal_never_stop_the_site(tab):
    # A route change can make the engine read the page again while the first
    # read still waits for the portal.
    portal(tab, "#/", body="<p>Loading</p>")
    tab.evaluate(f"window.__got = []; for (let i = 0; i < 2; i++) {WALK}.then((r) => window.__got.push(r.state)); 0")
    tab.evaluate("""() => { const s = Storage.prototype.setItem; window.__sets = 0;
      Storage.prototype.setItem = function (k, v) { if (k === 'statementSweepToStatements') window.__sets += 1; sessionStorage_log(window.__sets); return s.call(this, k, v); };
      window.sessionStorage_log = (n) => s.call(sessionStorage, 'sets', String(n)); }""")
    tab.evaluate("(h) => { document.body.innerHTML = h; location.hash = '#/dashboard'; }", HOME)
    tab.wait_for_url("**/AccountManagement/**", timeout=8000)
    assert tab.evaluate("sessionStorage.getItem('sets')") == "1"


def test_a_host_that_only_ends_like_ibkr_is_not_it(tab):
    load(tab, "https://interactivebrokers.com.example.test/portal/", "<h1>Portfolio</h1>")
    assert read(tab) == {"state": "no_list"}


def test_a_good_list_with_month_end_dates(tab):
    load(tab, PAGE, statements())
    got = read(tab)
    assert got["state"] == "ok"
    assert all(d.pop("nameMustMatch") for d in got["docs"])
    assert got["docs"] == [
        {"id": "U1234567-202609", "date": "2026-09-30", "title": "Activity Statement 4567", "method": "click", "account": ACCOUNT, "code": "202609"},
        {"id": "U1234567-202608", "date": "2026-08-31", "title": "Activity Statement 4567", "method": "click", "account": ACCOUNT, "code": "202608"},
        {"id": "U1234567-202402", "date": "2024-02-29", "title": "Activity Statement 4567", "method": "click", "account": ACCOUNT, "code": "202402"},
    ]
    assert tab.evaluate("window.wrongRun") in (None, False)
    assert tab.evaluate("window.pressed") == []


def test_reading_twice_uses_the_dialog_it_opened(tab):
    load(tab, PAGE, statements())
    assert read(tab)["state"] == "ok"
    assert read(tab)["state"] == "ok"
    assert tab.evaluate("window.runs") == 1


def test_an_account_on_the_page_is_required(tab):
    load(tab, PAGE, statements(account="(no number)"))
    got = read(tab)
    assert got["state"] == "stopped" and "account" in got["why"]
    assert tab.evaluate("window.runs") in (None, 0)


def test_a_notice_above_the_heading_does_not_hide_the_account(tab):
    load(tab, PAGE, statements(notice="<p>" + ("Notice words. " * 200) + "</p>"))
    assert read(tab)["docs"][0]["account"] == ACCOUNT


def test_another_statements_dialog_is_not_used(tab):
    load(tab, PAGE, statements(other=OTHER_DIALOG))
    got = read(tab)
    assert got["state"] == "stopped" and "dialog" in got["why"]
    assert tab.evaluate("window.runs") in (None, 0)


def test_a_month_that_cannot_be_read_stops(tab):
    months = MONTHS + [["Sometime, 2020", "202001"]]
    load(tab, PAGE, statements(months=months))
    got = read(tab)
    assert got["state"] == "stopped" and len(got["docs"]) == 3


def test_a_label_and_value_that_disagree_stop(tab):
    load(tab, PAGE, statements(months=[["September, 2026", "202608"], ["August, 2026", "202608"], ["July, 2026", "202607"]]))
    got = read(tab)
    assert got["state"] == "stopped"
    # The month that disagrees is left out, and the others are not cut short.
    assert [d["code"] for d in got["docs"]] == ["202608", "202607"]


MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


def every_month(first_year, last_year, last_month=12):
    out = []
    for year in range(last_year, first_year - 1, -1):
        for month in range(12 if year < last_year else last_month, 0, -1):
            out.append([f"{MONTH_NAMES[month - 1]}, {year}", f"{year}{month:02d}"])
    return out


def test_every_month_back_to_the_first_is_listed(tab):
    # PaperPull reads the whole Date select under Monthly, back to the month
    # the account opened, and so does this: ten years and nine months here.
    months = every_month(2016, 2026, last_month=9)
    load(tab, PAGE, statements(months=months))
    got = read(tab)
    assert got["state"] == "ok"
    codes = [d["code"] for d in got["docs"]]
    assert len(codes) == len(months) == 129
    assert codes[0] == "202609" and codes[-1] == "201601"
    assert {d["date"][:4] for d in got["docs"]} == {str(y) for y in range(2016, 2027)}


def test_a_month_that_cannot_be_read_in_the_middle_does_not_cut_the_older_ones(tab):
    # The dialog is known by its first three options being months, as in
    # PaperPull, so the odd one sits after them.
    months = MONTHS + [["Sometime, 2020", "202001"], ["January, 2024", "202401"]]
    load(tab, PAGE, statements(months=months))
    got = read(tab)
    assert got["state"] == "stopped" and "left out" in got["why"]
    assert [d["code"] for d in got["docs"]] == ["202609", "202608", "202402", "202401"]


def test_ids_are_stable_unique_and_the_same_whether_or_not_it_may_walk(tab):
    months = every_month(2024, 2026, last_month=9)
    load(tab, PAGE, statements(months=months))
    first = tab.evaluate("__sweep.readList({ walk: true })")
    load(tab, PAGE, statements(months=months))
    second = tab.evaluate("__sweep.readList({ walk: false })")
    ids = [d["id"] for d in first["docs"]]
    assert ids == [d["id"] for d in second["docs"]]
    assert len(set(ids)) == len(ids) == len(months)
    assert all(i == f"{ACCOUNT}-{m[1]}" for i, m in zip(ids, months))
    assert "more" not in first and "more" not in second


def name_passes(tab, doc, name):
    return tab.evaluate("([src, name]) => new RegExp(src).test(name)", [doc["nameMustMatch"], name])


@pytest.mark.parametrize("name,passes", [
    ("U1234567_202608_202608.pdf", True),
    ("u1234567_202608_202608.PDF", True),
    ("/Users/someone/Downloads/U1234567_202608_202608.pdf", True),
    # PaperPull's checks say nothing of a name in another shape.
    ("ActivityStatement.pdf", True),
    ("U1234567_202608.pdf", True),
    ("", True),
    ("U1234567_202607_202607.pdf", False),
    ("U1234567_202607_202608.pdf", False),
    ("U1234567_202608_202609.pdf", False),
    ("Statement_202607_202607.pdf", False),
    ("/Users/someone/Downloads/U1234567_202607_202607.pdf", False),
    ("U7654321_202608_202608.pdf", False),
    ("U12345678_202608_202608.pdf", False),
    ("DU1234567_202608_202608.pdf", False),
    ("C:\\Downloads\\U7654321_202608_202608.pdf", False),
])
def test_a_file_must_not_name_another_month_or_account(tab, name, passes):
    load(tab, PAGE, statements())
    doc = next(d for d in read(tab)["docs"] if d["code"] == "202608")
    assert name_passes(tab, doc, name) is passes


def test_each_month_carries_its_own_name_rule(tab):
    load(tab, PAGE, statements())
    docs = {d["code"]: d for d in read(tab)["docs"]}
    assert name_passes(tab, docs["202609"], "U1234567_202609_202609.pdf")
    assert not name_passes(tab, docs["202609"], "U1234567_202608_202608.pdf")


def test_the_click_asks_for_the_month_named(tab):
    load(tab, PAGE, statements())
    read(tab)
    assert tab.evaluate(f"__sweep.clickDoc({DOC})") == {"ok": True}
    assert tab.evaluate("window.pressed") == ["202608"]


def test_the_dialog_is_opened_again_when_it_closed_itself(tab):
    load(tab, PAGE, statements())
    read(tab)
    tab.evaluate("window.closesItself = true")
    tab.evaluate(f"__sweep.clickDoc({DOC})")
    assert tab.evaluate("document.getElementById('date')") is None
    assert tab.evaluate(f"__sweep.clickDoc({{code: '202609', account: '{ACCOUNT}'}})")["ok"] is True
    assert tab.evaluate("window.pressed") == ["202608", "202609"]
    assert tab.evaluate("window.runs") == 2


def test_a_button_under_something_else_is_not_pressed(tab):
    load(tab, PAGE, statements())
    read(tab)
    tab.evaluate("""() => {
      const cover = document.createElement('div');
      cover.style.cssText = 'position:fixed;inset:0;background:white;z-index:9999';
      document.body.appendChild(cover);
    }""")
    got = tab.evaluate(f"__sweep.clickDoc({DOC})")
    assert got["ok"] is False and "covering" in got["why"]
    assert tab.evaluate("window.pressed") == []


def test_another_account_on_the_page_is_not_pressed_for(tab):
    load(tab, PAGE, statements())
    read(tab)
    got = tab.evaluate("__sweep.clickDoc({code: '202608', account: 'U7654321'})")
    assert got["ok"] is False and tab.evaluate("window.pressed") == []


@pytest.mark.parametrize("doc", ["{code: '../x', account: 'U1234567'}", "{code: '202613', account: 'U1234567'}", "{code: '202608'}", "null"])
def test_a_bad_month_is_refused(tab, doc):
    load(tab, PAGE, statements())
    read(tab)
    assert tab.evaluate(f"__sweep.clickDoc({doc})")["ok"] is False
    assert tab.evaluate("window.pressed") == []


def test_the_live_period_choices_without_annual_still_open_monthly(tab):
    # Live (an account under a year old): Daily, Custom Date Range, Monthly,
    # Month to Date, Year to Date. No Annual.
    live = statements().replace("<option>Monthly</option><option>Annual</option>",
                                "<option>Monthly</option><option>Month to Date</option><option>Year to Date</option>")
    load(tab, PAGE, live)
    got = read(tab)
    assert got["state"] == "ok" and [d["code"] for d in got["docs"]] == ["202609", "202608", "202402"]


def test_an_activity_statement_dialog_ibkr_reopened_is_used(tab):
    # Live: IBKR reopens the last dialog it showed when Statements loads, and
    # it covers the row. Its title says it is the Activity Statement's own.
    load(tab, PAGE, statements())
    tab.evaluate("dialog()")
    got = read(tab)
    assert got["state"] == "ok" and [d["code"] for d in got["docs"]] == ["202609", "202608", "202402"]
    assert tab.evaluate("window.runs || 0") == 0

