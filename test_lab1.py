# МТ-202
# Кравченко Андрей — написал тесты для извлечения дат, телефонов и цен.
# Антонов Александр — проверил обезличивание всех 450 сообщений.

"""Проверки отдельных правил и файлов на всех строках варианта 05."""

import csv
import json
import re
import unittest
from collections import Counter
from xml.etree import ElementTree

from main import ROOT, SOURCE, STOP, extract, load_data, process


class Rules(unittest.TestCase):
    def test_example(self):
        text = "КУПИТЕ!!! новый ноутбук!!! https://shop.ru Цена: 89 990 руб. Тел: +7-999-123-45-67"
        row = process(dict(message_id="0", channel="web", created_at="", message=text))
        self.assertEqual(row["phones"], ["+7-999-123-45-67"])
        self.assertEqual(row["prices"], ["89 990 руб."])
        self.assertEqual(row["urls"], ["https://shop.ru"])
        self.assertEqual(row["anonymized_text"], "купите новый ноутбук [URL] цена [PRICE] тел [PHONE]")
        self.assertEqual(row["lemmas"][:3], ["купить", "новый", "ноутбук"])

    def test_multiple_and_nested(self):
        text = "A.B+id@x.ru, A.B+id@x.ru; WWW.x.ru/a???id=123 https://x.ru/2026-10-01!"
        masked, fields = extract(text)
        self.assertEqual(fields["emails"], ["A.B+id@x.ru"] * 2)
        self.assertEqual(fields["urls"], ["WWW.x.ru/a???id=123", "https://x.ru/2026-10-01"])
        self.assertEqual(fields["dates"], [])
        self.assertEqual(masked, "[EMAIL] [EMAIL] [URL] [URL]")

    def test_real_dates(self):
        dates = ["29.02.2024", "01/12/2026", "2026-01-05", "31-12-26"]
        _, values = extract(" ".join(dates + ["31.02.2026", "2026-13-01"]))
        self.assertEqual(values["dates"], dates)

    def test_price_formats_and_code(self):
        prices = ["89 990 руб.", "199957р", "518 ₽", "1200 RUB", "1 200,50 рублей"]
        masked, found = extract("API: ошибка 403!!! " + " / ".join(prices))
        self.assertEqual(found["prices"], prices)
        self.assertIn("ошибка 403", masked)

    def test_phones(self):
        values = ["+7 (999) 123-45-67", "+7-999-123-45-67", "89991234567",
                  "8 999 123 45 67", "+7 999 123 4567"]
        self.assertEqual(extract(" | ".join(values))[1]["phones"], values)

    def test_noise_and_typo(self):
        result = process(dict(message_id="0", channel="app", created_at="",
                              message="🙂 Приложенее  НЕ  открывается!!! ###"))
        self.assertEqual(result["clean_text"], "приложение не открывается")
        self.assertEqual(result["tokens"], ["приложение", "открывается"])
        self.assertEqual(result["lemmas"], ["приложение", "открываться"])


class Variant05(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw, cls.missing = load_data(SOURCE)
        with (ROOT / "clean_messages.csv").open(encoding="utf-8-sig", newline="") as f:
            cls.clean = list(csv.DictReader(f))
        for row in cls.clean:
            for name in ("phones", "urls", "emails", "dates", "prices", "tokens", "lemmas"):
                row[name] = json.loads(row[name])

    def test_all_rows_and_metadata(self):
        self.assertEqual(len(self.raw), 450)
        self.assertEqual(len(self.clean), 450)
        self.assertFalse(any(self.missing.values()))
        for original, clean in zip(self.raw, self.clean, strict=True):
            for k in ("message_id", "channel", "created_at"):
                self.assertEqual(original[k], clean[k])
            self.assertEqual(process(original), clean)

    def test_entities_by_independent_boundaries(self):
        # Второй способ извлечения, только для сверки с шаблонами учебной выгрузки.
        # Границы определяются подписями и разделителями, без шаблонов значений из main.py.
        labels = {
            "urls": ("URL", r"(?:ссылка:|url=|смотрите|вот страница)"),
            "phones": ("PHONE", r"(?:телефон:|тел:|мой номер:|звонить:)"),
            "emails": ("EMAIL", r"(?:e-?mail:|почта:|ответьте на:)"),
            "dates": ("DATE", r"(?:дата|оформлено|нужно на|с)(?=\s+\d)"),
            "prices": ("PRICE", r"(?:цена:|стоимость:|сумма:|списали:)"),
        }
        for name, (marker, label) in labels.items():
            pattern = re.compile(r"\b" + label + r"\s+(.+?)(?=\s{3,}|\s+[|/]|;|\s+[!?#.*]+$|$)", re.I)
            for src, clean in zip(self.raw, self.clean, strict=True):
                expected = pattern.findall(src["message"])
                self.assertEqual(clean[name], expected, f"{name}, ID {src['message_id']}")
                self.assertEqual(clean["anonymized_text"].count(f"[{marker}]"), len(expected))
                for value in expected:
                    self.assertNotIn(value.lower(), clean["anonymized_text"].lower())

    def test_no_noise_or_contacts(self):
        for row in self.clean:
            self.assertRegex(row["clean_text"], r"^[а-яёa-z0-9]+(?: [а-яёa-z0-9]+)*$")
            self.assertNotRegex(row["anonymized_text"], r"@|https?|www|[0-9]{4}|  ")
            self.assertFalse(set(row["tokens"]) & STOP)
            self.assertEqual(len(row["tokens"]), len(row["lemmas"]))
            self.assertTrue(row["lemmas"])
        self.assertEqual(sum("403" in r["tokens"] for r in self.clean), 49)

    def test_top20(self):
        with (ROOT / "top20.csv").open(encoding="utf-8-sig", newline="") as f:
            table = list(csv.DictReader(f))
        self.assertEqual([int(r["rank"]) for r in table], list(range(1, 21)))
        before = Counter(re.findall("[а-яёa-z]+", " ".join(r["message"].lower() for r in self.raw)))
        after = Counter(w for r in self.clean for w in r["lemmas"] if w.isalpha())
        for counts, word, freq in [(before, "word_before", "count_before"),
                                   (after, "lemma_after", "count_after")]:
            expected = sorted(counts, key=lambda w: (-counts[w], w))[:20]
            self.assertEqual([(r[word], int(r[freq])) for r in table], [(w, counts[w]) for w in expected])
        ElementTree.parse(ROOT / "top20.svg")


if __name__ == "__main__":
    unittest.main()
