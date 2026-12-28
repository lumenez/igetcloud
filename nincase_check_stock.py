import os
import random
import time
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["NINCASE_DISCORD_WEBHOOK_URL"]

STORES = [
    {
        "name": "한국닌텐도 공홈",
        "url": "https://store.nintendo.co.kr/beeapssabkor",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["품절"],
        "cart_selector": "#product-addtocart-button",
    },
    {
        "name": "겜우리",
        "url": "https://gamewoori.com/product/%EB%8B%8C%ED%85%90%EB%8F%84-%EC%8A%A4%EC%9C%84%EC%B9%98-2-%ED%9C%B4%EB%8C%80%EC%9A%A9-%EC%BC%80%EC%9D%B4%EC%8A%A4-%EC%A0%A4%EB%8B%A4%EC%9D%98-%EC%A0%84%EC%84%A4-40%EC%A3%BC%EB%85%84-%EC%95%A0%EB%8B%88%EB%B2%84%EC%84%9C%EB%A6%AC-%EC%97%90%EB%94%94%EC%85%98/19521/",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["SOLD OUT", "[품절]"],
        "cart_selector": None,
    },
    {
        "name": "컴퓨존",
        "url": "https://www.compuzone.co.kr/product/product_detail.htm?ProductNo=1393911",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["품절상품 재입고 알림", "재입고 알림 신청", "입고 지연 상품입니다"],
        "cart_selector": None,
    },
    {
        "name": "예스24",
        "url": "https://www.yes24.com/product/goods/197207916",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["일시품절"],
        "cart_selector": None,
    },
    {
        "name": "수정게임",
        "url": "https://m.sj-game.com/product/detail.html?product_no=4938&cate_no=1&display_group=3",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["SOLD OUT", "품절"],
        "cart_selector": None,
    },
]

def send_discord_alert(store_name: str = "", url: str = "", is_test: bool = False):
    if is_test:
        content = "✅ **[테스트] 디스코드 웹후크 연결 성공!**\n5개 쇼핑몰 중 재입고 시 이 채널로 바로 알림이 옵니다."
    else:
        content = (
            f"@everyone **[{store_name}] 재입고 감지!**\n"
            "Nintendo Switch 2 휴대용 케이스 (젤다 40주년 에디션)\n"
            f"{url}"
        )
    requests.post(WEBHOOK_URL, json={"content": content}, timeout=10).raise_for_status()
    print(f"디스코드 알림 전송 완료 ({store_name or '테스트'})")

def check_store(page, store: dict) -> bool:
    name = store["name"]
    url = store["url"]
    valid_kw = store["valid_keyword"]

    page.goto(url, wait_until="domcontentloaded", timeout=25000)

    try:
        page.wait_for_function(
            f"() => document.body && document.body.innerText.includes('{valid_kw}')",
            timeout=15000,
        )
    except Exception:
        title = page.title()
        print(f"[{name}] 로드 실패/지연 (건너뜀) | title={title}")
        return False

    text = page.inner_text("body")
    upper_text = text.upper()

    is_sold_out = any(
        (kw.upper() in upper_text) for kw in store["sold_out_keywords"]
    )
    has_cart_btn = (
        bool(store["cart_selector"])
        and page.locator(store["cart_selector"]).count() > 0
    )

    if (not is_sold_out) or has_cart_btn:
        send_discord_alert(store_name=name, url=url)
        return True

    print(f"[{name}] 품절")
    return False

def main():
    if os.environ.get("TEST_WEBHOOK", "false").lower() == "true":
        send_discord_alert(is_test=True)
        return

    start = time.time()
    max_duration = 19800  # 5시간 30분 연속 감시
    alerted_stores = set()  # 한 번 알림 보낸 곳은 중복 도배 방지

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
                for store in STORES:
                    if store["name"] in alerted_stores:
                        continue
                    try:
                        if check_store(page, store):
                            alerted_stores.add(store["name"])
                    except Exception as e:
                        print(f"[{store['name']}] 오류(건너뜀): {e}")

                sleep_sec = random.uniform(25, 35)
                if time.time() - start + sleep_sec >= max_duration:
                    break
                time.sleep(sleep_sec)
        finally:
            browser.close()

if __name__ == "__main__":
    main()
