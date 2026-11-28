"""
Читает публичный Telegram-канал, переводит новые посты на русский
и отправляет их тебе через Telegram-бота.

Переменные окружения:
  BOT_TOKEN  - токен бота от @BotFather
  CHAT_ID    - твой chat id (узнать у @userinfobot)
  CHANNEL    - имя канала без @ (по умолчанию technologyinsiders)
"""
import os
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
CHANNEL = os.environ.get("CHANNEL", "technologyinsiders")
STATE_FILE = Path(__file__).parent / "last_id.txt"

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def fetch_page(before=None):
    url = f"https://t.me/s/{CHANNEL}" + (f"?before={before}" if before else "")
    return parse_posts(requests.get(url, headers=HEADERS, timeout=30).text)


def fetch_posts(since_id=None, max_pages=15):
    """Посты новее since_id (листает страницы назад), от старых к новым."""
    posts = {pid: t for pid, t in fetch_page()}
    for _ in range(max_pages):
        if since_id is None or not posts or min(posts) <= since_id + 1:
            break
        page = fetch_page(before=min(posts))
        if not page:
            break
        posts.update({pid: t for pid, t in page})
        time.sleep(1)
    return sorted(posts.items())


def parse_posts(html):
    soup = BeautifulSoup(html, "html.parser")
    posts = []
    for msg in soup.select("div.tgme_widget_message[data-post]"):
        post_id = int(msg["data-post"].split("/")[-1])
        text_div = msg.select_one("div.tgme_widget_message_text")
        text = ""
        if text_div:
            for br in text_div.find_all("br"):
                br.replace_with("\n")
            text = text_div.get_text().strip()

        # Опросы (poll): вопрос + варианты ответа
        poll_q = msg.select_one("[class*=poll_question]")
        if poll_q:
            options = [o.get_text(" ", strip=True)
                       for o in msg.select("[class*=poll_option_text]")]
            poll_text = "📊 " + poll_q.get_text(" ", strip=True)
            if options:
                poll_text += "\n" + "\n".join(f"• {o}" for o in options)
            text = (text + "\n\n" + poll_text).strip()

        posts.append((post_id, text))
    posts.sort()
    return posts


def translate(text):
    """Переводит текст кусками (лимит Google ~5000 символов)."""
    chunks, current = [], ""
    for para in text.split("\n"):
        if len(current) + len(para) + 1 > 4500:
            chunks.append(current)
            current = ""
        current += para + "\n"
    chunks.append(current)

    tr = GoogleTranslator(source="auto", target="ru")
    result = []
    for chunk in chunks:
        if chunk.strip():
            result.append(tr.translate(chunk) or chunk)
        else:
            result.append(chunk)
    return "\n".join(result).strip()


def send(text):
    """Отправляет сообщение, режет на части по 4000 символов (лимит Telegram 4096)."""
    for i in range(0, len(text), 4000):
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": text[i:i + 4000]},
            timeout=30,
        )
        r.raise_for_status()
        time.sleep(1)


def main():
    last_id = int(STATE_FILE.read_text().strip()) if STATE_FILE.exists() else None
    posts = fetch_posts(since_id=last_id)
    if not posts:
        print("Посты не найдены")
        return

    if last_id is None:
        # Первый запуск: отправляем только самый свежий пост, чтобы не заспамить
        new_posts = posts[-1:]
    else:
        new_posts = [p for p in posts if p[0] > last_id]

    for post_id, text in new_posts:
        link = f"https://t.me/{CHANNEL}/{post_id}"
        if text:
            try:
                body = translate(text)
            except Exception as e:
                print(f"Ошибка перевода {post_id}: {e}")
                body = text  # если перевод упал — шлём оригинал
        else:
            body = "📷 Пост без текста (фото/видео)"
        send(f"{body}\n\n🔗 Оригинал: {link}")
        STATE_FILE.write_text(str(post_id))
        print(f"Отправлен пост {post_id}")

    if not new_posts:
        print("Новых постов нет")


if __name__ == "__main__":
    main()
