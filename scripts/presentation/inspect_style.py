"""Печать параметров шаблона: шрифты, цвета, заливки."""
from pptx import Presentation


def color_of(shape):
    try:
        fill = shape.fill
        if fill.type is not None and fill.fore_color.type is not None:
            return str(fill.fore_color.rgb)
    except Exception:
        return None
    return None


def font_of(shape):
    if not shape.has_text_frame:
        return None
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            font = run.font
            color = None
            try:
                color = str(font.color.rgb)
            except Exception:
                pass
            return {
                "name": font.name,
                "size": font.size.pt if font.size else None,
                "bold": font.bold,
                "color": color,
            }
    return None


def main() -> None:
    prs = Presentation("docs/template.pptx")
    for index in (0, 2, 3, 5, 8):
        slide = prs.slides[index]
        print(f"===== SLIDE {index + 1} =====")
        for shape in slide.shapes:
            if not shape.has_text_frame or not shape.text_frame.text.strip():
                continue
            print(
                repr(shape.name),
                "| fill",
                color_of(shape),
                "| font",
                font_of(shape),
                "|",
                shape.text_frame.text[:60].replace("\n", " / "),
            )


if __name__ == "__main__":
    main()
