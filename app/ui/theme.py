"""Colours and Qt stylesheet (palette taken from the original mod's who.css)."""
from __future__ import annotations

BG = "#0b0e12"
PANEL = "#10151c"
PANEL_HOVER = "#141b24"
PANEL_BORDER = "rgba(255, 255, 255, 0.08)"
ACCENT = "#c9b37e"
ACCENT_DIM = "#8a7c5c"
TEXT = "#f0f1f2"
TEXT_2 = "#d6dde3"
MUTED = "#8d979f"
MUTED_2 = "#7f8992"
DIM = "#69727a"
GREEN = "#79d27a"
RED = "#e07a7a"

SIDE_COLOR = {"with": GREEN, "vs": RED, "": DIM}
TONE_COLOR = {"good": GREEN, "bad": RED, "neutral": ACCENT}

SIDE_LABEL = {"with": "Сейчас в вашей команде", "vs": "Сейчас против вас", "": "Команда в этом матче неизвестна"}

QSS = """
QWidget { color: #e8ebee; font-family: "Segoe UI"; font-size: 13px; }
#Root { background-color: #0b0e12; }
#Header { background-color: #0e1319; border-bottom: 1px solid rgba(255, 255, 255, 0.07); }
#Title { color: #c9b37e; font-size: 14px; font-weight: 700; }
#TitleHint { color: #7f8992; font-size: 12px; }
#CountBadge { color: rgba(255, 255, 255, 0.60); font-size: 14px; font-weight: 600; }
#SensorPill { border-radius: 11px; padding: 4px 11px; font-size: 12px; background-color: rgba(255, 255, 255, 0.05); color: #8d979f; }
#SensorPill[online="true"] { color: #79d27a; background-color: rgba(121, 210, 122, 0.10); }
QPushButton#HeaderButton { background: transparent; border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 6px; padding: 5px 12px; color: #cfd6dc; font-size: 12px; }
QPushButton#HeaderButton:hover { background-color: rgba(255, 255, 255, 0.06); color: #ffffff; }
QPushButton#HeaderButton:pressed { background-color: rgba(255, 255, 255, 0.10); }
QPushButton#HeaderButton:checked { border-color: #c9b37e; color: #c9b37e; background-color: rgba(201, 179, 126, 0.10); }
QPushButton#HeaderButton:disabled { color: #59626a; border-color: rgba(255, 255, 255, 0.06); }
#Strip { color: #7f8992; font-size: 12px; }
#LegendWith { color: #79d27a; font-size: 12px; }
#LegendVs { color: #e07a7a; font-size: 12px; }
#LegendMuted { color: #7f8992; font-size: 12px; }
#ColTitleWith { font-size: 11px; font-weight: 700; color: #79d27a; }
#ColTitleVs { font-size: 11px; font-weight: 700; color: #e07a7a; }
#ColTitleUnknown { font-size: 11px; font-weight: 700; color: #8d979f; }
#ColCount { font-size: 11px; font-weight: 600; color: #6f7a84; }
#ColEmpty { font-size: 12px; color: #59626a; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
#PlayerCard { background-color: #10151c; border: 1px solid rgba(255, 255, 255, 0.07); border-radius: 8px; }
#PlayerCard:hover { background-color: #141b24; border-color: rgba(201, 179, 126, 0.40); }
#CardName { font-size: 15px; font-weight: 600; color: #f0f1f2; }
#CardHero { font-size: 13px; color: #d6dde3; }
#CardPhrase { font-size: 13px; }
#CardPhrase[tone="good"] { color: #79d27a; }
#CardPhrase[tone="bad"] { color: #e07a7a; }
#CardPhrase[tone="neutral"] { color: #c9b37e; }
#CardCounts { font-size: 12px; color: #8d979f; }
#CardSep { font-size: 12px; color: #69727a; }
#CardWhen { font-size: 11px; color: #7f8992; }
#CardLink { font-size: 11px; color: #8a7c5c; }
#CardLinkStatic { font-size: 11px; color: #7f8992; }
#PlayerCard:hover #CardLink { color: #c9b37e; }
#CardNote { font-size: 12px; color: #c9b37e; background-color: rgba(201, 179, 126, 0.08); border-left: 2px solid #c9b37e; border-radius: 3px; padding: 4px 7px; }
QPushButton#NoteButton { background: transparent; border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 5px; padding: 2px 8px; color: #9aa4ad; font-size: 11px; }
QPushButton#NoteButton:hover { background-color: rgba(255, 255, 255, 0.06); color: #ffffff; }
QPushButton#NoteButton[has_note="true"] { border-color: rgba(201, 179, 126, 0.55); color: #c9b37e; background-color: rgba(201, 179, 126, 0.10); }
QPushButton#NoteButton[has_note="true"]:hover { background-color: rgba(201, 179, 126, 0.20); }
#MatchList { background-color: #0c1117; border: 1px solid rgba(255, 255, 255, 0.07); border-top: none; border-radius: 0 0 8px 8px; }
#MatchCounts { font-size: 12px; color: #9aa4ad; }
#MatchNote { font-size: 11px; color: #6f7a84; }
#MatchStatus { font-size: 12px; color: #8d979f; }
#BigTitle { font-size: 22px; font-weight: 600; color: #f0f1f2; }
#SubTitle { font-size: 13px; color: #9aa4ad; }
#PanelBox { background-color: #10151c; border: 1px solid rgba(255, 255, 255, 0.07); border-radius: 8px; }
#PanelTitle { font-size: 11px; font-weight: 700; color: #c9b37e; }
#StepNum { color: #c9b37e; font-size: 13px; font-weight: 700; }
#StepText { color: #cfd6dc; font-size: 13px; }
#Hint { color: #7f8992; font-size: 12px; }
#Footer { color: #59626a; font-size: 11px; }
#LoadingTitle { font-size: 17px; font-weight: 600; color: #f0f1f2; }
QProgressBar { background-color: rgba(255, 255, 255, 0.06); border: none; border-radius: 2px; }
QProgressBar::chunk { background-color: #c9b37e; border-radius: 2px; }
QPushButton#PrimaryButton { background-color: rgba(201, 179, 126, 0.14); border: 1px solid #c9b37e; color: #c9b37e; border-radius: 6px; padding: 7px 18px; font-size: 13px; font-weight: 600; }
QPushButton#PrimaryButton:hover { background-color: rgba(201, 179, 126, 0.24); }
QPushButton#PrimaryButton:pressed { background-color: rgba(201, 179, 126, 0.32); }

/* ---- shared match rows (inline list) ---- */
QPushButton#ProfileRow { background-color: #121820; border: 1px solid rgba(255, 255, 255, 0.07); border-radius: 7px; text-align: left; padding: 0px; }
QPushButton#ProfileRow:hover { background-color: #18212c; border-color: rgba(201, 179, 126, 0.45); }
#RowLeft { font-size: 13px; font-weight: 600; color: #cfd6dc; }
#RowSideWith { font-size: 12px; color: #79d27a; }
#RowSideVs { font-size: 12px; color: #e07a7a; }
#RowWin { font-size: 11px; font-weight: 700; color: #79d27a; }
#RowLoss { font-size: 11px; font-weight: 700; color: #e07a7a; }
#RowDetail { font-size: 11px; color: #6f7a84; }
#RowHint { font-size: 11px; color: #59626a; }
QToolTip { background-color: #161c24; color: #e8ebee; border: 1px solid rgba(255, 255, 255, 0.12); padding: 4px 6px; }

/* ---- tabs ---- */
#TabBar { background-color: #0b0e12; border-bottom: 1px solid rgba(255, 255, 255, 0.06); }
QPushButton#TabButton { background: transparent; border: none; border-bottom: 2px solid transparent; padding: 7px 14px 8px 14px; color: #8d979f; font-size: 13px; font-weight: 600; }
QPushButton#TabButton:hover { color: #d6dde3; }
QPushButton#TabButton:checked { color: #c9b37e; border-bottom: 2px solid #c9b37e; }
#TabHint { color: #59626a; font-size: 11px; }

/* ---- team stats tab (scout-style table) ---- */
#TeamSection { background-color: #0e131a; border: 1px solid rgba(255, 255, 255, 0.07); border-radius: 8px; }
#TeamSectionHeader { background-color: rgba(255, 255, 255, 0.025); border: none; border-bottom: 1px solid rgba(255, 255, 255, 0.06); border-top-left-radius: 8px; border-top-right-radius: 8px; }
#TeamColTitle { color: #59626a; font-size: 9px; font-weight: 700; letter-spacing: 0.6px; }
#TeamRow { background-color: #121821; border: none; border-radius: 7px; }
#TeamRow:hover { background-color: #18212b; }
#TeamRowName { font-size: 13px; font-weight: 600; color: #f0f1f2; }
#TeamBadgeLocal { font-size: 9px; font-weight: 700; color: #c9b37e; background-color: rgba(201, 179, 126, 0.12); border: 1px solid rgba(201, 179, 126, 0.40); border-radius: 4px; padding: 0px 4px; }
#TeamBadgeParty { font-size: 9px; font-weight: 700; color: #9aa4ad; background-color: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 4px; padding: 0px 4px; }
#TeamRank { font-size: 10px; font-weight: 600; color: #c9b37e; background-color: rgba(201, 179, 126, 0.08); border: 1px solid rgba(201, 179, 126, 0.22); border-radius: 4px; padding: 2px 5px; }
#TeamCell { font-size: 11px; color: #d6dde3; }
#TeamCellMuted { font-size: 10px; color: #7f8992; }
#TeamStatus { font-size: 10px; color: #8d979f; }
#TeamHeroMain { font-size: 11px; color: #d6dde3; }
#TeamHeroMore { font-size: 10px; font-weight: 600; color: #8a7c5c; }
#TeamRowDetails { background-color: #0b1016; border: 1px solid rgba(255, 255, 255, 0.05); border-radius: 6px; }
#TeamDetailsTitle { font-size: 9px; font-weight: 700; color: #8a7c5c; letter-spacing: 0.5px; }
#TeamHeroRow { background: transparent; border: none; }
#TeamHeroName { font-size: 11px; font-weight: 600; color: #f0f1f2; }
#TeamHeroStats { font-size: 11px; color: #9aa4ad; }
#TeamHeroItems { font-size: 11px; color: #8a7c5c; }
#TeamRecent { font-size: 11px; color: #8d979f; }

/* ---- note dialog ---- */
QDialog { background-color: #0e1319; }
#DialogTitle { font-size: 16px; font-weight: 600; color: #f0f1f2; }
#DialogWho { font-size: 12px; color: #8d979f; }
QPlainTextEdit#NoteEdit { background-color: #10151c; border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 6px; padding: 7px; color: #e8ebee; selection-background-color: #c9b37e; selection-color: #0b0e12; font-size: 13px; }
QPlainTextEdit#NoteEdit:focus { border-color: #c9b37e; }
#DialogHint { font-size: 11px; color: #7f8992; }
QPushButton#DialogPrimary { background-color: rgba(201, 179, 126, 0.14); border: 1px solid #c9b37e; color: #c9b37e; border-radius: 6px; padding: 6px 16px; font-size: 12px; font-weight: 600; }
QPushButton#DialogPrimary:hover { background-color: rgba(201, 179, 126, 0.24); }
QPushButton#DialogButton { background: transparent; border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 6px; padding: 6px 14px; color: #cfd6dc; font-size: 12px; }
QPushButton#DialogButton:hover { background-color: rgba(255, 255, 255, 0.06); color: #ffffff; }
QPushButton#DialogDanger { background: transparent; border: 1px solid rgba(224, 122, 122, 0.45); border-radius: 6px; padding: 6px 14px; color: #e07a7a; font-size: 12px; }
QPushButton#DialogDanger:hover { background-color: rgba(224, 122, 122, 0.12); }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(255, 255, 255, 0.14); border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: rgba(255, 255, 255, 0.24); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""
