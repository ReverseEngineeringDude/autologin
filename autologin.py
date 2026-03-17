#!/usr/bin/env python3
"""
Auto-login script for campus WiFi portal.

Flow:
1. Check that the captive portal (172.16.100.1:8090) is reachable.
2. If internet is already working, exit.
3. Open a browser to http://172.16.100.1:8090.
4. If a login form is shown, fill username/password and submit.
5. If redirected to an external site (e.g. https://www.ssmpoly.ac.in/), treat as success.

Dependencies:
    pip install selenium webdriver-manager requests

You can pass credentials via CLI or environment variables:
    WIFI_USERNAME, WIFI_PASSWORD
CLI flags override env vars.
"""

import argparse
import os
import socket
import sys
import time

import requests
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException
from webdriver_manager.chrome import ChromeDriverManager


PORTAL_HOST = "172.16.100.1"
PORTAL_PORT = 8090
PORTAL_URL = f"http://{PORTAL_HOST}:{PORTAL_PORT}"
SUCCESS_HINT = "ssmpoly.ac.in"
CONNECT_TIMEOUT = 5
LOGIN_TIMEOUT = 30


def wifi_reachable() -> bool:
    try:
        with socket.create_connection((PORTAL_HOST, PORTAL_PORT), timeout=CONNECT_TIMEOUT):
            return True
    except OSError:
        return False


def already_online() -> bool:
    """If google's generate_204 returns without redirect, we have internet."""
    try:
        r = requests.get("https://www.google.com/generate_204", timeout=CONNECT_TIMEOUT, allow_redirects=False)
        return r.status_code in (204, 200) and "Location" not in r.headers
    except requests.RequestException:
        return False


def get_credentials(args) -> tuple[str, str]:
    username = args.username or os.getenv("WIFI_USERNAME")
    password = args.password or os.getenv("WIFI_PASSWORD")

    if not username or not password:
        print("[-] Username/password not provided. Use CLI flags or WIFI_USERNAME/WIFI_PASSWORD env vars.")
        sys.exit(1)

    return username, password


def setup_browser(headless: bool = False):
    options = webdriver.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    return driver


def find_first(driver, selectors):
    for sel in selectors:
        try:
            el = driver.find_element(By.CSS_SELECTOR, sel)
            if el:
                return el
        except Exception:
            continue
    raise RuntimeError(f"Could not find element using selectors: {selectors}")


def login_via_requests(username, password) -> bool:
    print("[*] Attempting high-speed login via direct request...")
    url = f"http://{PORTAL_HOST}:{PORTAL_PORT}/"
    # Cyberoam/Sophos typical login parameters
    data = {
        "mode": 191,
        "username": username,
        "password": password,
        "a": int(time.time() * 1000),
        "productType": 0,
    }
    try:
        # We send the POST request directly to the portal
        requests.post(url, data=data, timeout=5)
        # Give the portal a moment to process the authentication
        time.sleep(1)
        if already_online():
            print("[+] High-speed login successful!")
            return True
        print("[!] High-speed login did not result in internet access.")
        return False
    except Exception as e:
        print(f"[!] Quick login failed: {e}")
        return False


def login_via_browser(username: str, password: str, headless: bool = False) -> bool:
    print(f"[*] Starting browser (headless={headless})")
    driver = setup_browser(headless=headless)

    try:
        print(f"[*] Opening portal: {PORTAL_URL}")
        driver.get(PORTAL_URL)

        # If immediately redirected to external site, assume already logged in
        if SUCCESS_HINT in driver.current_url or not driver.current_url.startswith(("http://172.16.100.1", "https://172.16.100.1")):
            print(f"[+] Already logged in (redirected to {driver.current_url})")
            return True

        # Wait for username/password inputs (this page has no <form> tag)
        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "username"))
            )
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "password"))
            )
        except TimeoutException:
            current = driver.current_url
            print(f"[!] Username/password fields not detected quickly (URL: {current})")
            if SUCCESS_HINT in current or not current.startswith(("http://172.16.100.1", "https://172.16.100.1")):
                print("[+] Considered already logged in (no fields + external URL).")
                return True
            return False

        # Now fill the specific Cyberoam fields
        user_input = driver.find_element(By.ID, "username")
        pass_input = driver.find_element(By.ID, "password")

        print("[*] Filling credentials and submitting...")
        user_input.clear()
        user_input.send_keys(username)
        pass_input.clear()
        pass_input.send_keys(password)

        # Click the login button (wrapper div inside an <a href="javascript:submitRequest()">)
        try:
            login_anchor = driver.find_element(By.CSS_SELECTOR, "a[href^='javascript:submitRequest']")
            login_anchor.click()
        except Exception:
            # fallback: click by id on the inner div
            login_div = driver.find_element(By.ID, "loginbutton")
            login_div.click()

        def redirected(drv):
            # Store the current handle so we can return if needed
            original_handle = drv.current_window_handle
            try:
                for handle in drv.window_handles:
                    drv.switch_to.window(handle)
                    url = drv.current_url
                    if SUCCESS_HINT in url:
                        return True
                    # Any non-portal host
                    if not url.startswith(("http://172.16.100.1", "https://172.16.100.1")):
                        return True
                return False
            finally:
                # Always try to switch back to avoid leaving the driver in an inconsistent state
                try:
                    if drv.current_window_handle != original_handle:
                        drv.switch_to.window(original_handle)
                except Exception:
                    pass

        try:
            WebDriverWait(driver, LOGIN_TIMEOUT).until(redirected)
            print(f"[+] Login successful, now at {driver.current_url}")
            return True
        except Exception:
            print("[!] No redirect detected after login attempt; login may have failed.")
            return False

    finally:
        # Keep browser a bit if not headless so you can see result
        if not headless:
            time.sleep(5)
        driver.quit()


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Campus WiFi captive portal auto-login")
    parser.add_argument("-u", "--username", help="Portal username (or use WIFI_USERNAME env var)")
    parser.add_argument("-p", "--password", help="Portal password (or use WIFI_PASSWORD env var)")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    parser.add_argument("--monitor", action="store_true", help="Continuously monitor connection and re-login if needed")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Debug mode: run even if internet already works (portal still reachable).",
    )
    args = parser.parse_args()

    username, password = get_credentials(args)

    first_run = True
    while True:
        if not wifi_reachable():
            print("[-] Portal not reachable (WiFi disconnected or different network).")
            if not args.monitor:
                sys.exit(1)
            print("[*] Monitoring mode: waiting 10s for WiFi to connect...")
            time.sleep(10)
            continue

        if already_online() and not (args.debug and first_run):
            if not args.monitor:
                print("[+] Internet already working; no login needed. Use --debug to force portal login.")
                sys.exit(0)
            # Just wait for next check
        else:
            if args.debug and first_run:
                print("[*] Debug mode enabled: continuing even though internet may already be working.")

            # 1. Try high-speed request login first
            if not login_via_requests(username, password):
                # 2. Fallback to browser if needed
                print("[*] Falling back to browser-based login...")
                login_via_browser(username, password, headless=args.headless)

        if not args.monitor:
            break
        
        first_run = False
        print("[*] Monitoring: Connection OK. Checking again in 60s...")
        time.sleep(60)


if __name__ == "__main__":
    main()
