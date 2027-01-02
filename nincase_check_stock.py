import os
import random
import time
from datetime import datetime, timedelta, timezone
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["NINCASE_DISCORD_WEBHOOK_URL"]
KST = timezone(timedelta(hours=9))

# 생존 알림 주기 (초) — 기본 2시간(7200초). 1시간마다 받고 싶으면 3600으로 변경
HEARTBEAT_INTERVAL_SEC = 7200
# 특정 스토어가 연속으로 로드 실패할 때 경고를 보낼 기준 횟수
CONSECUTIVE_FAIL_THRESHOLD = 10

STORES = [
    {
        "name": "한국닌텐도 공홈",
        "url": "https://store.nintendo.co.kr/beeapssabkor",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["품절"],
        "cart_selector": "#product-addtocart-button",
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
]


def now_kst() -> str:
    return datetime.now(KST).strftime("%H:%M:%S")


def send_discord_message(content: str, label: str = "알림"):
    requests.post(WEBHOOK_URL, json={"content": content}, timeout=10).raise_for_status()
    print(f"디스코드 전송 완료 ({label})")


def send_discord_alert(store_name: str = "", url: str = "", is_test: bool = False):
    if is_test:
        content = "✅ **[테스트] 디스코드 웹후크 연결 성공!**\n재입고 시 이 채널로 바로 알림이 옵니다."
    else:
        content = (
            f"@everyone 🚨 **[{now_kst()}] [{store_name}] 재입고 감지!**\n"
            "Nintendo Switch 2 휴대용 케이스 (젤다 40주년 에디션)\n"
            f"{url}"
        )
    send_discord_message(content, label=store_name or "테스트")


def send_heartbeat(cycle: int, last_status: dict, is_first: bool = False):
    title = "🟢 감시 시작" if is_first else "⏳ 정상 감시 중"
    lines = [f"{title} **[{now_kst()}]** ({cycle}회차)"]
    for store in STORES:
        name = store["name"]
        status_text = last_status.get(name, "미확인")
        lines.append(f"- {name}: {status_text}")
    send_discord_message("\n".join(lines), label="생존 알림")


def check_store(page, store: dict) -> tuple[str, str]:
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
        return "failed", f"로드 실패/지연 (title: {title[:40]})"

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
        return "restocked", "🎉 재입고 감지됨"

    print(f"[{name}] 품절")
    return "sold_out", "품절 (정상 조회)"


def main():
    if os.environ.get("TEST_WEBHOOK", "false").lower() == "true":
        send_discord_alert(is_test=True)
        return

    start = time.time()
    max_duration = 19800  # 5시간 30분 연속 감시
    alerted_stores = set()
    last_status = {}
    fail_counts = {store["name"]: 0 for store in STORES}
    last_heartbeat = 0.0
    cycle = 0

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
                cycle += 1
                for store in STORES:
                    name = store["name"]
                    if name in alerted_stores:
                        continue
                    try:
                        status, detail = check_store(page, store)
                        last_status[name] = detail
                        if status == "restocked":
                            alerted_stores.add(name)
                            fail_counts[name] = 0
                        elif status == "sold_out":
                            fail_counts[name] = 0
                        else:
                            fail_counts[name] += 1
                    except Exception as e:
                        print(f"[{name}] 오류(건너뜀): {e}")
                        last_status[name] = f"오류 ({type(e).__name__})"
                        fail_counts[name] += 1

                    if fail_counts[name] == CONSECUTIVE_FAIL_THRESHOLD:
                        try:
                            send_discord_message(
                                f"⚠️ **[{now_kst()}] [{name}] {CONSECUTIVE_FAIL_THRESHOLD}회 연속 조회 실패**\n"
                                f"최근 상태: {last_status[name]}",
                                label=f"{name} 연속 실패 경고",
                            )
                        except Exception as we:
                            print(f"실패 경고 전송 오류: {we}")

                now_ts = time.time()
                if cycle == 1 or (now_ts - last_heartbeat >= HEARTBEAT_INTERVAL_SEC):
                    try:
                        send_heartbeat(cycle, last_status, is_first=(cycle == 1))
                        last_heartbeat = now_ts
                    except Exception as he:
                        print(f"생존 알림 전송 오류: {he}")

                sleep_sec = random.uniform(25, 35)
                if time.time() - start + sleep_sec >= max_duration:
                    break
                time.sleep(sleep_sec)
        except Exception as fatal_err:
            try:
                send_discord_message(
                    f"❌ **[{now_kst()}] 닌케이스 감시 스크립트 치명적 오류로 중단**\n`{str(fatal_err)[:300]}`",
                    label="치명적 오류",
                )
            except Exception:
                pass
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
