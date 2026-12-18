# МТ-202
# Исаев Максим — разбил сообщения на слова и убрал стоп-слова.
# Соболев Вадим — настроил лемматизацию и подсчёт частот.

"""Предобработка обращений в техническую поддержку. Запуск: python main.py."""

import argparse
import csv
import json
import re
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from pymorphy3 import MorphAnalyzer

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "05_tehnicheskaya_podderzhka.csv"
SCHEMA = {"message_id": "int", "channel": "str", "created_at": "datetime", "message": "str"}
FIELDS = {"URL": "urls", "EMAIL": "emails", "PHONE": "phones", "DATE": "dates", "PRICE": "prices"}

# Сначала захватываем целую ссылку, чтобы числа и даты внутри неё не считались дважды.
PATTERNS = {
    "URL": r"(?<![\w@])(?:https?://|www\.)[^\s|;,<>\"«»]+",
    "EMAIL": r"(?<![\w.+-])[\w%+-]+(?:\.[\w%+-]+)*@(?:[\w-]+\.)+[a-zа-яё]{2,}(?!\w)",
    "PHONE": (r"(?<![\w+])(?:\+7|8)[ \u00a0-]*(?:\(\d{3}\)|\d{3})"
              r"[ \u00a0-]*\d{3}[ \u00a0-]*\d{2}[ \u00a0-]*\d{2}(?!\w)"),
    "DATE": (r"(?<!\w)(?:\d{4}-\d{2}-\d{2}|\d{1,2}(?P<sep>[./-])"
             r"\d{1,2}(?P=sep)(?:\d{4}|\d{2}))(?!\w)"),
    "PRICE": (r"(?<!\w)(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?"
              r"[ \u00a0\u202f]*(?:₽|(?:рублей|рубля|рубль|руб|р|rub)\b\.?)"),
}
ENTITY = re.compile("|".join(f"(?P<{k}>{v})" for k, v in PATTERNS.items()), re.I)
MARKER = re.compile(r"\[(?:URL|EMAIL|PHONE|DATE|PRICE)\]")
WORD = re.compile(r"[а-яёa-z]+|[0-9]+", re.I)
# Удаляем служебные подписи только перед соответствующей сущностью.
# В частности, «на страницу авторизации» без маркера останется в тексте.
LABEL = re.compile(
    r"\b(?:url|ссылка|вот страница|смотрите) (?=\[URL\])|"
    r"\b(?:e mail|email|почта|ответьте на) (?=\[EMAIL\])|"
    r"\b(?:тел|телефон|мой номер|звонить) (?=\[PHONE\])|"
    r"\b(?:оформлено|дата|нужно на|с) (?=\[DATE\])|"
    r"\b(?:сумма|стоимость|цена|списали) (?=\[PRICE\])"
)
STOP = frozenset("""
а без бы был была были было быть в вам вас во вот вы где да даже для до его её ее
если есть же за и из или им их к как когда кто ли меня мне мой мы на нам нас не
ни но о об он она они от очень по после почему при с со так то только у хотя чем
что это я могу нужно нужна пожалуйста
""".split())
# Четыре наблюдаемые опечатки. Исправляем только целые токены, не содержимое сущностей.
TYPOS = {"приложенее": "приложение", "автаризации": "авторизации",
         "севодня": "сегодня", "оплта": "оплата"}


def load_data(path):
    """Проверяем структуру, пропуски, форматы и уникальность ключа до обработки."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if sorted(reader.fieldnames or []) != sorted(SCHEMA):
            raise ValueError(f"Неверные столбцы в {path.name}: {reader.fieldnames}")
        rows = list(reader)
    if not rows:
        raise ValueError("В таблице нет сообщений")
    if any(None in row for row in rows):
        raise ValueError("Лишние поля в CSV. Проверьте разделители и кавычки")
    missing = {k: sum(not (r[k] or "").strip() for r in rows) for k in SCHEMA}
    if any(missing.values()):
        raise ValueError(f"Пропуски по полям: {missing}")
    seen = set()
    for i, row in enumerate(rows, 2):
        try:
            key = int(row["message_id"])
            datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S")
        except ValueError as exc:
            raise ValueError(f"Строка {i}, неверный ID или время: {exc}") from exc
        if key in seen:
            raise ValueError(f"Строка {i}, повтор message_id {key}")
        seen.add(key)
    return rows, missing


def valid_date(value):
    sep = next(c for c in value if not c.isdigit())
    parts = value.split(sep)
    fmt = ["%Y", "%m", "%d"] if len(parts[0]) == 4 else [
        "%d", "%m", "%Y" if len(parts[-1]) == 4 else "%y"]
    try:
        datetime.strptime(value, sep.join(fmt))
        return True
    except ValueError:
        return False


def extract(message):
    """Сохраняем совпадения в порядке появления, включая повторы и исходный регистр."""
    found = {field: [] for field in FIELDS.values()}

    def replace(match):
        kind, value = match.lastgroup, match.group()
        if kind == "DATE" and not valid_date(value):
            return value
        if kind == "URL":
            value = value.rstrip(".,!?:)]}")
        found[FIELDS[kind]].append(value)
        return f" [{kind}] "

    masked = ENTITY.sub(replace, message)
    # Маркеры не приводим к нижнему регистру. Все остальные знаки заменяем пробелом.
    parts = re.findall(r"\[(?:URL|EMAIL|PHONE|DATE|PRICE)\]|[а-яёА-ЯЁa-zA-Z0-9]+", masked)
    return " ".join(p if MARKER.fullmatch(p) else p.lower() for p in parts), found


@lru_cache(maxsize=1)
def analyzer():
    return MorphAnalyzer()


@lru_cache(maxsize=50000)
def lemma(token):
    if not re.fullmatch("[а-яё]+", token):
        return token  # API, PDF, PRO и коды ошибок
    return analyzer().parse(token)[0].normal_form


def process(row):
    masked, found = extract(row["message"])
    text = MARKER.sub(" ", LABEL.sub("", masked))
    words = [TYPOS.get(w, w) for w in WORD.findall(text)]
    tokens = [w for w in words if w not in STOP]
    return {k: row[k] for k in SCHEMA if k != "message"} | found | {
        "anonymized_text": masked,
        "clean_text": " ".join(words),
        "tokens": tokens,
        "lemmas": [lemma(token) for token in tokens],
    }


def frequencies(rows, clean):
    """Сравниваем слова. Числовые коды остаются в CSV, но не входят в рейтинг."""
    before = Counter(w for r in rows for w in WORD.findall(r["message"].lower()) if w.isalpha())
    after = Counter(w for r in clean for w in r["lemmas"] if w.isalpha())
    return before, after


def top(counts):
    return sorted(counts.items(), key=lambda p: (-p[1], p[0]))[:20]


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v
                             for k, v in row.items()})


def run(source, out):
    from report import write_report

    rows, missing = load_data(source)
    clean = [process(r) for r in rows]
    before, after = frequencies(rows, clean)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "clean_messages.csv", clean)
    left, right = top(before), top(after)
    ranks = []
    for i in range(max(len(left), len(right))):
        a, n = left[i] if i < len(left) else ("", 0)
        b, m = right[i] if i < len(right) else ("", 0)
        ranks.append(dict(rank=i+1, word_before=a, count_before=n, lemma_after=b, count_after=m))
    write_csv(out / "top20.csv", ranks)
    write_report(out, rows, clean, SCHEMA, missing, FIELDS, before, after, ranks)
    print(f"Строк: {len(rows)}. Пропуски: {missing}")
    print("Сущности:", {k: sum(len(r[k]) for r in clean) for k in FIELDS.values()})
    print(f"Слов до обработки: {before.total()}, после: {after.total()}. Результаты: {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SOURCE)
    parser.add_argument("--out", type=Path, default=ROOT)
    args = parser.parse_args()
    run(args.input, args.out)
