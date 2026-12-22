"""Диагностика: python tools/diagnose.py"""
import asyncio, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx

from app.clients import (BROWSER_HEADERS, BOOK_LINK_RE, DEFAULT_CITY, LAN_BASE,
                         LAN_QUERY_PARAMS, LAN_SEARCH_PATHS, OVERPASS_MIRRORS,
                         UA, overpass_query)

TERM = "программирование"


async def check_lan():
    print("=== ЭБС Лань ===")
    found = None
    async with httpx.AsyncClient(timeout=20, headers=BROWSER_HEADERS, follow_redirects=True) as c:
        for path in LAN_SEARCH_PATHS:
            for param in LAN_QUERY_PARAMS:
                try:
                    r = await c.get(LAN_BASE + path, params={param: TERM})
                    n = len(set(BOOK_LINK_RE.findall(r.text)))
                    print(f"{'OK ' if n else '   '} {r.status_code}  {path}?{param}=…  ссылок на книги: {n}")
                    if n and not found:
                        found = (path, param, r.text)
                except Exception as e:
                    print(f"    ERR {path}?{param}: {type(e).__name__}")
                await asyncio.sleep(1)
        if not found:
            r = await c.get(LAN_BASE + "/books")
            n = len(set(BOOK_LINK_RE.findall(r.text)))
            print(f"\nКаталог /books без параметров: {r.status_code}, ссылок: {n}")
            Path("lan_books.html").write_text(r.text, encoding="utf-8")
            print("HTML сохранён в lan_books.html")
            if not n:
                print("Похоже на JS-рендеринг: открой e.lanbook.com/books, F12 → Network → XHR,")
                print("выполни поиск и посмотри реальный запрос — его и надо подключить.")
    if found:
        path, param, html = found
        Path("lan_search.html").write_text(html, encoding="utf-8")
        print(f'\nРАБОЧИЙ ВАРИАНТ: путь "{path}", параметр "{param}" (HTML в lan_search.html)')


async def check_overpass():
    print("\n=== Overpass (места) ===")
    q = overpass_query(DEFAULT_CITY["lat"], DEFAULT_CITY["lon"], 1500)
    async with httpx.AsyncClient(timeout=35, headers=UA) as c:
        for url in OVERPASS_MIRRORS:
            try:
                r = await c.post(url, data={"data": q})
                n = len(r.json().get("elements", [])) if r.status_code == 200 else 0
                print(f"{'OK ' if n else '   '} {r.status_code}  {url}  объектов: {n}")
            except Exception as e:
                print(f"    ERR {url}: {type(e).__name__}")


async def main():
    await check_lan()
    await check_overpass()


asyncio.run(main())