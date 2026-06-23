"""Selenium steps for internal Earlywave-style SQL assessment pages."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Optional

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from webdriver_manager.chrome import ChromeDriverManager


LogFn = Callable[[str], None]


def _noop_log(msg: str) -> None:
    _ = msg


def safe_clear_send(el, text: str) -> None:
    try:
        el.clear()
    except Exception:
        pass
    try:
        el.send_keys(Keys.CONTROL + "a")
        el.send_keys(Keys.DELETE)
    except Exception:
        pass
    el.send_keys(str(text))


def try_login(driver, wait: WebDriverWait, username: str, password: str, log: LogFn) -> bool:
    if not (username and password):
        log("No username/password — complete login manually if needed.")
        return False
    user_el = None
    for sel in ("input[name='username']", "#id_username", "input[type='email']", "input[name='email']"):
        try:
            user_el = WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.CSS_SELECTOR, sel)))
            if user_el:
                break
        except TimeoutException:
            continue
    pass_el = None
    for sel in ("input[name='password']", "#id_password", "input[type='password']"):
        try:
            pass_el = driver.find_element(By.CSS_SELECTOR, sel)
            if pass_el:
                break
        except NoSuchElementException:
            continue
    if not user_el or not pass_el:
        log("Could not find login fields — log in manually in the browser.")
        return False
    safe_clear_send(user_el, username)
    safe_clear_send(pass_el, password)
    clicked = False
    for sel in ("button[type='submit']", "input[type='submit']"):
        try:
            btn = driver.find_element(By.CSS_SELECTOR, sel)
            if btn.is_displayed():
                driver.execute_script("arguments[0].click();", btn)
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        try:
            pass_el.send_keys(Keys.RETURN)
        except Exception:
            pass
    time.sleep(1.0)
    return True


def js_click(driver, el) -> None:
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    time.sleep(0.05)
    driver.execute_script("arguments[0].click();", el)


def try_otp_login(
    driver,
    wait: WebDriverWait,
    phone: str,
    otp_code: Optional[str],
    otp_wait_manual_seconds: float,
    phone_input_css: str,
    log: LogFn,
) -> bool:
    """
    Portal mobile + OTP — matches Assessment Architect `run_automation` login
    (placeholder Number, GET OTP, Verify wait, JS OTP fill, Verify click).
    """
    from portal_login import run_portal_mob_otp_login

    if not (phone or "").strip():
        log("OTP flow: empty phone — skipping.")
        return False
    return run_portal_mob_otp_login(
        driver,
        wait,
        phone.strip(),
        otp_code,
        phone_input_css,
        otp_wait_manual_seconds,
        log,
    )

def click_resume_or_start_section_lens(
    driver, wait: WebDriverWait, log: LogFn, timeout: int = 25
) -> tuple[bool, str]:
    short = min(int(timeout), 12)

    for label, key in (("Resume Section", "resume"), ("Start Section", "start")):
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, "button[lens-role='button']"):
                try:
                    if el.is_displayed() and el.is_enabled():
                        if label.lower() in (el.text or "").lower():
                            js_click(driver, el)
                            log(f"Clicked {label} (lens-role button)")
                            return True, key
                except Exception:
                    continue
        except Exception:
            pass

        xp = f"//button[./div[contains(normalize-space(.),'{label}')]]"
        try:
            el = WebDriverWait(driver, short).until(
                EC.element_to_be_clickable((By.XPATH, xp))
            )
            js_click(driver, el)
            log(f"Clicked {label} (inner div XPath)")
            return True, key
        except TimeoutException:
            pass

        el = _first_visible_clickable_button(driver, label, float(short))
        if el:
            js_click(driver, el)
            log(f"Clicked {label} (text scan fallback)")
            return True, key

        short = 8

    log("Timeout: neither Resume Section nor Start Section (lens) found")
    return False, ""
def _first_visible_clickable_button(driver, span_substring: str, timeout: float = 25.0):
    deadline = time.time() + timeout
    sub = span_substring
    while time.time() < deadline:
        try:
            buttons = driver.find_elements(By.TAG_NAME, "button")
            for b in buttons:
                try:
                    if not b.is_displayed():
                        continue
                    txt = (b.text or "").strip()
                    if sub.lower() in txt.lower():
                        return b
                    for sp in b.find_elements(By.TAG_NAME, "span"):
                        st = (sp.text or "").strip()
                        if sub.lower() in st.lower():
                            return b
                except Exception:
                    continue
        except Exception:
            pass
        time.sleep(0.2)
    return None


def click_button_by_span_text(driver, wait: WebDriverWait, text: str, log: LogFn, timeout: int = 25) -> bool:
    el = _first_visible_clickable_button(driver, text, float(timeout))
    if el:
        js_click(driver, el)
        log(f"Clicked button containing: {text!r}")
        return True
    log(f"No visible button found containing: {text!r}")
    return False


def click_start_section_text(driver, wait: WebDriverWait, log: LogFn) -> bool:
    xp = (
        "//div[contains(@class,'text-sm') and contains(@class,'font-medium')]"
        "[contains(normalize-space(.),'Start Section')]"
    )
    try:
        el = WebDriverWait(driver, 25).until(EC.element_to_be_clickable((By.XPATH, xp)))
        js_click(driver, el)
        log("Clicked Start Section (div text)")
        return True
    except TimeoutException:
        log("Timeout: Start Section div not found")
        return False


def click_start_or_resume_section_text(driver, wait: WebDriverWait, log: LogFn) -> bool:
    """
    **Resume Section** div if present, otherwise **Start Section** div (same layout as
    :func:`click_start_section_text`).
    """
    for label in ("Resume Section", "Start Section"):
        xp = (
            "//div[contains(@class,'text-sm') and contains(@class,'font-medium')]"
            f"[contains(normalize-space(.),'{label}')]"
        )
        try:
            el = WebDriverWait(driver, 12).until(EC.element_to_be_clickable((By.XPATH, xp)))
            js_click(driver, el)
            log(f"Clicked {label} (div text)")
            return True
        except TimeoutException:
            continue
    log("Timeout: neither Resume Section nor Start Section (div text)")
    return False


def click_exam_start_button(driver, wait: WebDriverWait, log: LogFn) -> bool:
    try:
        el = WebDriverWait(driver, 25).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-testid='examStartButton']"))
        )
        js_click(driver, el)
        log("Clicked exam Start Section button (data-testid)")
        return True
    except TimeoutException:
        log("Timeout: examStartButton not found")
        return False


# ---------------------------------------------------------------------------
# Resume-path helpers
# ---------------------------------------------------------------------------

def click_resume_button(driver, wait: WebDriverWait, log: LogFn, timeout: int = 25) -> bool:
    """
    Step 1 of resume flow.

    Clicks the first visible button whose <span> text is exactly "Resume"
    (i.e. the sc-RcBXQ / dnqMOD branded button).

    HTML target:
        <button class="sc-RcBXQ dnqMOD ...">
            <span class="... buttonTextClassName">Resume</span>
        </button>
    """
    el = _first_visible_clickable_button(driver, "Resume", float(timeout))
    if el:
        # Make sure we don't accidentally click "Resume Section" here —
        # prefer the button whose *full* text is just "Resume".
        for candidate in driver.find_elements(By.TAG_NAME, "button"):
            try:
                if not candidate.is_displayed():
                    continue
                full_text = (candidate.text or "").strip()
                if full_text.lower() == "resume":
                    js_click(driver, candidate)
                    log("Clicked Resume button (exact text match)")
                    return True
            except Exception:
                continue
        # Fallback: first button that contains "resume" but not "section"
        for candidate in driver.find_elements(By.TAG_NAME, "button"):
            try:
                if not candidate.is_displayed():
                    continue
                full_text = (candidate.text or "").strip().lower()
                if "resume" in full_text and "section" not in full_text:
                    js_click(driver, candidate)
                    log("Clicked Resume button (fallback contains match)")
                    return True
            except Exception:
                continue
    log("No visible Resume button found")
    return False


def click_continue_button(driver, wait: WebDriverWait, log: LogFn, timeout: int = 25) -> bool:
    """
    Step 2 of resume flow.

    Targets:
        <button class="sc-dhVevo geLqJV">Continue</button>

    Falls back to any visible button whose text is "Continue".
    """
    # Try the known CSS class first
    try:
        el = WebDriverWait(driver, timeout).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "button.sc-dhVevo"))
        )
        if el.is_displayed():
            js_click(driver, el)
            log("Clicked Continue button (sc-dhVevo class)")
            return True
    except TimeoutException:
        pass

    # Generic fallback
    el = _first_visible_clickable_button(driver, "Continue", float(timeout))
    if el:
        js_click(driver, el)
        log("Clicked Continue button (text fallback)")
        return True

    log("No visible Continue button found")
    return False


def click_start_section_lens(driver, wait: WebDriverWait, log: LogFn, timeout: int = 25) -> bool:
    """Lens-style **Start Section** (fallback when **Resume Section** is not on screen)."""
    short = min(int(timeout), 12)
    try:
        for el in driver.find_elements(By.CSS_SELECTOR, "button[lens-role='button']"):
            try:
                if not el.is_displayed() or not el.is_enabled():
                    continue
                if "start section" in (el.text or "").lower():
                    js_click(driver, el)
                    log("Clicked Start Section (lens-role button)")
                    return True
            except Exception:
                continue
    except Exception:
        pass

    xp = "//button[./div[contains(normalize-space(.),'Start Section')]]"
    try:
        el = WebDriverWait(driver, short).until(EC.element_to_be_clickable((By.XPATH, xp)))
        js_click(driver, el)
        log("Clicked Start Section (inner div XPath)")
        return True
    except TimeoutException:
        pass

    el = _first_visible_clickable_button(driver, "Start Section", float(short))
    if el:
        js_click(driver, el)
        log("Clicked Start Section (text scan fallback)")
        return True

    log("No visible Start Section (lens) button found")
    return False


def click_resume_section_lens(driver, wait: WebDriverWait, log: LogFn, timeout: int = 25) -> bool:
    """
    Step 3 of resume flow.

    Targets the *lens-role* Resume Section button:
        <button lens-role="button" ... class="... sc-gIjDWZ hgBAez ...">
            <div class="text-sm font-medium ...">Resume Section</div>
        </button>

    Tries lens-role attribute first, then falls back to any button whose
    inner <div> text is "Resume Section". If none is found, tries **Start Section**.
    """
    # Attempt 1: lens-role attribute
    try:
        el = WebDriverWait(driver, timeout).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "button[lens-role='button']"))
        )
        txt = (el.text or "").strip()
        if "resume section" in txt.lower():
            js_click(driver, el)
            log("Clicked Resume Section (lens-role button)")
            return True
    except TimeoutException:
        pass

    # Attempt 2: find by inner div text via XPath
    xp = (
        "//button[./div[contains(normalize-space(.),'Resume Section')]]"
    )
    try:
        el = WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((By.XPATH, xp)))
        js_click(driver, el)
        log("Clicked Resume Section (inner div XPath)")
        return True
    except TimeoutException:
        pass

    # Attempt 3: generic span/text scan
    el = _first_visible_clickable_button(driver, "Resume Section", float(timeout))
    if el:
        js_click(driver, el)
        log("Clicked Resume Section (text scan fallback)")
        return True

    log("No visible Resume Section (lens) button found — trying Start Section…")
    return click_start_section_lens(driver, wait, log, timeout=timeout)


def click_resume_section_testid(driver, wait: WebDriverWait, log: LogFn, timeout: int = 25) -> bool:
    """
    Step 4 of resume flow.

    Targets:
        <button data-testid="resumeButton">
            <span class="... buttonTextClassName">Resume Section</span>
        </button>
    """
    try:
        el = WebDriverWait(driver, timeout).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-testid='resumeButton']"))
        )
        js_click(driver, el)
        log("Clicked Resume Section (data-testid='resumeButton')")
        return True
    except TimeoutException:
        log("Timeout: resumeButton not found")
        return False


# ---------------------------------------------------------------------------
# Question helpers (unchanged)
# ---------------------------------------------------------------------------

def collect_question_ids(driver) -> list[str]:
    """Return ordered unique question UUIDs from data-testid='question-<uuid>'."""
    script = r"""
        var nodes = document.querySelectorAll('[data-testid^="question-"]');
        var out = [];
        var re = /^question-([0-9a-f-]{36})$/i;
        for (var i = 0; i < nodes.length; i++) {
            var t = nodes[i].getAttribute('data-testid') || '';
            var m = t.match(re);
            if (m) out.push(m[1]);
        }
        // unique preserve order
        var seen = {};
        var u = [];
        for (var j = 0; j < out.length; j++) {
            var id = out[j];
            if (!seen[id]) { seen[id] = true; u.push(id); }
        }
        return u;
    """
    try:
        arr = driver.execute_script(script)
        if isinstance(arr, list):
            return [str(x) for x in arr if _UUID_RE.match(str(x))]
    except Exception:
        pass
    return []


def collect_question_entries(driver) -> list[tuple[str, str]]:
    """
    Ordered unique (question_uuid, kind) pairs.

    ``kind`` is ``\"sql\"`` or ``\"coding\"``, inferred from ancestor DOM ids/classes
    (e.g. ``sql-question-component-*`` vs ``coding-question-component-*``).
    Unknown layouts default to ``\"sql\"`` for backward compatibility.
    """
    script = r"""
        var nodes = document.querySelectorAll('[data-testid^="question-"]');
        var re = /^question-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;
        var out = [];
        var seen = {};
        for (var i = 0; i < nodes.length; i++) {
            var t = nodes[i].getAttribute('data-testid') || '';
            var m = t.match(re);
            if (!m) continue;
            var id = m[1];
            if (seen[id]) continue;
            seen[id] = true;
            var el = nodes[i];
            var chain = '';
            var w = el;
            for (var j = 0; j < 14 && w; j++) {
                chain += ' ' + (w.id || '') + ' ' + (w.className || '');
                w = w.parentElement;
            }
            chain = chain.toLowerCase();
            var kind = 'sql';
            if (chain.indexOf('coding-question') !== -1 ||
                chain.indexOf('ide-question') !== -1 ||
                chain.indexOf('code-question') !== -1 ||
                chain.indexOf('programming-question') !== -1) {
                kind = 'coding';
            } else if (chain.indexOf('sql-question') !== -1 ||
                       chain.indexOf('sqlquestion') !== -1) {
                kind = 'sql';
            }
            out.push([id, kind]);
        }
        return out;
    """
    try:
        arr = driver.execute_script(script)
        if isinstance(arr, list):
            out: list[tuple[str, str]] = []
            for row in arr:
                if isinstance(row, (list, tuple)) and len(row) >= 2:
                    qid, kind = str(row[0]), str(row[1]).lower()
                    if _UUID_RE.match(qid) and kind in ("sql", "coding"):
                        out.append((qid, kind))
            return out
    except Exception:
        pass
    return []


def get_question_scope_root(driver, question_id: str):
    """Wrapper around the question card / component root for scoped Ace + submit."""
    try:
        el = driver.find_element(By.CSS_SELECTOR, f'[data-testid="question-{question_id}"]')
        return driver.execute_script(
            """
            var n = arguments[0];
            return n.closest('[id*="question-component"], [id*="QuestionComponent"]') || n;
            """,
            el,
        )
    except Exception:
        return None


_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I
)

def run_section_and_end(
    driver,
    wait: WebDriverWait,
    *,
    kind: str,
    exam_label: str,
    section_index: int,
    generate_sql_fn: Callable[[str, Optional[str], str], str],
    mcq_pick_fn: Optional[McqPickFn],
    skip_claude: bool,
    review_fn: Optional[Callable[[str], dict]],
    log: LogFn,
) -> list[QuestionResult]:
    """
    Run the correct section runner (mcq / coding / sql) then always
    click End Section + Proceed regardless of outcome.
    """
    results: list[QuestionResult] = []

    if kind == "mcq":
        results.extend(
            run_mcq_section(
                driver,
                wait,
                mcq_pick_fn=mcq_pick_fn,
                skip_claude=skip_claude,
                review_fn=review_fn,
                log=log,
                section_index=section_index,
            )
        )
    elif kind == "coding":
        results.extend(
            run_coding_lab_section(
                driver,
                wait,
                generate_sql_fn=generate_sql_fn,
                skip_claude=skip_claude,
                review_fn=review_fn,
                log=log,
                section_index=section_index,
            )
        )
    else:
        log(f"Section {section_index + 1}: running SQL Ace question queue (exam label: {exam_label!r}).")
        rows, qerr = run_sql_coding_question_queue(
            driver,
            wait,
            generate_sql_fn=generate_sql_fn,
            skip_claude=skip_claude,
            review_fn=review_fn,
            log=log,
            section_index=section_index,
        )
        results.extend(rows)
        if qerr:
            log(f"SQL section note: {qerr}")

    log(f"Section {section_index + 1} done — clicking End Section.")
    click_end_section_and_proceed(driver, wait, log)
    time.sleep(1.0)

    return results
def get_question_markdown(driver, question_id: str) -> str:
    testid = f"question-{question_id}"
    try:
        root = driver.find_element(By.CSS_SELECTOR, f'[data-testid="{testid}"]')
    except NoSuchElementException:
        return ""
    try:
        md = root.find_element(By.CSS_SELECTOR, "#mark-down, [data-testid='markdown']")
        return (md.text or "").strip()
    except NoSuchElementException:
        return (root.text or "").strip()


def focus_question(driver, question_id: str, log: LogFn) -> bool:
    testid = f"question-{question_id}"
    try:
        el = driver.find_element(By.CSS_SELECTOR, f'[data-testid="{testid}"]')
        js_click(driver, el)
        time.sleep(0.35)
        return True
    except Exception as e:
        log(f"Could not focus question {question_id[:8]}…: {e}")
        return False


def paste_into_ace(
    driver,
    wait: WebDriverWait,
    sql: str,
    log: LogFn,
    scope_root=None,
) -> bool:
    """
    Write ``sql`` into the Ace editor for this question.

    If ``scope_root`` is the question component element, only editors **inside**
    that subtree are touched (so SQL vs coding neighbours do not clash).

    Strategy: Ace ``setValue`` via JS API, then keyboard fallback on
    ``textarea.ace_text-input`` scoped the same way.
    """
    sql_str = str(sql)

    def _wait_editor_present() -> None:
        if scope_root:
            wait.until(
                lambda d: len(
                    scope_root.find_elements(By.CSS_SELECTOR, ".ace_editor, .ace_content")
                ) > 0
            )
        else:
            wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".ace_editor, .ace_content")))

    try:
        _wait_editor_present()
    except TimeoutException:
        log("Ace paste: editor not found in DOM within wait timeout.")
        return False

    time.sleep(0.15)

    # Strategy 1: Ace JS API scoped to `scope_root` when provided
    try:
        result = driver.execute_script(
            """
            var sql  = arguments[0];
            var root = arguments[1];
            var scope = root || document;
            var list = scope.querySelectorAll('.ace_editor');
            var found = null;
            for (var i = 0; i < list.length; i++) {
                var el = list[i];
                if (el.closest('[data-testid="markdown-codeblock"]')) continue;
                if (el.offsetParent === null) continue;
                try {
                    var ed = ace.edit(el);
                    ed.setValue(sql, -1);
                    ed.focus();
                    found = 'ok';
                    break;
                } catch (e) {
                    found = 'err:' + e.message;
                }
            }
            return found;
            """,
            sql_str,
            scope_root,
        )

        if result == "ok":
            time.sleep(0.15)
            actual = driver.execute_script(
                """
                var root = arguments[0];
                var scope = root || document;
                var list = scope.querySelectorAll('.ace_editor');
                for (var i = 0; i < list.length; i++) {
                    if (list[i].offsetParent === null) continue;
                    try { return ace.edit(list[i]).getValue(); } catch (e) {}
                }
                return null;
                """,
                scope_root,
            )
            if actual and actual.strip() == sql_str.strip():
                log(f"Ace JS API: value set and verified ({len(sql_str)} chars).")
                return True
            log("Ace JS API: setValue vs readback mismatch — trying keyboard fallback.")
        else:
            log(f"Ace JS API returned: {result!r} — trying keyboard fallback.")

    except Exception as e:
        log(f"Ace JS API exception: {e} — trying keyboard fallback.")

    # Strategy 2: keyboard — surfaces and textarea scoped to `scope_root`
    try:
        for surface_sel in (".ace_content", ".ace_scroller", ".ace_editor"):
            try:
                if scope_root:
                    surfaces = scope_root.find_elements(By.CSS_SELECTOR, surface_sel)
                else:
                    surfaces = driver.find_elements(By.CSS_SELECTOR, surface_sel)
                for surface in surfaces:
                    if not surface.is_displayed():
                        continue
                    driver.execute_script(
                        "arguments[0].scrollIntoView({block:'center'});", surface
                    )
                    time.sleep(0.05)
                    driver.execute_script(
                        """
                        var el = arguments[0];
                        el.dispatchEvent(new MouseEvent('mousedown',
                            {bubbles:true, cancelable:true, view:window}));
                        el.dispatchEvent(new MouseEvent('mouseup',
                            {bubbles:true, cancelable:true, view:window}));
                        el.dispatchEvent(new MouseEvent('click',
                            {bubbles:true, cancelable:true, view:window}));
                        """,
                        surface,
                    )
                    time.sleep(0.15)
                    break
                else:
                    continue
                break
            except NoSuchElementException:
                continue

        ta = None
        search = (
            scope_root.find_elements(By.CSS_SELECTOR, "textarea.ace_text-input")
            if scope_root
            else driver.find_elements(By.CSS_SELECTOR, "textarea.ace_text-input")
        )
        for cand in search:
            try:
                if cand.is_enabled():
                    ta = cand
                    break
            except Exception:
                continue
        if ta is None:
            ta = driver.find_element(By.CSS_SELECTOR, "textarea.ace_text-input")

        driver.execute_script(
            "arguments[0].removeAttribute('readonly');"
            "arguments[0].removeAttribute('disabled');"
            "arguments[0].focus();",
            ta,
        )
        try:
            ta.click()
        except Exception:
            driver.execute_script("arguments[0].click();", ta)
        time.sleep(0.1)

        ta.send_keys(Keys.CONTROL + "a")
        time.sleep(0.05)
        ta.send_keys(Keys.DELETE)
        time.sleep(0.05)
        ta.send_keys(Keys.BACK_SPACE)
        time.sleep(0.05)
        ta.send_keys(sql_str)
        time.sleep(0.1)

        log(f"Ace keyboard fallback: sent {len(sql_str)} chars via textarea.")
        return True

    except Exception as e:
        log(f"Ace paste (keyboard fallback) failed: {e}")
        return False


def click_submit_solution(
    driver,
    wait: WebDriverWait,
    log: LogFn,
    question_kind: str,
    scope_root=None,
) -> bool:
    """Submit for SQL or coding: prefers type-specific ``data-testid``, then ``#submitCode``."""
    kind = (question_kind or "sql").strip().lower()
    if kind == "sql":
        selectors = (
            "#submitCode",
            "button[data-testid='sql-submit-button']",
        )
    else:
        # Coding IDE often uses a branded span inside the submit button.
        xp_abs = (
            "//span[contains(@class,'styles_submitButtonTextTypo') and contains(normalize-space(.),'Submit')]"
            "/ancestor::button[1]"
        )
        xp_rel = (
            ".//span[contains(@class,'styles_submitButtonTextTypo') and contains(normalize-space(.),'Submit')]"
            "/ancestor::button[1]"
        )
        try:
            xp_use = xp_rel if scope_root is not None else xp_abs
            root = scope_root if scope_root is not None else driver
            for btn in root.find_elements(By.XPATH, xp_use):
                try:
                    if btn.is_displayed() and btn.is_enabled():
                        js_click(driver, btn)
                        log(f"Clicked SUBMIT (XPath IDE span, kind={kind}).")
                        return True
                except Exception:
                    continue
        except Exception:
            pass
        selectors = (
            "[data-testid='coding-submit-button']",
            "[data-testid='code-submit-button']",
            "[data-testid='submit-code-button']",
            "[data-testid='program-submit-button']",
            "#submitCode",
            "button[id='submitCode']",
        )
    deadline = time.time() + 18.0
    while time.time() < deadline:
        for sel in selectors:
            try:
                if scope_root:
                    candidates = scope_root.find_elements(By.CSS_SELECTOR, sel)
                else:
                    candidates = driver.find_elements(By.CSS_SELECTOR, sel)
                for btn in candidates:
                    try:
                        if btn.is_displayed():
                            js_click(driver, btn)
                            log(f"Clicked SUBMIT ({sel}, kind={kind}).")
                            return True
                    except Exception:
                        continue
            except Exception:
                continue
        time.sleep(0.25)
    log(f"Submit click failed (kind={kind!r}).")
    return False


def poll_submission_result(driver, timeout: float = 45.0, interval: float = 0.35) -> tuple[str, str]:
    """
    Returns (status, message) where status in ('correct', 'failed', 'unknown').
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            body = driver.find_element(By.TAG_NAME, "body").text
        except Exception:
            time.sleep(interval)
            continue
        if "Correct Answer" in body:
            return "correct", "Correct Answer"
        if "Test Case Failed" in body or "Wrong" in body:
            msg = ""
            for xp in (
                "//span[contains(.,'Test Case Failed')]",
                "//span[contains(.,'Wrong')]",
                "//*[contains(@class,'sc-')][contains(.,'Test Case Failed')]",
            ):
                try:
                    el = driver.find_element(By.XPATH, xp)
                    msg = (el.text or "").strip()
                    if msg:
                        break
                except NoSuchElementException:
                    continue
            if not msg and "Test Case Failed" in body:
                idx = body.find("Test Case Failed")
                msg = body[idx : idx + 400].strip()
            return "failed", msg or "Test Case Failed (no detail span)"
        time.sleep(interval)
    return "unknown", "No pass/fail message detected within timeout."


@dataclass
class QuestionResult:
    question_id: str
    question_kind: str
    question_preview: str
    attempt1_ok: bool
    attempt1_error: str
    attempt2_ok: bool
    attempt2_error: str
    sql_used: str
    review_json: dict | None
    testcases_passed: int = -1
    testcases_total: int = -1
    testcases_failed: int = -1


def build_driver(headless: bool) -> webdriver.Chrome:
    options = Options()
    options.page_load_strategy = "normal"
    if headless:
        options.add_argument("--head=new")
    options.add_argument("--window-size=1400,900")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    drv = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    drv.set_page_load_timeout(120)
    return drv


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

def _run_start_flow(driver, wait: WebDriverWait, log: LogFn) -> tuple[bool, str]:
    """
    Enter an assessment from the landing page.

    - **New attempt:** **Get Access** → **Start** → **Resume Section** or **Start Section** (div,
      Resume first) → inner ``resumeButton`` / ``examStartButton`` (Resume first) → 60s pause.
    - **Returning attempt (no Get Access):** some builds only show **Resume** here.
      In that case we use the same chain as :func:`_run_resume_flow` (Resume → Continue →
      Resume Section lens → ``resumeButton``).
    """
    if click_button_by_span_text(driver, wait, "Get Access", log, timeout=12):
        time.sleep(1.0)
        if not click_button_by_span_text(driver, wait, "Start", log):
            return False, "Stopped: Start"
        time.sleep(1.0)
        if not click_start_or_resume_section_text(driver, wait, log):
            return False, "Stopped: Resume/Start Section (div text)"
        time.sleep(0.8)
        if not click_inner_section_start(driver, wait, log):
            return False, "Stopped: inner Resume/Start Section (resumeButton / examStartButton)"
        log("Pausing 60s after inner Resume/Start Section control…")
        time.sleep(0.0)
        return True, ""

    log("No Get Access on this page — using **Resume** entry (returning attempt).")
    return _run_resume_flow(driver, wait, log)


def _run_resume_flow(driver, wait: WebDriverWait, log: LogFn) -> tuple[bool, str]:
    if not click_resume_button(driver, wait, log):
        return False, "Stopped: Resume button"
    time.sleep(1.0)
    if not click_continue_button(driver, wait, log):
        return False, "Stopped: Continue button"
    time.sleep(1.0)

    ok, which = click_resume_or_start_section_lens(driver, wait, log)
    if not ok:
        return False, "Stopped: Resume/Start Section (lens-role)"
    time.sleep(0.8)

    if which == "resume":
        if not click_resume_section_testid(driver, wait, log):
            return False, "Stopped: Resume Section (resumeButton testid)"
    else:
        if not _try_click_start_section_inner(driver, wait, log):
            return False, "Stopped: Start Section (examStartButton)"

    log("Resume flow complete — proceeding to questions.")
    return True, ""


McqPickFn = Callable[[str, list[tuple[str, str]], Optional[str]], str]


def _normalize_label(s: str) -> str:
    return " ".join((s or "").split()).strip().lower()


_EXAM_TYPE_LABELS_EXACT = (
    "Multiple Choice Exam",
    "SQL Coding Exam",
    "SQL coding Exam",
    "Coding Exam",
)


def classify_exam_label(label: str) -> str | None:
    """
    Map exam-type UI text to runner kind.

    **SQL Coding Exam** must be detected before plain **Coding Exam** (substring overlap).
    """
    low = _normalize_label(label)
    if not low:
        return None
    if low == "coding exam":
        return "coding"
    if low == "sql coding exam":
        return "sql"
    if "multiple choice" in low and "exam" in low:
        return "mcq"
    if re.search(r"\bsql\s+coding\s+exam\b", low):
        return "sql"
    if re.search(r"\bsql\s+coding\b", low) and re.search(r"\bexam\b", low):
        return "sql"
    if re.search(r"\bcoding\s+exam\b", low):
        return "coding"
    return None


def _exam_label_spans_from_card(card) -> list[str]:
    """
    Collect exam-type strings from a section card.

    Prefers exact exam lines (**Coding Exam**, **SQL Coding Exam**, …) and styled spans
    (``sc-gwVKww``, ``sc-eKQksS`` in current builds).
    """
    seen: set[str] = set()
    ordered: list[str] = []

    def add(txt: str) -> None:
        t = (txt or "").strip()
        if not t or len(t) > 160 or t in seen:
            return
        seen.add(t)
        ordered.append(t)

    try:
        for exact in _EXAM_TYPE_LABELS_EXACT:
            for sp in card.find_elements(By.TAG_NAME, "span"):
                try:
                    if (sp.text or "").strip() == exact:
                        add(exact)
                except Exception:
                    continue
    except Exception:
        pass

    try:
        for sp in card.find_elements(
            By.CSS_SELECTOR,
            "span[class*='gwVKww'], span[class*='eKQksS'], span.sc-gwVKww",
        ):
            add(sp.text)
    except Exception:
        pass

    try:
        for sp in card.find_elements(By.CSS_SELECTOR, "span"):
            txt = (sp.text or "").strip()
            if not txt or len(txt) > 160:
                continue
            low = _normalize_label(txt)
            if "exam" not in low and "choice" not in low:
                continue
            add(txt)
    except Exception:
        pass

    return ordered


def parse_section_exam_kind_from_card(card) -> tuple[str, str]:
    """
    Read exam type directly from the section card span text.
    Checks for exact label spans first:
        'Multiple Choice Exam' → mcq
        'SQL Coding Exam'      → sql
        'Coding Exam'          → coding
    Falls back to card blob text if no span matched.
    """
    # Check all spans on the card for exact exam type labels
    try:
        for sp in card.find_elements(By.TAG_NAME, "span"):
            try:
                txt = (sp.text or "").strip()
                if not txt:
                    continue
                low = _normalize_label(txt)
                if low == "multiple choice exam":
                    return "mcq", txt
                if low == "sql coding exam":
                    return "sql", txt
                if low == "coding exam":
                    return "coding", txt
            except Exception:
                continue
    except Exception:
        pass

    # Fallback: search full card text
    try:
        blob = (card.text or "").replace("\r", " ").replace("\n", " ")
        low = _normalize_label(blob)
        if "multiple choice exam" in low:
            return "mcq", "Multiple Choice Exam (card text)"
        if re.search(r"\bsql\s+coding\s+exam\b", low):
            return "sql", "SQL Coding Exam (card text)"
        if re.search(r"\bcoding\s+exam\b", low):
            return "coding", "Coding Exam (card text)"
    except Exception:
        pass

    return "sql", "unknown_exam_type (defaulting to sql)"


def _safe_parse_section_exam_kind(card) -> tuple[str, str]:
    """Parse section card kind; return empty strings if the card element is stale."""
    try:
        return parse_section_exam_kind_from_card(card)
    except StaleElementReferenceException:
        return "", ""
    except Exception:
        return "", ""


def page_looks_like_coding_lab(driver) -> bool:
    # Hard markers — only present in the coding lab, never in SQL Ace
    marker_selectors = (
        '[data-testid="codingCardsContainer"]',
        '[data-testid="coding-question-info-card"]',
        '[data-testid="problem-list-button"]',
        '[data-testid="codingQuestionInfoContainer"]',
    )
    for sel in marker_selectors:
        for el in driver.find_elements(By.CSS_SELECTOR, sel):
            try:
                if el.is_displayed():
                    return True
            except Exception:
                continue

    # Removed the generic has_coding_md + has_writable_ace heuristic — it
    # also matches SQL Ace pages and causes false positives.
    return False

def wait_for_coding_cards_container(driver, log: LogFn, timeout: float = 45.0) -> bool:
    """Wait until the coding-lab problem list (``codingCardsContainer``) is visible."""
    deadline = time.time() + max(1.0, float(timeout))
    while time.time() < deadline:
        for el in driver.find_elements(By.CSS_SELECTOR, '[data-testid="codingCardsContainer"]'):
            try:
                if el.is_displayed():
                    log("Coding lab UI detected (codingCardsContainer).")
                    time.sleep(0.4)
                    return True
            except Exception:
                continue
        time.sleep(0.35)
    return False


def _wait_for_mcq_radio_groups(driver, log: LogFn, timeout: float = 30.0) -> bool:
    """Wait until at least one visible ``radioGroupOptions`` is present on the page."""
    deadline = time.time() + max(1.0, float(timeout))
    while time.time() < deadline:
        try:
            groups = driver.find_elements(By.CSS_SELECTOR, '[data-testid="radioGroupOptions"]')
            if any(g.is_displayed() for g in groups):
                log("MCQ radio groups detected on page.")
                return True
        except Exception:
            pass
        time.sleep(0.35)
    return False


def resolve_section_runner_kind(
    driver,
    card,
    log: LogFn,
    *,
    planned_kind: str = "",
    planned_label: str = "",
) -> tuple[str, str]:
    card_kind, card_label = _safe_parse_section_exam_kind(card)
    label = planned_label or card_label or planned_kind
    label_low = _normalize_label(label)

    hints_mcq = (
        planned_kind == "mcq"
        or card_kind == "mcq"
        or "multiple choice" in label_low
    )
    hints_coding = (
        planned_kind == "coding"
        or card_kind == "coding"
        # FIX: must be "coding exam" but NOT "sql coding exam"
        or (re.search(r"\bcoding\s+exam\b", label_low) and "sql" not in label_low)
    )
    hints_sql = (
        planned_kind == "sql"
        or card_kind == "sql"
        or re.search(r"\bsql\b", label_low) is not None
    )

    # MCQ short-circuit
    if hints_mcq:
        log("Section planned as MCQ — waiting for radio groups…")
        if _wait_for_mcq_radio_groups(driver, log, timeout=30.0):
            return "mcq", label
        log("Radio groups not found within 30s but planned as MCQ — proceeding as MCQ.")
        return "mcq", label

    # SQL takes priority over coding when label says "sql coding exam"
    if hints_sql and not hints_coding:
        log(f"Section label indicates SQL — using SQL question queue.")
        return "sql", label

    # Coding: wait for coding lab container
    if hints_coding:
        if wait_for_coding_cards_container(driver, log, timeout=90.0):
            return "coding", label
        if page_looks_like_coding_lab(driver):
            log("Live page looks like coding lab — using coding runner.")
            return "coding", label
        log("Overview indicates Coding Exam — using coding lab runner.")
        return "coding", label

    # Unknown: check live DOM
    if wait_for_coding_cards_container(driver, log, timeout=18.0):
        return "coding", label
    if page_looks_like_coding_lab(driver):
        return "coding", label
    if _wait_for_mcq_radio_groups(driver, log, timeout=8.0):
        return "mcq", label

    if planned_kind == "sql":
        if page_looks_like_coding_lab(driver):
            return "coding", label
        return "sql", label

    if card_kind in ("mcq", "sql", "coding"):
        return card_kind, label or card_label

    return planned_kind or card_kind or "sql", label
def list_attempt_section_cards(driver):
    return driver.find_elements(By.CSS_SELECTOR, '[data-testid="AttemptCardWrapper"]')


def wait_for_section_cards_page(
    driver,
    wait: WebDriverWait,
    log: LogFn,
    *,
    timeout: float = 45.0,
    min_cards: int = 1,
) -> bool:
    """Wait until the section overview with ``AttemptCardWrapper`` cards is visible."""
    deadline = time.time() + max(1.0, float(timeout))
    while time.time() < deadline:
        cards = list_attempt_section_cards(driver)
        visible = [c for c in cards if c.is_displayed()]
        if len(visible) >= min_cards:
            log(f"Section cards page ready ({len(visible)} card(s) visible).")
            time.sleep(0.6)
            return True
        time.sleep(0.35)
    log("Timed out waiting for section cards page.")
    return False


def section_card_has_enabled_entry(card) -> bool:
    """True if the card has an enabled **Resume Section** or **Start Section** button."""
    for needle in ("resume section", "start section"):
        for btn in card.find_elements(By.CSS_SELECTOR, "button"):
            try:
                if not btn.is_displayed() or not btn.is_enabled():
                    continue
                if needle in (btn.text or "").lower():
                    return True
            except Exception:
                continue
    return False


def section_card_likely_completed(card) -> bool:
    """True only when the card text suggests the section is already finished."""
    if section_card_has_enabled_entry(card):
        return False
    blob = (card.text or "").replace("\n", " ").lower()
    return any(k in blob for k in ("completed", "section completed", "finished", "submitted"))


def _click_section_label_on_card(driver, card, log: LogFn, needle: str, label: str) -> bool:
    """Click the first enabled card button whose text contains ``needle``."""
    saw_label = False
    for btn in card.find_elements(By.CSS_SELECTOR, "button"):
        try:
            if not btn.is_displayed():
                continue
            if needle not in (btn.text or "").lower():
                continue
            saw_label = True
            if not btn.is_enabled():
                continue
            js_click(driver, btn)
            log(f"Clicked {label} on section card.")
            return True
        except Exception:
            continue
    if saw_label:
        log(f"{label} on card is present but not enabled.")
    return False


def click_start_or_resume_section_on_card(driver, card, log: LogFn) -> bool:
    """
    On a section card: if **Resume Section** is available, click it; otherwise click
    **Start Section**.
    """
    if _click_section_label_on_card(driver, card, log, "resume section", "Resume Section"):
        return True
    if _click_section_label_on_card(driver, card, log, "start section", "Start Section"):
        return True
    log("No enabled Resume Section or Start Section button on this card.")
    return False


def _try_click_resume_section_inner(driver, wait: WebDriverWait, log: LogFn) -> bool:
    for el in driver.find_elements(By.CSS_SELECTOR, "[data-testid='resumeButton']"):
        try:
            if el.is_displayed() and el.is_enabled():
                js_click(driver, el)
                log("Clicked inner Resume Section (resumeButton).")
                return True
        except Exception:
            continue

    xp = (
        "//span[contains(@class,'buttonTextClassName') and "
        "contains(normalize-space(.),'Resume Section')]"
    )
    for sp in driver.find_elements(By.XPATH, xp):
        try:
            if not sp.is_displayed():
                continue
            btn = sp.find_element(By.XPATH, "./ancestor::button[1]")
            if btn.is_enabled():
                js_click(driver, btn)
                log("Clicked inner Resume Section (span → button).")
                return True
        except Exception:
            continue

    if click_button_by_span_text(driver, wait, "Resume Section", log, timeout=8):
        return True

    try:
        el = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-testid='resumeButton']"))
        )
        js_click(driver, el)
        log("Clicked inner Resume Section (resumeButton, short wait).")
        return True
    except TimeoutException:
        pass

    return click_resume_section_testid(driver, wait, log, timeout=8)


def _try_click_start_section_inner(driver, wait: WebDriverWait, log: LogFn) -> bool:
    for el in driver.find_elements(By.CSS_SELECTOR, "[data-testid='examStartButton']"):
        try:
            if el.is_displayed() and el.is_enabled():
                js_click(driver, el)
                log("Clicked inner Start Section (examStartButton).")
                return True
        except Exception:
            continue

    xp = (
        "//span[contains(@class,'buttonTextClassName') and "
        "contains(normalize-space(.),'Start Section')]"
    )
    for sp in driver.find_elements(By.XPATH, xp):
        try:
            if not sp.is_displayed():
                continue
            btn = sp.find_element(By.XPATH, "./ancestor::button[1]")
            if btn.is_enabled():
                js_click(driver, btn)
                log("Clicked inner Start Section (span → button).")
                return True
        except Exception:
            continue

    if click_button_by_span_text(driver, wait, "Start Section", log, timeout=8):
        return True

    return click_exam_start_button(driver, wait, log)


def click_inner_section_start(driver, wait: WebDriverWait, log: LogFn) -> bool:
    """
    After the card click: **Resume Section** inner control if present, otherwise
    **Start Section** (``resumeButton`` / ``examStartButton`` / span).
    """
    if _try_click_resume_section_inner(driver, wait, log):
        return True
    if _try_click_start_section_inner(driver, wait, log):
        return True
    log("Inner Resume Section / Start Section control not found.")
    return False


def _click_end_section_div(driver, log: LogFn, attempt: int) -> bool:
    # 1. Known branded div classes
    for sel in (
        "div.sc-jqIZGH",
        "div.bfYvFx",
        "div[class*='jqIZGH']",
        "div[class*='bfYvFx']",
    ):
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                try:
                    if el.is_displayed() and "end section" in (el.text or "").lower():
                        js_click(driver, el)
                        log(f"Clicked End Section div ({sel}, pass {attempt + 1}).")
                        return True
                except Exception:
                    continue
        except Exception:
            continue

    # 2. Known branded span classes (SQL coding section layout)
    for sel in (
        "span.sc-bdVaJa",
        "span.sc-bwzfXH",
        "span.sc-fBuWsC",
        "span.sc-hZXwJW",
        "span[class*='bdVaJa']",
        "span[class*='bwzfXH']",
        "span[class*='fBuWsC']",
        "span[class*='hZXwJW']",
        "span[class*='ezxrjD']",
    ):
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                try:
                    if el.is_displayed() and "end section" in (el.text or "").lower():
                        js_click(driver, el)
                        log(f"Clicked End Section span ({sel}, pass {attempt + 1}).")
                        return True
                except Exception:
                    continue
        except Exception:
            continue

    # 3. Any visible div whose text is 'End Section'
    try:
        for el in driver.find_elements(
            By.XPATH, "//div[normalize-space(.)='End Section']"
        ):
            try:
                if el.is_displayed():
                    js_click(driver, el)
                    log(f"Clicked End Section div (XPath, pass {attempt + 1}).")
                    return True
            except Exception:
                continue
    except Exception:
        pass

    # 4. Any visible span whose text is 'End Section'
    try:
        for el in driver.find_elements(
            By.XPATH, "//span[normalize-space(.)='End Section']"
        ):
            try:
                if el.is_displayed():
                    js_click(driver, el)
                    log(f"Clicked End Section span (XPath, pass {attempt + 1}).")
                    return True
            except Exception:
                continue
    except Exception:
        pass

    # 5. Button fallback
    b = _first_visible_clickable_button(driver, "End Section", 8.0)
    if b:
        js_click(driver, b)
        log(f"Clicked End Section button (pass {attempt + 1}).")
        return True

    return False
def _wait_for_stem_change(driver, wait: WebDriverWait, previous_stem: str, timeout: float = 15.0) -> str:
    """Wait until the visible stem text changes from previous_stem. Returns new stem."""
    deadline = time.time() + timeout
    selectors = (
        '[data-testid="codingQuestionInfoContainer"] #mark-down',
        '[data-testid="codingQuestionInfoContainer"] [data-testid="markdown"]',
        "#mark-down",
    )
    while time.time() < deadline:
        for sel in selectors:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                txt = (el.text or "").strip()
                if txt and txt != previous_stem and len(txt) > 20:
                    return txt[:120_000]
            except Exception:
                continue
        time.sleep(0.4)
    return ""
def _click_proceed_or_continue(driver, wait: WebDriverWait, log: LogFn, timeout: float = 20.0) -> bool:
    """
    After End Section confirmation: clicks the Proceed button.
    Targets span.buttonTextClassName containing 'Proceed' first,
    then falls back to broader button/div/span search.
    """
    deadline = time.time() + timeout

    while time.time() < deadline:
        # 1. Target buttonTextClassName span directly (matches portal's Proceed button)
        try:
            for sp in driver.find_elements(By.CSS_SELECTOR, "span.buttonTextClassName"):
                try:
                    if not sp.is_displayed():
                        continue
                    txt = (sp.text or "").strip().lower()
                    if txt in ("proceed", "continue", "next", "ok", "done"):
                        btn = sp.find_element(By.XPATH, "./ancestor::button[1]")
                        if btn.is_displayed() and btn.is_enabled():
                            js_click(driver, btn)
                            log(f"Clicked Proceed button (buttonTextClassName span: {txt!r}).")
                            return True
                except StaleElementReferenceException:
                    continue
                except Exception:
                    continue
        except Exception:
            pass

        # 2. XPath: button containing span with buttonTextClassName
        try:
            for label in ("Proceed", "Continue", "Next", "OK", "Done"):
                xp = (
                    f"//button[.//span[contains(@class,'buttonTextClassName') "
                    f"and normalize-space(.)='{label}']]"
                )
                for btn in driver.find_elements(By.XPATH, xp):
                    try:
                        if btn.is_displayed() and btn.is_enabled():
                            js_click(driver, btn)
                            log(f"Clicked {label!r} button (buttonTextClassName XPath).")
                            return True
                    except StaleElementReferenceException:
                        continue
                    except Exception:
                        continue
        except Exception:
            pass

        # 3. Any visible button whose text matches
        try:
            for label in ("Proceed", "Continue", "Next", "OK", "Done"):
                for btn in driver.find_elements(By.TAG_NAME, "button"):
                    try:
                        if not btn.is_displayed() or not btn.is_enabled():
                            continue
                        if label.lower() in (btn.text or "").lower():
                            js_click(driver, btn)
                            log(f"Clicked {label!r} button (tag scan).")
                            return True
                    except StaleElementReferenceException:
                        continue
                    except Exception:
                        continue
        except Exception:
            pass

        time.sleep(0.4)

    log("No post-section Proceed button found within timeout.")
    return False

def click_end_section_and_proceed(driver, wait: WebDriverWait, log: LogFn) -> None:
    """
    End Section flow:
        Pass 1 — click End Section div → confirmation dialog appears.
        Pass 2 — click End Section again on confirmation dialog.
        Then click Proceed / Continue / Next / OK / Done.
        Then wait for section cards page or any sign of next section.
    """
    # Pass 1: initial End Section click
    if _click_end_section_div(driver, log, attempt=0):
        time.sleep(1.0)
    else:
        log("End Section (pass 1): not found.")

    # Pass 2: confirmation dialog End Section click
    if _click_end_section_div(driver, log, attempt=1):
        time.sleep(1.0)
    else:
        log("End Section (pass 2): not found.")

    time.sleep(0.5)

    # Click whatever navigation button appears after confirmation
    _click_proceed_or_continue(driver, wait, log)
    time.sleep(1.5)
def click_problems_list_button(driver, log: LogFn) -> bool:
    """Open the coding IDE **PROBLEMS LIST** panel."""
    try:
        el = driver.find_element(By.CSS_SELECTOR, '[data-testid="problem-list-button"]')
        if el.is_displayed():
            js_click(driver, el)
            log("Opened PROBLEMS LIST (data-testid=problem-list-button).")
            time.sleep(0.55)
            return True
    except NoSuchElementException:
        pass
    except Exception as e:
        log(f"problem-list-button click error: {e}")
    return click_problems_list_sidebar(driver, log)


def click_problems_list_sidebar(driver, log: LogFn) -> bool:
    for xp in (
        "//span[contains(.,'PROBLEMS LIST')]",
        "//span[contains(translate(., 'PROBLEMSLIST', 'problemslist'),'problems list')]",
    ):
        try:
            for el in driver.find_elements(By.XPATH, xp):
                if el.is_displayed():
                    js_click(driver, el)
                    log("Opened PROBLEMS LIST.")
                    time.sleep(0.35)
                    return True
        except Exception:
            continue
    return False


def read_coding_solution_ace_value(driver) -> str:
    """Read the main solution Ace editor (exclude read-only markdown example blocks)."""
    try:
        v = driver.execute_script(
            """
            var list = document.querySelectorAll('.ace_editor');
            var best = '';
            for (var i = 0; i < list.length; i++) {
                if (list[i].closest('[data-testid="markdown-codeblock"]')) continue;
                if (list[i].offsetParent === null) continue;
                try {
                    var val = ace.edit(list[i]).getValue();
                    if (val && val.length >= best.length) best = val;
                } catch (e) {}
            }
            return best || '';
            """
        )
        return (v or "").strip() if isinstance(v, str) else ""
    except Exception:
        return ""

def get_coding_problem_count_and_current(driver) -> tuple[int, int]:
    """
    Read 'X / Y' or 'Problem X of Y' style counter from the coding IDE.
    Returns (current_index_0based, total). Returns (-1, -1) if not found.
    """
    patterns = [
        re.compile(r"(\d+)\s*/\s*(\d+)"),           # "1 / 3"
        re.compile(r"problem\s+(\d+)\s+of\s+(\d+)", re.I),  # "Problem 1 of 3"
        re.compile(r"(\d+)\s+of\s+(\d+)", re.I),    # "1 of 3"
        re.compile(r"question\s+(\d+)\s*/\s*(\d+)", re.I),  # "Question 1/3"
    ]
    try:
        for el in driver.find_elements(By.CSS_SELECTOR, 
            "span, div[class*='counter'], div[class*='Counter'], div[class*='progress']"):
            try:
                if not el.is_displayed():
                    continue
                txt = (el.text or "").strip()
                if not txt or len(txt) > 40:
                    continue
                for pat in patterns:
                    m = pat.search(txt)
                    if m:
                        cur = int(m.group(1))
                        total = int(m.group(2))
                        if 1 <= cur <= total <= 50:
                            return cur - 1, total  # 0-based current
            except Exception:
                continue
    except Exception:
        pass
    return -1, -1


def click_next_problem_button(driver, log: LogFn) -> bool:
    """Click the Next / → arrow button to advance to the next coding problem."""
    # Try data-testid first
    for sel in (
        "[data-testid='next-problem']",
        "[data-testid='nextProblem']", 
        "[data-testid='next-question']",
        "[data-testid='nextQuestion']",
    ):
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                if el.is_displayed() and el.is_enabled():
                    js_click(driver, el)
                    log(f"Clicked Next problem ({sel}).")
                    time.sleep(0.85)
                    return True
        except Exception:
            continue

    # Try arrow buttons / Next text buttons
    for label in ("Next", "→", ">", "next"):
        try:
            for btn in driver.find_elements(By.TAG_NAME, "button"):
                if not btn.is_displayed() or not btn.is_enabled():
                    continue
                txt = (btn.text or "").strip()
                if txt == label or txt.lower() == "next":
                    js_click(driver, btn)
                    log(f"Clicked Next button ({txt!r}).")
                    time.sleep(0.85)
                    return True
        except Exception:
            continue

    # SVG arrow next button (common in coding IDEs)
    try:
        btns = driver.find_elements(By.TAG_NAME, "button")
        for btn in btns:
            try:
                if not btn.is_displayed() or not btn.is_enabled():
                    continue
                svgs = btn.find_elements(By.TAG_NAME, "svg")
                if not svgs:
                    continue
                # Next button is usually the second/last arrow button
                aria = (btn.get_attribute("aria-label") or "").lower()
                if "next" in aria or "right" in aria or "forward" in aria:
                    js_click(driver, btn)
                    log("Clicked Next arrow button (aria-label).")
                    time.sleep(0.85)
                    return True
            except Exception:
                continue
    except Exception:
        pass

    log("No Next problem button found.")
    return False
def get_coding_solution_ace_scope(driver):
    """DOM node wrapping the writable coding IDE Ace (not markdown samples)."""
    try:
        return driver.execute_script(
            """
            var list = document.querySelectorAll('.ace_editor');
            for (var i = list.length - 1; i >= 0; i--) {
                var ed = list[i];
                if (ed.closest('[data-testid="markdown-codeblock"]')) continue;
                if (ed.offsetParent === null) continue;
                return ed.closest('.ace_editor') || ed;
            }
            return null;
            """
        )
    except Exception:
        return None


def list_coding_lab_titles_from_cards(container) -> list[str]:
    titles: list[str] = []
    seen: set[str] = set()
    for card in container.find_elements(By.CSS_SELECTOR, '[data-testid="card-container"]'):
        try:
            el = card.find_element(By.CSS_SELECTOR, '[data-testid="coding-question-info-card"]')
            t = (el.text or "").strip()
            if t and t not in seen:
                seen.add(t)
                titles.append(t)
        except Exception:
            continue
    return titles


def _strip_problem_list_prefix(title: str) -> str:
    t = (title or "").strip()
    m = re.match(r"^\d+\.\s*(.+)$", t)
    return (m.group(1) if m else t).strip()


_PROBLEMS_LIST_NOISE = frozenset({
    "description",
    "encountered an issue? report this question for review",
    "query result",
    "test cases",
    "output",
    "expected output",
    "submit",
    "run",
})

def list_coding_lab_titles_from_problems_list(driver, log: LogFn) -> list[str]:
    click_problems_list_button(driver, log)
    time.sleep(0.45)
    titles: list[str] = []
    seen: set[str] = set()
    for sel in (
        "div[title]",
        "div.sc-gsCAQV",
        "div[class*='gsCAQV']",
        "div.sc-limVHe",
        "div[class*='limVHe']",
    ):
        try:
            rows = driver.find_elements(By.CSS_SELECTOR, sel)
        except Exception:
            continue
        for row in rows:
            try:
                if not row.is_displayed():
                    continue
                raw = (row.get_attribute("title") or row.text or "").strip()
                if not raw or len(raw) > 200:
                    continue
                t = _strip_problem_list_prefix(raw)
                # Filter known UI noise
                if t.lower() in _PROBLEMS_LIST_NOISE:
                    continue
                # Filter strings that look like UI chrome (no alphanumeric word chars)
                if not re.search(r'[A-Za-z0-9_]{2,}', t):
                    continue
                if t and t.lower() not in seen:
                    seen.add(t.lower())
                    titles.append(t)
            except Exception:
                continue
    return titles

def open_coding_problem_on_card(driver, card, log: LogFn) -> bool:
    """Click ``[data-testid="coding-question-info-card"]`` (e.g. *Reformat Date*)."""
    try:
        el = card.find_element(By.CSS_SELECTOR, '[data-testid="coding-question-info-card"]')
        if el.is_displayed():
            js_click(driver, el)
            log(f"Opened coding problem from card: {(el.text or '').strip()!r}")
            time.sleep(0.85)
            return True
    except Exception:
        pass
    for sel in ("svg", '[data-testid="card-container"]'):
        try:
            target = card.find_element(By.CSS_SELECTOR, sel) if sel != '[data-testid="card-container"]' else card
            if target.is_displayed():
                js_click(driver, target)
                log("Opened coding problem (card / SVG fallback).")
                time.sleep(0.85)
                return True
        except Exception:
            continue
    return False


def click_coding_problem_list_row(driver, log: LogFn, title: str, index: int) -> bool:
    """
    Pick a row in the PROBLEMS LIST sidebar (e.g. ``1. Reformat Date``).
    """
    title = (title or "").strip()
    time.sleep(0.35)
    candidates: list = []
    for sel in (
        "div.sc-limVHe",
        "div[class*='limVHe']",
        "div.sc-LbPHZ",
        "div[class*='LbPHZ']",
    ):
        try:
            candidates.extend(driver.find_elements(By.CSS_SELECTOR, sel))
        except Exception:
            continue

    for row in candidates:
        try:
            if not row.is_displayed():
                continue
            row_title = (row.get_attribute("title") or "").strip()
            row_text = (row.text or "").strip()
            inner_title = ""
            try:
                inner = row.find_element(By.CSS_SELECTOR, "div[title]")
                inner_title = (inner.get_attribute("title") or inner.text or "").strip()
            except Exception:
                pass
            hay = " ".join((row_title, row_text, inner_title)).lower()
            if title and title.lower() in hay:
                click_el = row
                try:
                    click_el = row.find_element(By.CSS_SELECTOR, "div[title], div[class*='gsCAQV']")
                except Exception:
                    pass
                js_click(driver, click_el)
                log(f"PROBLEMS LIST: opened {title!r}.")
                time.sleep(0.85)
                return True
        except Exception:
            continue

    rows = driver.find_elements(
        By.CSS_SELECTOR,
        "div[title], div.sc-gsCAQV, div[class*='gsCAQV']",
    )
    matched: list = []
    for el in rows:
        try:
            if not el.is_displayed():
                continue
            t = (el.get_attribute("title") or el.text or "").strip()
            if title and (title.lower() in t.lower() or t.lower().endswith(title.lower())):
                matched.append(el)
        except Exception:
            continue
    if index < len(matched):
        js_click(driver, matched[index])
        log(f"PROBLEMS LIST: opened by index {index} ({title!r}).")
        time.sleep(0.85)
        return True
    if index < len(rows):
        try:
            js_click(driver, rows[index])
            log(f"PROBLEMS LIST: opened row index {index} (fallback).")
            time.sleep(0.85)
            return True
        except Exception:
            pass
    log(f"PROBLEMS LIST: could not find row for {title!r}.")
    return False


def read_coding_lab_stem(driver, wait: WebDriverWait) -> str:
    """Full problem statement from ``#mark-down`` / markdown body in the coding IDE."""
    selectors = (
        '[data-testid="codingQuestionInfoContainer"] #mark-down',
        '[data-testid="codingQuestionInfoContainer"] [data-testid="markdown"]',
        "#mark-down",
        "[data-testid='markdown'] .markdown-body",
        ".markdown-body#mark-down",
    )
    for sel in selectors:
        try:
            el = WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.CSS_SELECTOR, sel)))
            txt = (el.text or "").strip()
            if len(txt) > 40:
                return txt[:120_000]
        except TimeoutException:
            continue
        except Exception:
            continue
    try:
        return (driver.find_element(By.CSS_SELECTOR, "#mark-down").text or "").strip()[:120_000]
    except Exception:
        return ""


def wait_for_coding_ide_ready(driver, wait: WebDriverWait, log: LogFn) -> bool:
    try:
        WebDriverWait(driver, 25).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "#mark-down, [data-testid='codingQuestionInfoContainer'], .ace_editor")
            )
        )
        time.sleep(0.4)
        return True
    except TimeoutException:
        log("Coding IDE: timed out waiting for question / editor.")
        return False


def read_visible_ace_value(driver, scope_root=None) -> str:
    try:
        v = driver.execute_script(
            """
            var root = arguments[0];
            var scope = root || document;
            var list = scope.querySelectorAll('.ace_editor');
            var best = '';
            for (var i = 0; i < list.length; i++) {
                if (list[i].offsetParent === null) continue;
                try {
                    var val = ace.edit(list[i]).getValue();
                    if (val && val.length >= best.length) best = val;
                } catch (e) {}
            }
            return best || '';
            """,
            scope_root,
        )
        return (v or "").strip() if isinstance(v, str) else ""
    except Exception:
        return ""


def read_coding_lab_language(driver) -> str:
    for el in driver.find_elements(By.CSS_SELECTOR, ".Select__single-value"):
        try:
            if el.is_displayed():
                return (el.text or "").strip()
        except Exception:
            continue
    return ""


def _mcq_option_signature(group) -> str:
    parts: list[str] = []
    for lab in group.find_elements(By.CSS_SELECTOR, "label[data-testid]"):
        dt = (lab.get_attribute("data-testid") or "").strip()
        if dt and dt.lower() != "radiobutton":
            parts.append(dt)
    return "||".join(sorted(parts))[:4000]


def _mcq_stem_near_group(group) -> str:
    """
    Extract the question stem text for the MCQ radio group.

    Strategy (most specific → broadest):
    1. Walk up ancestors looking for a sibling or cousin ``span[data-testid="text"]``
       (the real build uses MultiFormatText inside the question wrapper).
    2. Walk up to a common question-wrapper ancestor and grab its full text minus
       the options text (so we isolate just the stem).
    3. Broad ancestor with ``div[data-testid='markdown']`` or ``table`` (original).
    4. Grandparent text fallback.
    """
    # Strategy 1: find span[data-testid="text"] that is a sibling/cousin of the group.
    # The question stem sits in the same wrapper as the radio group — walk up a few
    # levels and look for the first text span that is NOT inside the radio group itself.
    try:
        # Walk up to the outer question container (up to 8 levels)
        ancestor = group
        for _ in range(8):
            try:
                ancestor = ancestor.find_element(By.XPATH, "..")
            except Exception:
                break
            # Look for span[data-testid="text"] in this ancestor that is NOT
            # a descendant of the radio group itself.
            spans = ancestor.find_elements(By.CSS_SELECTOR, 'span[data-testid="text"]')
            if spans:
                # Filter out any spans that live inside the radio group options
                group_option_texts: set[str] = set()
                for lab in group.find_elements(By.CSS_SELECTOR, 'span[data-testid="text"]'):
                    try:
                        group_option_texts.add((lab.text or "").strip())
                    except Exception:
                        pass
                stem_parts: list[str] = []
                for sp in spans:
                    try:
                        t = (sp.text or "").strip()
                        if t and t not in group_option_texts:
                            stem_parts.append(t)
                    except Exception:
                        continue
                if stem_parts:
                    return " ".join(stem_parts)[:80_000]
    except Exception:
        pass

    # Strategy 2: walk up to a question-wrapper ancestor and subtract option texts
    try:
        option_texts: set[str] = set()
        for lab in group.find_elements(By.CSS_SELECTOR, "label[data-testid]"):
            try:
                option_texts.add((lab.text or "").strip())
            except Exception:
                pass
        anc = group
        for _ in range(6):
            try:
                anc = anc.find_element(By.XPATH, "..")
            except Exception:
                break
            full = (anc.text or "").strip()
            # Remove option lines from full text to isolate the stem
            stem = full
            for ot in option_texts:
                stem = stem.replace(ot, "")
            stem = re.sub(r"\n{2,}", "\n", stem).strip()
            if stem and len(stem) > 10:
                return stem[:80_000]
    except Exception:
        pass

    # Strategy 3: original — ancestor with markdown div or table
    try:
        anc = group.find_element(
            By.XPATH,
            "./ancestor::*[.//div[@data-testid='markdown'] or .//table][1]",
        )
        return (anc.text or "").strip()[:80_000]
    except Exception:
        pass

    # Strategy 4: grandparent text
    try:
        anc = group.find_element(By.XPATH, "../..")
        return (anc.text or "").strip()[:80_000]
    except Exception:
        return ""


def run_mcq_section(
    driver,
    wait: WebDriverWait,
    *,
    mcq_pick_fn: Optional[McqPickFn],
    skip_claude: bool,
    review_fn: Optional[Callable[[str], dict]],
    log: LogFn,
    section_index: int,
) -> list[QuestionResult]:
    results: list[QuestionResult] = []
    seen: set[str] = set()
    stagnant = 0
    max_rounds = 400
    rounds = 0

    while rounds < max_rounds:
        rounds += 1

        # Re-fetch groups fresh every round to avoid stale refs
        try:
            groups = [
                g
                for g in driver.find_elements(By.CSS_SELECTOR, '[data-testid="radioGroupOptions"]')
                if g.is_displayed()
            ]
        except StaleElementReferenceException:
            time.sleep(0.35)
            continue
        except Exception:
            time.sleep(0.35)
            continue

        fresh = None
        fresh_sig = None
        for g in groups:
            try:
                sig = _mcq_option_signature(g)
                if sig and sig not in seen:
                    fresh = g
                    fresh_sig = sig
                    break
            except StaleElementReferenceException:
                continue
            except Exception:
                continue

        if fresh is None:
            stagnant += 1
            if stagnant >= 25:
                log("MCQ: no new radio groups — assuming section complete.")
                break
            time.sleep(0.35)
            continue

        stagnant = 0

        # Get stem — re-fetch safe
        try:
            stem = _mcq_stem_near_group(fresh)
        except StaleElementReferenceException:
            log("MCQ: stale element reading stem — retrying.")
            time.sleep(0.35)
            continue
        except Exception as e:
            log(f"MCQ: error reading stem: {e}")
            stem = ""

        # Get options — re-fetch safe
        options: list[tuple[str, str]] = []
        try:
            for lab in fresh.find_elements(By.CSS_SELECTOR, "label[data-testid]"):
                try:
                    tid = (lab.get_attribute("data-testid") or "").strip()
                    if not tid:
                        continue
                    options.append((tid, (lab.text or "").strip()))
                except StaleElementReferenceException:
                    continue
        except StaleElementReferenceException:
            log("MCQ: stale element reading options — retrying.")
            time.sleep(0.35)
            continue

        if not options:
            log("MCQ: radio group had no labeled options — skipping.")
            seen.add(fresh_sig or f"empty-{rounds}")
            continue

        qid = f"mcq-s{section_index + 1}-r{len(results) + 1}"
        preview = (stem[:240] + "…") if len(stem) > 240 else stem
        review: dict | None = None
        if review_fn is not None and stem.strip():
            try:
                review = review_fn(stem)
            except Exception as e:
                review = {"review_error": str(e)}

        # Pick answer
        picked = ""
        if skip_claude or mcq_pick_fn is None:
            picked = options[0][0]
            log("MCQ: skip_claude or no mcq_pick_fn — defaulting to first option.")
        else:
            try:
                picked = mcq_pick_fn(stem, options, None)
            except Exception as e:
                log(f"MCQ Claude pick error: {e}")
                picked = options[0][0]

        # Click the chosen label — re-fetch fresh to avoid stale
        clicked = False
        try:
            # Re-fetch the group fresh before clicking
            current_groups = [
                g
                for g in driver.find_elements(By.CSS_SELECTOR, '[data-testid="radioGroupOptions"]')
                if g.is_displayed()
            ]
            for g in current_groups:
                try:
                    sig = _mcq_option_signature(g)
                    if sig != fresh_sig:
                        continue
                    for lab in g.find_elements(By.CSS_SELECTOR, "label[data-testid]"):
                        try:
                            if (lab.get_attribute("data-testid") or "").strip() == picked.strip():
                                js_click(driver, lab)
                                clicked = True
                                break
                        except StaleElementReferenceException:
                            continue
                    if clicked:
                        break
                except StaleElementReferenceException:
                    continue
        except Exception as e:
            log(f"MCQ: label click error: {e}")

        if not clicked:
            log(f"MCQ: could not click label for data-testid={picked!r}")

        time.sleep(0.3)

        # Submit — re-fetch fresh
        sub_ok = False
        try:
            _mcq_submit_selectors = (
                '[data-testid="submit"]',
                '[data-testid="submitButton"]',
                '[data-testid="mcq-submit-button"]',
                'button[data-testid*="submit"]',
            )
            for _sel in _mcq_submit_selectors:
                if sub_ok:
                    break
                try:
                    for sub in driver.find_elements(By.CSS_SELECTOR, _sel):
                        try:
                            if sub.is_displayed() and sub.is_enabled():
                                js_click(driver, sub)
                                sub_ok = True
                                log(f"Clicked MCQ Submit ({_sel}).")
                                break
                        except StaleElementReferenceException:
                            continue
                except Exception:
                    continue

            if not sub_ok:
                sub_btn = _first_visible_clickable_button(driver, "Submit", 8.0)
                if sub_btn:
                    js_click(driver, sub_btn)
                    sub_ok = True
                    log("Clicked MCQ Submit (text scan fallback).")
        except Exception as e:
            log(f"MCQ submit error: {e}")

        # Poll result
        ok1 = False
        err1 = ""
        if sub_ok:
            try:
                st, msg = poll_submission_result(driver, timeout=12.0)
                ok1 = st == "correct" or st == "unknown"
                err1 = "" if ok1 else msg
            except Exception as e:
                err1 = f"poll_error:{e}"
        else:
            err1 = "submit_not_clicked"

        results.append(
            QuestionResult(
                question_id=qid,
                question_kind="mcq",
                question_preview=preview,
                attempt1_ok=ok1,
                attempt1_error=err1,
                attempt2_ok=False,
                attempt2_error="",
                sql_used=picked[:8000],
                review_json=review,
            )
        )

        seen.add(fresh_sig)
        time.sleep(1.0)

    return results

def run_coding_lab_section(
    driver,
    wait: WebDriverWait,
    *,
    generate_sql_fn: Callable[[str, Optional[str], str], str],
    skip_claude: bool,
    review_fn: Optional[Callable[[str], dict]],
    log: LogFn,
    section_index: int,
) -> list[QuestionResult]:
    results: list[QuestionResult] = []

    has_container = wait_for_coding_cards_container(driver, log, timeout=90.0)
    if not has_container:
        log("Coding lab: codingCardsContainer not found — waiting 10s and retrying…")
        time.sleep(10.0)
        has_container = wait_for_coding_cards_container(driver, log, timeout=20.0)

    card_els: list = []

    if has_container:
        try:
            container = driver.find_element(By.CSS_SELECTOR, '[data-testid="codingCardsContainer"]')
            card_els = container.find_elements(By.CSS_SELECTOR, '[data-testid="card-container"]')
            n = len(card_els)
            log(f"Coding lab: {n} problem(s) from cards container.")
        except NoSuchElementException:
            has_container = False

    # No cards container — detect from IDE directly
    if not has_container:
        if not wait_for_coding_ide_ready(driver, wait, log):
            # Last resort: check for writable Ace
            has_writable_ace = False
            try:
                has_writable_ace = bool(driver.execute_script(
                    """
                    var list = document.querySelectorAll('.ace_editor');
                    for (var i = 0; i < list.length; i++) {
                        if (list[i].closest('[data-testid="markdown-codeblock"]')) continue;
                        if (list[i].offsetParent !== null) return true;
                    }
                    return false;
                    """
                ))
            except Exception:
                pass
            if not has_writable_ace:
                log("Coding lab: no coding UI detected.")
                results.append(QuestionResult(
                    question_id=f"codinglab-s{section_index + 1}-missing-ui",
                    question_kind="coding_lab",
                    question_preview="coding lab UI missing",
                    attempt1_ok=False,
                    attempt1_error="coding_lab_ui_not_found",
                    attempt2_ok=False,
                    attempt2_error="",
                    sql_used="",
                    review_json=None,
                ))
                return results

        # Read problem count from IDE counter
        cur_idx, n = get_coding_problem_count_and_current(driver)
        if n <= 0:
            n = 1  # assume at least 1
        log(f"Coding lab: {n} problem(s) detected from IDE counter.")

    # -----------------------------------------------------------------------
    # Main loop — navigate purely by index, use Next button or card click
    # -----------------------------------------------------------------------
    prev_stem = ""
    for idx in range(n):
        qid = f"codinglab-s{section_index + 1}-{idx + 1}"
        log(f"--- Coding lab {idx + 1}/{n} ---")

        # Navigate to the problem
        if has_container and card_els:
            if idx == 0:
                open_coding_problem_on_card(driver, card_els[0], log)
            else:
                # Try Next button first, fall back to card click
                if not click_next_problem_button(driver, log):
                    if idx < len(card_els):
                        open_coding_problem_on_card(driver, card_els[idx], log)
                    else:
                        # Fall back to PROBLEMS LIST
                        click_problems_list_button(driver, log)
                        time.sleep(0.3)
                        rows = driver.find_elements(
                            By.CSS_SELECTOR,
                            "div.sc-limVHe, div[class*='limVHe'], div.sc-gsCAQV, div[class*='gsCAQV']"
                        )
                        visible_rows = [r for r in rows if r.is_displayed()]
                        if idx < len(visible_rows):
                            js_click(driver, visible_rows[idx])
                            time.sleep(0.85)
        else:
            # IDE-only mode: use Next button for idx > 0
            if idx > 0:
                if not click_next_problem_button(driver, log):
                    log(f"Could not navigate to problem {idx + 1} — stopping.")
                    break

        if not wait_for_coding_ide_ready(driver, wait, log):
            results.append(QuestionResult(
                question_id=qid,
                question_kind="coding_lab",
                question_preview=f"problem_{idx + 1}",
                attempt1_ok=False,
                attempt1_error="coding_ide_not_ready",
                attempt2_ok=False,
                attempt2_error="",
                sql_used="",
                review_json=None,
            ))
            continue

        # Wait for stem to change from previous problem
        if idx > 0 and prev_stem:
            deadline = time.time() + 15.0
            stem = ""
            while time.time() < deadline:
                candidate = read_coding_lab_stem(driver, wait)
                if candidate and candidate != prev_stem:
                    stem = candidate
                    break
                time.sleep(0.4)
            if not stem:
                log(f"Stem did not change after navigation to problem {idx + 1} — using current.")
                stem = read_coding_lab_stem(driver, wait)
        else:
            stem = read_coding_lab_stem(driver, wait)

        prev_stem = stem
        preview = (stem[:240] + "…") if len(stem) > 240 else (stem or f"problem_{idx + 1}")

        review: dict | None = None
        if review_fn is not None and stem.strip():
            try:
                review = review_fn(stem)
            except Exception as e:
                review = {"review_error": str(e)}

        lang = read_coding_lab_language(driver)
        time.sleep(0.25)
        starter = read_coding_solution_ace_value(driver)
        bundle = f"{stem}\n\n---INTERNAL_STARTER---\n{starter}\n---INTERNAL_LANG---\n{lang}"

        code1 = ""
        tc_passed, tc_total, tc_failed = -1, -1, -1
        if not skip_claude:
            try:
                code1 = generate_sql_fn(bundle, None, "coding_lab")
            except Exception as e:
                log(f"Claude coding_lab error: {e}")
                results.append(QuestionResult(
                    question_id=qid,
                    question_kind="coding_lab",
                    question_preview=preview,
                    attempt1_ok=False,
                    attempt1_error=f"claude:{e}",
                    attempt2_ok=False,
                    attempt2_error="",
                    sql_used="",
                    review_json=review,
                ))
                continue

        ok1 = False
        err1 = ""
        ok2 = False
        err2 = ""
        used = code1

        if not skip_claude:
            pasted = paste_into_ace(driver, wait, code1, log, scope_root=None)
            submitted = click_submit_solution(driver, wait, log, "coding_lab", scope_root=None)
            if pasted and submitted:
                st1, msg1, tc_passed, tc_total = poll_coding_submission_result(driver)
                ok1 = st1 == "correct"
                err1 = msg1 if st1 != "correct" else ""
                tc_failed = (tc_total - tc_passed) if tc_passed >= 0 and tc_total > 0 else -1
            else:
                err1 = "paste_or_submit_failed"

            if not ok1 and err1 and "paste" not in err1 and "claude" not in err1:
                try:
                    code2 = generate_sql_fn(bundle, err1, "coding_lab")
                    used = code2
                    if paste_into_ace(driver, wait, code2, log, scope_root=None) and \
                       click_submit_solution(driver, wait, log, "coding_lab", scope_root=None):
                        st2, msg2, tc_passed, tc_total = poll_coding_submission_result(driver)
                        ok2 = st2 == "correct"
                        err2 = msg2 if st2 != "correct" else ""
                        tc_failed = (tc_total - tc_passed) if tc_passed >= 0 and tc_total > 0 else tc_failed
                except Exception as e:
                    err2 = f"retry_claude:{e}"
        else:
            err1 = "skip_claude_no_submit"

        results.append(QuestionResult(
            question_id=qid,
            question_kind="coding_lab",
            question_preview=preview,
            attempt1_ok=ok1,
            attempt1_error="" if ok1 else err1,
            attempt2_ok=ok2,
            attempt2_error=err2,
            sql_used=("" if skip_claude else used)[:8000],
            review_json=review,
            testcases_passed=tc_passed,
            testcases_total=tc_total,
            testcases_failed=tc_failed,
        ))
        time.sleep(0.75)

    return results
def wait_for_sql_ace_ready(driver, wait: WebDriverWait, log: LogFn, timeout: float = 30.0) -> bool:
    """Wait until a writable Ace editor is visible and the SQL submit button is present."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        # Check Ace editor is visible
        try:
            has_ace = bool(driver.execute_script(
                """
                var list = document.querySelectorAll('.ace_editor');
                for (var i = 0; i < list.length; i++) {
                    if (list[i].closest('[data-testid="markdown-codeblock"]')) continue;
                    if (list[i].offsetParent !== null) return true;
                }
                return false;
                """
            ))
        except Exception:
            has_ace = False

        # Check submit button is present
        has_submit = False
        for sel in ("#submitCode", "[data-testid='sql-submit-button']"):
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                if any(e.is_displayed() for e in els):
                    has_submit = True
                    break
            except Exception:
                continue

        if has_ace and has_submit:
            log("SQL Ace editor and submit button ready.")
            return True

        time.sleep(0.4)

    log("Timed out waiting for SQL Ace editor to be ready.")
    return False
def run_multi_section_flow(
    driver,
    wait: WebDriverWait,
    *,
    generate_sql_fn: Callable[[str, Optional[str], str], str],
    mcq_pick_fn: Optional[McqPickFn],
    skip_claude: bool,
    review_fn: Optional[Callable[[str], dict]],
    section_step_wait_sec: float,
    log: LogFn,
) -> tuple[list[QuestionResult], Optional[str]]:
    """
    Completes all sections in order. After each section, waits for the
    section cards page to reappear and checks for remaining sections.
    Skips already-completed sections and stops when no more are available.
    """
    results: list[QuestionResult] = []

    if not wait_for_section_cards_page(driver, wait, log, timeout=30.0):
        return results, "No AttemptCardWrapper on page"

    cards0 = list_attempt_section_cards(driver)
    if not cards0:
        return results, "No AttemptCardWrapper on page"

    n = len(cards0)
    plan: list[tuple[str, str]] = [parse_section_exam_kind_from_card(c) for c in cards0]
    log(
        f"Multi-section: {n} card(s) — "
        + "; ".join(f"{i + 1}:{lab!r}→{k}" for i, (k, lab) in enumerate(plan))
    )

    si = 0
    while si < n:
        log(f"=== Section {si + 1}/{n} ===")

        # After first section, wait for cards page to reappear
        if si > 0:
            log(f"Waiting for section overview before section {si + 1}…")
            # Give portal time to load next section cards after Proceed
            time.sleep(2.0)
            if not wait_for_section_cards_page(driver, wait, log, timeout=90.0):
                # Even if cards don't appear, check if we landed directly
                # on a new section (MCQ / coding / SQL already visible)
                if _wait_for_mcq_radio_groups(driver, log, timeout=5.0):
                    log("MCQ page detected directly after End Section — running MCQ runner.")
                    results.extend(
                        run_section_and_end(
                            driver,
                            wait,
                            kind="mcq",
                            exam_label="mcq (auto-detected)",
                            section_index=si,
                            generate_sql_fn=generate_sql_fn,
                            mcq_pick_fn=mcq_pick_fn,
                            skip_claude=skip_claude,
                            review_fn=review_fn,
                            log=log,
                        )
                    )
                    si += 1
                    continue
                elif page_looks_like_coding_lab(driver) or wait_for_coding_cards_container(driver, log, timeout=5.0):
                    log("Coding lab detected directly after End Section — running coding runner.")
                    results.extend(
                        run_section_and_end(
                            driver,
                            wait,
                            kind="coding",
                            exam_label="coding (auto-detected)",
                            section_index=si,
                            generate_sql_fn=generate_sql_fn,
                            mcq_pick_fn=mcq_pick_fn,
                            skip_claude=skip_claude,
                            review_fn=review_fn,
                            log=log,
                        )
                    )
                    si += 1
                    continue
                else:
                    log(f"Section cards page did not reappear before section {si + 1} — stopping.")
                    break

        # Re-fetch cards fresh every iteration
        cards = list_attempt_section_cards(driver)
        if not cards:
            log("No section cards found — stopping.")
            break

        # Find the next incomplete section starting from si
        target_card = None
        target_si = si
        for idx in range(si, len(cards)):
            try:
                card = cards[idx]
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", card)
                time.sleep(0.3)
                if section_card_likely_completed(card):
                    log(f"Section {idx + 1} already completed — checking next.")
                    continue
                target_card = card
                target_si = idx
                break
            except StaleElementReferenceException:
                continue

        if target_card is None:
            log("All remaining sections are completed — done.")
            break

        # Update n in case more cards appeared
        n = max(n, len(cards))
        planned_kind, planned_label = plan[target_si] if target_si < len(plan) else ("sql", "")
        kind, exam_label = parse_section_exam_kind_from_card(target_card)
        log(f"Section {target_si + 1}/{n} exam label: {exam_label!r} → {kind}")

        if not click_start_or_resume_section_on_card(driver, target_card, log):
            if section_card_likely_completed(target_card):
                log(f"Section {target_si + 1} has no entry control (likely completed) — next.")
                si = target_si + 1
                continue
            results.append(
                QuestionResult(
                    question_id=f"section-{target_si + 1}-gate",
                    question_kind=kind,
                    question_preview="start_or_resume_section_on_card",
                    attempt1_ok=False,
                    attempt1_error="section_entry_disabled_or_missing",
                    attempt2_ok=False,
                    attempt2_error="",
                    sql_used="",
                    review_json=None,
                )
            )
            si = target_si + 1
            continue

        log(f"Pausing {section_step_wait_sec:.0f}s after card Resume/Start Section…")
        time.sleep(max(0.0, float(section_step_wait_sec)))

        if not click_inner_section_start(driver, wait, log):
            results.append(
                QuestionResult(
                    question_id=f"section-{target_si + 1}-inner",
                    question_kind=kind,
                    question_preview="click_inner_section_start",
                    attempt1_ok=False,
                    attempt1_error="inner_section_start_missing",
                    attempt2_ok=False,
                    attempt2_error="",
                    sql_used="",
                    review_json=None,
                )
            )
            si = target_si + 1
            continue

        log(f"Pausing {section_step_wait_sec:.0f}s after inner section control…")
        time.sleep(max(0.0, float(section_step_wait_sec)))

        # Resolve actual kind from live page
        kind, exam_label = resolve_section_runner_kind(
            driver,
            target_card,
            log,
            planned_kind=planned_kind,
            planned_label=planned_label,
        )
        log(f"Section {target_si + 1} runner: {kind!r} (label: {exam_label!r})")

        results.extend(
            run_section_and_end(
                driver,
                wait,
                kind=kind,
                exam_label=exam_label,
                section_index=target_si,
                generate_sql_fn=generate_sql_fn,
                mcq_pick_fn=mcq_pick_fn,
                skip_claude=skip_claude,
                review_fn=review_fn,
                log=log,
            )
        )

        log(f"Finished section {target_si + 1}/{n}.")
        si = target_si + 1

    return results, None

def run_sql_coding_question_queue(
    driver,
    wait: WebDriverWait,
    *,
    generate_sql_fn: Callable[[str, Optional[str], str], str],
    skip_claude: bool,
    review_fn: Optional[Callable[[str], dict]],
    log: LogFn,
    section_index: int = 0,
) -> tuple[list[QuestionResult], str | None]:

    if page_looks_like_coding_lab(driver) or wait_for_coding_cards_container(driver, log, timeout=3.0):
        log("Coding lab page detected — switching to coding lab runner.")
        rows = run_coding_lab_section(
            driver, wait,
            generate_sql_fn=generate_sql_fn,
            skip_claude=skip_claude,
            review_fn=review_fn,
            log=log,
            section_index=section_index,
        )
        return rows, None

    # Wait for SQL Ace editor to be ready before collecting questions
    if not wait_for_sql_ace_ready(driver, wait, log, timeout=45.0):
        log("SQL Ace editor not ready — attempting to collect questions anyway.")

    results: list[QuestionResult] = []
    entries = collect_question_entries(driver)
    if not entries:
        entries = [(qid, "sql") for qid in collect_question_ids(driver)]
    log(f"Found {len(entries)} question(s) (SQL Ace queue).")
    if not entries:
        return results, "No questions found (check page state / selectors)."

    for i, (qid, qkind) in enumerate(entries, start=1):
        log(f"--- Question {i}/{len(entries)} ({qid[:8]}…) [{qkind}] ---")

        if not focus_question(driver, qid, log):
            results.append(QuestionResult(
                question_id=qid,
                question_kind=qkind,
                question_preview="",
                attempt1_ok=False,
                attempt1_error="focus_failed",
                attempt2_ok=False,
                attempt2_error="",
                sql_used="",
                review_json=None,
            ))
            continue

        # Wait for Ace to be ready for this specific question
        if not wait_for_sql_ace_ready(driver, wait, log, timeout=20.0):
            log(f"Ace not ready for question {qid[:8]} — skipping.")
            results.append(QuestionResult(
                question_id=qid,
                question_kind=qkind,
                question_preview="",
                attempt1_ok=False,
                attempt1_error="ace_not_ready",
                attempt2_ok=False,
                attempt2_error="",
                sql_used="",
                review_json=None,
            ))
            continue

        scope = get_question_scope_root(driver, qid)
        qtext = get_question_markdown(driver, qid)
        preview = (qtext[:240] + "…") if len(qtext) > 240 else qtext

        review: dict | None = None
        if review_fn is not None and qtext.strip():
            try:
                review = review_fn(qtext)
            except Exception as e:
                review = {"review_error": str(e)}

        sql1 = ""
        if not skip_claude:
            try:
                sql1 = generate_sql_fn(qtext, None, qkind)
            except Exception as e:
                log(f"Claude error (gen): {e}")
                results.append(QuestionResult(
                    question_id=qid,
                    question_kind=qkind,
                    question_preview=preview,
                    attempt1_ok=False,
                    attempt1_error=f"claude:{e}",
                    attempt2_ok=False,
                    attempt2_error="",
                    sql_used="",
                    review_json=review,
                ))
                continue

        ok1 = False
        err1 = ""
        if not skip_claude:
            pasted = paste_into_ace(driver, wait, sql1, log, scope_root=scope)
            if not pasted:
                log(f"Paste failed for question {qid[:8]} — retrying after 2s.")
                time.sleep(2.0)
                pasted = paste_into_ace(driver, wait, sql1, log, scope_root=scope)

            submitted = False
            if pasted:
                submitted = click_submit_solution(driver, wait, log, qkind, scope_root=scope)
                if not submitted:
                    log(f"Submit failed for question {qid[:8]} — retrying after 1s.")
                    time.sleep(1.0)
                    submitted = click_submit_solution(driver, wait, log, qkind, scope_root=scope)

            if pasted and submitted:
                st1, msg1 = poll_submission_result(driver)
                ok1 = st1 == "correct"
                err1 = msg1 if st1 != "correct" else ""
            else:
                err1 = f"paste={'ok' if pasted else 'fail'}_submit={'ok' if submitted else 'fail'}"
        else:
            ok1 = False
            err1 = "skip_claude_no_submit"

        ok2 = False
        err2 = ""
        sql_used = sql1
        if not skip_claude and not ok1 and "paste=fail" not in err1 and "claude" not in err1:
            try:
                sql2 = generate_sql_fn(qtext, err1, qkind)
                sql_used = sql2
                pasted2 = paste_into_ace(driver, wait, sql2, log, scope_root=scope)
                if pasted2 and click_submit_solution(driver, wait, log, qkind, scope_root=scope):
                    st2, msg2 = poll_submission_result(driver)
                    ok2 = st2 == "correct"
                    err2 = msg2 if st2 != "correct" else ""
            except Exception as e:
                err2 = f"retry_claude:{e}"

        results.append(QuestionResult(
            question_id=qid,
            question_kind=qkind,
            question_preview=preview,
            attempt1_ok=ok1,
            attempt1_error="" if ok1 else err1,
            attempt2_ok=ok2,
            attempt2_error=err2,
            sql_used=("" if skip_claude else sql_used)[:8000],
            review_json=review,
        ))
        time.sleep(0.5)

    return results, None
def _parse_test_case_counts(driver) -> tuple[int, int]:
    """
    Parse 'X / Y Test Cases Passed' from the page.
    Returns (passed, total). Returns (-1, -1) if not found.
    """
    pattern = re.compile(r"(\d+)\s*/\s*(\d+)\s*Test Cases? Passed", re.IGNORECASE)
    for el in driver.find_elements(By.TAG_NAME, "span"):
        try:
            txt = (el.text or "").strip()
            m = pattern.search(txt)
            if m:
                return int(m.group(1)), int(m.group(2))
        except Exception:
            continue
    try:
        body = driver.find_element(By.TAG_NAME, "body").text
        m = pattern.search(body)
        if m:
            return int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return -1, -1


def poll_coding_submission_result(
    driver, timeout: float = 60.0, interval: float = 0.35
) -> tuple[str, str, int, int]:
    """
    Coding lab specific poll — waits for 'X / Y Test Cases Passed' span.

    Returns (status, message, passed, total) where:
        status  : 'correct' | 'failed' | 'unknown'
        message : human-readable detail
        passed  : number of test cases passed (-1 if unknown)
        total   : total test cases (-1 if unknown)

    timeout is 60s to allow coding submissions time to compile and run.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        passed, total = _parse_test_case_counts(driver)
        if passed >= 0 and total > 0:
            if passed == total:
                return (
                    "correct",
                    f"{passed}/{total} Test Cases Passed",
                    passed,
                    total,
                )
            else:
                failed = total - passed
                return (
                    "failed",
                    f"{passed}/{total} Test Cases Passed — {failed} failed",
                    passed,
                    total,
                )
        time.sleep(interval)
    return "unknown", "No test case result detected within timeout.", -1, -1

def run_assessment_flow(
    *,
    login_url: str,
    assessment_url: str,
    username: str,
    password: str,
    headless: bool,
    post_login_wait: float,
    skip_claude: bool,
    generate_sql_fn: Callable[[str, Optional[str], str], str],
    review_fn: Optional[Callable[[str], dict]] = None,
    log: LogFn = _noop_log,
    use_otp_login: bool = False,
    otp_phone: str = "",
    otp_code: str = "",
    otp_wait_manual_seconds: float = 75.0,
    phone_input_css: str = "",
    resume_mode: bool = False,
    mcq_pick_fn: Optional[McqPickFn] = None,
    section_step_wait_sec: float = 30.0,
) -> tuple[list[QuestionResult], str | None]:
    """
    ``generate_sql_fn(question_markdown, previous_error_or_none, question_kind)``
    → solution text. ``question_kind`` is ``\"sql\"``, ``\"coding\"``, or ``\"coding_lab\"``.

    ``mcq_pick_fn(stem, options, previous_error)`` → exact ``data-testid`` string for MCQ sections.

    ``review_fn(question_markdown)`` → dict (optional)

    resume_mode=False  →  **Get Access** path when shown; if only **Resume** appears, same steps as resume (Resume → Continue → Resume Section…).
    resume_mode=True   →  Resume → Continue → Resume Section (lens) → Resume Section (testid)

    If ``AttemptCardWrapper`` cards are present after that flow, runs **multi-section** mode
    (card **Resume Section** or **Start Section**, Resume first → ``section_step_wait_sec`` → inner Resume/Start, Resume first → wait → MCQ / SQL / coding lab).
    """

    driver = None
    results: list[QuestionResult] = []
    try:
        driver = build_driver(headless=headless)
        wait = WebDriverWait(driver, 25)

        log("Opening login URL…")
        driver.get(login_url.strip())
        if use_otp_login and (otp_phone or "").strip():
            try_otp_login(
                driver,
                wait,
                otp_phone.strip(),
                (otp_code or "").strip() or None,
                otp_wait_manual_seconds,
                phone_input_css,
                log,
            )
        else:
            try_login(driver, wait, username, password, log)
        log(f"Waiting {post_login_wait:.0f}s for manual steps (SSO, 2FA)…")
        time.sleep(max(0.0, post_login_wait))

        log("Navigating to assessment URL…")
        driver.get(assessment_url.strip())
        time.sleep(1.5)

        # ------------------------------------------------------------------
        # Branch: fresh start vs. resume
        # ------------------------------------------------------------------
        if resume_mode:
            log("Resume mode selected.")
            ok, reason = _run_resume_flow(driver, wait, log)
        else:
            log("Start mode selected.")
            ok, reason = _run_start_flow(driver, wait, log)

        if not ok:
            return results, reason

        time.sleep(0.6)
        if driver.find_elements(By.CSS_SELECTOR, '[data-testid="AttemptCardWrapper"]'):
            ms, merr = run_multi_section_flow(
                driver,
                wait,
                generate_sql_fn=generate_sql_fn,
                mcq_pick_fn=mcq_pick_fn,
                skip_claude=skip_claude,
                review_fn=review_fn,
                section_step_wait_sec=section_step_wait_sec,
                log=log,
            )
            results.extend(ms)
            if merr:
                return results, merr
        else:
            if _wait_for_mcq_radio_groups(driver, log, timeout=10.0):
                kind = "mcq"
                exam_label = "Multiple Choice Exam (single section)"
            elif page_looks_like_coding_lab(driver) or wait_for_coding_cards_container(driver, log, timeout=12.0):
                kind = "coding"
                exam_label = "coding lab (single section)"
            else:
                kind = "sql"
                exam_label = "sql (single section)"

            log(f"Single section detected as: {kind!r} ({exam_label})")
            results.extend(
                run_section_and_end(
                    driver,
                    wait,
                    kind=kind,
                    exam_label=exam_label,
                    section_index=0,
                    generate_sql_fn=generate_sql_fn,
                    mcq_pick_fn=mcq_pick_fn,
                    skip_claude=skip_claude,
                    review_fn=review_fn,
                    log=log,
                )
            )

            # After finishing, check if section cards page appeared
            # (some portals show cards only after the first section completes)
            if wait_for_section_cards_page(driver, wait, log, timeout=15.0):
                log("Section cards appeared after single section — checking for more sections.")
                ms, merr = run_multi_section_flow(
                    driver,
                    wait,
                    generate_sql_fn=generate_sql_fn,
                    mcq_pick_fn=mcq_pick_fn,
                    skip_claude=skip_claude,
                    review_fn=review_fn,
                    section_step_wait_sec=section_step_wait_sec,
                    log=log,
                )
                results.extend(ms)
                if merr:
                    return results, merr
    except TimeoutException as e:
        return results, f"Timeout: {e}"
    except WebDriverException as e:
        return results, f"Browser error: {e}"
    except Exception as e:
        return results, f"Unexpected error: {e}"
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
    return results, None