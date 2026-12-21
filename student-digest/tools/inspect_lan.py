"""Подбор рабочего URL поиска ЭБС «Лань». Запуск: python tools/inspect_lan.py"""
import asyncio, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from app.clients import UA, LAN_BASE

PATHS = ["/search", "/books", "/catalog", "/search/book"]
PARAMS = ["query", "q", "text", "search", "keyword"]
TERM = "программирование"
BOOK_RE = re.compile(r"/book/\d+")


async def main():
    ok = []
    async with httpx.AsyncClient(timeout=15, headers=UA, follow_redirects=True) as c:
        for path in PATHS:
            for param in PARAMS:
                url = LAN_BASE + path
                try:
                    r = await c.get(url, params={param: TERM})
                    links = set(BOOK_RE.findall(r.text))
                    flag = "✅" if links else "  "
                    print(f"{flag} {r.status_code}  {path:<14} ?{param}=<запрос>   ссылок на книги: {len(links)}")
                    if links:
                        ok.append((url, param, r.text))
                except Exception as e:
                    print(f"   ERR {path} ?{param}: {type(e).__name__}")
                await asyncio.sleep(1)          # вежливая пауза
    if ok:
        url, param, html = ok[0]
        Path("lan_search.html").write_text(html, encoding="utf-8")
        print(f"\nРАБОЧИЙ ВАРИАНТ: LAN_SEARCH_URL = \"{url}\"   LAN_QUERY_PARAM = \"{param}\"")
        print("HTML сохранён в lan_search.html — открой и посмотри структуру карточек.")
    else:
        print("\nНи один вариант не дал ссылок. Открой e.lanbook.com в браузере, F12 → Network,")
        print("выполни поиск и посмотри реальный URL запроса — подставь его в clients.py.")


asyncio.run(main())