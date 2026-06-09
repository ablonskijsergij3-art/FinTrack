"""
FinTrack v4.1 — Застосунок для обліку особистих фінансів
Потребує: pip install PyQt6 matplotlib
"""

import sys
import sqlite3
import csv
from datetime import datetime, date, timedelta
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QComboBox, QDateEdit, QTableWidget,
    QTableWidgetItem, QHeaderView, QFrame, QDialog, QFormLayout,
    QMessageBox, QStackedWidget, QScrollArea, QSizePolicy,
    QDoubleSpinBox, QFileDialog, QProgressBar, QRadioButton,
    QAbstractItemView, QMenu, QTextEdit,
)
from PyQt6.QtCore import Qt, QDate, QTimer, QSettings, QLocale
from PyQt6.QtGui import QColor

import matplotlib
matplotlib.use("QtAgg")
import matplotlib.dates as mdates
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import numpy as np


# ══════════════════════════════════════════════════════════════════════════════
#  УКРАЇНСЬКА ЛОКАЛІЗАЦІЯ
# ══════════════════════════════════════════════════════════════════════════════

UA_MONTHS_GEN = [
    "", "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
]
UA_MONTHS_NOM = [
    "", "Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень",
    "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень",
]
UA_MONTHS_SHORT = [
    "", "Січ", "Лют", "Бер", "Кві", "Тра", "Чер",
    "Лип", "Сер", "Вер", "Жов", "Лис", "Гру",
]
UA_WEEKDAYS = [
    "Понеділок", "Вівторок", "Середа", "Четвер",
    "П'ятниця", "Субота", "Неділя",
]

def ua_date_full(d: date) -> str:
    return f"{d.day} {UA_MONTHS_GEN[d.month]} {d.year}"

def ua_date_short(d: date) -> str:
    return d.strftime("%d.%m.%Y")

def ua_weekday(d: date) -> str:
    return UA_WEEKDAYS[d.weekday()]

def ua_month_short(ym: str) -> str:
    try:
        y, m = ym.split("-")
        return f"{UA_MONTHS_SHORT[int(m)]}'{y[2:]}"
    except Exception:
        return ym


# ══════════════════════════════════════════════════════════════════════════════
#  БАЗА ДАНИХ
# ══════════════════════════════════════════════════════════════════════════════

DB_PATH = Path.home() / ".fintrack" / "data.db"
DB_PATH.parent.mkdir(exist_ok=True)


def init_db():
    conn = sqlite3.connect(DB_PATH)
    # Створюємо таблиці якщо не існують
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS expenses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            amount      REAL    NOT NULL,
            category    TEXT    NOT NULL,
            description TEXT    DEFAULT '',
            date        TEXT    NOT NULL,
            is_income   INTEGER DEFAULT 0,
            tags        TEXT    DEFAULT '',
            note        TEXT    DEFAULT '',
            created_at  TEXT    DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS budgets (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT    NOT NULL UNIQUE,
            monthly  REAL    NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS goals (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            target     REAL NOT NULL,
            saved      REAL NOT NULL DEFAULT 0,
            deadline   TEXT DEFAULT '',
            emoji      TEXT DEFAULT '🎯',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS recurring (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            amount      REAL NOT NULL,
            category    TEXT NOT NULL,
            description TEXT DEFAULT '',
            frequency   TEXT NOT NULL,
            next_date   TEXT NOT NULL,
            active      INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS notes (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            content    TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)
    # Додаємо нові колонки до старої БД якщо їх немає (міграція)
    for col, defval in [("note", "''"), ("tags", "''")]:
        try:
            conn.execute(f"ALTER TABLE expenses ADD COLUMN {col} TEXT DEFAULT {defval}")
        except Exception:
            pass
    for col, defval in [("emoji", "'🎯'")]:
        try:
            conn.execute(f"ALTER TABLE goals ADD COLUMN {col} TEXT DEFAULT {defval}")
        except Exception:
            pass
    conn.commit()
    conn.close()


def get_conn():
    return sqlite3.connect(DB_PATH)


def process_recurring() -> int:
    today = date.today().isoformat()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, amount, category, description, frequency, next_date FROM recurring WHERE active=1")
    rows = c.fetchall()
    added = 0
    for rid, amount, category, desc, freq, next_date in rows:
        while next_date <= today:
            c.execute(
                "INSERT INTO expenses(amount,category,description,date,is_income,tags,note) VALUES(?,?,?,?,0,'','')",
                (amount, category, desc or f"Авто: {category}", next_date)
            )
            nd = datetime.strptime(next_date, "%Y-%m-%d")
            if freq == "daily":
                nd += timedelta(days=1)
            elif freq == "weekly":
                nd += timedelta(weeks=1)
            elif freq == "monthly":
                m = nd.month % 12 + 1
                y = nd.year + (1 if nd.month == 12 else 0)
                nd = nd.replace(year=y, month=m)
            next_date = nd.strftime("%Y-%m-%d")
            added += 1
        c.execute("UPDATE recurring SET next_date=? WHERE id=?", (next_date, rid))
    conn.commit()
    conn.close()
    return added


# ══════════════════════════════════════════════════════════════════════════════
#  ТЕМИ
# ══════════════════════════════════════════════════════════════════════════════

THEMES = {
    "dark": {
        "bg": "#0D0D12", "sidebar": "#13131A", "card": "#13131A",
        "card_border": "#252535", "input_bg": "#1A1A28",
        "text": "#E8E6F0", "text_muted": "#7A7A9A",
        "accent": "#8B5CF6", "accent_light": "#A78BFA", "accent_hover": "#7C3AED",
        "nav_hover": "#1A1A28", "header_bg": "#111118", "row_sel": "#221A3A",
        "danger": "#EF4444", "danger_bg": "#2D1010",
        "success": "#10B981", "warning": "#F59E0B",
        "plot_bg": "#13131A", "plot_fg": "#E8E6F0", "plot_grid": "#252535",
        "income_color": "#10B981", "expense_color": "#EF4444",
        "logo_color": "#A78BFA", "scrollbar": "#252535",
    },
    "light": {
        "bg": "#F5F4FF", "sidebar": "#FFFFFF", "card": "#FFFFFF",
        "card_border": "#E0DFF0", "input_bg": "#F0EFF8",
        "text": "#18172A", "text_muted": "#7270A0",
        "accent": "#7C3AED", "accent_light": "#8B5CF6", "accent_hover": "#6D28D9",
        "nav_hover": "#F0EEF8", "header_bg": "#FAFAFE", "row_sel": "#EDE9FF",
        "danger": "#DC2626", "danger_bg": "#FEE2E2",
        "success": "#059669", "warning": "#D97706",
        "plot_bg": "#FFFFFF", "plot_fg": "#18172A", "plot_grid": "#E0DFF0",
        "income_color": "#059669", "expense_color": "#DC2626",
        "logo_color": "#7C3AED", "scrollbar": "#D1CFE8",
    },
    "ocean": {
        "bg": "#060F1E", "sidebar": "#09182E", "card": "#09182E",
        "card_border": "#112540", "input_bg": "#0D1E35",
        "text": "#C8E6F8", "text_muted": "#5A8CAD",
        "accent": "#0EA5E9", "accent_light": "#38BDF8", "accent_hover": "#0284C7",
        "nav_hover": "#0D1E35", "header_bg": "#0A1628", "row_sel": "#0F2840",
        "danger": "#FB7185", "danger_bg": "#2D0A15",
        "success": "#34D399", "warning": "#FBBF24",
        "plot_bg": "#09182E", "plot_fg": "#C8E6F8", "plot_grid": "#112540",
        "income_color": "#34D399", "expense_color": "#FB7185",
        "logo_color": "#38BDF8", "scrollbar": "#112540",
    },
    "nord": {
        "bg": "#1E2030", "sidebar": "#252740", "card": "#252740",
        "card_border": "#343860", "input_bg": "#2C2F50",
        "text": "#CDD6F4", "text_muted": "#8890C4",
        "accent": "#CBA6F7", "accent_light": "#D9C0FF", "accent_hover": "#B48EF7",
        "nav_hover": "#2C2F50", "header_bg": "#222438", "row_sel": "#353870",
        "danger": "#F38BA8", "danger_bg": "#2D1020",
        "success": "#A6E3A1", "warning": "#FAB387",
        "plot_bg": "#252740", "plot_fg": "#CDD6F4", "plot_grid": "#343860",
        "income_color": "#A6E3A1", "expense_color": "#F38BA8",
        "logo_color": "#CBA6F7", "scrollbar": "#343860",
    },
}

CURRENT_THEME = "dark"


def T(k):
    return THEMES[CURRENT_THEME].get(k, "#888888")


def build_css(t):
    return f"""
QMainWindow, QWidget#MainContainer {{ background:{t['bg']}; }}
QWidget {{ background:{t['bg']}; color:{t['text']}; font-family:'Segoe UI',sans-serif; font-size:14px; }}
QDialog {{ background:{t['sidebar']}; }}
QWidget#Sidebar {{ background:{t['sidebar']}; border-right:1px solid {t['card_border']}; min-width:230px; max-width:230px; }}
QFrame#Card {{ background:{t['card']}; border:1px solid {t['card_border']}; border-radius:14px; }}
QFrame#CardFlat {{ background:{t['card']}; border:1px solid {t['card_border']}; border-radius:10px; }}
QPushButton#NavBtn {{ background:transparent; border:none; color:{t['text_muted']}; text-align:left; padding:12px 24px; font-size:14px; font-weight:500; border-radius:0; }}
QPushButton#NavBtn:hover {{ background:{t['nav_hover']}; color:{t['text']}; }}
QPushButton#NavBtn[active="true"] {{ background:{t['nav_hover']}; color:{t['accent_light']}; border-left:3px solid {t['accent_light']}; padding-left:21px; }}
QPushButton#PrimaryBtn {{ background:{t['accent']}; color:#fff; border:none; border-radius:8px; padding:10px 22px; font-weight:600; font-size:14px; }}
QPushButton#PrimaryBtn:hover {{ background:{t['accent_hover']}; }}
QPushButton#SecondaryBtn {{ background:transparent; color:{t['text_muted']}; border:1px solid {t['card_border']}; border-radius:8px; padding:10px 22px; font-size:14px; }}
QPushButton#SecondaryBtn:hover {{ background:{t['nav_hover']}; color:{t['text']}; }}
QPushButton#DangerBtn {{ background:transparent; color:{t['danger']}; border:1px solid {t['danger_bg']}; border-radius:6px; padding:4px 12px; font-size:12px; }}
QPushButton#DangerBtn:hover {{ background:{t['danger_bg']}; }}
QPushButton#ThemeBtn {{ background:transparent; border:none; border-radius:0; padding:8px 16px; color:{t['text_muted']}; font-size:13px; text-align:left; }}
QPushButton#ThemeBtn:hover {{ background:{t['nav_hover']}; color:{t['text']}; }}
QPushButton#ThemeBtn[active="true"] {{ background:{t['nav_hover']}; color:{t['accent_light']}; border-left:3px solid {t['accent_light']}; padding-left:13px; }}
QPushButton#SegBtn {{ background:transparent; border:1px solid {t['card_border']}; color:{t['text_muted']}; padding:7px 16px; font-size:13px; border-radius:0; }}
QPushButton#SegBtn:first-child {{ border-top-left-radius:8px; border-bottom-left-radius:8px; }}
QPushButton#SegBtn:last-child {{ border-top-right-radius:8px; border-bottom-right-radius:8px; border-left:none; }}
QPushButton#SegBtn:not(:first-child):not(:last-child) {{ border-left:none; }}
QPushButton#SegBtn[active="true"] {{ background:{t['accent']}; color:#fff; border-color:{t['accent']}; }}
QLineEdit, QComboBox, QDateEdit, QDoubleSpinBox, QTextEdit {{
    background:{t['input_bg']}; border:1px solid {t['card_border']}; border-radius:8px;
    padding:8px 12px; color:{t['text']}; font-size:14px; selection-background-color:{t['accent']};
}}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QDoubleSpinBox:focus {{ border:1px solid {t['accent']}; }}
QComboBox::drop-down {{ border:none; width:28px; }}
QComboBox::down-arrow {{ image:none; border-left:5px solid transparent; border-right:5px solid transparent; border-top:6px solid {t['text_muted']}; margin-right:8px; }}
QComboBox QAbstractItemView {{ background:{t['input_bg']}; border:1px solid {t['card_border']}; selection-background-color:{t['accent']}; selection-color:#fff; }}
QDateEdit::up-button, QDateEdit::down-button {{ border:none; width:0; }}
QDateEdit::drop-down {{ border:none; width:28px; }}
QDateEdit::down-arrow {{ border-left:5px solid transparent; border-right:5px solid transparent; border-top:6px solid {t['text_muted']}; margin-right:8px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ border:none; width:20px; background:transparent; }}
QTableWidget {{ background:{t['card']}; border:none; gridline-color:{t['input_bg']}; border-radius:14px; font-size:13px; }}
QTableWidget::item {{ padding:10px 16px; border-bottom:1px solid {t['input_bg']}; }}
QTableWidget::item:selected {{ background:{t['row_sel']}; color:{t['text']}; }}
QHeaderView::section {{ background:{t['header_bg']}; color:{t['text_muted']}; font-size:11px; font-weight:600; letter-spacing:1px; padding:12px 16px; border:none; border-bottom:1px solid {t['card_border']}; }}
QScrollBar:vertical {{ background:transparent; width:6px; margin:0; }}
QScrollBar::handle:vertical {{ background:{t['scrollbar']}; border-radius:3px; min-height:30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
QScrollBar:horizontal {{ background:transparent; height:6px; }}
QScrollBar::handle:horizontal {{ background:{t['scrollbar']}; border-radius:3px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}
QProgressBar {{ background:{t['input_bg']}; border:none; border-radius:6px; height:8px; text-align:center; color:transparent; }}
QProgressBar::chunk {{ background:{t['accent']}; border-radius:6px; }}
QLabel#Title {{ font-size:22px; font-weight:700; color:{t['text']}; }}
QLabel#Subtitle {{ font-size:13px; color:{t['text_muted']}; }}
QLabel#CardTitle {{ font-size:11px; font-weight:600; color:{t['text_muted']}; letter-spacing:1px; }}
QLabel#AppLogo {{ font-size:19px; font-weight:700; color:{t['logo_color']}; padding:22px 24px 8px; }}
QMenu {{ background:{t['card']}; border:1px solid {t['card_border']}; color:{t['text']}; padding:4px; border-radius:8px; }}
QMenu::item {{ padding:8px 20px; border-radius:4px; }}
QMenu::item:selected {{ background:{t['nav_hover']}; color:{t['accent_light']}; }}
"""


CATEGORIES = [
    "🛒 Продукти", "🚗 Транспорт", "🏠 Житло", "💊 Здоров'я",
    "🎮 Розваги", "👗 Одяг", "📚 Освіта", "🍕 Ресторани",
    "✈️ Подорожі", "💻 Технології", "💰 Заощадження", "📦 Інше",
    "💼 Зарплата", "🎁 Подарунки", "📈 Інвестиції",
]
INCOME_CATS = ["💼 Зарплата", "🎁 Подарунки", "📈 Інвестиції"]
EXPENSE_CATS = [c for c in CATEGORIES if c not in INCOME_CATS]

CAT_COLORS = {
    "🛒 Продукти": "#34D399", "🚗 Транспорт": "#60A5FA",
    "🏠 Житло": "#F472B6", "💊 Здоров'я": "#FB923C",
    "🎮 Розваги": "#A78BFA", "👗 Одяг": "#F9A8D4",
    "📚 Освіта": "#38BDF8", "🍕 Ресторани": "#FBBF24",
    "✈️ Подорожі": "#6EE7B7", "💻 Технології": "#818CF8",
    "💰 Заощадження": "#4ADE80", "📦 Інше": "#94A3B8",
    "💼 Зарплата": "#22D3EE", "🎁 Подарунки": "#F0ABFC",
    "📈 Інвестиції": "#86EFAC",
}

GOAL_EMOJIS = ["🎯", "✈️", "🏠", "🚗", "💻", "📚", "💍", "🏋️", "🌴", "💰", "🎓", "🏖️"]


# ══════════════════════════════════════════════════════════════════════════════
#  МЕНЕДЖЕР ТЕМ
# ══════════════════════════════════════════════════════════════════════════════

class ThemeManager:
    _app = None
    _style_callbacks = []   # лише перестилізація (швидко)
    _data_callbacks  = []   # повний refresh з БД (важко) — НЕ викликаємо при зміні теми

    @classmethod
    def init(cls, app):
        cls._app = app

    @classmethod
    def register(cls, fn, data=False):
        """
        fn    — функція яка викликається при зміні теми.
        data  — якщо True, це важкий refresh (SQL + rebuild), при зміні теми НЕ викликається.
        """
        if data:
            cls._data_callbacks.append(fn)
        else:
            cls._style_callbacks.append(fn)

    @classmethod
    def apply(cls, name: str):
        global CURRENT_THEME
        CURRENT_THEME = name
        cls._app.setStyleSheet(build_css(THEMES[name]))
        # При зміні теми — тільки легкий restyle
        for fn in cls._style_callbacks:
            try:
                fn()
            except Exception:
                pass
        QSettings("FinTrack", "App").setValue("theme", name)


# ══════════════════════════════════════════════════════════════════════════════
#  MATPLOTLIB CANVAS
# ══════════════════════════════════════════════════════════════════════════════

class MplCanvas(FigureCanvas):
    def __init__(self, figsize=(9, 4)):
        self.fig = Figure(figsize=figsize, tight_layout=True)
        super().__init__(self.fig)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.fig.patch.set_alpha(0)

    def style(self):
        t = THEMES[CURRENT_THEME]
        self.fig.set_facecolor(t["plot_bg"])
        for ax in self.fig.get_axes():
            ax.set_facecolor(t["plot_bg"])
            ax.tick_params(colors=t["text_muted"], labelsize=10)
            for spine in ax.spines.values():
                spine.set_edgecolor(t["plot_grid"])
            ax.grid(color=t["plot_grid"], linestyle="--", linewidth=0.5, alpha=0.6)
            ax.xaxis.label.set_color(t["text_muted"])
            ax.yaxis.label.set_color(t["text_muted"])
        self.draw()


# ══════════════════════════════════════════════════════════════════════════════
#  ДІАЛОГ ТРАНЗАКЦІЇ
# ══════════════════════════════════════════════════════════════════════════════

class TxDialog(QDialog):
    def __init__(self, parent=None, expense=None):
        super().__init__(parent)
        self.expense = expense
        self.setWindowTitle("Транзакція")
        self.setModal(True)
        self.setMinimumWidth(460)
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        # ── Банер-заголовок (як на скріншоті) ──────────────────────────────
        is_edit = bool(self.expense)
        banner = QFrame()
        banner.setStyleSheet(
            f"background:{T('accent')}22; border:1px solid {T('accent')}55;"
            f" border-radius:10px;"
        )
        ban_lay = QHBoxLayout(banner)
        ban_lay.setContentsMargins(16, 10, 16, 10)
        ban_lay.setSpacing(10)

        icon_lbl = QLabel("✏️" if is_edit else "➕")
        icon_lbl.setStyleSheet("font-size:26px;")

        ban_text = QVBoxLayout()
        ban_text.setSpacing(2)
        ttl = QLabel("Редагувати транзакцію" if is_edit else "Нова транзакція")
        ttl.setStyleSheet(f"font-size:17px; font-weight:700; color:{T('text')};")
        sub = QLabel(
            "Змініть дані нижче та натисніть «Зберегти»"
            if is_edit else
            "Заповніть поля та натисніть «Зберегти»"
        )
        sub.setStyleSheet(f"font-size:12px; color:{T('text_muted')};")
        ban_text.addWidget(ttl)
        ban_text.addWidget(sub)

        ban_lay.addWidget(icon_lbl)
        ban_lay.addLayout(ban_text)
        ban_lay.addStretch()
        root.addWidget(banner)

        # Тип транзакції
        tr = QHBoxLayout()
        self.rb_exp = QRadioButton("💸 Витрата")
        self.rb_inc = QRadioButton("💵 Дохід")
        self.rb_exp.setChecked(True)
        self.rb_exp.toggled.connect(self._sync_cats)
        for rb in (self.rb_exp, self.rb_inc):
            rb.setStyleSheet(f"color:{T('text')}; font-size:14px;")
        tr.addWidget(self.rb_exp)
        tr.addWidget(self.rb_inc)
        tr.addStretch()
        root.addLayout(tr)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        # ── Поле суми: порожнє при відкритті, автофокус ────────────────────
        self.amt = QDoubleSpinBox()
        self.amt.setRange(0, 9_999_999)
        self.amt.setDecimals(2)
        self.amt.setSuffix("  ₴")
        self.amt.setMinimum(0)
        self.amt.setSpecialValueText(" ")   # при значенні 0 показує пусте поле
        self.amt.setValue(0)
        self.amt.lineEdit().setPlaceholderText("0.00")
        # Автофокус + виділення для нової транзакції
        if not is_edit:
            from PyQt6.QtCore import QTimer as _QT
            _QT.singleShot(60, lambda: (self.amt.setFocus(), self.amt.selectAll()))

        self.cat = QComboBox()
        self._fill_cats(False)

        self.desc = QLineEdit(placeholderText="Опис (необов'язково)")
        self.tags = QLineEdit(placeholderText="теги через кому: кафе, вихід")
        self.note = QLineEdit(placeholderText="Нотатка (необов'язково)")

        self.dt = QDateEdit(calendarPopup=True)
        self.dt.setDisplayFormat("dd.MM.yyyy")
        try:
            self.dt.setLocale(QLocale(QLocale.Language.Ukrainian, QLocale.Country.Ukraine))
        except Exception:
            pass
        self.dt.setDate(QDate.currentDate())

        form.addRow("Сума:", self.amt)
        form.addRow("Категорія:", self.cat)
        form.addRow("Опис:", self.desc)
        form.addRow("Теги:", self.tags)
        form.addRow("Нотатка:", self.note)
        form.addRow("Дата:", self.dt)
        root.addLayout(form)
        root.addStretch()

        # Заповнення при редагуванні
        if self.expense:
            try:
                # expense це tuple: id, amount, category, description, date, is_income, tags, note
                e = self.expense
                self.amt.setValue(float(e[1]))
                is_inc = bool(e[5]) if len(e) > 5 else False
                self.rb_inc.setChecked(is_inc)
                self.rb_exp.setChecked(not is_inc)
                self._fill_cats(is_inc)
                idx = self.cat.findText(str(e[2]))
                if idx >= 0:
                    self.cat.setCurrentIndex(idx)
                self.desc.setText(str(e[3] or ""))
                self.tags.setText(str(e[6]) if len(e) > 6 and e[6] else "")
                self.note.setText(str(e[7]) if len(e) > 7 and e[7] else "")
                d = QDate.fromString(str(e[4]), "yyyy-MM-dd")
                if d.isValid():
                    self.dt.setDate(d)
            except Exception:
                pass

        btns = QHBoxLayout()
        c = QPushButton("Скасувати")
        c.setObjectName("SecondaryBtn")
        c.clicked.connect(self.reject)
        s = QPushButton("Зберегти")
        s.setObjectName("PrimaryBtn")
        s.clicked.connect(self._save)
        btns.addWidget(c)
        btns.addWidget(s)
        root.addLayout(btns)

    def _fill_cats(self, income: bool):
        self.cat.clear()
        self.cat.addItems(INCOME_CATS if income else EXPENSE_CATS)

    def _sync_cats(self):
        self._fill_cats(self.rb_inc.isChecked())

    def _save(self):
        if self.amt.value() <= 0:
            QMessageBox.warning(self, "Помилка", "Введіть суму більше 0.")
            self.amt.setFocus()
            return
        self.result_data = {
            "amount": self.amt.value(),
            "category": self.cat.currentText(),
            "description": self.desc.text().strip(),
            "tags": self.tags.text().strip(),
            "note": self.note.text().strip(),
            "date": self.dt.date().toString("yyyy-MM-dd"),
            "is_income": 1 if self.rb_inc.isChecked() else 0,
        }
        self.accept()


# ══════════════════════════════════════════════════════════════════════════════
#  ДІАЛОГ БЮДЖЕТУ
# ══════════════════════════════════════════════════════════════════════════════

class BudgetDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Місячні бюджети")
        self.setMinimumSize(440, 520)
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        lbl = QLabel("Встановити місячні ліміти")
        lbl.setStyleSheet(f"font-size:16px; font-weight:700; color:{T('text')};")
        root.addWidget(lbl)

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT category, monthly FROM budgets")
        bgt = {r[0]: r[1] for r in c.fetchall()}
        conn.close()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        vb = QVBoxLayout(w)
        vb.setSpacing(10)
        vb.setContentsMargins(0, 0, 0, 0)

        self.spins = {}
        for cat in EXPENSE_CATS:
            row = QHBoxLayout()
            lbl2 = QLabel(cat)
            lbl2.setFixedWidth(200)
            sp = QDoubleSpinBox()
            sp.setRange(0, 999999)
            sp.setDecimals(0)
            sp.setSuffix(" ₴")
            sp.setValue(bgt.get(cat, 0))
            row.addWidget(lbl2)
            row.addWidget(sp)
            vb.addLayout(row)
            self.spins[cat] = sp
        vb.addStretch()
        scroll.setWidget(w)
        root.addWidget(scroll, 1)

        btns = QHBoxLayout()
        cc = QPushButton("Скасувати")
        cc.setObjectName("SecondaryBtn")
        cc.clicked.connect(self.reject)
        ss = QPushButton("Зберегти")
        ss.setObjectName("PrimaryBtn")
        ss.clicked.connect(self._save)
        btns.addWidget(cc)
        btns.addWidget(ss)
        root.addLayout(btns)

    def _save(self):
        conn = sqlite3.connect(DB_PATH)
        for cat, sp in self.spins.items():
            conn.execute(
                "INSERT OR REPLACE INTO budgets(category, monthly) VALUES(?, ?)",
                (cat, sp.value())
            )
        conn.commit()
        conn.close()
        self.accept()


# ══════════════════════════════════════════════════════════════════════════════
#  ДІАЛОГ ЦІЛІ
# ══════════════════════════════════════════════════════════════════════════════

class GoalDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Нова ціль")
        self.setMinimumWidth(420)
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # ── Банер-заголовок ─────────────────────────────────────────────────
        banner = QFrame()
        banner.setStyleSheet(
            f"background:{T('accent')}22; border:1px solid {T('accent')}55;"
            f" border-radius:10px;"
        )
        ban_lay = QHBoxLayout(banner)
        ban_lay.setContentsMargins(14, 10, 14, 10)
        ban_lay.setSpacing(10)
        icon_lbl = QLabel("🎯")
        icon_lbl.setStyleSheet("font-size:26px;")
        ban_text = QVBoxLayout()
        ban_text.setSpacing(2)
        ttl2 = QLabel("Нова фінансова ціль")
        ttl2.setStyleSheet(f"font-size:16px; font-weight:700; color:{T('text')};")
        sub2 = QLabel("Вкажіть назву, суму та дедлайн")
        sub2.setStyleSheet(f"font-size:12px; color:{T('text_muted')};")
        ban_text.addWidget(ttl2)
        ban_text.addWidget(sub2)
        ban_lay.addWidget(icon_lbl)
        ban_lay.addLayout(ban_text)
        ban_lay.addStretch()
        root.addWidget(banner)

        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit(placeholderText="Наприклад: Відпустка в Туреччині")
        self.emoji = QComboBox()
        self.emoji.addItems(GOAL_EMOJIS)

        self.tgt = QDoubleSpinBox()
        self.tgt.setRange(0, 9_999_999)
        self.tgt.setSuffix("  ₴")
        self.tgt.setDecimals(2)
        self.tgt.setMinimum(0)
        self.tgt.setSpecialValueText(" ")   # порожнє при 0
        self.tgt.setValue(0)
        self.tgt.lineEdit().setPlaceholderText("0.00")

        self.dl = QDateEdit(calendarPopup=True)
        self.dl.setDisplayFormat("dd.MM.yyyy")
        try:
            self.dl.setLocale(QLocale(QLocale.Language.Ukrainian, QLocale.Country.Ukraine))
        except Exception:
            pass
        self.dl.setDate(QDate.currentDate().addMonths(6))
        form.addRow("Назва:", self.name)
        form.addRow("Іконка:", self.emoji)
        form.addRow("Сума:", self.tgt)
        form.addRow("Дедлайн:", self.dl)
        root.addLayout(form)
        root.addStretch()

        btns = QHBoxLayout()
        cc = QPushButton("Скасувати")
        cc.setObjectName("SecondaryBtn")
        cc.clicked.connect(self.reject)
        ss = QPushButton("Створити")
        ss.setObjectName("PrimaryBtn")
        ss.clicked.connect(self._save)
        btns.addWidget(cc)
        btns.addWidget(ss)
        root.addLayout(btns)

    def _save(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Помилка", "Введіть назву.")
            return
        self.result_data = {
            "name": self.name.text().strip(),
            "emoji": self.emoji.currentText(),
            "target": self.tgt.value(),
            "deadline": self.dl.date().toString("yyyy-MM-dd"),
        }
        self.accept()


# ══════════════════════════════════════════════════════════════════════════════
#  СТОРІНКА: ДАШБОРД
# ══════════════════════════════════════════════════════════════════════════════

class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()
        # Тема → тільки перестилізуємо matplotlib (без SQL-запитів)
        ThemeManager.register(self._restyle_canvas)
        self._build()

    def _build(self):
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(22)

        # Заголовок
        self.date_lbl = QLabel()
        self.date_lbl.setObjectName("Subtitle")
        title = QLabel("Дашборд")
        title.setObjectName("Title")
        layout.addWidget(title)
        layout.addWidget(self.date_lbl)

        # Метрики рядок 1
        g1 = QHBoxLayout()
        g1.setSpacing(14)
        self.m_income  = self._metric("Доходи місяця",   "₴0", "income_color")
        self.m_expense = self._metric("Витрати місяця",  "₴0", "expense_color")
        self.m_balance = self._metric("Баланс",           "₴0", "accent_light")
        self.m_saving  = self._metric("Заощаджено",       "₴0", "success")
        for m in [self.m_income, self.m_expense, self.m_balance, self.m_saving]:
            g1.addWidget(m)
        layout.addLayout(g1)

        # Метрики рядок 2
        g2 = QHBoxLayout()
        g2.setSpacing(14)
        self.m_today = self._metric("Сьогодні",             "₴0", "warning")
        self.m_week  = self._metric("За тиждень",           "₴0", "text_muted")
        self.m_avg   = self._metric("Середнє/день (міс.)", "₴0", "text_muted")
        self.m_count = self._metric("Транзакцій",            "0",  "text")
        for m in [self.m_today, self.m_week, self.m_avg, self.m_count]:
            g2.addWidget(m)
        layout.addLayout(g2)

        # Міні-графік
        lbl = QLabel("Витрати за останні 30 днів")
        lbl.setObjectName("Title")
        lbl.setStyleSheet("font-size:15px;")
        layout.addWidget(lbl)
        self.mini_canvas = MplCanvas(figsize=(9, 2.8))
        layout.addWidget(self.mini_canvas)

        # Бюджети
        lbl2 = QLabel("Стан бюджетів цього місяця")
        lbl2.setObjectName("Title")
        lbl2.setStyleSheet("font-size:15px;")
        layout.addWidget(lbl2)
        self.bgt_frame = QFrame()
        self.bgt_frame.setObjectName("Card")
        self.bgt_layout = QVBoxLayout(self.bgt_frame)
        self.bgt_layout.setContentsMargins(20, 16, 20, 16)
        self.bgt_layout.setSpacing(14)
        layout.addWidget(self.bgt_frame)

        # Останні транзакції
        lbl3 = QLabel("Останні транзакції")
        lbl3.setObjectName("Title")
        lbl3.setStyleSheet("font-size:15px;")
        layout.addWidget(lbl3)
        self.recent_tbl = QTableWidget()
        self.recent_tbl.setColumnCount(5)
        self.recent_tbl.setHorizontalHeaderLabels(["Дата", "Категорія", "Опис", "Тип", "Сума"])
        hh = self.recent_tbl.horizontalHeader()
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for i in [0, 1, 3, 4]:
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.recent_tbl.verticalHeader().setVisible(False)
        self.recent_tbl.setShowGrid(False)
        self.recent_tbl.setMaximumHeight(300)
        self.recent_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.recent_tbl)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _metric(self, title, val, color_key):
        f = QFrame()
        f.setObjectName("Card")
        v = QVBoxLayout(f)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(4)
        lt = QLabel(title)
        lt.setObjectName("CardTitle")
        lv = QLabel(val)
        lv.setStyleSheet(f"font-size:22px; font-weight:700; color:{T(color_key)};")
        v.addWidget(lt)
        v.addWidget(lv)
        f._lv = lv
        f._ck = color_key
        return f

    def _upd(self, frame, text):
        t = THEMES[CURRENT_THEME]
        frame._lv.setText(text)
        frame._lv.setStyleSheet(f"font-size:22px; font-weight:700; color:{t[frame._ck]};")

    def _restyle_canvas(self):
        """Лише перемальовуємо кольори matplotlib — без SQL. Швидко."""
        try:
            self.mini_canvas.style()
        except Exception:
            pass

    def refresh(self):
        try:
            self._do_refresh()
        except Exception as e:
            pass

    def _do_refresh(self):
        t = THEMES[CURRENT_THEME]
        today = date.today()
        self.date_lbl.setText(f"{ua_weekday(today)}, {ua_date_full(today)}")

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        ms = today.replace(day=1).isoformat()
        ws = (today - timedelta(days=6)).isoformat()
        td = today.isoformat()

        def q1(sql, *args):
            try:
                result = c.execute(sql, args).fetchone()
                return (result[0] or 0) if result else 0
            except Exception:
                return 0

        income  = q1("SELECT SUM(amount) FROM expenses WHERE date>=? AND is_income=1", ms)
        expense = q1("SELECT SUM(amount) FROM expenses WHERE date>=? AND is_income=0", ms)
        today_e = q1("SELECT SUM(amount) FROM expenses WHERE date=? AND is_income=0", td)
        week_e  = q1("SELECT SUM(amount) FROM expenses WHERE date>=? AND is_income=0", ws)
        saving  = q1("SELECT SUM(saved) FROM goals")
        count   = q1("SELECT COUNT(*) FROM expenses")
        days_passed = today.day
        avg = expense / days_passed if days_passed else 0

        self._upd(self.m_income, f"₴{income:,.0f}")
        self._upd(self.m_expense, f"₴{expense:,.0f}")
        bal = income - expense
        self.m_balance._lv.setText(f"₴{bal:,.0f}")
        bc = t["income_color"] if bal >= 0 else t["expense_color"]
        self.m_balance._lv.setStyleSheet(f"font-size:22px; font-weight:700; color:{bc};")
        self._upd(self.m_saving, f"₴{saving:,.0f}")
        self._upd(self.m_today, f"₴{today_e:,.0f}")
        self._upd(self.m_week, f"₴{week_e:,.0f}")
        self._upd(self.m_avg, f"₴{avg:,.0f}")
        self._upd(self.m_count, str(int(count)))

        # Міні-графік
        since = (today - timedelta(days=29)).isoformat()
        c.execute(
            "SELECT date, SUM(amount) FROM expenses WHERE date>=? AND is_income=0 GROUP BY date ORDER BY date",
            (since,)
        )
        rows = c.fetchall()
        self.mini_canvas.fig.clear()
        ax = self.mini_canvas.fig.add_subplot(111)
        ax.set_facecolor(t["plot_bg"])
        if rows:
            dates = [datetime.strptime(r[0], "%Y-%m-%d") for r in rows]
            vals = [r[1] for r in rows]
            ax.fill_between(dates, vals, alpha=0.15, color=t["accent"])
            ax.plot(dates, vals, color=t["accent"], linewidth=2.2, marker="o", markersize=4,
                    markerfacecolor=t["plot_bg"], markeredgecolor=t["accent"], markeredgewidth=1.8)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
            self.mini_canvas.fig.autofmt_xdate(rotation=30)
        else:
            ax.text(0.5, 0.5, "Ще немає витрат", ha="center", va="center",
                    color=t["text_muted"], fontsize=12, transform=ax.transAxes)
            ax.set_axis_off()
        self.mini_canvas.style()

        # Бюджети — оновлюємо значення існуючих рядків, видаляємо зайві
        c.execute("SELECT category, monthly FROM budgets WHERE monthly>0")
        budgets = c.fetchall()

        # Приховуємо всі існуючі рядки (reuse)
        if not hasattr(self, '_bgt_rows'):
            self._bgt_rows = []

        if not budgets:
            for rw in self._bgt_rows:
                rw.hide()
            if self.bgt_layout.count() == 0 or not isinstance(
                self.bgt_layout.itemAt(0).widget(), QLabel
            ):
                while self.bgt_layout.count():
                    item = self.bgt_layout.takeAt(0)
                    if item.widget():
                        item.widget().deleteLater()
                self._bgt_rows.clear()
                empty_lbl = QLabel("Бюджети не встановлені — натисніть «Цілі та бюджети»")
                empty_lbl.setObjectName("Subtitle")
                self.bgt_layout.addWidget(empty_lbl)
        else:
            # Видаляємо «порожній» лейбл якщо є
            if self.bgt_layout.count() > 0:
                first = self.bgt_layout.itemAt(0).widget()
                if isinstance(first, QLabel) and "не встановлені" in (first.text() or ""):
                    self.bgt_layout.takeAt(0).widget().deleteLater()
                    self._bgt_rows.clear()

            for i, (cat, lim) in enumerate(budgets):
                spent = q1(
                    "SELECT SUM(amount) FROM expenses WHERE date>=? AND category=? AND is_income=0",
                    ms, cat
                )
                pct = min(int(spent / lim * 100), 100) if lim else 0
                col = t["danger"] if pct >= 90 else t["warning"] if pct >= 70 else t["success"]

                if i < len(self._bgt_rows):
                    # Оновлюємо існуючий рядок
                    rw = self._bgt_rows[i]
                    rw._cat_lbl.setText(cat)
                    rw._info_lbl.setText(f"₴{spent:,.0f} / ₴{lim:,.0f}  ({pct}%)")
                    rw._info_lbl.setStyleSheet(f"font-size:12px; color:{col};")
                    rw._bar.setValue(pct)
                    rw._bar.setStyleSheet(
                        f"QProgressBar::chunk{{background:{col}; border-radius:3px;}}"
                    )
                    rw.show()
                else:
                    # Створюємо новий рядок
                    rw = QWidget()
                    rw.setStyleSheet("background:transparent;")
                    rv = QVBoxLayout(rw)
                    rv.setContentsMargins(0, 0, 0, 0)
                    rv.setSpacing(4)
                    top = QHBoxLayout()
                    rw._cat_lbl = QLabel(cat)
                    top.addWidget(rw._cat_lbl)
                    rw._info_lbl = QLabel(f"₴{spent:,.0f} / ₴{lim:,.0f}  ({pct}%)")
                    rw._info_lbl.setStyleSheet(f"font-size:12px; color:{col};")
                    top.addStretch()
                    top.addWidget(rw._info_lbl)
                    rw._bar = QProgressBar()
                    rw._bar.setFixedHeight(6)
                    rw._bar.setRange(0, 100)
                    rw._bar.setValue(pct)
                    rw._bar.setStyleSheet(
                        f"QProgressBar::chunk{{background:{col}; border-radius:3px;}}"
                    )
                    rv.addLayout(top)
                    rv.addWidget(rw._bar)
                    self.bgt_layout.addWidget(rw)
                    self._bgt_rows.append(rw)

            # Ховаємо зайві рядки
            for i in range(len(budgets), len(self._bgt_rows)):
                self._bgt_rows[i].hide()

        # Останні транзакції
        c.execute(
            "SELECT amount, category, description, date, is_income FROM expenses ORDER BY date DESC, id DESC LIMIT 10"
        )
        recent = c.fetchall()
        conn.close()

        self.recent_tbl.setRowCount(0)
        for amount, cat, desc, dt, isinc in recent:
            r = self.recent_tbl.rowCount()
            self.recent_tbl.insertRow(r)
            try:
                d_str = ua_date_short(datetime.strptime(dt, "%Y-%m-%d").date())
            except Exception:
                d_str = dt
            ci = QTableWidgetItem(cat)
            ci.setForeground(QColor(CAT_COLORS.get(cat, t["text_muted"])))
            self.recent_tbl.setItem(r, 0, QTableWidgetItem(d_str))
            self.recent_tbl.setItem(r, 1, ci)
            self.recent_tbl.setItem(r, 2, QTableWidgetItem(desc or "—"))
            ti = QTableWidgetItem("💵 Дохід" if isinc else "💸 Витрата")
            ti.setForeground(QColor(t["income_color"] if isinc else t["expense_color"]))
            self.recent_tbl.setItem(r, 3, ti)
            ai = QTableWidgetItem(f"₴{amount:,.2f}")
            ai.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ai.setForeground(QColor(t["income_color"] if isinc else t["expense_color"]))
            self.recent_tbl.setItem(r, 4, ai)
            self.recent_tbl.setRowHeight(r, 44)


# ══════════════════════════════════════════════════════════════════════════════
#  СТОРІНКА: ТРАНЗАКЦІЇ
# ══════════════════════════════════════════════════════════════════════════════

class TransactionsPage(QWidget):
    def __init__(self, on_change):
        super().__init__()
        self.on_change = on_change
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(20)

        hdr = QHBoxLayout()
        ttl = QLabel("Транзакції")
        ttl.setObjectName("Title")
        hdr.addWidget(ttl)
        hdr.addStretch()
        imp_btn = QPushButton("📥 Імпорт")
        imp_btn.setObjectName("SecondaryBtn")
        imp_btn.clicked.connect(self._import)
        exp_btn = QPushButton("📤 Експорт")
        exp_btn.setObjectName("SecondaryBtn")
        exp_btn.clicked.connect(self._export)
        add_btn = QPushButton("＋ Додати")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self._add)
        hdr.addWidget(imp_btn)
        hdr.addWidget(exp_btn)
        hdr.addWidget(add_btn)
        root.addLayout(hdr)

        # Фільтри
        ff = QFrame()
        ff.setObjectName("CardFlat")
        fl = QHBoxLayout(ff)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.setSpacing(12)
        self.search = QLineEdit(placeholderText="🔍 Пошук...")
        self.search.textChanged.connect(self._load)
        self.cb_cat = QComboBox()
        self.cb_cat.addItem("Всі категорії")
        self.cb_cat.addItems(CATEGORIES)
        self.cb_cat.currentIndexChanged.connect(self._load)
        self.cb_type = QComboBox()
        self.cb_type.addItems(["Всі типи", "💸 Витрати", "💵 Доходи"])
        self.cb_type.currentIndexChanged.connect(self._load)
        self.cb_year = QComboBox()
        self.cb_year.addItems(["Будь-який рік", "2023", "2024", "2025", "2026"])
        self.cb_year.currentIndexChanged.connect(self._load)
        self.cb_month = QComboBox()
        self.cb_month.addItems(["Будь-який місяць"] + UA_MONTHS_NOM[1:])
        self.cb_month.currentIndexChanged.connect(self._load)
        fl.addWidget(self.search, 2)
        fl.addWidget(self.cb_cat, 1)
        fl.addWidget(self.cb_type, 1)
        fl.addWidget(self.cb_year, 1)
        fl.addWidget(self.cb_month, 1)
        root.addWidget(ff)

        # Таблиця
        self.tbl = QTableWidget()
        self.tbl.setColumnCount(8)
        self.tbl.setHorizontalHeaderLabels(["Дата", "Тип", "Категорія", "Опис", "Теги", "Нотатка", "Сума", ""])
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for i in [0, 1, 2, 4, 5, 6, 7]:
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setShowGrid(False)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        root.addWidget(self.tbl)

        self.summary = QLabel()
        self.summary.setObjectName("Subtitle")
        root.addWidget(self.summary)

    def refresh(self):
        self._load()

    def _build_query(self):
        q = "SELECT id, amount, category, description, date, is_income, tags, note FROM expenses WHERE 1=1"
        p = []
        s = self.search.text().strip()
        if s:
            q += " AND (description LIKE ? OR category LIKE ? OR tags LIKE ? OR note LIKE ?)"
            p += [f"%{s}%"] * 4
        cat = self.cb_cat.currentText()
        if cat != "Всі категорії":
            q += " AND category=?"
            p.append(cat)
        if self.cb_type.currentIndex() == 1:
            q += " AND is_income=0"
        elif self.cb_type.currentIndex() == 2:
            q += " AND is_income=1"
        yr = self.cb_year.currentText()
        if yr != "Будь-який рік":
            q += " AND strftime('%Y', date)=?"
            p.append(yr)
        mi = self.cb_month.currentIndex()
        if mi > 0:
            q += " AND strftime('%m', date)=?"
            p.append(f"{mi:02d}")
        return q + " ORDER BY date DESC, id DESC", p

    def _load(self):
        try:
            q, p = self._build_query()
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute(q, p)
            rows = c.fetchall()
            conn.close()
        except Exception as e:
            return

        t = THEMES[CURRENT_THEME]
        self.tbl.setRowCount(0)
        total_exp = total_inc = 0.0

        for row in rows:
            try:
                rid    = row[0]
                amount = row[1]
                cat    = row[2]
                desc   = row[3] or ""
                dt     = row[4]
                isinc  = row[5]
                tags   = row[6] if row[6] else ""
                note   = row[7] if row[7] else ""

                r = self.tbl.rowCount()
                self.tbl.insertRow(r)

                try:
                    d_str = ua_date_short(datetime.strptime(dt, "%Y-%m-%d").date())
                except Exception:
                    d_str = dt

                self.tbl.setItem(r, 0, QTableWidgetItem(d_str))

                ti = QTableWidgetItem("💵" if isinc else "💸")
                ti.setForeground(QColor(t["income_color"] if isinc else t["expense_color"]))
                self.tbl.setItem(r, 1, ti)

                ci = QTableWidgetItem(cat)
                ci.setForeground(QColor(CAT_COLORS.get(cat, t["text_muted"])))
                self.tbl.setItem(r, 2, ci)

                self.tbl.setItem(r, 3, QTableWidgetItem(desc))
                self.tbl.setItem(r, 4, QTableWidgetItem(tags))
                self.tbl.setItem(r, 5, QTableWidgetItem(note))

                sign = "+" if isinc else "−"
                ai = QTableWidgetItem(f"{sign}₴{amount:,.2f}")
                ai.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                ai.setForeground(QColor(t["income_color"] if isinc else t["expense_color"]))
                self.tbl.setItem(r, 6, ai)

                ab = QPushButton("⋯")
                ab.setObjectName("DangerBtn")
                ab.setStyleSheet(
                    f"color:{t['text_muted']}; border:1px solid {t['card_border']};"
                    f"padding:3px 10px; font-size:15px;"
                )
                # Зберігаємо дані рядка для меню
                row_data = (rid, amount, cat, desc, dt, isinc, tags, note)
                ab.clicked.connect(lambda _, i=rid, rw=row_data: self._row_menu(i, rw))
                self.tbl.setCellWidget(r, 7, ab)
                self.tbl.setRowHeight(r, 46)

                if isinc:
                    total_inc += amount
                else:
                    total_exp += amount
            except Exception:
                continue

        self.summary.setText(
            f"Знайдено: {len(rows)}  •  "
            f"Доходи: ₴{total_inc:,.2f}  •  "
            f"Витрати: ₴{total_exp:,.2f}  •  "
            f"Баланс: ₴{total_inc - total_exp:,.2f}"
        )

    def _row_menu(self, rid, row_data):
        menu = QMenu(self)
        edit_a = menu.addAction("✎  Редагувати")
        dup_a  = menu.addAction("⧉  Дублювати")
        menu.addSeparator()
        del_a  = menu.addAction("✕  Видалити")
        btn = self.sender()
        pos = btn.mapToGlobal(btn.rect().bottomLeft()) if btn else self.mapToGlobal(self.rect().center())
        action = menu.exec(pos)
        if action == edit_a:
            self._edit(rid)
        elif action == dup_a:
            self._duplicate(row_data)
        elif action == del_a:
            self._delete(rid)

    def _add(self):
        dlg = TxDialog(self)
        if dlg.exec():
            d = dlg.result_data
            conn = sqlite3.connect(DB_PATH)
            conn.execute(
                "INSERT INTO expenses(amount, category, description, tags, note, date, is_income) VALUES(?,?,?,?,?,?,?)",
                (d["amount"], d["category"], d["description"], d["tags"], d["note"], d["date"], d["is_income"])
            )
            conn.commit()
            conn.close()
            self._load()
            self.on_change()

    def _edit(self, rid):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT id, amount, category, description, date, is_income, tags, note FROM expenses WHERE id=?",
            (rid,)
        )
        row = c.fetchone()
        conn.close()
        if not row:
            return
        dlg = TxDialog(self, expense=row)
        if dlg.exec():
            d = dlg.result_data
            conn = sqlite3.connect(DB_PATH)
            conn.execute(
                "UPDATE expenses SET amount=?, category=?, description=?, tags=?, note=?, date=?, is_income=? WHERE id=?",
                (d["amount"], d["category"], d["description"], d["tags"], d["note"], d["date"], d["is_income"], rid)
            )
            conn.commit()
            conn.close()
            self._load()
            self.on_change()

    def _duplicate(self, row_data):
        rid, amount, cat, desc, dt, isinc, tags, note = row_data
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO expenses(amount, category, description, tags, note, date, is_income) VALUES(?,?,?,?,?,?,?)",
            (amount, cat, desc, tags, note, date.today().isoformat(), isinc)
        )
        conn.commit()
        conn.close()
        self._load()
        self.on_change()

    def _delete(self, rid):
        reply = QMessageBox.question(
            self, "Видалити?", "Видалити цю транзакцію?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("DELETE FROM expenses WHERE id=?", (rid,))
            conn.commit()
            conn.close()
            self._load()
            self.on_change()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Зберегти CSV", "transactions.csv", "CSV (*.csv)")
        if not path:
            return
        q, p = self._build_query()
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(q, p)
        rows = c.fetchall()
        conn.close()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Сума", "Категорія", "Опис", "Теги", "Нотатка", "Дата", "Тип"])
            for r in rows:
                w.writerow([r[1], r[2], r[3], r[6], r[7], r[4], "Дохід" if r[5] else "Витрата"])
        QMessageBox.information(self, "Готово", f"Збережено: {path}")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Відкрити CSV", "", "CSV (*.csv)")
        if not path:
            return
        added = 0
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                conn = sqlite3.connect(DB_PATH)
                for row in reader:
                    try:
                        amt = float(str(row.get("Сума", "0")).replace(",", "."))
                        cat = row.get("Категорія", "📦 Інше")
                        desc = row.get("Опис", "")
                        dt = row.get("Дата", date.today().isoformat())
                        isinc = 1 if row.get("Тип", "") == "Дохід" else 0
                        if amt > 0:
                            conn.execute(
                                "INSERT INTO expenses(amount, category, description, date, is_income, tags, note) VALUES(?,?,?,?,?,?,?)",
                                (amt, cat, desc, dt, isinc, "", "")
                            )
                            added += 1
                    except Exception:
                        continue
                conn.commit()
                conn.close()
            QMessageBox.information(self, "Імпорт", f"Імпортовано {added} записів.")
            self._load()
            self.on_change()
        except Exception as e:
            QMessageBox.warning(self, "Помилка імпорту", str(e))


# ══════════════════════════════════════════════════════════════════════════════
#  СТОРІНКА: АНАЛІТИКА
# ══════════════════════════════════════════════════════════════════════════════

class AnalyticsPage(QWidget):
    _current = "line"

    def __init__(self):
        super().__init__()
        # Тема → лише перестилізуємо полотно (без SQL і перебудови)
        ThemeManager.register(self._restyle_only)
        self._build()

    def _restyle_only(self):
        """Лише оновлює кольори вже побудованого графіка."""
        try:
            self.canvas.style()
        except Exception:
            pass

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(20)

        hdr = QHBoxLayout()
        ttl = QLabel("Аналітика")
        ttl.setObjectName("Title")
        hdr.addWidget(ttl)
        hdr.addStretch()

        self.seg = {}
        seg_row = QHBoxLayout()
        seg_row.setSpacing(0)
        for k, lbl in [("line", "📈 Динаміка"), ("bar", "📊 Категорії"),
                        ("pie", "🥧 Частки"), ("balance", "⚖️ Баланс"),
                        ("heat", "🗓 Активність")]:
            btn = QPushButton(lbl)
            btn.setObjectName("SegBtn")
            btn.clicked.connect(lambda _, kk=k: self._switch(kk))
            seg_row.addWidget(btn)
            self.seg[k] = btn
        hdr.addLayout(seg_row)
        root.addLayout(hdr)

        fr = QHBoxLayout()
        fr.setSpacing(12)
        lp = QLabel("Період:")
        lp.setObjectName("Subtitle")
        self.cb_period = QComboBox()
        self.cb_period.addItems([
            "Останні 30 днів", "Останні 3 місяці",
            "Останні 6 місяців", "Цей рік", "Весь час"
        ])
        self.cb_period.currentIndexChanged.connect(self._refresh)
        fr.addWidget(lp)
        fr.addWidget(self.cb_period)
        fr.addStretch()
        root.addLayout(fr)

        self.canvas = MplCanvas(figsize=(9, 4.8))
        root.addWidget(self.canvas, 1)

        self.sum_frame = QFrame()
        self.sum_frame.setObjectName("Card")
        self.sum_layout = QHBoxLayout(self.sum_frame)
        self.sum_layout.setContentsMargins(20, 12, 20, 12)
        root.addWidget(self.sum_frame)

        self._switch("line")

    def _switch(self, key):
        self._current = key
        for k, btn in self.seg.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh()

    def _range(self):
        idx = self.cb_period.currentIndex()
        today = date.today()
        if idx == 0:   return today - timedelta(days=30), today
        elif idx == 1: return today - timedelta(days=90), today
        elif idx == 2: return today - timedelta(days=180), today
        elif idx == 3: return date(today.year, 1, 1), today
        else:          return date(2020, 1, 1), today

    def _refresh(self):
        try:
            d_from, d_to = self._range()
            t = THEMES[CURRENT_THEME]
            self.canvas.fig.clear()
            getattr(self, f"_draw_{self._current}")(d_from, d_to, t)
            self.canvas.style()
        except Exception:
            pass

    def _draw_line(self, d_from, d_to, t):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT date, SUM(amount) FROM expenses WHERE date BETWEEN ? AND ? AND is_income=0 GROUP BY date ORDER BY date",
            (d_from.isoformat(), d_to.isoformat())
        )
        rows = c.fetchall()
        conn.close()
        if not rows:
            self._empty()
            return
        dates = [datetime.strptime(r[0], "%Y-%m-%d") for r in rows]
        vals = [r[1] for r in rows]
        cumul = list(np.cumsum(vals))
        ax = self.canvas.fig.add_subplot(111)
        ax.fill_between(dates, vals, alpha=0.15, color=t["accent"])
        ax.plot(dates, vals, color=t["accent"], lw=2.5, marker="o", ms=5,
                markerfacecolor=t["plot_bg"], markeredgecolor=t["accent"], markeredgewidth=2,
                label="Витрати за день")
        ax2 = ax.twinx()
        ax2.plot(dates, cumul, color=t["danger"], lw=1.8, ls="--", alpha=0.75,
                 label="Наростаючий підсумок")
        ax2.tick_params(colors=t["text_muted"], labelsize=10)
        for sp in ax2.spines.values():
            sp.set_edgecolor(t["plot_grid"])
        ax2.set_ylabel("Підсумок (₴)", color=t["text_muted"])
        ax.set_xlabel("Дата", color=t["text_muted"])
        ax.set_ylabel("Сума (₴)", color=t["text_muted"])
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
        self.canvas.fig.autofmt_xdate(rotation=35)
        l1, lb1 = ax.get_legend_handles_labels()
        l2, lb2 = ax2.get_legend_handles_labels()
        ax.legend(l1 + l2, lb1 + lb2,
                  facecolor=t["plot_bg"], edgecolor=t["plot_grid"],
                  labelcolor=t["text"], fontsize=10)
        self._summary([
            ("Днів з витратами", str(len(rows))),
            ("Макс. за день", f"₴{max(vals):,.0f}"),
            ("Середнє за день", f"₴{sum(vals)/len(vals):,.0f}"),
            ("Всього", f"₴{sum(vals):,.0f}"),
        ], t)

    def _draw_bar(self, d_from, d_to, t):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT category, SUM(amount) FROM expenses WHERE date BETWEEN ? AND ? AND is_income=0 GROUP BY category ORDER BY SUM(amount) DESC",
            (d_from.isoformat(), d_to.isoformat())
        )
        rows = c.fetchall()
        conn.close()
        if not rows:
            self._empty()
            return
        cats = [r[0] for r in rows]
        vals = [r[1] for r in rows]
        colors = [CAT_COLORS.get(c, "#888") for c in cats]
        short = [c.split(" ", 1)[1] if " " in c else c for c in cats]
        ax = self.canvas.fig.add_subplot(111)
        bars = ax.barh(short[::-1], vals[::-1], color=colors[::-1], height=0.55, edgecolor="none")
        for bar, val in zip(bars, vals[::-1]):
            ax.text(bar.get_width() + max(vals) * 0.015, bar.get_y() + bar.get_height() / 2,
                    f"₴{val:,.0f}", va="center", fontsize=10, color=t["text_muted"])
        ax.set_xlabel("Сума (₴)", color=t["text_muted"])
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.set_xlim(0, max(vals) * 1.25)
        self._summary([
            ("Категорій", str(len(rows))),
            ("Найбільша", short[0]),
            ("Найменша", short[-1]),
            ("Всього", f"₴{sum(vals):,.0f}"),
        ], t)

    def _draw_pie(self, d_from, d_to, t):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT category, SUM(amount) FROM expenses WHERE date BETWEEN ? AND ? AND is_income=0 GROUP BY category ORDER BY SUM(amount) DESC",
            (d_from.isoformat(), d_to.isoformat())
        )
        rows = c.fetchall()
        conn.close()
        if not rows:
            self._empty()
            return
        cats = [r[0] for r in rows]
        vals = [r[1] for r in rows]
        colors = [CAT_COLORS.get(c, "#888") for c in cats]
        ax = self.canvas.fig.add_subplot(111)
        wedges, _ = ax.pie(
            vals, colors=colors,
            wedgeprops=dict(width=0.52, edgecolor=t["plot_bg"], linewidth=2.5),
            startangle=90
        )
        total = sum(vals)
        ax.text(0, 0, f"₴{total:,.0f}", ha="center", va="center",
                fontsize=14, fontweight="bold", color=t["text"])
        labels = [
            f"{c.split(' ',1)[1] if ' ' in c else c}  ₴{v:,.0f}  ({v/total*100:.1f}%)"
            for c, v in zip(cats, vals)
        ]
        ax.legend(wedges, labels, loc="center left", bbox_to_anchor=(1.02, 0.5),
                  frameon=False, fontsize=10, labelcolor=t["text"])
        self._summary([
            ("Категорій", str(len(rows))),
            ("Топ частка", f"{vals[0]/total*100:.1f}%"),
            ("Топ кат.", cats[0].split(" ", 1)[1] if " " in cats[0] else cats[0]),
            ("Всього", f"₴{total:,.0f}"),
        ], t)

    def _draw_balance(self, d_from, d_to, t):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT strftime('%Y-%m', date), SUM(amount), is_income FROM expenses WHERE date BETWEEN ? AND ? GROUP BY strftime('%Y-%m', date), is_income ORDER BY 1",
            (d_from.isoformat(), d_to.isoformat())
        )
        rows = c.fetchall()
        conn.close()
        months = sorted(set(r[0] for r in rows))
        if not months:
            self._empty()
            return
        inc_v = [sum(r[1] for r in rows if r[0] == m and r[2] == 1) for m in months]
        exp_v = [sum(r[1] for r in rows if r[0] == m and r[2] == 0) for m in months]
        x = np.arange(len(months))
        w = 0.35
        ax = self.canvas.fig.add_subplot(111)
        ax.bar(x - w / 2, inc_v, w, label="Доходи", color=t["income_color"], alpha=0.85, edgecolor="none")
        ax.bar(x + w / 2, exp_v, w, label="Витрати", color=t["expense_color"], alpha=0.85, edgecolor="none")
        ax.set_xticks(x)
        ax.set_xticklabels([ua_month_short(m) for m in months], fontsize=9, color=t["text_muted"])
        ax.legend(facecolor=t["plot_bg"], edgecolor=t["plot_grid"], labelcolor=t["text"], fontsize=10)
        ax.set_ylabel("Сума (₴)", color=t["text_muted"])
        self._summary([
            ("Місяців", str(len(months))),
            ("Доходи всього", f"₴{sum(inc_v):,.0f}"),
            ("Витрати всього", f"₴{sum(exp_v):,.0f}"),
            ("Чистий баланс", f"₴{sum(inc_v)-sum(exp_v):,.0f}"),
        ], t)

    def _draw_heat(self, d_from, d_to, t):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT date, SUM(amount) FROM expenses WHERE date BETWEEN ? AND ? AND is_income=0 GROUP BY date",
            (d_from.isoformat(), d_to.isoformat())
        )
        rows = c.fetchall()
        conn.close()
        if not rows:
            self._empty()
            return
        data = {r[0]: r[1] for r in rows}
        cur = d_from
        weeks = []
        week = [0] * 7
        while cur <= d_to:
            wd = cur.weekday()
            week[wd] = data.get(cur.isoformat(), 0)
            if wd == 6:
                weeks.append(week[:])
                week = [0] * 7
            cur += timedelta(days=1)
        if any(week):
            weeks.append(week)
        if not weeks:
            self._empty()
            return
        matrix = np.array(weeks).T
        ax = self.canvas.fig.add_subplot(111)
        max_val = max(data.values()) if data else 1
        im = ax.imshow(matrix, aspect="auto", cmap="YlOrRd",
                       interpolation="nearest", vmin=0, vmax=max_val)
        ax.set_yticks(range(7))
        ax.set_yticklabels(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"],
                           fontsize=10, color=t["text_muted"])
        ax.set_xticks([])
        ax.set_xlabel("Тижні →", color=t["text_muted"])
        self.canvas.fig.colorbar(im, ax=ax, label="₴", shrink=0.8)
        total = sum(data.values())
        days = len(data)
        self._summary([
            ("Активних днів", str(days)),
            ("Макс. день", f"₴{max(data.values()):,.0f}"),
            ("Серед./день", f"₴{total/days:,.0f}" if days else "—"),
            ("Всього", f"₴{total:,.0f}"),
        ], t)

    def _empty(self):
        ax = self.canvas.fig.add_subplot(111)
        ax.text(0.5, 0.5, "Немає даних за обраний період",
                ha="center", va="center", fontsize=14,
                color=THEMES[CURRENT_THEME]["text_muted"], transform=ax.transAxes)
        ax.set_axis_off()
        self.canvas.style()
        self._summary([], THEMES[CURRENT_THEME])

    def _summary(self, items, t):
        while self.sum_layout.count():
            w = self.sum_layout.takeAt(0)
            if w.widget():
                w.widget().deleteLater()
        for i, (lbl_t, val_t) in enumerate(items):
            cell = QWidget()
            cell.setStyleSheet("background:transparent;")
            cv = QVBoxLayout(cell)
            cv.setContentsMargins(0, 0, 0, 0)
            cv.setSpacing(2)
            lbl = QLabel(lbl_t)
            lbl.setObjectName("CardTitle")
            val = QLabel(val_t)
            val.setStyleSheet(f"font-size:17px; font-weight:700; color:{t['accent_light']};")
            cv.addWidget(lbl)
            cv.addWidget(val)
            self.sum_layout.addWidget(cell)
            if i < len(items) - 1:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.VLine)
                sep.setStyleSheet(f"color:{t['card_border']}; margin:4px 16px;")
                self.sum_layout.addWidget(sep)

    def refresh(self):
        self._refresh()


# ══════════════════════════════════════════════════════════════════════════════
#  СТОРІНКА: ЦІЛІ ТА БЮДЖЕТИ
# ══════════════════════════════════════════════════════════════════════════════

class GoalsPage(QWidget):
    def __init__(self, on_change):
        super().__init__()
        self.on_change = on_change
        # GoalsPage не реєструється в ThemeManager —
        # QSS автоматично оновлює кольори при setStyleSheet на app.
        # Refresh тільки при переході на сторінку або зміні даних.
        self._build()

    def _build(self):
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(24)

        hdr = QHBoxLayout()
        ttl = QLabel("Цілі та бюджети")
        ttl.setObjectName("Title")
        hdr.addWidget(ttl)
        hdr.addStretch()
        bgt_btn = QPushButton("⚙ Бюджети")
        bgt_btn.setObjectName("SecondaryBtn")
        bgt_btn.clicked.connect(self._edit_budgets)
        add_btn = QPushButton("＋ Нова ціль")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self._add_goal)
        hdr.addWidget(bgt_btn)
        hdr.addWidget(add_btn)
        root.addLayout(hdr)

        lbl_g = QLabel("Фінансові цілі")
        lbl_g.setObjectName("Title")
        lbl_g.setStyleSheet("font-size:15px;")
        root.addWidget(lbl_g)

        self.goals_frame = QFrame()
        self.goals_frame.setObjectName("Card")
        self.goals_layout = QVBoxLayout(self.goals_frame)
        self.goals_layout.setContentsMargins(20, 16, 20, 16)
        self.goals_layout.setSpacing(16)
        root.addWidget(self.goals_frame)
        root.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def refresh(self):
        try:
            self._do_refresh()
        except Exception:
            pass

    def _do_refresh(self):
        while self.goals_layout.count():
            w = self.goals_layout.takeAt(0)
            if w.widget():
                w.widget().deleteLater()

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id, name, target, saved, deadline, emoji FROM goals ORDER BY id DESC")
        goals = c.fetchall()
        conn.close()
        t = THEMES[CURRENT_THEME]

        if not goals:
            lbl = QLabel("Цілей ще немає — натисніть «＋ Нова ціль»")
            lbl.setObjectName("Subtitle")
            self.goals_layout.addWidget(lbl)
            return

        for gid, name, target, saved, deadline, emoji in goals:
            pct = min(int(saved / target * 100), 100) if target else 0
            color = t["success"] if pct >= 100 else t["accent_light"]
            card = QFrame()
            card.setObjectName("CardFlat")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(16, 14, 16, 14)
            cv.setSpacing(8)

            top = QHBoxLayout()
            em = emoji or "🎯"
            name_lbl = QLabel(f"{em} {name}")
            name_lbl.setStyleSheet(f"font-size:15px; font-weight:600; color:{t['text']};")
            top.addWidget(name_lbl)
            top.addStretch()

            if deadline:
                try:
                    dl = datetime.strptime(deadline, "%Y-%m-%d").date()
                    days_left = (dl - date.today()).days
                    dl_lbl = QLabel(f"📅 {ua_date_short(dl)}  ({days_left} дн.)")
                    dl_lbl.setStyleSheet(f"font-size:12px; color:{t['text_muted']};")
                    top.addWidget(dl_lbl)
                except Exception:
                    pass

            del_btn = QPushButton("✕")
            del_btn.setObjectName("DangerBtn")
            del_btn.clicked.connect(lambda _, i=gid: self._del_goal(i))
            top.addWidget(del_btn)
            cv.addLayout(top)

            pr = QHBoxLayout()
            pct_lbl = QLabel(f"₴{saved:,.0f} / ₴{target:,.0f}  ({pct}%)")
            pct_lbl.setStyleSheet(f"font-size:13px; color:{color}; font-weight:600;")
            pr.addWidget(pct_lbl)
            pr.addStretch()
            add_btn = QPushButton("＋ Поповнити")
            add_btn.setStyleSheet(
                f"background:{t['success']}; color:#fff; border:none;"
                f"border-radius:6px; padding:4px 14px; font-size:12px;"
            )
            add_btn.clicked.connect(lambda _, i=gid, s=saved, tg=target: self._replenish(i, s, tg))
            pr.addWidget(add_btn)
            cv.addLayout(pr)

            bar = QProgressBar()
            bar.setFixedHeight(8)
            bar.setRange(0, 100)
            bar.setValue(pct)
            bar.setStyleSheet(f"QProgressBar::chunk{{background:{color}; border-radius:4px;}}")
            cv.addWidget(bar)

            rem = target - saved
            if rem > 0:
                info = QLabel(f"До цілі: ₴{rem:,.0f}")
                info.setStyleSheet(f"font-size:12px; color:{t['text_muted']};")
                cv.addWidget(info)
            else:
                done = QLabel("✅ Ціль досягнута!")
                done.setStyleSheet(f"font-size:13px; color:{t['success']}; font-weight:600;")
                cv.addWidget(done)

            self.goals_layout.addWidget(card)

    def _add_goal(self):
        dlg = GoalDialog(self)
        if dlg.exec():
            d = dlg.result_data
            conn = sqlite3.connect(DB_PATH)
            conn.execute(
                "INSERT INTO goals(name, target, deadline, emoji) VALUES(?,?,?,?)",
                (d["name"], d["target"], d["deadline"], d["emoji"])
            )
            conn.commit()
            conn.close()
            self.refresh()

    def _del_goal(self, gid):
        reply = QMessageBox.question(
            self, "Видалити?", "Видалити ціль?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("DELETE FROM goals WHERE id=?", (gid,))
            conn.commit()
            conn.close()
            self.refresh()

    def _replenish(self, gid, saved, target):
        dlg = QDialog(self)
        dlg.setWindowTitle("Поповнити ціль")
        dlg.setMinimumWidth(300)
        vb = QVBoxLayout(dlg)
        vb.setContentsMargins(20, 16, 20, 16)
        vb.setSpacing(12)
        sp = QDoubleSpinBox()
        sp.setRange(0.01, max(target - saved + 1, 1))
        sp.setDecimals(2)
        sp.setSuffix(" ₴")
        sp.setValue(min(1000, max(target - saved, 0.01)))
        vb.addWidget(QLabel("Сума поповнення:"))
        vb.addWidget(sp)
        btns = QHBoxLayout()
        cc = QPushButton("Скасувати")
        cc.setObjectName("SecondaryBtn")
        cc.clicked.connect(dlg.reject)
        ss = QPushButton("Додати")
        ss.setObjectName("PrimaryBtn")
        ss.clicked.connect(dlg.accept)
        btns.addWidget(cc)
        btns.addWidget(ss)
        vb.addLayout(btns)
        if dlg.exec():
            conn = sqlite3.connect(DB_PATH)
            conn.execute("UPDATE goals SET saved=? WHERE id=?", (saved + sp.value(), gid))
            conn.commit()
            conn.close()
            self.refresh()

    def _edit_budgets(self):
        dlg = BudgetDialog(self)
        if dlg.exec():
            self.refresh()


# ══════════════════════════════════════════════════════════════════════════════
#  СТОРІНКА: РЕГУЛЯРНІ ПЛАТЕЖІ
# ══════════════════════════════════════════════════════════════════════════════

class RecurringPage(QWidget):
    def __init__(self, on_change=None):
        super().__init__()
        self._on_change = on_change  # callback → оновлює дашборд
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(20)

        hdr = QHBoxLayout()
        ttl = QLabel("Регулярні платежі")
        ttl.setObjectName("Title")
        hdr.addWidget(ttl)
        hdr.addStretch()
        add_btn = QPushButton("＋ Додати")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self._add)
        hdr.addWidget(add_btn)
        root.addLayout(hdr)

        sub = QLabel("Автоматично нараховуються при кожному запуску застосунку.")
        sub.setObjectName("Subtitle")
        root.addWidget(sub)

        self.tbl = QTableWidget()
        self.tbl.setColumnCount(7)
        self.tbl.setHorizontalHeaderLabels(
            ["Назва", "Категорія", "Сума", "Частота", "Наступна дата", "", ""]
        )
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in [1, 2, 3, 4, 5, 6]:
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setShowGrid(False)
        root.addWidget(self.tbl)

    def refresh(self):
        self._load()

    def _load(self):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT id, description, category, amount, frequency, next_date "
            "FROM recurring ORDER BY id DESC"
        )
        rows = c.fetchall()
        conn.close()
        t = THEMES[CURRENT_THEME]
        freq_ua = {"daily": "Щодня", "weekly": "Щотижня", "monthly": "Щомісяця"}
        self.tbl.setRowCount(0)
        for row in rows:
            rid, desc, cat, amt, freq, next_d = row
            r = self.tbl.rowCount()
            self.tbl.insertRow(r)
            self.tbl.setItem(r, 0, QTableWidgetItem(desc or cat))
            ci = QTableWidgetItem(cat)
            ci.setForeground(QColor(CAT_COLORS.get(cat, t["text_muted"])))
            self.tbl.setItem(r, 1, ci)
            ai = QTableWidgetItem(f"₴{amt:,.2f}")
            ai.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tbl.setItem(r, 2, ai)
            self.tbl.setItem(r, 3, QTableWidgetItem(freq_ua.get(freq, freq)))
            try:
                nd_str = ua_date_short(datetime.strptime(next_d, "%Y-%m-%d").date())
            except Exception:
                nd_str = next_d
            self.tbl.setItem(r, 4, QTableWidgetItem(nd_str))

            # Кнопка редагувати
            eb = QPushButton("✎")
            eb.setObjectName("SecondaryBtn")
            eb.setToolTip("Редагувати")
            eb.setMinimumWidth(42)
            eb.clicked.connect(lambda _, i=rid, d=desc, ct=cat, a=amt, f=freq, nd=next_d:
                               self._edit(i, d, ct, a, f, nd))
            self.tbl.setCellWidget(r, 5, eb)

            # Кнопка видалити
            db = QPushButton("✕")
            db.setObjectName("DangerBtn")
            db.clicked.connect(lambda _, i=rid: self._delete(i))
            self.tbl.setCellWidget(r, 6, db)
            self.tbl.setRowHeight(r, 46)

    def _open_dialog(self, title, desc="", cat=None, amt=0.01, freq_idx=2, next_date=None):
        """Відкриває діалог додавання/редагування. Повертає dict або None."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.setMinimumWidth(440)
        vb = QVBoxLayout(dlg)
        vb.setContentsMargins(24, 20, 24, 20)
        vb.setSpacing(14)

        # Банер-заголовок
        banner = QFrame()
        banner.setStyleSheet(
            f"background:{T('accent')}22; border:1px solid {T('accent')}55; border-radius:10px;"
        )
        ban_lay = QHBoxLayout(banner)
        ban_lay.setContentsMargins(14, 10, 14, 10)
        icon_lbl = QLabel("🔄")
        icon_lbl.setStyleSheet("font-size:24px;")
        ttl_lbl = QLabel(title)
        ttl_lbl.setStyleSheet(f"font-size:15px; font-weight:700; color:{T('text')};")
        ban_lay.addWidget(icon_lbl)
        ban_lay.addWidget(ttl_lbl)
        ban_lay.addStretch()
        vb.addWidget(banner)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        desc_in = QLineEdit(placeholderText="Назва платежу")
        desc_in.setText(desc)

        cat_cb = QComboBox()
        cat_cb.addItems(EXPENSE_CATS)
        if cat and cat in EXPENSE_CATS:
            cat_cb.setCurrentText(cat)

        amt_sp = QDoubleSpinBox()
        amt_sp.setRange(0.01, 999999)
        amt_sp.setDecimals(2)
        amt_sp.setSuffix("  ₴")
        amt_sp.setSpecialValueText(" ")
        amt_sp.setValue(max(amt, 0.01))

        freq_cb = QComboBox()
        freq_cb.addItems(["Щодня", "Щотижня", "Щомісяця"])
        freq_cb.setCurrentIndex(freq_idx)

        date_ed = QDateEdit(calendarPopup=True)
        date_ed.setDisplayFormat("dd.MM.yyyy")
        try:
            date_ed.setLocale(QLocale(QLocale.Language.Ukrainian, QLocale.Country.Ukraine))
        except Exception:
            pass
        if next_date:
            try:
                qd = QDate.fromString(next_date, "yyyy-MM-dd")
                date_ed.setDate(qd if qd.isValid() else QDate.currentDate().addDays(1))
            except Exception:
                date_ed.setDate(QDate.currentDate().addDays(1))
        else:
            date_ed.setDate(QDate.currentDate().addDays(1))

        form.addRow("Назва:", desc_in)
        form.addRow("Категорія:", cat_cb)
        form.addRow("Сума:", amt_sp)
        form.addRow("Частота:", freq_cb)
        form.addRow("З дати:", date_ed)
        vb.addLayout(form)
        vb.addStretch()

        btns = QHBoxLayout()
        cc = QPushButton("Скасувати")
        cc.setObjectName("SecondaryBtn")
        cc.clicked.connect(dlg.reject)
        ss = QPushButton("Зберегти")
        ss.setObjectName("PrimaryBtn")
        ss.clicked.connect(dlg.accept)
        btns.addWidget(cc)
        btns.addWidget(ss)
        vb.addLayout(btns)

        if not dlg.exec():
            return None

        fmap = {0: "daily", 1: "weekly", 2: "monthly"}
        return {
            "desc": desc_in.text().strip(),
            "cat":  cat_cb.currentText(),
            "amt":  amt_sp.value(),
            "freq": fmap[freq_cb.currentIndex()],
            "date": date_ed.date().toString("yyyy-MM-dd"),
        }

    def _add(self):
        data = self._open_dialog("Новий регулярний платіж")
        if data is None:
            return

        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO recurring(description, category, amount, frequency, next_date) "
            "VALUES(?,?,?,?,?)",
            (data["desc"] or data["cat"], data["cat"],
             data["amt"], data["freq"], data["date"])
        )
        conn.commit()
        conn.close()
        self._load()
        # Одразу нараховуємо якщо дата вже настала — оновлюємо дашборд
        process_recurring()
        if self._on_change:
            self._on_change()

    def _edit(self, rid, desc, cat, amt, freq, next_date):
        freq_map = {"daily": 0, "weekly": 1, "monthly": 2}
        data = self._open_dialog(
            "Редагувати регулярний платіж",
            desc=desc or "",
            cat=cat,
            amt=amt,
            freq_idx=freq_map.get(freq, 2),
            next_date=next_date,
        )
        if data is None:
            return

        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "UPDATE recurring SET description=?, category=?, amount=?, frequency=?, next_date=? "
            "WHERE id=?",
            (data["desc"] or data["cat"], data["cat"],
             data["amt"], data["freq"], data["date"], rid)
        )
        conn.commit()
        conn.close()
        self._load()
        if self._on_change:
            self._on_change()

    def _delete(self, rid):
        reply = QMessageBox.question(
            self, "Видалити?", "Видалити регулярний платіж?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("DELETE FROM recurring WHERE id=?", (rid,))
            conn.commit()
            conn.close()
            self._load()
            if self._on_change:
                self._on_change()


# ══════════════════════════════════════════════════════════════════════════════
#  СТОРІНКА: НОТАТКИ
# ══════════════════════════════════════════════════════════════════════════════

class NotesPage(QWidget):
    def __init__(self):
        super().__init__()
        # Нотатки не потребують rebuild при зміні теми —
        # QSS оновлює кольори автоматично через setStyleSheet на app.
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(20)

        hdr = QHBoxLayout()
        ttl = QLabel("Нотатки")
        ttl.setObjectName("Title")
        hdr.addWidget(ttl)
        hdr.addStretch()
        add_btn = QPushButton("＋ Нотатка")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self._add)
        hdr.addWidget(add_btn)
        root.addLayout(hdr)

        sub = QLabel("Зберігайте фінансові нотатки, плани та нагадування.")
        sub.setObjectName("Subtitle")
        root.addWidget(sub)

        self.notes_container = QWidget()
        self.notes_layout = QVBoxLayout(self.notes_container)
        self.notes_layout.setContentsMargins(0, 0, 0, 0)
        self.notes_layout.setSpacing(12)
        self.notes_layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.notes_container)
        root.addWidget(scroll, 1)

    def refresh(self):
        try:
            self._load()
        except Exception:
            pass

    def _load(self):
        # Видаляємо всі елементи крім останнього stretch
        while self.notes_layout.count() > 1:
            item = self.notes_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id, date, content FROM notes ORDER BY id DESC")
        notes = c.fetchall()
        conn.close()
        t = THEMES[CURRENT_THEME]

        if not notes:
            lbl = QLabel("Нотаток ще немає — натисніть «＋ Нотатка»")
            lbl.setObjectName("Subtitle")
            self.notes_layout.insertWidget(0, lbl)
            return

        for idx, (nid, dt, content) in enumerate(notes):
            card = QFrame()
            card.setObjectName("CardFlat")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(16, 12, 16, 12)
            cv.setSpacing(6)

            top = QHBoxLayout()
            try:
                d_str = ua_date_short(datetime.strptime(dt, "%Y-%m-%d").date())
            except Exception:
                d_str = dt
            date_lbl = QLabel(f"📅 {d_str}")
            date_lbl.setStyleSheet(f"font-size:12px; color:{t['text_muted']};")
            top.addWidget(date_lbl)
            top.addStretch()

            # Кнопка редагувати
            edit_btn = QPushButton("✎ Редагувати")
            edit_btn.setObjectName("SecondaryBtn")
            edit_btn.setToolTip("Редагувати нотатку")
            edit_btn.clicked.connect(lambda _, i=nid, d=dt, c=content: self._edit(i, d, c))
            top.addWidget(edit_btn)

            del_btn = QPushButton("✕")
            del_btn.setObjectName("DangerBtn")
            del_btn.clicked.connect(lambda _, i=nid: self._delete(i))
            top.addWidget(del_btn)
            cv.addLayout(top)

            txt_lbl = QLabel(content)
            txt_lbl.setWordWrap(True)
            txt_lbl.setStyleSheet(f"font-size:14px; color:{t['text']};")
            cv.addWidget(txt_lbl)
            self.notes_layout.insertWidget(idx, card)

    def _open_dialog(self, title, date_str=None, content=""):
        """Відкриває діалог додавання/редагування нотатки. Повертає (date_str, text) або None."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.setMinimumSize(480, 320)
        vb = QVBoxLayout(dlg)
        vb.setContentsMargins(24, 20, 24, 20)
        vb.setSpacing(14)

        # Банер-заголовок
        banner = QFrame()
        banner.setStyleSheet(
            f"background:{T('accent')}22; border:1px solid {T('accent')}55; border-radius:10px;"
        )
        ban_lay = QHBoxLayout(banner)
        ban_lay.setContentsMargins(14, 10, 14, 10)
        icon_lbl = QLabel("📝")
        icon_lbl.setStyleSheet("font-size:24px;")
        ttl_lbl = QLabel(title)
        ttl_lbl.setStyleSheet(f"font-size:15px; font-weight:700; color:{T('text')};")
        ban_lay.addWidget(icon_lbl)
        ban_lay.addWidget(ttl_lbl)
        ban_lay.addStretch()
        vb.addWidget(banner)

        date_edit = QDateEdit(calendarPopup=True)
        date_edit.setDisplayFormat("dd.MM.yyyy")
        try:
            date_edit.setLocale(QLocale(QLocale.Language.Ukrainian, QLocale.Country.Ukraine))
        except Exception:
            pass
        if date_str:
            try:
                qd = QDate.fromString(date_str, "yyyy-MM-dd")
                date_edit.setDate(qd if qd.isValid() else QDate.currentDate())
            except Exception:
                date_edit.setDate(QDate.currentDate())
        else:
            date_edit.setDate(QDate.currentDate())

        form = QFormLayout()
        form.addRow("Дата:", date_edit)
        vb.addLayout(form)

        te = QTextEdit()
        te.setPlaceholderText("Введіть нотатку...")
        te.setPlainText(content)
        vb.addWidget(te, 1)

        btns = QHBoxLayout()
        cc = QPushButton("Скасувати")
        cc.setObjectName("SecondaryBtn")
        cc.clicked.connect(dlg.reject)
        ss = QPushButton("Зберегти")
        ss.setObjectName("PrimaryBtn")
        ss.clicked.connect(dlg.accept)
        btns.addWidget(cc)
        btns.addWidget(ss)
        vb.addLayout(btns)

        if dlg.exec() and te.toPlainText().strip():
            return date_edit.date().toString("yyyy-MM-dd"), te.toPlainText().strip()
        return None

    def _add(self):
        result = self._open_dialog("Нова нотатка")
        if result is None:
            return
        date_str, text = result
        conn = sqlite3.connect(DB_PATH)
        conn.execute("INSERT INTO notes(date, content) VALUES(?,?)", (date_str, text))
        conn.commit()
        conn.close()
        self._load()

    def _edit(self, nid, date_str, content):
        result = self._open_dialog("Редагувати нотатку", date_str=date_str, content=content)
        if result is None:
            return
        new_date, new_text = result
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "UPDATE notes SET date=?, content=? WHERE id=?",
            (new_date, new_text, nid)
        )
        conn.commit()
        conn.close()
        self._load()

    def _delete(self, nid):
        reply = QMessageBox.question(
            self, "Видалити?", "Видалити нотатку?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("DELETE FROM notes WHERE id=?", (nid,))
            conn.commit()
            conn.close()
            self._load()


# ══════════════════════════════════════════════════════════════════════════════
#  ГОЛОВНЕ ВІКНО
# ══════════════════════════════════════════════════════════════════════════════

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FinTrack")
        # Іконка вікна — використовуємо emoji через QIcon з pixmap
        self._set_window_icon()
        self.setMinimumSize(1200, 720)
        self._current_page = None          # для refresh тільки при зміні
        self._theme_timer = QTimer(self)   # дебаунс теми
        self._theme_timer.setSingleShot(True)
        self._theme_timer.timeout.connect(self._apply_theme_deferred)
        self._pending_theme = None
        saved = QSettings("FinTrack", "App").value("theme", "dark")
        self._build()
        ThemeManager.apply(saved)
        self._mark_theme(saved)
        self._nav("dashboard")

    def _set_window_icon(self):
        """Встановлює іконку вікна через emoji на pixmap."""
        from PyQt6.QtGui import QPixmap, QPainter, QFont
        from PyQt6.QtCore import Qt as _Qt
        px = QPixmap(64, 64)
        px.fill(_Qt.GlobalColor.transparent)
        painter = QPainter(px)
        font = QFont("Segoe UI Emoji", 40)
        painter.setFont(font)
        painter.drawText(px.rect(), _Qt.AlignmentFlag.AlignCenter, "💹")
        painter.end()
        from PyQt6.QtGui import QIcon
        self.setWindowIcon(QIcon(px))

    def _build(self):
        central = QWidget()
        central.setObjectName("MainContainer")
        self.setCentralWidget(central)
        ml = QHBoxLayout(central)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)

        # ── Бічна панель ──
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(0)

        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(24, 22, 24, 8)
        logo_row.setSpacing(8)
        icon_lbl = QLabel("💹")
        icon_lbl.setStyleSheet("font-size:22px;")
        nm = QLabel("FinTrack")
        nm.setObjectName("AppLogo")
        logo_row.addWidget(icon_lbl)
        logo_row.addWidget(nm)
        logo_row.addStretch()
        sb.addLayout(logo_row)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color:#252535; margin:0 16px 8px;")
        sb.addWidget(sep)

        self.nav_btns = {}
        nav_items = [
            ("dashboard",    "📊  Дашборд"),
            ("transactions", "💳  Транзакції"),
            ("analytics",    "📈  Аналітика"),
            ("goals",        "🎯  Цілі та бюджети"),
            ("recurring",    "🔄  Регулярні"),
            ("notes",        "📝  Нотатки"),
        ]
        for key, lbl in nav_items:
            btn = QPushButton(lbl)
            btn.setObjectName("NavBtn")
            btn.clicked.connect(lambda _, k=key: self._nav(k))
            sb.addWidget(btn)
            self.nav_btns[key] = btn

        sb.addStretch()

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color:#252535; margin:4px 16px;")
        sb.addWidget(sep2)

        tl = QLabel("ТЕМА")
        tl.setObjectName("CardTitle")
        tl.setStyleSheet("padding:6px 24px 4px; font-size:11px;")
        sb.addWidget(tl)

        self.theme_btns = {}
        for name, icon in [("dark", "🌙  Темна"), ("light", "☀️  Світла"),
                            ("ocean", "🌊  Океан"), ("nord", "❄️  Nord")]:
            btn = QPushButton(icon)
            btn.setObjectName("ThemeBtn")
            btn.clicked.connect(lambda _, n=name: self._set_theme(n))
            sb.addWidget(btn)
            self.theme_btns[name] = btn

        ver = QLabel("v4.4  •  FinTrack")
        ver.setObjectName("Subtitle")
        ver.setStyleSheet("padding:10px 24px 16px; font-size:11px;")
        sb.addWidget(ver)

        # ── Сторінки ──
        self.stack = QStackedWidget()
        self.pg_dash = DashboardPage()
        self.pg_tx   = TransactionsPage(on_change=self._on_data)
        self.pg_an   = AnalyticsPage()
        self.pg_gl   = GoalsPage(on_change=self._on_data)
        self.pg_rec  = RecurringPage(on_change=self._on_data)
        self.pg_nt   = NotesPage()

        self._pages = {
            "dashboard":    (0, self.pg_dash),
            "transactions": (1, self.pg_tx),
            "analytics":    (2, self.pg_an),
            "goals":        (3, self.pg_gl),
            "recurring":    (4, self.pg_rec),
            "notes":        (5, self.pg_nt),
        }

        for _, pg in self._pages.values():
            self.stack.addWidget(pg)

        ml.addWidget(sidebar)
        ml.addWidget(self.stack, 1)

        # Авто-оновлення дашборду кожну хвилину
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.pg_dash.refresh)
        self._timer.start(60_000)

    def _nav(self, key):
        # ── Підсвічування кнопок навігації ──────────────────────────────────
        for k, btn in self.nav_btns.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        idx, page = self._pages[key]
        self.stack.setCurrentIndex(idx)

        # Refresh тільки якщо сторінка змінилась
        if self._current_page is not key:
            self._current_page = key
            try:
                page.refresh()
            except Exception:
                pass

    def _set_theme(self, name):
        """Дебаунс 80 мс — не перемальовуємо якщо клікають кілька разів швидко."""
        self._pending_theme = name
        self._mark_theme(name)          # кнопки оновлюємо одразу
        self._theme_timer.start(80)

    def _apply_theme_deferred(self):
        if self._pending_theme:
            ThemeManager.apply(self._pending_theme)
            self._pending_theme = None

    def _mark_theme(self, active):
        for name, btn in self.theme_btns.items():
            btn.setProperty("active", name == active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_data(self):
        self.pg_dash.refresh()


# ══════════════════════════════════════════════════════════════════════════════
#  ТОЧКА ВХОДУ
# ══════════════════════════════════════════════════════════════════════════════

def main():
    init_db()
    added = process_recurring()

    app = QApplication(sys.argv)
    app.setApplicationName("FinTrack")

    # Встановлюємо українську локаль глобально (правильний спосіб)
    QLocale.setDefault(QLocale(QLocale.Language.Ukrainian, QLocale.Country.Ukraine))

    ThemeManager.init(app)

    win = MainWindow()
    win.show()

    if added:
        QMessageBox.information(
            win, "Регулярні платежі",
            f"Автоматично додано {added} регулярних транзакцій."
        )

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
