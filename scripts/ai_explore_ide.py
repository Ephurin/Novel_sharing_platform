"""Exploration only (no accept/reject clicks): dumps the AI controls of the Author IDE on the held stack (.ai-explore.json)."""
import json
import os
import re
import sys
import time

from selenium import webdriver
from selenium.webdriver.common.by import By

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
info = json.load(open(os.path.join(HERE, "..", ".ai-explore.json"), encoding="utf-8"))
seed = open(os.path.join(HERE, "..", "backend", "src", "scripts", "seed-sample-stories.ts"), encoding="utf-8").read()
PW = re.search(r"bcrypt\.hash\((['\"])([^'\"]+)\1", seed).group(2)
WEB = info["web"]
step = sys.argv[1] if len(sys.argv) > 1 else "ide"

opts = webdriver.ChromeOptions()
opts.add_argument("--headless=new")
opts.add_argument("--window-size=1440,900")
d = webdriver.Chrome(options=opts)
d.implicitly_wait(3)


def js(code, *a):
    return json.dumps(d.execute_script(code, *a), ensure_ascii=False)[:3500]


def controls(scope="body"):
    return js("return [...document.querySelectorAll(arguments[0]+' button,'+arguments[0]+' a,'+arguments[0]+' textarea,'+arguments[0]+' input,'+arguments[0]+' [role=tab]')]"
              ".filter(e=>e.offsetParent!==null).map(e=>[e.tagName,(e.getAttribute('aria-label')||''),(e.innerText||'').trim().slice(0,28),e.dataset.testid||'',e.disabled||false])", scope)


try:
    d.get(WEB + "/dang-nhap")
    d.find_element(By.CSS_SELECTOR, "input[autocomplete='username']").send_keys("reader03@example.com")
    d.find_element(By.CSS_SELECTOR, "input[type='password']").send_keys(PW)
    d.find_element(By.CSS_SELECTOR, "form button[type='submit']").click()
    time.sleep(3)
    ch2 = info["chapters"]["2"]["chapter_id"]
    if step == "ide":
        d.get(f"{WEB}/sang-tac/viet?novelId={info['novel_id']}&chapterId={ch2}")
        time.sleep(5)
        print("URL", d.current_url)
        print("TEXT", d.find_element(By.TAG_NAME, "body").text[:700].replace("\n", " | "))
        print("CONTROLS", controls())
        d.save_screenshot(os.path.join(HERE, "..", ".explore-ide.png"))
    elif step == "ai":
        d.get(f"{WEB}/sang-tac/viet?novelId={info['novel_id']}&chapterId={ch2}")
        time.sleep(5)
        toggles = [b for b in d.find_elements(By.CSS_SELECTOR, "button") if (b.get_attribute("aria-label") or "") in ("Trợ lý viết", "Trợ lý AI", "Mở trợ lý AI")]
        print("TOGGLES", [t.get_attribute("aria-label") for t in toggles])
        if toggles:
            toggles[0].click()
            time.sleep(1.5)
        print("PANEL", js("const p=document.querySelector('#studio-ai-panel');return p?p.innerText.slice(0,600):null"))
        quick = [b for b in d.find_elements(By.CSS_SELECTOR, "#studio-ai-panel button") if b.text.strip().endswith("Viết tiếp")]
        if quick:
            quick[0].click()
            for _ in range(40):
                time.sleep(1)
                if "Gợi ý từ AI Copilot" in d.find_element(By.TAG_NAME, "body").text:
                    break
        print("AFTER", js("const p=document.querySelector('#studio-ai-panel');return p?p.innerText.slice(0,900):null"))
        print("PANEL CONTROLS", controls("#studio-ai-panel"))
        d.save_screenshot(os.path.join(HERE, "..", ".explore-ai.png"))
    elif step == "brain":
        d.get(f"{WEB}/sang-tac/viet?novelId={info['novel_id']}&chapterId={ch2}")
        time.sleep(5)
        b = d.find_elements(By.CSS_SELECTOR, "[data-testid='btn-story-brain']")
        print("BTN", [x.text for x in b], js("const p=document.querySelector('[data-testid=story-brain-pending]');return p?p.innerText:null"))
        if b:
            b[0].click()
            time.sleep(3)
        print("BRAIN TEXT", js("const m=[...document.querySelectorAll('[role=dialog],aside,.sc-memory-panel,[class*=memory]')].filter(e=>e.offsetParent!==null);return m.map(e=>e.className.toString().slice(0,40)+' :: '+e.innerText.slice(0,900))"))
        print("BRAIN CONTROLS", controls("[role=dialog]"))
        d.save_screenshot(os.path.join(HERE, "..", ".explore-brain.png"))
        bible = [x for x in d.find_elements(By.CSS_SELECTOR, "button") if (x.get_attribute("aria-label") or "") == "Cẩm nang"]
        print("BIBLE BTN", len(bible))
    elif step == "bible":
        d.get(f"{WEB}/sang-tac/viet?novelId={info['novel_id']}&chapterId={ch2}")
        time.sleep(5)
        bible = [x for x in d.find_elements(By.CSS_SELECTOR, "button") if (x.get_attribute("aria-label") or "") == "Cẩm nang"]
        if bible:
            bible[0].click()
            time.sleep(3)
        print("BIBLE", js("const m=document.querySelector('.sc-story-bible-dialog, [role=dialog]');return m?m.innerText.slice(0,1200):null"))
        print("BIBLE CONTROLS", controls("[role=dialog]"))
        d.save_screenshot(os.path.join(HERE, "..", ".explore-bible.png"))
    elif step == "analyze":
        ch3 = info["chapters"]["3"]["chapter_id"]
        d.get(f"{WEB}/sang-tac/viet?novelId={info['novel_id']}&chapterId={ch3}")
        time.sleep(5)
        d.find_element(By.CSS_SELECTOR, "[data-testid='btn-story-brain']").click()
        time.sleep(3)
        btn = [b for b in d.find_elements(By.CSS_SELECTOR, "[role=dialog] button") if b.text.strip() == "Phân tích lại chương đang mở"]
        print("REANALYSE BTN", len(btn))
        if btn:
            d.execute_script("arguments[0].scrollIntoView({block:'center'})", btn[0])
            btn[0].click()
        for _ in range(30):
            time.sleep(2)
            label = d.execute_script("const b=[...document.querySelectorAll('[role=dialog] button')].find(x=>(x.getAttribute('aria-label')||'').startsWith('Chờ duyệt'));return b?b.getAttribute('aria-label'):''")
            if label and not label.startswith("Chờ duyệt: 0 chương chờ duyệt danh tính, 0 đề xuất"):
                break
        print("PENDING LABEL", label)
        toasts = js("return [...document.querySelectorAll('[role=status],[role=alert],.mantine-Notification-root')].filter(e=>e.offsetParent!==null).map(e=>e.innerText.slice(0,160))")
        print("TOASTS", toasts)
        pend = [b for b in d.find_elements(By.CSS_SELECTOR, "[role=dialog] button") if (b.get_attribute("aria-label") or "").startswith("Chờ duyệt")]
        if pend:
            d.execute_script("arguments[0].click()", pend[0])
            time.sleep(2)
        print("PENDING VIEW", js("const m=document.querySelector('[role=dialog]');return m?m.innerText.slice(0,1600):null"))
        print("PENDING CONTROLS", controls("[role=dialog]"))
        d.save_screenshot(os.path.join(HERE, "..", ".explore-analyze.png"))
    elif step in ("import", "import-new"):
        target = info["novel_id"]
        if step == "import-new":
            import uuid
            import psycopg
            target = str(uuid.uuid4())
            with psycopg.connect(f"postgresql://postgres:postgres@localhost:5432/{info['db']}", autocommit=True) as conn:
                author = conn.execute("SELECT user_id FROM users WHERE email='reader03@example.com'").fetchone()[0]
                conn.execute("INSERT INTO novels (novel_id, author_id, title, slug, synopsis, status) VALUES (%s,%s,%s,%s,%s,'DRAFT')",
                             (target, author, "Nhập mới " + target[:6], "nhap-moi-" + target[:8], "Truyện mới để thử nhập bản thảo."))
            print("NEW NOVEL", target)
        d.get(f"{WEB}/sang-tac/tac-pham/{target}/nhap-ban-thao")
        time.sleep(5)
        print("URL", d.current_url)
        print("TEXT", d.find_element(By.TAG_NAME, "body").text[:1500].replace("\n", " | "))
        print("CONTROLS", controls())
        print("FILE INPUTS", js("return [...document.querySelectorAll('input[type=file]')].map(i=>[i.accept,i.multiple,i.id,i.name])"))
        d.save_screenshot(os.path.join(HERE, "..", ".explore-import.png"))
        import tempfile
        path = os.path.join(tempfile.mkdtemp(prefix="ai-import-"), "ban-thao.txt")
        body = ("Chương 4: Rời sa mạc\n\n" + "Tiêu Viêm rời sa mạc Tháp Qua Nhĩ cùng Hải Ba Đông. " * 6 +
                "\n\nChương 5: Ô Thản Thành\n\n" + "Dược Lão dặn Tiêu Viêm giữ kín Dị Hỏa khi vào Ô Thản Thành. " * 6)
        open(path, "w", encoding="utf-8").write(body)
        d.find_element(By.CSS_SELECTOR, "input[type=file]").send_keys(path)
        time.sleep(4)
        print("STEP2 SUMMARY", js("return (document.body.innerText.match(/\\d+ chương được phát hiện[^\\n]*/)||[''])[0]"))
        confirm = [b for b in d.find_elements(By.CSS_SELECTOR, "button") if "Xác nhận" in b.text and "file_download_done" in b.text]
        print("CONFIRM", [c.text.replace("\n", " ") for c in confirm])
        if confirm:
            d.execute_script("arguments[0].scrollIntoView({block:'center'})", confirm[0])
            confirm[0].click()
        for _ in range(40):
            time.sleep(2)
            if d.find_elements(By.CSS_SELECTOR, "[data-testid=import-chapter-review],[data-testid=import-entity-review],[data-testid=import-proposal-summary],[data-testid=import-retry]"):
                break
        print("STEP3 TEXT", d.find_element(By.TAG_NAME, "body").text[:2200].replace("\n", " | "))
        print("STEP3 TESTIDS", js("return [...document.querySelectorAll('[data-testid^=import]')].map(e=>e.dataset.testid+' :: '+e.innerText.slice(0,80))"))
        print("STEP3 BUTTONS", js("return [...document.querySelectorAll('main button')].filter(e=>e.offsetParent!==null).map(e=>e.innerText.trim().slice(0,40)+'|'+(e.dataset.testid||''))"))
        d.save_screenshot(os.path.join(HERE, "..", ".explore-import3.png"))
finally:
    d.quit()
