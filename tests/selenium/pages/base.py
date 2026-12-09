"""Shared behaviour of every page object: navigation, explicit waits, buttons by visible label, toasts."""

from typing import Any, Callable, List, Optional

from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait


class BasePage:
    PATH = "/"

    def __init__(self, driver: WebDriver, web_url: str):
        self.driver = driver
        self.web = web_url

    # navigation ------------------------------------------------------------------------------------------------------
    def open(self, path: Optional[str] = None) -> "BasePage":
        self.driver.get(self.web + (path or self.PATH))
        return self

    def path(self) -> str:
        return self.driver.execute_script("return location.pathname + location.search")

    def wait_path(self, path: str, timeout: float = 15) -> None:
        self.wait(lambda d: d.execute_script("return location.pathname") == path, timeout, f"đường dẫn {path}")

    def wait_path_startswith(self, prefix: str, timeout: float = 15) -> None:
        self.wait(lambda d: self.path().startswith(prefix), timeout, f"đường dẫn bắt đầu bằng {prefix}")

    # waits -----------------------------------------------------------------------------------------------------------
    def wait(self, condition: Callable[[WebDriver], Any], timeout: float = 15, what: str = "") -> Any:
        def safe(driver: WebDriver) -> Any:
            try:
                return condition(driver)
            except StaleElementReferenceException:
                return False
        try:
            return WebDriverWait(self.driver, timeout, poll_frequency=0.25).until(safe)
        except TimeoutException as error:
            raise AssertionError(f"Hết {timeout:.0f} giây vẫn chưa thấy: {what}") from error

    def body(self) -> str:
        return self.driver.find_element(By.TAG_NAME, "body").text

    def wait_text(self, text: str, timeout: float = 15) -> None:
        self.wait(lambda d: text in self.body(), timeout, f'chữ "{text}" trên trang')

    def element(self, css: str, timeout: float = 15, what: str = "") -> WebElement:
        return self.wait(lambda d: next((e for e in d.find_elements(By.CSS_SELECTOR, css) if e.is_displayed()), False),
                         timeout, what or css)

    def exists(self, css: str) -> bool:
        return any(e.is_displayed() for e in self.driver.find_elements(By.CSS_SELECTOR, css))

    # controls --------------------------------------------------------------------------------------------------------
    def button(self, label: str, scope: str = "body", exact: bool = False, enabled: bool = True, timeout: float = 10) -> WebElement:
        def find(driver: WebDriver) -> Any:
            for element in driver.find_elements(By.CSS_SELECTOR, f"{scope} button, {scope} a"):
                text = element.text.strip()
                if element.is_displayed() and (text == label if exact else label in text) and (element.is_enabled() or not enabled):
                    return element
            return False
        return self.wait(find, timeout, f'nút "{label}"')

    def click(self, label: str, scope: str = "body", exact: bool = False) -> None:
        element = self.button(label, scope, exact)
        self.scroll_to(element)
        element.click()

    def scroll_to(self, element: WebElement) -> None:
        self.driver.execute_script("arguments[0].scrollIntoView({block:'center'})", element)

    def type_into(self, element: WebElement, text: str, clear: bool = True) -> None:
        if clear:
            element.clear()
        element.send_keys(text)

    def clear_toasts(self, timeout: float = 8) -> None:
        """Closes visible toasts (they can sit on top of buttons near the bottom-right corner) and waits until none is left."""
        self.driver.execute_script(
            "document.querySelectorAll('.sc-toast button, .mantine-Notification-root button').forEach(b=>{try{b.click()}catch(e){}})")
        try:
            WebDriverWait(self.driver, timeout, poll_frequency=0.25).until(
                lambda d: not any(t.is_displayed() for t in d.find_elements(By.CSS_SELECTOR, ".sc-toast")))
        except TimeoutException:
            pass

    def toasts(self) -> List[str]:
        return self.driver.execute_script(
            "return [...document.querySelectorAll('.mantine-Notification-root,[role=status],[role=alert]')]"
            ".filter(e=>e.offsetParent!==null).map(e=>e.innerText.trim()).filter(Boolean)")

    # session ---------------------------------------------------------------------------------------------------------
    def role(self) -> str:
        return self.driver.execute_script(
            "const m=document.querySelector('[data-testid=\"shell-session\"]');return m?(m.dataset.userRole||''):''")
