"""Small custom widgets shared by the main window (player cards and their match lists)."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..present import profile_counts, profile_row, short
from . import theme


def repolish(widget: QWidget) -> None:
    """Re-evaluate the stylesheet after a dynamic property changed."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def make_dot(color: str, size: int = 8) -> QLabel:
    dot = QLabel()
    dot.setFixedSize(size, size)
    dot.setStyleSheet(f"background-color: {color}; border-radius: {size // 2}px; border: none;")
    return dot


def clear_layout(layout: Any) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        else:
            child = item.layout()
            if child is not None:
                clear_layout(child)


class ElidedLabel(QLabel):
    """One-line label that adds an ellipsis (and a tooltip) when it is too narrow.

    In the two-column layout a card is only half as wide as before, so long
    names and dates must shrink gracefully instead of pushing the layout wider.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = str(text)
        self._tooltip_shown = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(20)
        self._apply_elide()

    def full_text(self) -> str:
        return self._full_text

    def set_full_text(self, text: str) -> None:
        self._full_text = str(text)
        self._apply_elide()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(self._full_text), metrics.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        return QSize(20, self.fontMetrics().height())

    def _apply_elide(self) -> None:
        width = max(0, self.contentsRect().width())
        shown = self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, width)
        if shown != self.text():
            self.setText(shown)
        elided = shown != self._full_text
        if elided != self._tooltip_shown:
            self._tooltip_shown = elided
            self.setToolTip(self._full_text if elided else "")

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._apply_elide()

    def changeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._apply_elide()


def counts_for_wrap(text: str) -> str:
    """Keep non-breaking spaces inside each counter so wrapping breaks only between ``·``."""
    parts = [part.replace(" ", "\u00a0") for part in str(text).split(" \u00b7 ")]
    return " \u00b7 ".join(parts)


class PlayerCard(QFrame):
    """One player row. Clicking it expands all shared matches; the note button edits a local note."""

    clicked = Signal(str)
    note_clicked = Signal(str)

    def __init__(self, view: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player_id = str(view.get("id") or "")
        self.note = ""
        self._expandable = bool(view.get("expandable"))
        self._link_text = str(view.get("link_text") or "")
        self._details: MatchListWidget | None = None
        self._expanded = False
        self.setObjectName("PlayerCard")
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if self._expandable else Qt.CursorShape.ArrowCursor
        )
        # Preferred (not Fixed) vertically: wrapped counters may need a second line.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        side = str(view.get("side") or "")
        side_label = theme.SIDE_LABEL.get(side, "")
        if self._expandable:
            tip = f"{side_label}.\nНажмите, чтобы раскрыть все общие матчи."
        elif int(view.get("total") or 0) == 1:
            tip = f"{side_label}.\nЕдинственный общий матч показан на карточке."
        else:
            tip = side_label
        self.setToolTip(tip)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._header = QWidget()
        root = QHBoxLayout(self._header)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        outer.addWidget(self._header)

        accent = QFrame()
        accent.setFixedWidth(3)
        accent.setStyleSheet(f"background-color: {theme.SIDE_COLOR.get(side, theme.DIM)}; border: none; border-radius: 1px;")
        root.addWidget(accent)

        body = QHBoxLayout()
        body.setContentsMargins(13, 11, 14, 11)
        body.setSpacing(9)
        root.addLayout(body, 1)

        dot = make_dot(theme.SIDE_COLOR.get(side, theme.DIM), 8)
        # Top margin keeps the dot level with the first text line.
        dot_box = QVBoxLayout()
        dot_box.setContentsMargins(0, 6, 0, 0)
        dot_box.addWidget(dot)
        body.addLayout(dot_box)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(3)
        body.addLayout(text, 1)

        # Line 1: name (left, elided if needed) + hero and KDA of the last shared match (right).
        line1 = QHBoxLayout()
        line1.setSpacing(10)
        name = ElidedLabel(str(view.get("name") or "Неизвестный"))
        name.setObjectName("CardName")
        line1.addWidget(name, 1)
        hero = QLabel(str(view.get("hero_line") or "\u2014"))
        hero.setObjectName("CardHero")
        line1.addWidget(hero, 0, Qt.AlignmentFlag.AlignRight)
        text.addLayout(line1)

        # Line 2: result phrase + counts (counts wrap between `·` separators when narrow).
        phrase_text = str(view.get("phrase") or "")
        counts_text = str(view.get("counts") or "")
        if phrase_text or counts_text:
            line2 = QHBoxLayout()
            line2.setSpacing(0)
            if phrase_text:
                phrase = QLabel(phrase_text)
                phrase.setObjectName("CardPhrase")
                phrase.setProperty("tone", str(view.get("tone") or "neutral"))
                line2.addWidget(phrase, 0)
            if phrase_text and counts_text:
                sep = QLabel("\u00b7")
                sep.setObjectName("CardSep")
                sep.setContentsMargins(6, 0, 6, 0)
                line2.addWidget(sep, 0)
            if counts_text:
                counts = QLabel(counts_for_wrap(counts_text))
                counts.setObjectName("CardCounts")
                counts.setWordWrap(True)
                counts.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                counts.setToolTip(counts_text)
                line2.addWidget(counts, 1)
            text.addLayout(line2)

        # Local note preview (hidden when the player has no note).
        self._note_label = QLabel("")
        self._note_label.setObjectName("CardNote")
        self._note_label.setWordWrap(True)
        self._note_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._note_label.hide()
        text.addWidget(self._note_label)

        # Line 3: mode + local time of the last shared match + note button + expand link.
        line3 = QHBoxLayout()
        line3.setSpacing(8)
        when = ElidedLabel(str(view.get("when") or ""))
        when.setObjectName("CardWhen")
        line3.addWidget(when, 1)
        self._note_btn = QPushButton("Заметка")
        self._note_btn.setObjectName("NoteButton")
        self._note_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._note_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._note_btn.clicked.connect(self._emit_note_clicked)
        line3.addWidget(self._note_btn, 0)
        self._link = QLabel(self._link_text)
        self._link.setObjectName("CardLink" if self._expandable else "CardLinkStatic")
        line3.addWidget(self._link, 0)
        text.addLayout(line3)

        self._apply_note(str(view.get("note") or ""))

        self._details_host = QVBoxLayout()
        self._details_host.setContentsMargins(0, 0, 0, 0)
        self._details_host.setSpacing(0)
        outer.addLayout(self._details_host)

    def _emit_note_clicked(self, _checked: bool = False) -> None:
        self.note_clicked.emit(self.player_id)

    def _apply_note(self, note: str) -> None:
        self.note = str(note or "").strip()
        if self.note:
            self._note_label.setText("Заметка: " + short(self.note, 180))
            self._note_label.setToolTip(self.note)
            self._note_label.show()
            self._note_btn.setText("Заметка \u2713")
            self._note_btn.setToolTip("Изменить или удалить заметку об игроке")
        else:
            self._note_label.clear()
            self._note_label.setToolTip("")
            self._note_label.hide()
            self._note_btn.setText("Заметка")
            self._note_btn.setToolTip("Добавить заметку об игроке (хранится локально)")
        self._note_btn.setProperty("has_note", "true" if self.note else "false")
        repolish(self._note_btn)

    def set_note(self, note: str) -> None:
        self._apply_note(note)

    def attach_details(self, details: "MatchListWidget") -> None:
        self._details = details
        self._details_host.addWidget(details)
        details.hide()

    def set_expanded(self, expanded: bool) -> None:
        if self._details is None:
            return
        self._expanded = bool(expanded)
        self._details.setVisible(self._expanded)
        self._link.setText("Свернуть \u25b4" if self._expanded else self._link_text)

    def is_expanded(self) -> bool:
        return self._expanded

    @property
    def details(self) -> "MatchListWidget | None":
        return self._details

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        if (
            self._expandable
            and event.button() == Qt.MouseButton.LeftButton
            and self._header.geometry().contains(event.position().toPoint())
        ):
            self.clicked.emit(self.player_id)
        super().mouseReleaseEvent(event)


class MatchListWidget(QFrame):
    """Expandable list of all shared matches with one familiar player."""

    def __init__(self, view: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MatchList")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 13)
        root.setSpacing(7)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.counts_label = QLabel("")
        self.counts_label.setObjectName("MatchCounts")
        self.counts_label.setWordWrap(True)
        header.addWidget(self.counts_label, 1)
        self.note_label = QLabel("")
        self.note_label.setObjectName("MatchNote")
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.note_label)
        root.addLayout(header)

        self.status_label = QLabel("")
        self.status_label.setObjectName("MatchStatus")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.rows_box = QVBoxLayout()
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(6)
        root.addLayout(self.rows_box)

    def _clear_rows(self) -> None:
        clear_layout(self.rows_box)

    def set_loading(self) -> None:
        self._clear_rows()
        self.counts_label.clear()
        self.counts_label.hide()
        self.note_label.clear()
        self.note_label.hide()
        self.status_label.setText("Загружаем общие матчи\u2026")
        self.status_label.show()

    def set_error(self, text: str) -> None:
        self._clear_rows()
        self.counts_label.clear()
        self.counts_label.hide()
        self.note_label.clear()
        self.note_label.hide()
        self.status_label.setText(text)
        self.status_label.show()

    def set_result(self, data: dict[str, Any]) -> None:
        items = data.get("list") if isinstance(data.get("list"), list) else []
        counts = profile_counts(data)
        self.counts_label.setText(counts_for_wrap(counts))
        self.counts_label.setToolTip(counts)
        self.counts_label.setVisible(bool(counts))
        self._clear_rows()

        shown = 0
        for raw in items:
            if not isinstance(raw, dict):
                continue
            row = profile_row(raw)
            if not row["mid"]:
                continue
            button = ProfileRowButton(row)
            button.clicked.connect(
                lambda _checked=False, mid=row["mid"], url=row["url"]: self.open_match(url, mid)
            )
            self.rows_box.addWidget(button)
            shown += 1

        total = int(data.get("m") or 0) + int(data.get("e") or 0)
        if total > shown and shown:
            self.note_label.setText(f"Показаны последние {shown} из {total}")
        else:
            self.note_label.clear()
        self.note_label.setVisible(bool(self.note_label.text()))

        if shown:
            self.status_label.hide()
        else:
            self.status_label.setText("Детали матчей недоступны")
            self.status_label.show()

    def open_match(self, url: str, mid: str) -> None:
        try:
            QGuiApplication.clipboard().setText(str(mid))
        except Exception:  # noqa: BLE001 - clipboard is a fallback only
            pass
        QDesktopServices.openUrl(QUrl(url))


class ProfileRowButton(QPushButton):
    """Clickable shared-match row of an expanded player card."""

    def __init__(self, row: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mid = str(row.get("mid") or "")
        self.url = str(row.get("url") or "")
        self.setObjectName("ProfileRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        tip = f"Открыть матч #{self.mid} на deadlock-api.com\n(ID матча также копируется в буфер обмена)"
        if row.get("detail"):
            tip += f"\n{row['detail']}"
        self.setToolTip(tip)

        root = QVBoxLayout(self)
        # Spacing lives in the layout (the stylesheet has no padding here):
        # two text lines plus the arrow need a comfortable, fixed minimum height.
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(4)
        self.setMinimumHeight(62)

        top = QHBoxLayout()
        top.setSpacing(10)
        left = ElidedLabel(str(row.get("left") or "Матч"))
        left.setObjectName("RowLeft")
        top.addWidget(left, 1)
        side = QLabel(str(row.get("side_text") or ""))
        side.setObjectName("RowSideWith" if row.get("side") == "with" else "RowSideVs")
        top.addWidget(side, 0)
        root.addLayout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        result_text = str(row.get("result_text") or "")
        if result_text:
            result = QLabel(result_text)
            result.setObjectName("RowWin" if row.get("result_tone") == "good" else "RowLoss")
            bottom.addWidget(result, 0)
            dot = QLabel("\u00b7")
            dot.setObjectName("RowHint")
            bottom.addWidget(dot, 0)
        detail = ElidedLabel(str(row.get("detail") or ""))
        detail.setObjectName("RowDetail")
        bottom.addWidget(detail, 1)
        hint = QLabel("\u2197")
        hint.setObjectName("RowHint")
        bottom.addWidget(hint, 0)
        root.addLayout(bottom)

        # Let clicks land on the button itself, not on the labels inside it.
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
