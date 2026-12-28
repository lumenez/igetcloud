import os
import random
import time
import requests
from playwright.sync_api import sync_playwright

URL = "https://store.nintendo.co.kr/beeapssabkor"
WEBHOOK_URL = os.environ["NINCASE_DISCORD_WEBHOOK_URL"]

def send_discord_alert():
    payload = {
        "content": (
            "@everyone **재입고 감지!**\n"
            "Nintendo Switch 2 휴대용 케이스 (젤다 40주년 에디션)\n"
            f"{URL}"
        )
    }
    requests.post(WEBHOOK_URL, json=payload, timeout=10).raise_for_status()
    print("디스코드 알림 전송 완료")

def check_page(page) -> bool:
    page.goto(URL, wait_until="domcontentloaded", timeout=30000)

    # AWS WAF JS 챌린지 자동 통과 및 리로드 대기 (최대 20초)
    try:
        page.wait_for_function(
            "() => document.body && document.body.innerText.includes('젤다의 전설 40주년')",
            timeout=20000,
        )
    except Exception:
        title = page.title()
        snippet = page.inner_text("body")[:150].replace("\n", " ")
        print(f"로드 실패 | url={page.url} | title={title} | 본문={snippet}")
        return False

    text = page.inner_text("body")
    is_sold_out = "품절" in text
    has_cart_btn = page.locator("#product-addtocart-button").count() > 0

    if (not is_sold_out) or has_cart_btn:
        send_discord_alert()
        return True

    print("현재 품절 상태")
    return False

def main():
    start = time.time()
    max_duration = 240  # 브라우저 설치 시간 고려해 4분 동안 체크

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="ko-KR",
            viewport={"width": 1280, "height": 800},
        )
        page = context.new_page()

        try:
            while True:
                try:
                    if check_page(page):
                        break
                except Exception as e:
                    print(f"요청 오류(재시도 예정): {e}")

                sleep_sec = random.uniform(25, 35)
                if time.time() - start + sleep_sec >= max_duration:
                    break
                time.sleep(sleep_sec)
        finally:
            browser.close()

if __name__ == "__main__":
    main()
