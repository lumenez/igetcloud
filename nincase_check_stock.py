import os
import random
import time
import requests
from bs4 import BeautifulSoup

URL = "https://store.nintendo.co.kr/beeapssabkor"
WEBHOOK_URL = os.environ["NINCASE_DISCORD_WEBHOOK_URL"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}

def check_once(session: requests.Session) -> bool:
    res = session.get(URL, headers=HEADERS, timeout=15)
    res.raise_for_status()

    # res.content(바이트)로 넘겨 한글 UTF-8 인코딩 깨짐 방지
    soup = BeautifulSoup(res.content, "html.parser", from_encoding="utf-8")
    text = soup.get_text(" ", strip=True)

    if "젤다의 전설 40주년" not in text:
        title = soup.title.get_text(strip=True) if soup.title else "제목없음"
        print(f"로드 실패 | status={res.status_code} | url={res.url} | title={title} | 본문={text[:150]}")
        return False

    is_sold_out = "품절" in text
    add_to_cart_btn = soup.select_one("#product-addtocart-button")

    if (not is_sold_out) or add_to_cart_btn:
        payload = {
            "content": (
                "@everyone **재입고 감지!**\n"
                "Nintendo Switch 2 휴대용 케이스 (젤다 40주년 에디션)\n"
                f"{URL}"
            )
        }
        requests.post(WEBHOOK_URL, json=payload, timeout=10).raise_for_status()
        print("디스코드 알림 전송 완료")
        return True

    print("현재 품절 상태")
    return False

def main():
    start = time.time()
    max_duration = 270

    with requests.Session() as session:
        while True:
            try:
                if check_once(session):
                    break
            except Exception as e:
                print(f"요청 오류(재시도 예정): {e}")

            sleep_sec = random.uniform(25, 35)
            if time.time() - start + sleep_sec >= max_duration:
                break
            time.sleep(sleep_sec)

if __name__ == "__main__":
    main()
