import html
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["NINCASE_DISCORD_WEBHOOK_URL"]
KST = timezone(timedelta(hours=9))

# 생존 알림 주기 (초) — 현재 10분(600초). 1시간은 3600, 2시간은 7200
HEARTBEAT_INTERVAL_SEC = 600
# 특정 스토어가 연속으로 로드 실패할 때 경고를 보낼 기준 횟수
CONSECUTIVE_FAIL_THRESHOLD = 10

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

HTTP_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}

STORES = [
    {
        "name": "한국닌텐도 공홈",
        "url": "https://store.nintendo.co.kr/beeapssabkor",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["품절"],
        "cart_selector": "#product-addtocart-button",
        "use_http_first": False,
    },
    {
        "name": "컴퓨존",
        "url": "https://www.compuzone.co.kr/product/product_detail.htm?ProductNo=1393911",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["품절상품 재입고 알림", "재입고 알림 신청", "입고 지연 상품입니다"],
        "cart_selector": None,
        "use_http_first": True,
    },
    {
        "name": "예스24",
        "url": "https://www.yes24.com/product/goods/197207916",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["일시품절"],
        "cart_selector": None,
        "use_http_first": True,
    },
    {
        "name": "겜우리",
        "url": "https://gamewoori.com/product/%EB%8B%8C%ED%85%90%EB%8F%84-%EC%8A%A4%EC%9C%84%EC%B9%98-2-%ED%9C%B4%EB%8C%80%EC%9A%A9-%EC%BC%80%EC%9D%B4%EC%8A%A4-%EC%A0%A4%EB%8B%A4%EC%9D%98-%EC%A0%84%EC%84%A4-40%EC%A3%BC%EB%85%84-%EC%95%A0%EB%8B%88%EB%B2%84%EC%84%9C%EB%A6%AC-%EC%97%90%EB%94%94%EC%85%98/19521/",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["SOLD OUT", "[품절]"],
        "cart_selector": None,
        # Cafe24 기반은 HTML에 숨겨진 SOLD OUT이 포함될 수 있어 Playwright(보이는 텍스트)로 판별
        "use_http_first": False,
    },
    {
        "name": "게임터치몰",
        "url": "https://gametouchmall.com/product/%EB%8B%8C%ED%85%90%EB%8F%84-%EC%8A%A4%EC%9C%84%EC%B9%98-2-%EC%A0%95%ED%92%88-%ED%9C%B4%EB%8C%80%EC%9A%A9-%EC%BC%80%EC%9D%B4%EC%8A%A4-%EC%A0%A4%EB%8B%A4%EC%9D%98%EC%A0%84%EC%84%A4-40%EC%A3%BC%EB%85%84-%EC%95%A0%EB%8B%88%EB%B2%84%EC%84%9C%EB%A6%AC/2338/",
        "valid_keyword": "40주년",
        "sold_out_keywords": ["SOLD OUT", "재입고 알림 신청"],
        "cart_selector": None,
        "use_http_first": False,
    },
]


def now_kst() -> str:
    return datetime.now(KST).strftime("%H:%M:%S")


def format_error(err: Exception) -> str:
    msg = str(err).replace("\n", " ").strip()
    match = re.search(r"(net::ERR_[A-Z0-9_]+|Timeout \d+ms exceeded|\d{3} Client Error|\d{3} Server Error)", msg)
    if match:
        return f"{type(err).__name__}: {match.group(1)}"
    short = msg[:60] if msg else ""
    return f"{type(err).__name__}: {short}" if short else type(err).__name__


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


def decode_html(resp: requests.Response) -> str:
    raw = resp.content
    candidates = []
    if resp.encoding and resp.encoding.lower() not in ("iso-8859-1", "latin-1"):
        candidates.append(resp.encoding)
    if resp.apparent_encoding:
        candidates.append(resp.apparent_encoding)
    candidates.extend(["utf-8", "cp949", "euc-kr"])

    for enc in candidates:
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def check_store_http_sold_out(store: dict) -> bool:
    """가벼운 HTTP 요청으로 명확한 품절 상태만 빠르게 판별.
    재입고 의심이나 로드 실패 시 False를 반환해 Playwright로 정밀 재확인."""
    name = store["name"]
    try:
        resp = requests.get(store["url"], headers=HTTP_HEADERS, timeout=12)
        if resp.status_code != 200:
            print(f"[{name}] HTTP {resp.status_code} -> Playwright로 재확인")
            return False

        raw_html = decode_html(resp)
        plain = html.unescape(re.sub(r"<[^>]+>", " ", raw_html))
        if store["valid_keyword"] not in plain:
            return False

        upper_text = plain.upper()
        is_sold_out = any((kw.upper() in upper_text) for kw in store["sold_out_keywords"])
        if is_sold_out:
            print(f"[{name}] 품절 (HTTP)")
            return True
        return False
    except Exception as e:
        print(f"[{name}] HTTP 실패 ({format_error(e)}) -> Playwright로 재확인")
        return False


def check_store_playwright(context, store: dict) -> tuple[str, str]:
    name = store["name"]
    url = store["url"]
    valid_kw = store["valid_keyword"]

    # 스토어마다 독립 탭을 열어 이전 사이트 오류가 다음 사이트에 영향을 주지 않도록 격리
    page = context.new_page()
    try:
        # 이미지/폰트/미디어 로딩 차단으로 해외 IP 로딩 속도 개선
        page.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ("image", "media", "font")
            else route.continue_(),
        )

        goto_error = None
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
        except Exception as e:
            goto_error = e

        try:
            page.wait_for_function(
                f"() => document.body && document.body.innerText.includes('{valid_kw}')",
                timeout=12000,
            )
        except Exception as wait_err:
            if goto_error is not None:
                err_text = format_error(goto_error)
                print(f"[{name}] 페이지 이동 실패: {err_text}")
                return "failed", f"오류 ({err_text})"
            title = (page.title() or "").strip()
            print(f"[{name}] 로드 실패/지연 (건너뜀) | title={title} | {format_error(wait_err)}")
            return "failed", f"로드 실패/지연 (title: {title[:35]})"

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
    finally:
        try:
            page.close()
        except Exception:
            pass


def check_store(context, store: dict) -> tuple[str, str]:
    if store.get("use_http_first"):
        if check_store_http_sold_out(store):
            return "sold_out", "품절 (HTTP 정상)"
    return check_store_playwright(context, store)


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
            user_agent=USER_AGENT,
            locale="ko-KR",
            viewport={"width": 1280, "height": 800},
        )

        try:
            while True:
                cycle += 1
                for store in STORES:
                    name = store["name"]
                    if name in alerted_stores:
                        continue
                    try:
                        status, detail = check_store(context, store)
                        last_status[name] = detail
                        if status == "restocked":
                            alerted_stores.add(name)
                            fail_counts[name] = 0
                        elif status == "sold_out":
                            fail_counts[name] = 0
                        else:
                            fail_counts[name] += 1
                    except Exception as e:
                        err_text = format_error(e)
                        print(f"[{name}] 오류(건너뜀): {err_text}")
                        last_status[name] = f"오류 ({err_text})"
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
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
