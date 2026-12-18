"""Transient controls over the reading area; never resize the document."""
from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QStyle

from config.i18n import t
from ui.components import load_svg_icon


class PageSlider(QSlider):
    """Preview the destination during a drag and navigate once, on release."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setObjectName("ReadingScale")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setTracking(False)
        self.setMinimumWidth(72)

    def _preview(self, event):
        handle = self.style().pixelMetric(QStyle.PM_SliderLength, None, self)
        x = round(event.position().x() - handle / 2)
        self.setSliderPosition(QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), x, max(1, self.width() - handle)
        ))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self._preview(event)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._preview(event)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isSliderDown():
            self._preview(event)
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class FullscreenBar(QFrame):
    seek = Signal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("FullscreenBar")
        self.setFixedHeight(54)
        self.hide()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(10, 7, 10, 7)
        self.row.setSpacing(4)
        self.tools = []
        self.contents = self._button("list", "reader.toc_tooltip")
        self.search = self._button("search", "reader.search_tooltip")
        self.bookmark = self._button("bookmark", "reader.bookmark_add")
        self.listen = self._button("headphones", "reader.listen_tooltip")
        self.appearance = self._button("sliders", "reader.appearance_tooltip")
        self._divider()
        self.previous = self._button("chevron-left", "reader.nav_prev")
        self.page = self._button(None, "dialog.jump.title")
        self.page.setObjectName("FullscreenPage")
        self.next = self._button("chevron-right", "reader.nav_next")
        self.slider = PageSlider()
        self.slider.sliderMoved.connect(self._preview_page)
        self.slider.sliderReleased.connect(lambda: self.page.setText(self._position_text))
        self._position_text = ""
        self.slider.valueChanged.connect(self.seek.emit)
        self.row.addWidget(self.slider, 1)
        self.percent = QLabel()
        self.percent.setObjectName("FullscreenPercent")
        self.percent.setAlignment(Qt.AlignCenter)
        self.percent.setFixedWidth(48)
        self.row.addWidget(self.percent)
        self._divider()
        self.exit = self._button("minimize", "reader.exit_fullscreen_tooltip")
        self.exit.setObjectName("FullscreenExit")
        self.exit.setText(" Esc")
        self.exit.setFixedWidth(70)
        self.retranslate_ui()

    def _button(self, icon, key):
        button = QPushButton()
        button.setFixedHeight(36)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.TabFocus)
        if icon:
            button.setIcon(load_svg_icon(icon, "#E4E6EB", 17))
            button.setFixedWidth(36)
        self.tools.append((button, key))
        self.row.addWidget(button)
        return button

    def _divider(self):
        line = QFrame()
        line.setObjectName("SidebarDivider")
        line.setFixedSize(1, 22)
        self.row.addSpacing(3)
        self.row.addWidget(line)
        self.row.addSpacing(3)

    def retranslate_ui(self):
        for button, key in self.tools:
            button.setAccessibleName(t(key))
            button.setToolTip(t(key))
        self.slider.setAccessibleName(t("dialog.jump.title"))

    def _preview_page(self, page):
        self.page.setText(f"{page + 1} / {self.slider.maximum() + 1}")

    def set_position(self, page, total, percent, step):
        with QSignalBlocker(self.slider):
            self.slider.setRange(0, max(0, total - 1))
            self.slider.setValue(page)
            self.slider.setSingleStep(step)
        self.slider.setEnabled(total > 1)
        self.previous.setEnabled(page > 0)
        self.next.setEnabled(page + step < total)
        self.page.setEnabled(total > 1)
        end = min(page + step, total)
        start = str(page + 1) if end == page + 1 else f"{page + 1}–{end}"
        self._position_text = f"{start} / {total}"
        self.page.setText(self._position_text)
        self.page.setAccessibleDescription(self._position_text)
        self.percent.setText(f"{percent}%")

    def place(self, width, height):
        available = min(680, max(1, width - 24))
        # Reserve room for a dual-page range and a multi-digit page count.
        available_for_tools = available - max(0, self.page.sizeHint().width() - 50)
        self.slider.setVisible(available_for_tools >= 580)
        self.percent.setVisible(available_for_tools >= 510)
        self.listen.setVisible(available_for_tools >= 460)
        self.search.setVisible(available_for_tools >= 410)
        self.bookmark.setVisible(available_for_tools >= 365)
        self.appearance.setVisible(available_for_tools >= 325)
        self.exit.setText(" Esc" if available_for_tools >= 430 else "")
        self.exit.setFixedWidth(70 if available_for_tools >= 430 else 36)
        self.setGeometry((width - available) // 2, max(0, height - self.height() - 18),
                         available, self.height())
