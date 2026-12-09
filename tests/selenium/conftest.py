"""
pytest fixtures for the Selenium UI suite.

One pytest session = one browser (--browser chrome|edge) = one disposable stack (scripts/e2e_isolated_stack.py): its own
PostgreSQL/MongoDB databases and ports, migrated and seeded, API + production web build. The shared development database
is only fingerprinted (before/after must match) and the disposable databases are dropped at the end of the session.

Registration mail goes to the local Mailpit (docker compose --profile dev-mail up -d mailpit); payments use the mock
gateway. The demo password comes from EPHURIN_E2E_DEMO_PASSWORD and is never written to the reports.

Every test gets a fresh browser, a screenshot of its last screen (attached to pytest-html and Allure) and one entry in
<evidence-dir>/selenium-evidence.json with its steps, expected and actual result.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import allure
import psycopg
import pytest
from selenium import webdriver

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))
sys.path.insert(0, HERE)

from e2e_isolated_stack import IsolatedStack, RefusedError, config_from_env, diff_fingerprints, fingerprint_shared  # noqa: E402

from pages.auth import LoginPage  # noqa: E402
from support import AUTHOR, CURRENT, FILTER_WORD, NOVEL_SLUG, RUN  # noqa: E402

PORTS = {"chrome": (4350, 5350), "edge": (4351, 5351)}


# ---- options ------------------------------------------------------------------------------------------------------------
def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--browser", default="chrome", choices=sorted(PORTS), help="chrome or edge")
    parser.addoption("--headed", action="store_true", help="show the browser window")
    parser.addoption("--evidence-dir", default=None, help="where screenshots and selenium-evidence.json go")
    parser.addoption("--mailpit-url", default=os.environ.get("EPHURIN_E2E_MAILPIT_URL", "http://127.0.0.1:8026"))
    parser.addoption("--ai-stack", action="store_true",
                     help="also start the ai-service (scripts/ai_test_lib.AiStack, fake LLM) for the AI UI tests")


@pytest.hookimpl(trylast=True)
def pytest_configure(config: pytest.Config) -> None:
    evidence = config.getoption("--evidence-dir") or os.path.join(REPO_ROOT, ".data", "selenium", config.getoption("--browser"))
    os.makedirs(os.path.join(evidence, "screenshots"), exist_ok=True)
    RUN.update({"browser_option": config.getoption("--browser"), "evidence_dir": os.path.abspath(evidence),
                "started": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")})
    try:  # keep machine details (paths, Python packages, env) out of the HTML report
        from pytest_metadata.plugin import metadata_key
        metadata = config.stash[metadata_key]
        metadata.clear()
        metadata.update({"Trình duyệt": config.getoption("--browser"), "Bộ test": "tests/selenium (pytest + Page Object Model)",
                         "Dữ liệu": "DB tạm ephurin_test_* (tạo và xoá trong phiên chạy)"})
    except Exception:
        pass


# ---- fixtures -----------------------------------------------------------------------------------------------------------
class App:
    def __init__(self, stack: IsolatedStack, password: str, mailpit: str, fixture: Dict[str, str]):
        self.stack, self.password, self.mailpit, self.fixture = stack, password, mailpit, fixture
        self.web = stack.web_url

    def sql(self, query: str, params: tuple = ()) -> List[tuple]:
        with psycopg.connect(self.stack.pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                return cur.fetchall() if cur.description else []


def git(args: str) -> str:
    exe = os.environ.get("GIT_EXECUTABLE") or shutil.which("git") or "git"
    return subprocess.run(f'"{exe}" {args}', shell=True, capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip()


def resolve_fixture(pg_url: str) -> Dict[str, str]:
    with psycopg.connect(pg_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT c.chapter_number, c.slug, c.is_vip, c.price_coins FROM chapters c JOIN novels n ON n.novel_id = c.novel_id "
                        "WHERE n.slug = %s AND c.status = 'PUBLISHED' ORDER BY c.chapter_number", (NOVEL_SLUG,))
            chapters = cur.fetchall()
            cur.execute("SELECT public_key FROM users WHERE email = %s", (AUTHOR,))
            author_key = cur.fetchone()[0]
            # Test precondition shared with the SRS acceptance suite: one keyword rule so flagged content goes to moderation.
            cur.execute("INSERT INTO content_filter_rules (name, pattern, category, severity) VALUES ('Selenium UI suite', %s, 'TEST', 'HIGH')",
                        (FILTER_WORD,))
        conn.commit()
    by_number = {row[0]: row for row in chapters}
    vip = next(row for row in chapters if row[2])
    novel = f"/truyen/{NOVEL_SLUG}"
    paths = {f"chapter{n}": f"{novel}/chuong/{by_number[n][1]}" for n in (1, 2, 3, 4) if n in by_number and not by_number[n][2]}
    return {"novel": novel, **paths, "vip": f"{novel}/chuong/{vip[1]}", "vip_number": str(vip[0]), "vip_price": str(vip[3]),
            "author": f"/tac-gia/{author_key}"}


@pytest.fixture(scope="session")
def app(pytestconfig: pytest.Config):
    browser = pytestconfig.getoption("--browser")
    password = os.environ.get("EPHURIN_E2E_DEMO_PASSWORD")
    if not password:
        pytest.exit("REFUSED: missing EPHURIN_E2E_DEMO_PASSWORD. Nothing was written.", returncode=3)
    backend_port, web_port = PORTS[browser]
    if pytestconfig.getoption("--ai-stack"):
        from ai_test_lib import AiStack  # own ports (4361+/5361+/8361+), guarded ephurin_test_* databases, fake LLM
        stack = AiStack(f"sel{browser}ai", log=lambda message: print(scrub(message)))
    else:
        stack = IsolatedStack(config_from_env(f"selenium{browser}", default_backend_port=backend_port, default_web_port=web_port),
                              log=lambda message: print(scrub(message)))  # stack logs end up in the HTML/Allure reports
    try:
        stack.preflight()
    except RefusedError as error:
        pytest.exit(f"REFUSED: {error}. Nothing was written.", returncode=3)
    os.environ["SMTP_URL"] = os.environ.get("EPHURIN_E2E_SMTP_URL", "smtp://localhost:1026")
    os.environ["SMTP_FROM"] = "StoryCraft <no-reply@storycraft.test>"
    os.environ["PAYMENT_GATEWAY"] = "mock"
    RUN.update({"tested_code_sha": git("rev-parse HEAD"), "branch": git("rev-parse --abbrev-ref HEAD"),
                "working_tree_dirty": bool(git("status --porcelain --untracked-files=no")), "disposable_database": stack.config.db_name})
    before = fingerprint_shared()
    RUN["shared_fingerprint_before"] = before["sha256"]
    try:
        stack.start()
        RUN["stack_steps"] = stack.steps
        fixture = resolve_fixture(stack.pg_url)
        RUN["fixture"] = fixture
        yield App(stack, password, pytestconfig.getoption("--mailpit-url"), fixture)
    finally:
        stack.stop()
        after = fingerprint_shared()
        RUN.update({"teardown_ok": stack.teardown_ok, "db_ownership": stack.ownership, "shared_fingerprint_after": after["sha256"],
                    "shared_changes": diff_fingerprints(before, after)})


def make_driver(browser: str, headed: bool, mobile: bool = False) -> webdriver.Remote:
    options = webdriver.EdgeOptions() if browser == "edge" else webdriver.ChromeOptions()
    if not headed:
        options.add_argument("--headless=new")
    options.add_argument("--lang=vi-VN")
    options.add_argument("--window-size=1440,900")
    if mobile:
        options.add_experimental_option("mobileEmulation", {"deviceMetrics": {"width": 390, "height": 844, "pixelRatio": 3.0,
                                                                              "mobile": True, "touch": True},
                                                            "userAgent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                                                                         "(KHTML, like Gecko) Chrome/158.0 Mobile Safari/537.36"})
    driver = webdriver.Edge(options=options) if browser == "edge" else webdriver.Chrome(options=options)
    if not mobile:
        driver.set_window_size(1440, 900)
    caps = driver.capabilities
    RUN.setdefault("browser", {"name": caps.get("browserName"), "version": caps.get("browserVersion"),
                               "driver": ((caps.get("msedge") or caps.get("chrome") or {}).get("msedgedriverVersion")
                                          or (caps.get("chrome") or {}).get("chromedriverVersion") or "").split(" ")[0],
                               "headless": not headed, "window": "1440x900"})
    return driver


@pytest.fixture
def driver(app: App, pytestconfig: pytest.Config):
    drv = make_driver(pytestconfig.getoption("--browser"), pytestconfig.getoption("--headed"))
    yield drv
    drv.quit()


@pytest.fixture
def mobile_driver(app: App, pytestconfig: pytest.Config):
    drv = make_driver(pytestconfig.getoption("--browser"), pytestconfig.getoption("--headed"), mobile=True)
    yield drv
    drv.quit()


@pytest.fixture
def login(app: App):
    """login(driver, email) signs in through the rendered form with the demo password."""
    def sign_in(drv, email: str) -> None:
        LoginPage(drv, app.web).login(email, app.password)
        LoginPage(drv, app.web).wait(lambda d: d.execute_script("return location.pathname") != "/dang-nhap", 15, "rời trang đăng nhập")
    return sign_in


# ---- per-test evidence --------------------------------------------------------------------------------------------------
def pytest_runtest_setup(item: pytest.Item) -> None:
    CURRENT.clear()
    CURRENT["started"] = time.time()


def pytest_runtest_call(item: pytest.Item) -> None:
    CURRENT["started"] = time.time()  # test time without stack start-up and browser launch


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()
    if report.when == "setup" and report.passed:
        return
    if report.when == "teardown":
        return
    marker = item.get_closest_marker("tc")
    tc, title, role = marker.args if marker else (item.name, item.name, "")
    drv = item.funcargs.get("driver") or item.funcargs.get("mobile_driver")
    shot = None
    if drv is not None:
        index = len(RUN["results"]) + 1
        shot = f"{index:02d}-{tc}.png"
        path = os.path.join(RUN["evidence_dir"], "screenshots", shot)
        try:
            time.sleep(0.4)
            drv.save_screenshot(path)
            allure.attach.file(path, name="Ảnh màn hình cuối", attachment_type=allure.attachment_type.PNG)
            try:
                import pytest_html
                report.extras = getattr(report, "extras", []) + [pytest_html.extras.image(f"screenshots/{shot}")]
            except Exception:
                pass
        except Exception as error:  # screenshot problems never hide the test result
            shot = f"(không chụp được: {type(error).__name__})"
    password = os.environ.get("EPHURIN_E2E_DEMO_PASSWORD") or "\0"
    error_text = ""
    if report.failed:
        error_text = (str(call.excinfo.value) if call.excinfo else report.longreprtext).splitlines()[0][:400] if (call.excinfo or report.longreprtext) else ""
    RUN["results"].append({
        "tc": tc, "title": title, "role": role, "test": item.nodeid.split("::")[-1], "file": item.nodeid.split("::")[0],
        "steps": list(CURRENT.get("steps", [])), "expected": CURRENT.get("expected", ""),
        "actual": (CURRENT.get("actual", "") if report.passed else f"LỖI: {error_text}").replace(password, "***"),
        "result": "PASS" if report.passed else ("ERROR" if report.when == "setup" else "FAIL"),
        "seconds": round(time.time() - CURRENT.get("started", time.time()), 1), "screenshot": shot,
    })


def scrub(value: Any) -> Any:
    password = os.environ.get("EPHURIN_E2E_DEMO_PASSWORD") or "\0"
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, str):
        return value.replace(password, "***").replace(REPO_ROOT, "<repo>").replace(os.path.expanduser("~"), "~")
    return value


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    results = RUN["results"]
    failed = sum(r["result"] != "PASS" for r in results)
    RUN.update({"gate": "SELENIUM-UI-SUITE", "finished": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "checks_total": len(results), "checks_failed": failed, "pytest_exit": int(exitstatus)})
    import selenium
    RUN["selenium"] = selenium.__version__
    RUN["pytest"] = pytest.__version__
    RUN["verdict"] = "PASS" if results and not failed and RUN.get("teardown_ok") and not RUN.get("shared_changes") else "FAIL"
    evidence_dir = RUN["evidence_dir"]
    data = scrub({key: value for key, value in RUN.items() if key != "evidence_dir"})
    with open(os.path.join(evidence_dir, "selenium-evidence.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False, default=str)
    print(f"\nSelenium {RUN.get('browser_option')}: {len(results) - failed}/{len(results)} PASS; teardown_ok={RUN.get('teardown_ok')}; "
          f"shared_changes={RUN.get('shared_changes') or 'none'}; VERDICT={RUN['verdict']}")
