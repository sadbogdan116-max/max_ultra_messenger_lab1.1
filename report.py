# МТ-202
# Давлатов Мансур — построил диаграмму частот до и после очистки.
# Исмаилов Богдан — сформировал отчёт по сообщениям и найденным сущностям.

"""Частотная диаграмма и показатели качества для просмотра на GitHub."""

from collections import Counter
from html import escape


def draw_chart(path, ranks, before, after):
    """Две независимые сортировки с единой шкалой числа вхождений."""
    width, step = 1100, 38
    height = 235 + len(ranks) * step
    limit = max([1, *before.values(), *after.values()])
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Самые частые слова до и после обработки</title>',
        '<desc id="desc">Длина полосы показывает число вхождений в одном масштабе для обоих списков.</desc>',
        '<rect width="100%" height="100%" fill="#f6f8fb" rx="18"/>',
        '<path fill="#112e46" d="M0 18Q0 0 18 0H1082Q1100 0 1100 18V100H0Z"/>',
        '<g font-family="Segoe UI, DejaVu Sans, sans-serif">',
    ]

    def label(x, y, value, size=18, color="#163148", weight=400, align="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                   f'fill="{color}" text-anchor="{align}">{escape(str(value))}</text>')

    label(32, 35, "МТ-202    /    ЛР 01     •     ТЕХНИЧЕСКАЯ ПОДДЕРЖКА", 15, "#9cdcd5", 600)
    label(30, 77, "Что чаще всего встречается в обращениях", 31, "#ffffff", 700)
    label(1066, 71, f"ТОП-{len(ranks)}", 24, "#ffffff", 600, "end")
    for i in range(0, len(ranks), 2):
        svg.append(f'<rect x="18" y="{159+i*step}" width="1064" height="{step}" rx="5" fill="#eaf0f5"/>')
    for x, heading, key, number, color in [
        (32, "До обработки  /  слова", "word_before", "count_before", "#416898"),
        (572, "После обработки  /  леммы", "lemma_after", "count_after", "#00776e"),
    ]:
        label(x, 139, heading, 22, color, 700)
        for i, row in enumerate(ranks):
            if not row[key]:
                continue
            y, count = 184 + i * step, row[number]
            label(x, y, f"{i+1:02}", 15, "#51677d")
            label(x+38, y, row[key], 18, weight=500)
            svg.append(f'<rect x="{x+242}" y="{y-12}" width="{200*count/limit:.2f}" '
                       f'height="10" rx="5" fill="{color}"/>')
            label(x+494, y, count, 18, color, 700, "end")
    svg.append(f'<path d="M550 122V{height-73}" stroke="#cbd7e1"/>')
    label(32, height-28, "Обе шкалы показывают число вхождений. Место в каждом списке определяется независимо.",
          17, "#466179")
    svg.append("</g></svg>")
    path.write_text("\n".join(svg), encoding="utf-8")


def write_report(out, rows, clean, schema, missing, fields, before, after, ranks):
    draw_chart(out / "top20.svg", ranks, before, after)
    groups = Counter(r["clean_text"] for r in clean)
    channels = Counter(r["channel"] for r in rows)
    counts = {k: sum(len(r[v]) for r in clean) for k, v in fields.items()}
    date_times = [r["created_at"] for r in rows]
    lines = [
        "# Что изменилось после обработки",
        "",
        f"МТ-202 · ЛР № 1 · Вариант 05 · {len(rows)} сообщений",
        "",
        "## Данные",
        "",
        f"Выгрузка охватывает период с {min(date_times)} по {max(date_times)}. "
        f"Уникальных идентификаторов — {len({r['message_id'] for r in rows})}, "
        f"исходных текстов — {len({r['message'] for r in rows})}.",
        "",
        "| Столбец | Тип после проверки | Пропуски |",
        "|---|---|---:|",
        *[f"| {k} | {t} | {missing[k]} |" for k, t in schema.items()],
        "",
        "Распределение по каналам — " + ", ".join(f"{k} ({n})" for k, n in channels.most_common()) + ".",
        "",
        "## Какие значения извлечены",
        "",
        "| Маркер | Вхождения | Сообщения с маркером |",
        "|---|---:|---:|",
        *[f"| `[{k}]` | {counts[k]} | {sum(bool(r[v]) for r in clean)} |" for k, v in fields.items()],
        "",
        f"Всего найдено **{sum(counts.values())}** значений. В одном сообщении могут встретиться несколько типов.",
        "",
        "## Сравнение частот",
        "",
        "![Двадцать самых частых слов и лемм](top20.svg)",
        "",
        f"Число словоупотреблений изменилось с **{before.total()}** до **{after.total()}**, "
        f"размер словаря — с **{len(before)}** словоформ до **{len(after)}** лемм. "
        "Для обоих списков учитываются буквенные последовательности без различия регистра. "
        "Числовые коды исключены из частот слов. При равных частотах применяется алфавитный порядок.",
        "",
        "[Скачать оба рейтинга в CSV](top20.csv)",
        "",
        "## Повторяющиеся формулировки",
        "",
        f"После удаления служебных фрагментов и исправления опечаток осталось **{len(groups)}** "
        "различных текстов. Группировка выполнена по точному совпадению clean_text. "
        "Все строки сохранены, поскольку каждая соответствует отдельному обращению.",
        "",
        "| Формулировка после очистки | Обращения | Доля |",
        "|---|---:|---:|",
        *[f"| {text.replace('|', ' ')} | {n} | {100*n/len(rows):.1f}% |" for text, n in groups.most_common(10)],
        "",
    ]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
