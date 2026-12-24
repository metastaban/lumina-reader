"""Library file import, virtual collections and shared grid/list selection."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMenu, QMessageBox, QPushButton,
)

from config.formats import BOOK_EXTENSIONS
from config.i18n import t
from ui.components import SegmentedControl, load_svg_icon


class LibraryActions:
    def _build_library_actions(self, content, title):
        header = QHBoxLayout()
        header.setSpacing(8)
        header.addLayout(title, 1)
        self.view_switch = SegmentedControl([("grid", ""), ("list", "")])
        for key, button in self.view_switch.buttons.items():
            button.setIcon(load_svg_icon(key))
            button.setFixedSize(36, 32)
        self.view_switch.set_value("list" if self.list_mode else "grid")
        self.view_switch.changed.connect(self._change_view)
        header.addWidget(self.view_switch)
        self.btn_select = QPushButton()
        self.btn_select.setCheckable(True)
        self.btn_select.setObjectName("SegmentBtn")
        self.btn_select.setCursor(Qt.PointingHandCursor)
        self.btn_select.toggled.connect(self._selection_mode)
        header.addWidget(self.btn_select)
        self.btn_add_file = QPushButton()
        self.btn_add_file.setObjectName("PrimaryBtn")
        self.btn_add_file.setCursor(Qt.PointingHandCursor)
        self.btn_add_file.clicked.connect(self._choose_files)
        header.addWidget(self.btn_add_file)
        content.addLayout(header)

        self.bulk_bar = QFrame()
        self.bulk_bar.setObjectName("BulkBar")
        row = QHBoxLayout(self.bulk_bar)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(6)
        self.selection_count = QLabel()
        row.addWidget(self.selection_count)
        row.addStretch()
        self.btn_all = QPushButton()
        self.btn_all.clicked.connect(self._toggle_all)
        self.btn_collect = QPushButton()
        self.btn_collect.clicked.connect(self._selected_collections)
        self.btn_bulk = QPushButton()
        self.bulk_menu = QMenu(self.btn_bulk)
        self.btn_bulk.setMenu(self.bulk_menu)
        self.bulk_menu.aboutToShow.connect(self._build_bulk_menu)
        for button in (self.btn_all, self.btn_collect, self.btn_bulk):
            button.setCursor(Qt.PointingHandCursor)
            row.addWidget(button)
        self.bulk_bar.hide()
        self._translate_library_actions()

        for key, callback in (("Ctrl+O", self._choose_files), ("Ctrl+A", self._select_all)):
            shortcut = QShortcut(QKeySequence(key), self)
            # The navigation bar owns focus on startup and after returning to the library.
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(callback)

    def _translate_library_actions(self):
        self.manual_header.set_title(t("collection.heading"))
        self.btn_new_collection.setToolTip(t("collection.new"))
        self.btn_new_collection.setAccessibleName(t("collection.new"))
        self.btn_add_file.setText("+ " + t("library.add_files"))
        self.btn_add_file.setToolTip(t("library.drop") + "  (Ctrl+O)")
        self.btn_select.setText(t("bulk.done" if self.btn_select.isChecked() else "bulk.select"))
        self.btn_collect.setText(t("bulk.collections"))
        self.btn_bulk.setText(t("bulk.actions"))
        for key, button in self.view_switch.buttons.items():
            button.setToolTip(t("library.view." + key))
            button.setAccessibleName(button.toolTip())

    def _change_view(self, mode):
        self.list_mode = mode == "list"
        self.settings.set("library_view", mode)
        self._load_active_library_catalog()

    def _choose_files(self):
        if self.active_worker:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, t("library.add_files"), "", "PDF / EPUB (*.pdf *.epub)")
        if paths:
            self._import_files(paths)

    def _import_files(self, paths, collection_id=None):
        if self.active_worker:
            return
        unique = {}
        for path in paths:
            path = os.path.abspath(path)
            if path.lower().endswith(BOOK_EXTENSIONS):
                unique.setdefault(os.path.normcase(path), path)
        if unique:
            self.scan_libraries([{"id": "files", "name": t("library.files"), "paths": list(unique.values())}],
                                collection_id=collection_id)

    @staticmethod
    def _drop_paths(event):
        return [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]

    def dragEnterEvent(self, event):
        paths = self._drop_paths(event)
        if self.active_worker or not paths or not (event.possibleActions() & Qt.CopyAction):
            event.ignore()
            return
        if not (any(p.lower().endswith(BOOK_EXTENSIONS) for p in paths)
                or (len(paths) == 1 and os.path.isdir(paths[0]))):
            event.ignore()
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        self.drop_hint.setGeometry(self.scroll.geometry().adjusted(6, 6, -6, -6))
        self.drop_hint.show()
        self.drop_hint.raise_()

    def dragLeaveEvent(self, event):
        self.drop_hint.hide()
        event.accept()

    def dropEvent(self, event):
        self.drop_hint.hide()
        paths = self._drop_paths(event)
        if self.active_worker or not paths or not (event.possibleActions() & Qt.CopyAction):
            event.ignore()
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if len(paths) == 1 and os.path.isdir(paths[0]):
            self.add_new_library(folder=paths[0])
        else:
            point = event.position().toPoint()
            target = next((key for key, item in self.collection_items.items()
                           if item.isVisible() and item.visibleRegion().contains(item.mapFrom(self, point))), None)
            self._import_files(paths, target)

    # Collections contain references, not copies of the files.
    def _update_title(self):
        collection = self.settings.collection(self.current_filter)
        title = collection["name"] if collection else t(self.nav_key_to_i18n.get(self.current_filter, "sidebar.all_books"))
        self.lbl_view_title.setToolTip(title)
        self.lbl_view_title.setText(self.lbl_view_title.fontMetrics().elidedText(
            title, Qt.ElideRight, max(80, self.lbl_view_title.width())
        ))

    def _sync_active_filter(self):
        if self.current_filter not in self.nav_items_map and not self.settings.collection(self.current_filter):
            self.current_filter = "all"
        if self._new_sort != (self.current_filter == "new"):
            self._new_sort = self.current_filter == "new"
            mode = "added" if self._new_sort else self.settings.get("sort_by", "recent")
            if mode in ("oldest", "newest"):
                mode = "added"
            self.sort_combo.blockSignals(True)
            self.sort_combo.setCurrentIndex(max(0, self.sort_combo.findData(mode)))
            self.sort_combo.blockSignals(False)
            self._sync_direction()
        self._update_title()
        for key, item in {**self.nav_items_map, **self.collection_items}.items():
            item.set_active(key == self.current_filter)

    def _edit_collection(self, key=None, paths=()):
        original = self.settings.collection(key)
        name = original["name"] if original else ""
        title = t("collection.rename" if original else "collection.new")
        while True:
            name, ok = QInputDialog.getText(self, title, t("collection.name"), text=name)
            if not ok:
                return
            try:
                saved = self.settings.save_collection(name, collection_id=key, paths=paths)
            except ValueError:
                QMessageBox.warning(self, title, t("collection.invalid"))
                continue
            if saved:
                self._end_selection()
                self._rebuild_collections()
                self._sync_active_filter()
                self._apply_filters()
            return

    def _collection_options(self, key, pos):
        menu = QMenu(self)
        rename = menu.addAction(t("collection.rename"))
        delete = menu.addAction(t("collection.delete"))
        choice = menu.exec(pos)
        if choice == rename:
            self._edit_collection(key)
        elif choice == delete:
            name = self.settings.collection(key)["name"]
            if self._confirm(t("collection.delete"), t("collection.confirm", name=name)):
                if self.settings.delete_collection(key):
                    self._end_selection()
                    self._rebuild_collections()
                    self._sync_active_filter()
                    self._apply_filters()

    def _drop_books_on_collection(self, key, path):
        paths = self._selected_books() if path in self.selected_paths else [path]
        self._apply_action("add", paths, key)

    def _card_collections(self, path, pos):
        paths = self._selected_books() if path in self.selected_paths else [path]
        self._collection_menu(paths, pos)

    def _selected_collections(self):
        self._collection_menu(self._selected_books(), self.btn_collect.mapToGlobal(self.btn_collect.rect().bottomLeft()))

    def _collection_menu(self, paths, pos):
        if not paths:
            return
        menu = QMenu(self)
        new = menu.addAction(load_svg_icon("plus"), t("collection.new"))
        menu.addSeparator()
        actions = {}
        for collection in self.settings.get("collections"):
            members = set(collection["paths"])
            included = members.issuperset(paths)
            label = collection["name"].replace("&", "&&")
            action = menu.addAction(t("collection.remove_from", name=label) if included else label)
            action.setCheckable(True)
            action.setChecked(included)
            actions[action] = ("detach" if included else "add", collection["id"])
        chosen = menu.exec(pos)
        if chosen == new:
            self._edit_collection(paths=paths)
        elif chosen in actions:
            action, key = actions[chosen]
            self._apply_action(action, paths, key)

    # Selection is shared across duplicate cards, groups and view modes.
    def _visible_paths(self):
        return list(dict.fromkeys(c.file_path for s in self.sections for c in s["visible_cards"]))

    def _selected_books(self):
        return [p for p in self._visible_paths() if p in self.selected_paths]

    def _selection_mode(self, enabled):
        if not enabled:
            self.selected_paths.clear()
            self.selection_anchor = None
        self.bulk_bar.setVisible(enabled)
        self.btn_select.setText(t("bulk.done" if enabled else "bulk.select"))
        self._sync_selection()
        if enabled or self.search_input.text().strip():
            self.hero_card.hide()
        else:
            self._update_hero_card()

    def _end_selection(self):
        self.btn_select.setChecked(False)

    def _select_path(self, path, modifiers):
        self.btn_select.setChecked(True)
        visible = self._visible_paths()
        if modifiers & Qt.ShiftModifier and self.selection_anchor in visible:
            start, end = sorted((visible.index(path), visible.index(self.selection_anchor)))
            self.selected_paths.update(visible[start:end + 1])
        else:
            self.selected_paths.symmetric_difference_update([path])
            self.selection_anchor = path
        self._sync_selection()

    def _select_all(self):
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit):
            focus.selectAll()
            return
        visible = self._visible_paths()
        if visible:
            self.btn_select.setChecked(True)
            self.selected_paths = set(visible)
            self._sync_selection()

    def _toggle_all(self):
        visible = self._visible_paths()
        self.selected_paths = set() if len(self.selected_paths) == len(visible) else set(visible)
        self.selection_anchor = None
        self._sync_selection()

    def _sync_selection(self):
        visible = set(self._visible_paths())
        self.selected_paths.intersection_update(visible)
        if self.selection_anchor not in visible:
            self.selection_anchor = None
        enabled = self.btn_select.isChecked()
        for card in self.cards:
            card.set_selection(enabled, card.file_path in self.selected_paths)
        count = len(self.selected_paths)
        self.selection_count.setText(t("bulk.count", count=count))
        self.btn_collect.setEnabled(bool(count))
        self.btn_bulk.setEnabled(bool(count))
        self.btn_all.setEnabled(bool(visible))
        self.btn_select.setEnabled(not self.active_worker and (enabled or bool(visible)))
        self.btn_all.setText(t("bulk.clear" if count and count == len(visible) else "bulk.all"))

    def _build_bulk_menu(self):
        self.bulk_menu.clear()
        choices = [
            ("favorite", "card.fav_add"), ("unfavorite", "card.fav_remove"),
            ("finish", "card.ctx.mark_finished"), ("reset", "card.ctx.reset_progress"),
        ]
        if self.settings.collection(self.current_filter):
            choices.append(("detach", "collection.detach"))
        choices.append(("remove", "card.ctx.remove"))
        for action, key in choices:
            if action == "remove":
                self.bulk_menu.addSeparator()
            item = self.bulk_menu.addAction(t(key))
            item.triggered.connect(lambda checked=False, a=action: self._apply_action(
                a, self._selected_books(), self.current_filter if a == "detach" else None
            ))

    def _confirm(self, title, text):
        return QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def _apply_action(self, action, paths, collection_id=None):
        if not paths:
            return
        if action in ("remove", "reset", "finish"):
            if not self._confirm(t("bulk.actions"), t("bulk.confirm." + action, count=len(paths))):
                return
        if self.settings.apply_book_action(action, paths, collection_id):
            self._end_selection()
            if action == "remove":
                self.reload_all_from_settings()
            else:
                self._rebuild_collections()
                self.refresh_states()
