"""Генерация схемы архитектуры для презентации."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path("docs/img")
OUT.mkdir(parents=True, exist_ok=True)

DARK = "#024869"
TEAL = "#00A6A7"
LIGHT = "#EEF4F8"
GREY = "#5A6B7A"
WHITE = "#FFFFFF"


def box(ax, x, y, w, h, title, subtitle="", fill=WHITE, edge=DARK, color=DARK,
        title_size=15, sub_size=10.5):
    ax.add_patch(
        FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.012,rounding_size=0.02",
            linewidth=1.6, edgecolor=edge, facecolor=fill, zorder=2,
        )
    )
    ax.text(x + w / 2, y + h / 2 + (0.032 if subtitle else 0), title,
            ha="center", va="center", fontsize=title_size, color=color,
            fontweight="bold", zorder=3)
    if subtitle:
        ax.text(x + w / 2, y + h / 2 - 0.052, subtitle,
                ha="center", va="center", fontsize=sub_size, color=color, zorder=3)


def arrow(ax, x1, y1, x2, y2):
    ax.add_patch(
        FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=14,
                        linewidth=1.6, color=DARK, zorder=1)
    )


def main() -> None:
    fig, ax = plt.subplots(figsize=(10.0, 6.1), dpi=220)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    fig.patch.set_facecolor(WHITE)

    columns = (0.035, 0.36, 0.685)

    # Верхний ряд
    box(ax, columns[0], 0.615, 0.28, 0.18, "Технолог / ОТК", "запрос словами", fill=LIGHT)
    box(ax, columns[1], 0.615, 0.28, 0.18, "React + FastAPI", "чат, журнал, SSE", fill=WHITE)
    box(ax, columns[2], 0.615, 0.28, 0.18, "RAG-оркестратор", "поиск → ответ", fill=DARK, color=WHITE)

    # Средний ряд
    box(ax, columns[0], 0.335, 0.28, 0.18, "Корпус: 14 PDF", "9 ГОСТов + 5 документов", fill=WHITE)
    box(ax, columns[1], 0.335, 0.28, 0.18, "Гибридный поиск", "FTS5 + bge-m3, RRF", fill=LIGHT)
    box(ax, columns[2], 0.335, 0.28, 0.18, "Qwen3-4B", "Ollama, только фрагменты", fill=LIGHT)

    # Нижний ряд
    box(ax, columns[0], 0.055, 0.28, 0.18, "Индекс", "953 фрагмента · страницы", fill=WHITE)
    box(ax, columns[1], 0.055, 0.28, 0.18, "SQLite", "история · оценки · журнал", fill=WHITE)
    box(ax, columns[2], 0.055, 0.28, 0.18, "Проверка", "цитаты · числа · секции", fill=TEAL, color=WHITE)

    # Стрелки: запрос и данные
    arrow(ax, 0.315, 0.705, 0.36, 0.705)
    arrow(ax, 0.64, 0.705, 0.685, 0.705)
    arrow(ax, 0.825, 0.615, 0.825, 0.515)
    arrow(ax, 0.685, 0.425, 0.64, 0.425)
    arrow(ax, 0.50, 0.615, 0.50, 0.515)
    arrow(ax, 0.175, 0.515, 0.175, 0.415)
    arrow(ax, 0.315, 0.235, 0.36, 0.235)
    arrow(ax, 0.685, 0.145, 0.64, 0.145)
    arrow(ax, 0.50, 0.335, 0.50, 0.235)

    ax.text(0.035, 0.95, "Локальный контур: модель, эмбеддинги и данные не покидают машину",
            fontsize=11.5, color=GREY, ha="left", va="center")

    fig.tight_layout(pad=0.1)
    target = OUT / "architecture.png"
    fig.savefig(target, facecolor=WHITE, bbox_inches="tight")
    plt.close(fig)
    print(target)


if __name__ == "__main__":
    main()
