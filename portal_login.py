"""
Topin / Earlywave portal login — mobile + OTP.

Mirrors the **Assessment Architect** `run_automation` login steps:
  - Mobile via native value setter + input/change events
  - `//button[contains(., 'GET OTP')]`
  - Wait for `//button[contains(., 'Verify')]`
  - OTP fill via the same JS used in Assessment Architect (6× maxlength=1 or fallbacks)
  - `//button[contains(., 'Verify')]` to submit (covers “Verify & Login”)
"""

from __future__ import annotations

import re
import time
from typing import Callable, Optional

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import NoSuchElementException, TimeoutException

LogFn = Callable[[str], None]


def _noop(msg: str) -> None:
    _ = msg


def find_and_click(driver, xpath: str, timeout: float = 15.0) -> bool:
    try:
        el = WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((By.XPATH, xpath)))
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        driver.execute_script("arguments[0].click();", el)
        return True
    except Exception:
        return False


def find_mobile_input(driver, phone_input_css: str):
    """Assessment Architect primary: placeholder contains 'Number'."""
    if (phone_input_css or "").strip():
        try:
            el = driver.find_element(By.CSS_SELECTOR, phone_input_css.strip())
            if el.is_displayed():
                return el
        except NoSuchElementException:
            pass
    for xp in (
        "//input[contains(@placeholder,'Number')]",
        "//input[contains(@placeholder,'number')]",
    ):
        try:
            el = driver.find_element(By.XPATH, xp)
            if el.is_displayed():
                cls = el.get_attribute("class") or ""
                if "otp-input" in cls:
                    continue
                return el
        except NoSuchElementException:
            continue
    for sel in (
        "input[name='phone']",
        "input[name='mobile']",
        "input[type='tel']",
    ):
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                if not el.is_displayed():
                    continue
                if "otp-input" in (el.get_attribute("class") or ""):
                    continue
                al = (el.get_attribute("aria-label") or "").lower()
                if "digit" in al or "verification code" in al:
                    continue
                return el
        except Exception:
            continue
    return None


def set_mobile_js(driver, el, mobile_num: str) -> None:
    """Same pattern as Assessment Architect `run_automation`."""
    driver.execute_script(
        """
        var el = arguments[0], val = arguments[1];
        el.focus();
        var s = Object.getOwnPropertyDescriptor(
            window.HTMLInputElement.prototype, 'value').set;
        s.call(el, val);
        el.dispatchEvent(new Event('input',  { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        """,
        el,
        str(mobile_num),
    )


def fill_otp_assessment_architect_js(driver, otp_code: str) -> int:
    """Returns number of OTP characters applied (Assessment Architect script)."""
    otp = re.sub(r"\D", "", otp_code)[:6]
    if len(otp) != 6:
        return 0
    try:
        filled = driver.execute_script(
            """
            var otp = arguments[0], filled = 0;
            var boxes = document.querySelectorAll('input[maxlength="1"]');
            if (boxes.length >= 6) {
                for (var i = 0; i < 6; i++) {
                    var s = Object.getOwnPropertyDescriptor(
                        window.HTMLInputElement.prototype, 'value').set;
                    s.call(boxes[i], otp[i]);
                    boxes[i].dispatchEvent(new Event('input',  {bubbles:true}));
                    boxes[i].dispatchEvent(new Event('change', {bubbles:true}));
                    boxes[i].dispatchEvent(
                        new KeyboardEvent('keyup', {key:otp[i],bubbles:true}));
                    filled++;
                }
                return filled;
            }
            var sels = ['input[type="text"]','input[type="tel"]','input[type="number"]'];
            for (var s2 = 0; s2 < sels.length && filled < 6; s2++) {
                var inputs = document.querySelectorAll(sels[s2]);
                for (var j = 0; j < inputs.length && filled < otp.length; j++) {
                    if (!inputs[j].offsetParent) continue;
                    var setter = Object.getOwnPropertyDescriptor(
                        window.HTMLInputElement.prototype, 'value').set;
                    setter.call(inputs[j], otp[filled]);
                    inputs[j].dispatchEvent(new Event('input',  {bubbles:true}));
                    inputs[j].dispatchEvent(new Event('change', {bubbles:true}));
                    inputs[j].dispatchEvent(
                        new KeyboardEvent('keyup',{key:otp[filled],bubbles:true}));
                    filled++;
                }
            }
            return filled;
            """,
            otp,
        )
        return int(filled) if filled is not None else 0
    except Exception:
        return 0


def click_verify_portal(driver, wait_seconds: float) -> bool:
    xpaths = (
        "//button[contains(., 'Verify')]",
        "//button[contains(., 'Verify') and contains(., 'Login')]",
        "//span[contains(., 'Verify') and contains(., 'Login')]",
    )
    for xp in xpaths:
        if find_and_click(driver, xp, timeout=wait_seconds):
            return True
    return False


def run_portal_mob_otp_login(
    driver,
    wait: WebDriverWait,
    mobile_num: str,
    otp_code: Optional[str],
    phone_input_css: str,
    otp_wait_manual_seconds: float,
    log: LogFn = _noop,
) -> bool:
    """
    Full portal OTP login after `driver` is already on the login page.
    """
    mobile_num = (mobile_num or "").strip()
    if not mobile_num:
        log("Portal login: empty mobile — skipping.")
        return False

    wait_seconds = float(getattr(wait, "_timeout", None) or 15)

    tel = find_mobile_input(driver, phone_input_css)
    if not tel:
        log("Portal login: mobile input not found (try Phone field CSS).")
        return False

    time.sleep(0.02)
    set_mobile_js(driver, tel, mobile_num)
    time.sleep(0.15)
    log(f"Portal login: set mobile ({len(mobile_num)} digits).")

    if not find_and_click(driver, "//button[contains(., 'GET OTP')]", timeout=wait_seconds):
        try:
            b = driver.find_element(By.CSS_SELECTOR, "[data-testid='getOTPButton'], #getOTPButton")
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", b)
            driver.execute_script("arguments[0].click();", b)
        except Exception:
            log("Portal login: GET OTP click failed.")
            return False
    log("Portal login: clicked GET OTP.")
    time.sleep(0.2)

    try:
        WebDriverWait(driver, wait_seconds).until(
            EC.presence_of_element_located((By.XPATH, "//button[contains(., 'Verify')]"))
        )
    except TimeoutException:
        log("Portal login: Verify button did not appear — check OTP step UI.")
        return False

    otp_clean = re.sub(r"\D", "", (otp_code or "").strip())[:6]
    if len(otp_clean) == 6:
        time.sleep(0.15)
        filled = fill_otp_assessment_architect_js(driver, otp_clean)
        if filled < 6:
            try:
                el = driver.find_element(By.CSS_SELECTOR, "input.otp-input[maxlength='6']")
                if el.is_displayed():
                    set_mobile_js(driver, el, otp_clean)
                    filled = 6
            except NoSuchElementException:
                pass
        if filled >= 6:
            log(f"Portal login: OTP filled via JS ({filled} cells).")
        else:
            log(
                f"Portal login: OTP JS filled {filled}/6 — complete digits in Chrome if needed."
            )
    else:
        log(
            f"Portal login: no 6-digit OTP in app — wait {otp_wait_manual_seconds:.0f}s, "
            "type OTP in Chrome, then Verify will be clicked."
        )
        time.sleep(max(0.0, float(otp_wait_manual_seconds)))

    time.sleep(0.05)
    if not click_verify_portal(driver, wait_seconds):
        log("Portal login: Verify / Verify & Login click failed.")
        return False
    log("Portal login: clicked Verify.")
    time.sleep(0.8)
    return True
