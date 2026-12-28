import os
import random
import time
import requests
from playwright.sync_api import sync_playwright

URL = "https://store.nintendo.co.kr/beeapssabkor"
WEBHOOK_URL = os.environ["NINCASE_DISCORD_WEBHOOK_URL"]

def send_discord_alert(is_test: bool = False):
    if is_test:
        content = "✅ **[테스트] 디스코드 웹후크 연결 성공!**\n재입고 시 이 채널로 바로 알림이 옵니다."
    else:
        content = (
            "@everyone **재입고 감지!**\n"
            "Nintendo Switch 2 휴대용 케이스 (젤다 40주년 에디션)\n"
            f"{URL}"
        )
    requests.post(WEBHOOK_URL, json={"content": content}, timeout=10).raise_for_status()
    print("디스코드 알림 전송 완료")

def check_page(page) -> bool:
    page.goto(URL, wait_until="domcontentloaded", timeout=30000)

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
        send_discord_alert(is_test=False)
        return True

    print("현재 품절 상태")
    return False

def main():
    # 수동 테스트 모드일 때는 바로 테스트 메시지만 보내고 종료
    if os.environ.get("TEST_WEBHOOK", "false").lower() == "true":
        send_discord_alert(is_test=True)
        return

    start = time.time()
    max_duration = 19800  # 5시간 30분 동안 공백 없이 30초 간격 연속 감시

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
