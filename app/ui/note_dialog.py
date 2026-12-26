"""Dialog for creating, editing and deleting a local note about a player."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..notes import clean_note


class NoteDialog(QDialog):
    """Modal editor for one player note.

    Accepted with ``was_deleted() == False`` -> save ``note_text()``;
    accepted with ``was_deleted() == True`` -> delete the note.
    """

    def __init__(
        self,
        player_name: str,
        player_id: str,
        note: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.player_id = str(player_id)
        self._initial = clean_note(note)
        self._deleted = False

        self.setWindowTitle("Заметка об игроке")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.resize(480, 330)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(8)

        title = QLabel("Заметка об игроке")
        title.setObjectName("DialogTitle")
        root.addWidget(title)

        name = str(player_name or "").strip() or "Неизвестный игрок"
        who = QLabel(f"{name}  \u00b7  ID {self.player_id}")
        who.setObjectName("DialogWho")
        who.setWordWrap(True)
        root.addWidget(who)
        root.addSpacing(4)

        self.edit = QPlainTextEdit()
        self.edit.setObjectName("NoteEdit")
        self.edit.setPlaceholderText(
            "Например: токсичный в чате, хорошо играет на Haze, часто берёт Carry\u2026"
        )
        self.edit.setTabChangesFocus(True)
        self.edit.setPlainText(self._initial)
        self.edit.textChanged.connect(self._on_text_changed)
        root.addWidget(self.edit, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.counter = QLabel("")
        self.counter.setObjectName("DialogHint")
        footer.addWidget(self.counter)
        footer.addStretch(1)

        self.delete_btn = QPushButton("Удалить")
        self.delete_btn.setObjectName("DialogDanger")
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.clicked.connect(self._on_delete)
        footer.addWidget(self.delete_btn)

        self.cancel_btn = QPushButton("Отмена")
        self.cancel_btn.setObjectName("DialogButton")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        footer.addWidget(self.cancel_btn)

        self.save_btn = QPushButton("Сохранить")
        self.save_btn.setObjectName("DialogPrimary")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._on_save)
        footer.addWidget(self.save_btn)
        root.addLayout(footer)

        self._on_text_changed()
        self.edit.setFocus()
        cursor = self.edit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.edit.setTextCursor(cursor)

    def _on_text_changed(self) -> None:
        text = self.edit.toPlainText()
        if len(text) > config.NOTE_MAX_LEN:
            pos = self.edit.textCursor().position()
            self.edit.blockSignals(True)
            self.edit.setPlainText(text[: config.NOTE_MAX_LEN])
            self.edit.blockSignals(False)
            cursor = self.edit.textCursor()
            cursor.setPosition(min(pos, config.NOTE_MAX_LEN))
            self.edit.setTextCursor(cursor)
            text = self.edit.toPlainText()
        self.counter.setText(f"{len(text)} / {config.NOTE_MAX_LEN}")
        self.delete_btn.setVisible(bool(self._initial))

    def keyPressEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self._on_save()
            return
        super().keyPressEvent(event)

    def note_text(self) -> str:
        return clean_note(self.edit.toPlainText())

    def was_deleted(self) -> bool:
        return self._deleted

    def _on_save(self) -> None:
        self._deleted = False
        self.accept()

    def _on_delete(self) -> None:
        self._deleted = True
        self.accept()
