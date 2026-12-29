"""Logowanie CareLink z wypelnionym formularzem (osobny proces, wlasny venv).
Dane: JSON na stdin {login, password, us, out}."""
import json, re, sys, time, types
from pathlib import Path
import requests
from selenium.webdriver.common.by import By
from seleniumwire import webdriver

COMMIT = "a627bd955932c06b3619a58332830b8ffdafddc7"  # sprawdzona wersja ondrej1024
URL = f"https://raw.githubusercontent.com/ondrej1024/carelink-python-client/{COMMIT}/carelink_carepartner_api_login.py"
USER_CSS = "input[name=username], input#username, input[type=email], input[autocomplete=username], input[type=text]"


def autofill(driver, login, password):
    """Wypelnia puste, widoczne pola (takze logowanie dwuetapowe). Nie klika."""
    for css, value in ((USER_CSS, login), ("input[type=password]", password)):
        if not value:
            continue
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, css):
                if el.is_displayed() and el.is_enabled() and not el.get_attribute("value"):
                    el.send_keys(value)
                    break
        except Exception:
            pass  # strona sie przeladowuje


def main():
    args = json.load(sys.stdin)
    script = Path(__file__).with_name(".carelink_upstream.py")
    if not script.exists():
        resp = requests.get(URL, timeout=30)
        resp.raise_for_status()
        script.write_bytes(resp.content)

    def do_captcha(url, redirect_url):
        driver = webdriver.Firefox()
        filled = set()
        try:
            driver.get(url)
            end = time.time() + 600
            while time.time() < end:
                for r in driver.requests:
                    location = r.response.headers.get("location", "") if r.response else ""
                    if redirect_url in location and "code=" in location:
                        code = re.search(r"code=([^&]+)", location).group(1)
                        state = re.search(r"state=([^&]+)", location)
                        return code, state.group(1) if state else None
                _ = driver.window_handles  # wyjatek, gdy operator zamknie okno
                # kazde pole raz na adres strony, by nie nadpisywac poprawek operatora
                page = driver.current_url
                if (page, "u") not in filled or (page, "p") not in filled:
                    for key, l, p, css in (("u", args["login"], "", USER_CSS),
                                           ("p", "", args["password"], "input[type=password]")):
                        if (page, key) not in filled and driver.find_elements(By.CSS_SELECTOR, css):
                            time.sleep(0.5)
                            autofill(driver, l, p)
                            filled.add((page, key))
                time.sleep(0.3)
            raise TimeoutError("Minelo 10 minut bez zalogowania")
        finally:
            driver.quit()

    # skrypt uruchamia main() przy imporcie, wiec ladujemy go bez tej koncowki
    source = script.read_text(encoding="utf-8").split("# Parse command line")[0]
    mod = types.ModuleType("upstream")
    exec(compile(source, str(script), "exec"), mod.__dict__)
    mod.do_captcha = do_captcha
    mod.logindata_file = args["out"]
    mod.main(args["us"])


if __name__ == "__main__":
    main()
