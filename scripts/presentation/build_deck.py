"""Сборка презентации по шаблону docs/template.pptx."""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "docs" / "template.pptx"
OUT = ROOT / "docs" / "presentation.pptx"
IMG = ROOT / "docs" / "img"

REPO = "github.com/Kirill2459/RUSAL-Technolog"


def shape(slide, name: str):
    for item in slide.shapes:
        if item.name == name:
            return item
    raise KeyError(f"{name} not found in {slide.slide_layout.name}")


def remove(slide, name: str) -> None:
    item = shape(slide, name)
    item._element.getparent().remove(item._element)


def slide_title(slide):
    for item in slide.shapes:
        if item.is_placeholder and item.placeholder_format.type in (1, 3):
            return item
    raise KeyError("title placeholder not found")


def fill(item, text: str, size: float | None = None, bold: bool | None = None,
         color: RGBColor | None = None, align: PP_ALIGN | None = None) -> None:
    """Заменяет текст, сохраняя оформление первого run."""
    text_frame = item.text_frame
    text_frame.word_wrap = True
    text_frame.auto_size = MSO_AUTO_SIZE.NONE
    lines = str(text).split("\n")

    # Удаляем лишние абзацы шаблона, чтобы не оставались [подсказки]
    for extra_paragraph in list(text_frame.paragraphs)[1:]:
        extra_paragraph._p.getparent().remove(extra_paragraph._p)

    paragraph = text_frame.paragraphs[0]
    template_run = paragraph.runs[0] if paragraph.runs else None
    for extra in list(paragraph.runs)[1:]:
        extra._r.getparent().remove(extra._r)
    if template_run is None:
        template_run = paragraph.add_run()
    template_run.text = lines[0]
    sources = [template_run]

    for line in lines[1:]:
        new_paragraph = text_frame.add_paragraph()
        run = new_paragraph.add_run()
        run.text = line
        if template_run.font.name:
            run.font.name = template_run.font.name
        if template_run.font.size:
            run.font.size = template_run.font.size
        if template_run.font.bold is not None:
            run.font.bold = template_run.font.bold
        try:
            if template_run.font.color and template_run.font.color.rgb:
                run.font.color.rgb = template_run.font.color.rgb
        except Exception:
            pass
        if template_run.font.italic is not None:
            run.font.italic = template_run.font.italic
        sources.append(run)

    for run in sources:
        if size:
            run.font.size = Pt(size)
        if bold is not None:
            run.font.bold = bold
        if color is not None:
            run.font.color.rgb = color
    if align is not None:
        for paragraph in text_frame.paragraphs:
            paragraph.alignment = align


def crop_to(path: Path, target: Path, ratio: float) -> Path:
    image = Image.open(path).convert("RGB")
    width, height = image.size
    current = width / height
    if current > ratio:
        new_width = int(height * ratio)
        left = (width - new_width) // 2
        image = image.crop((left, 0, left + new_width, height))
    elif current < ratio:
        new_height = int(width / ratio)
        top = (height - new_height) // 3
        image = image.crop((0, top, width, top + new_height))
    image.save(target, quality=92)
    return target


def place_picture(slide, name: str, image_path: Path, inset: float = 0.035) -> None:
    """Кладёт картинку в карточку scr* с сохранением пропорций."""
    card = shape(slide, name)
    left = card.left + Inches(inset)
    top = card.top + Inches(inset)
    width = card.width - Inches(inset * 2)
    height = card.height - Inches(inset * 2)
    ratio = width / height
    target = IMG / f"slide_{image_path.stem}.png"
    crop_to(image_path, target, ratio)
    slide.shapes.add_picture(str(target), left, top, width=width, height=height)


def notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def copy_icon(slide, source_name: str, target_name: str) -> None:
    """Заменяет иконку карточки на «проходит» из другой карточки."""
    source = shape(slide, source_name)
    target = shape(slide, target_name)
    blob = source.image.blob
    temp = IMG / "_check_icon.png"
    temp.write_bytes(blob)
    left, top, width, height = target.left, target.top, target.width, target.height
    target._element.getparent().remove(target._element)
    slide.shapes.add_picture(str(temp), left, top, width=width, height=height)


def main() -> None:
    prs = Presentation(str(TEMPLATE))
    slides = list(prs.slides)

    cover, team, task, approach, arch, demo, example, reliability, results, final = slides

    # Слайд «Команда» в шаблоне не используем: проект сдаётся одним участником,
    # а освободившееся время отдаём задаче и демо. Удаляем после добавления
    # резервного слайда, чтобы не конфликтовать именами частей PPTX.

    # ---------- 1. Обложка ----------
    fill(shape(cover, "Text 3"), "РУСАЛ-Технолог")
    for item in cover.shapes:
        if item.has_text_frame and "Решение в одной фразе" in item.text_frame.text:
            fill(
                item,
                "Ассистент технолога-литейщика: подбор продукции по корпусу документов "
                "с проверяемыми цитатами и страницами",
                17,
            )
        if item.has_text_frame and "Команда «" in item.text_frame.text:
            fill(
                item,
                "Команда «РУСАЛ-Технолог»\nТрек 1: ассистент технолога-литейщика",
                13,
            )
    notes(
        cover,
        "Здравствуйте. Мы сделали ассистента технолога-литейщика: он подбирает продукцию "
        "по 14 выданным документам и подтверждает каждое число цитатой со страницей. "
        "Работает локально, полный ответ — 4–12 секунд.",
    )

    # ---------- 2. Задача ----------
    fill(shape(task, "Text 1"), "Задача пользователя")
    fill(shape(task, "u-who"), "Технолог-литейщик\nинженер ИТЦ или ОТК")
    fill(shape(task, "u0-v"), "Оценить возможность изготовления по требованиям потребителя", 12.5)
    fill(shape(task, "u1-v"), "14 документов, ручная сверка, опыт не сохраняется", 12.5)
    fill(
        shape(task, "lead"),
        "Ассистент подбирает вид продукции и марку, подтверждает каждое число цитатой "
        "со страницей и показывает, чего в корпусе нет.",
        15.5,
    )
    fill(shape(task, "crit0-t"), "Ответ только по 14 PDF: документ, страница, дословная цитата", 12)
    fill(shape(task, "crit1-t"), "Уточняющий диалог, журнал запросов и оценка эксперта", 12)
    fill(shape(task, "crit2-t"), "Полный ответ с источниками — не дольше 60 секунд", 12)
    notes(
        task,
        "Пользователь — технолог или инженер ОТК. Ему нужно за минуты понять, можем ли мы "
        "сделать деталь по требованиям заказчика. Сейчас сведения разбросаны по 14 документам, "
        "а проверка каждого числа занимает часы.",
    )

    # ---------- 3. Подход ----------
    fill(
        shape(approach, "Text 2"),
        "Не «чат по документам», а проверяемый подбор: поиск по корпусу, локальная модель "
        "и программный контроль цитат и чисел.",
        24,
    )
    fill(
        shape(approach, "f0-t"),
        "Гибридный поиск\nBM25 + bge-m3, маршрутизация по документам и марке",
        15,
    )
    fill(
        shape(approach, "f1-t"),
        "Ответ с источниками\nдокумент, страница и дословная цитата для каждого числа",
        15,
    )
    fill(
        shape(approach, "f2-t"),
        "Программная проверка\nсверка чисел, таблицы ГОСТ 1583, честные пробелы",
        15,
    )
    notes(
        approach,
        "Ключевая идея: модель не является источником фактов. Она формулирует ответ по найденным "
        "фрагментам, а сервер сам подставляет документ, страницу и цитату. Числа сверяются "
        "программно с таблицами и текстом запроса.",
    )

    # ---------- 4. Архитектура ----------
    fill(shape(arch, "Text 1"), "Как устроено")
    for name in ("arch", "arch-ic", "arch-hint"):
        remove(arch, name)
    diagram = IMG / "architecture.png"
    arch.shapes.add_picture(
        str(diagram), Inches(0.75), Inches(2.0), width=Inches(6.75)
    )
    fill(shape(arch, "own0"), "RAG-оркестратор и состояние диалога", 11.5)
    fill(shape(arch, "own1"), "Гибридный поиск и проверка чисел", 11.5)
    fill(shape(arch, "own2"), "Интерфейс, журнал, оценки", 11.5)
    fill(shape(arch, "ext0"), "FastAPI, SQLite FTS5, PyMuPDF", 11.5)
    fill(shape(arch, "ext1"), "Qwen3-4B и bge-m3 (Ollama)", 11.5)
    fill(shape(arch, "ext2"), "React, Vite, TypeScript", 11.5)
    fill(shape(arch, "ai-t"), "OpenCode — разработка; в продукте только локальная модель", 10.5)
    notes(
        arch,
        "Слева — поток: React, FastAPI, оркестратор, поиск и проверка. Справа — что сделали сами "
        "и что взяли готовым. Модель и эмбеддинги работают локально через Ollama, наружу данные "
        "не уходят.",
    )

    # ---------- 5. Демо ----------
    fill(shape(demo, "Text 1"), "Демо: полный рабочий цикл")
    place_picture(demo, "scr0", IMG / "demo_input.png")
    place_picture(demo, "scr1", IMG / "demo_processing.png")
    place_picture(demo, "scr2", IMG / "demo_answer.png")
    place_picture(demo, "scr3", IMG / "demo_journal.png")
    fill(shape(demo, "scr0-h"), "Ввод", 12)
    fill(shape(demo, "scr0-t"), "запрос словами: продукция, прочность, свойства", 10.5)
    fill(shape(demo, "scr1-h"), "Обработка", 12)
    fill(shape(demo, "scr1-t"), "поиск → проверка ограничений → генерация", 10.5)
    fill(shape(demo, "scr2-h"), "Результат", 12)
    fill(shape(demo, "scr2-t"), "марка, режимы, цитаты и страницы", 10.5)
    fill(shape(demo, "scr3-h"), "История", 12)
    fill(shape(demo, "scr3-t"), "журнал, оценки, повтор запроса", 10.5)
    fill(shape(demo, "bar0-t"), "Видео-демо: docs/demo.mp4 (31 с) · резервный слайд", 12)
    fill(shape(demo, "bar1-t"), f"Репозиторий: {REPO}", 12)
    notes(
        demo,
        "Показываем полный цикл: новый диалог, запрос про кронштейн, стадии обработки, ответ, "
        "клик по ссылке и открытие PDF на странице 20, журнал и оценку.",
    )

    # ---------- 6. Пример ----------
    fill(shape(example, "Text 1"), "Разбор результата")
    fill(
        shape(example, "in-v"),
        "«Нужен сплав для литого кронштейна: предел прочности не менее 320 МПа, важна "
        "свариваемость и стойкость к атмосферной коррозии»",
        11.5,
    )
    fill(shape(example, "in-c"), "Корпус: 14 PDF\nОтвет: 10 с, 4 источника", 10.5)
    fill(shape(example, "status-t"), "СТАТУС: ПОДОБРАНО С ОГРАНИЧЕНИЯМИ", 10)
    fill(
        shape(example, "f0-v"),
        "АМ4,5Кд (ВАЛ10): 490 МПа в кокиль/Т6, 392 МПа в песчаные формы/Т5; АК8М3ч — 392 МПа",
        10.5,
    )
    fill(
        shape(example, "f1-v"),
        "«АМ4,5Кд(ВАЛ10) 3, В Т5 392(40,0) … К Т5 431(44,0) … К Тб 490(50,0)» — ГОСТ 1583-93, стр. 20",
        10.5,
    )
    fill(
        shape(example, "f2-v"),
        "3 цитаты проверены на страницах; все числа сверены с таблицей; неподтверждённых нет",
        10.5,
    )
    fill(
        shape(example, "f3-v"),
        "Уточнить свариваемость и коррозионную стойкость: в корпусе не нормируются",
        10.5,
    )
    notes(
        example,
        "Пример: запрос про кронштейн на 320 МПа. Ответ даёт АМ4,5Кд с конкретными режимами и "
        "значениями, цитатой из таблицы 2 ГОСТ 1583-93 на странице 20. Отдельно сказано, что "
        "свариваемость и коррозионная стойкость в корпусе не подтверждены.",
    )

    # ---------- 7. Надёжность ----------
    fill(shape(reliability, "Text 1"), "Ошибки и неопределённость")
    fill(
        shape(reliability, "e0-t"),
        "Пишет, чего нет: температура и скорость заливки в кокиль; перечисляет, что запросить у технолога.",
        10.5,
    )
    fill(
        shape(reliability, "e1-t"),
        "Приводит оба значения с условиями: способ литья, термообработка, страница. Не переносит данные между условиями.",
        10.5,
    )
    fill(shape(reliability, "e2-h"), "Сбой модели или поиска")
    fill(
        shape(reliability, "e2-t"),
        "Запрос сохраняется до генерации: статус «ошибка», причина и кнопка «Повторить». История не теряется.",
        10.5,
    )
    fill(
        shape(reliability, "e3-t"),
        "SQLite: диалоги, источники и оценки сохраняются после перезапуска приложения.",
        10.5,
    )
    notes(
        reliability,
        "Четыре сценария, которые чаще всего ломают RAG: нехватка данных, противоречия, сбой "
        "модели и перезапуск. Во всех случаях запрос и история сохраняются, а пробелы "
        "показываются явно.",
    )

    # ---------- 8. Результаты ----------
    fill(shape(results, "Text 1"), "Результаты и ограничения")
    fill(shape(results, "met0-v"), "12,3 с")
    fill(shape(results, "met0-l"), "максимальное время ответа", 10.5)
    fill(shape(results, "met1-v"), "5 из 5")
    fill(shape(results, "met1-l"), "контрольных запросов", 10.5)
    fill(shape(results, "met2-v"), "100%")
    fill(shape(results, "met2-l"), "цитат проверено программно", 10.5)
    scenarios = [
        "Подбор по требованиям",
        "Уточнение условий",
        "Недостаток данных",
        "Вопрос вне темы",
        "Журнал и оценка",
        "Ошибка и повтор",
    ]
    for index, text in enumerate(scenarios):
        fill(shape(results, f"sc{index}-t"), text, 9.5)
    for icon_index in (3, 4, 5):
        copy_icon(results, "sc0-ic", f"sc{icon_index}-ic")
    fill(
        shape(results, "l0"),
        "Модель 4B: формулировки варьируются; числа и цитаты проверяются программно",
        10.5,
    )
    fill(
        shape(results, "l1"),
        "Закрытые литейные режимы в корпус не входят — ассистент честно указывает пробел",
        10.5,
    )
    fill(
        shape(results, "l2"),
        "Для внедрения: SSO, очередь запросов, обновление корпуса и индекса",
        10.5,
    )
    notes(
        results,
        "Все пять контрольных запросов пройдены, максимальное время — 12,3 секунды при лимите 60. "
        "Все цитаты проверены на страницах, неподтверждённых чисел в ответах нет. Ограничения "
        "честно перечислены.",
    )

    # ---------- 9. Финал ----------
    fill(shape(final, "Text 3"), "Спасибо!")
    fill(shape(final, "link0-v"), REPO, 11)
    fill(shape(final, "link1-v"), "docs/demo.mp4 · docs/report.pdf", 11)
    fill(shape(final, "link2-v"), "Кирилл · GitHub: Kirill2459", 11)
    notes(
        final,
        "Ссылки на репозиторий, видео и отчёт. Готовы ответить на вопросы: почему 4B, как "
        "проверяются цитаты, что с закрытыми режимами и как масштабировать.",
    )

    # ---------- Резерв: доказательства ----------
    reserve = prs.slides.add_slide(prs.slide_layouts[4])
    fill(slide_title(reserve), "Резерв: цитата и исходный PDF")
    reserve.shapes.add_picture(
        str(IMG / "demo_pdf.png"), Inches(0.6), Inches(1.75), width=Inches(8.2)
    )
    reserve.shapes.add_picture(
        str(IMG / "demo_sources.png"), Inches(9.0), Inches(1.75), width=Inches(3.6)
    )
    fill(
        reserve.shapes.add_textbox(Inches(0.75), Inches(6.55), Inches(11.8), Inches(0.5)),
        "Каждая цифра ответа открывается в исходном PDF на указанной странице",
        12,
    )
    reserve._element.set("show", "0")
    notes(reserve, "Резервный слайд для вопросов: доказательство цитаты и исходная страница.")

    # ---------- Резерв: видео ----------
    video_slide = prs.slides.add_slide(prs.slide_layouts[4])
    fill(slide_title(video_slide), "Видео-демо: полный цикл (31 с)")
    video_slide.shapes.add_movie(
        str(ROOT / "docs" / "demo.mp4"),
        Inches(1.45),
        Inches(1.55),
        width=Inches(10.4),
        height=Inches(5.85),
        poster_frame_image=str(IMG / "video_poster.png"),
        mime_type="video/mp4",
    )
    video_slide._element.set("show", "0")
    notes(video_slide, "Резервный слайд с встроенным видео — на случай, если не открывается файл.")

    # Удаляем слайд «Команда» (он второй в шаблоне) после добавления резерва.
    slide_ids = list(prs.slides._sldIdLst)
    prs.part.drop_rel(slide_ids[1].rId)
    prs.slides._sldIdLst.remove(slide_ids[1])

    # ---------- Нумерация ----------
    for index, slide in enumerate(prs.slides, start=1):
        for item in slide.shapes:
            if item.is_placeholder and item.placeholder_format.type == 13:
                item.text_frame.text = str(index)
        if slide is not reserve:
            label = shape(slide, "label-t") if any(
                s.name == "label-t" for s in slide.shapes
            ) else None
            if label is not None:
                text = label.text_frame.text
                if "·" in text:
                    suffix = text.split("·", 1)[1].strip()
                    label_number = index - 1 if index > 1 else 1
                    fill(label, f"{label_number:02d}  ·  {suffix}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print("saved:", OUT, OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
