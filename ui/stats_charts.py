"""Interactive, DPI-independent charts for the statistics dashboard."""

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget, QToolTip

from config.i18n import t
from ui.theme import palette_color
from services.reading_stats import DAY


def duration(seconds):
    hours, minutes = divmod(int(seconds) // 60, 60)
    if hours:
        return t("stats.kpi.time_hm", hours=hours, mins=minutes)
    if seconds and not minutes:
        return t("ins.short_seconds", n=int(seconds))
    return t("stats.kpi.time_m", mins=minutes)


def span(first, last):
    return first.strftime("%d.%m.%Y") if first == last else f"{first:%d.%m.%Y} – {last:%d.%m.%Y}"


class ActivityChart(QWidget):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(210)
        self.buckets = []
        self.hover = -1
        self.hits = []

    def populate(self, series, metric):
        self.unit, self.buckets = series
        self.measure = metric
        self.hover = -1
        self.update()

    def display(self, value):
        if self.measure == "seconds":
            return duration(value)
        return f"{value} {t('ins.' + self.measure).lower()}"

    def mouseMoveEvent(self, event):
        self.hover = next((i for i, rect in enumerate(self.hits) if rect.contains(event.position())), -1)
        if self.hover >= 0:
            a, b, value = self.buckets[self.hover]
            QToolTip.showText(event.globalPosition().toPoint(), span(a, b) + "\n" + self.display(value), self)
        self.update()

    def leaveEvent(self, event):
        self.hover = -1
        QToolTip.hideText()
        self.update()

    def paintEvent(self, event):
        if not self.buckets:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setPixelSize(11)
        painter.setFont(font)
        muted = QColor(palette_color("muted"))
        peak = max(value for _, _, value in self.buckets)
        self.hits = []
        if not peak:
            painter.setPen(muted)
            painter.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, t("ins.empty"))
            painter.end()
            return
        left = painter.fontMetrics().horizontalAdvance(self.display(peak)) + 12
        height = self.height() - 47
        width = max(1, self.width() - left - 12)
        step = width / len(self.buckets)
        for i in range(3):
            y = 18 + i * height / 2
            painter.setPen(QPen(QColor(palette_color("border")), 1, Qt.DotLine))
            painter.drawLine(left, round(y), self.width(), round(y))
            painter.setPen(muted)
            label = self.display(round(peak * (2 - i) / 2))
            if i != 1 or peak > 1:
                painter.drawText(QRectF(0, y - 9, left - 7, 18), Qt.AlignRight | Qt.AlignVCenter, label)
        months = t("stats.months_short").split(",")
        stride = max(1, int(48 / step) + 1)
        for i, (first, last, value) in enumerate(self.buckets):
            x = left + (i + .5) * step
            bar_w = min(56, step * .68)
            bar_h = max(3, height * value / peak)
            self.hits.append(QRectF(x - step / 2, 0, step, self.height()))
            painter.setPen(Qt.NoPen)
            color = QColor(palette_color("accent") if value else palette_color("border"))
            if value and i != self.hover and value != peak:
                color.setAlpha(165)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(x - bar_w / 2, 18 + height - bar_h, bar_w, bar_h), 3, 3)
            if i % stride == 0:
                label = (months[first.month - 1].strip() if self.unit == "month" else
                         str(first.year) if self.unit == "year" else first.strftime("%d.%m"))
                painter.setPen(muted)
                painter.drawText(QRectF(min(x, self.width() - 24) - 24, height + 23, 48, 22),
                                 Qt.AlignCenter, label)
        painter.end()


class ReadingCalendar(QWidget):
    selected = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.cells = []
        self.setMinimumHeight(149)
        self.report = None

    def populate(self, report, start, end):
        self.report, self.start, self.end = report, start, end
        self.short = (end - start).days < 31
        self.setFixedHeight(62 if self.short else 149)
        self.cells.clear()
        self.update()

    def _at(self, point):
        return next((day for rect, day in self.cells if rect.contains(point)), None)

    def mouseMoveEvent(self, event):
        day = self._at(event.position())
        self.setCursor(Qt.PointingHandCursor if day else Qt.ArrowCursor)
        if day:
            record = self.report.days.get(day)
            detail = (t("ins.day_detail", time=duration(record.seconds), pages=record.pages,
                        audio=duration(record.audio), books=record.finished) if record else t("ins.empty"))
            if record and record.manual:
                detail += "\n" + t("ins.manual", count=record.manual)
            if record and (record.legacy or record.legacy_seconds):
                detail += "\n" + t("ins.legacy", time=duration(record.legacy_seconds), count=record.legacy)
            QToolTip.showText(event.globalPosition().toPoint(), span(day, day) + "\n" + detail, self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event):
        day = self._at(event.position())
        if day and event.button() == Qt.LeftButton:
            self.selected.emit(day)

    def paintEvent(self, event):
        if self.report is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        self.cells.clear()
        months = t("stats.months_short").split(",")
        monday = self.start - self.start.weekday() * DAY
        weeks = (self.end - monday).days // 7 + 1
        step = min(36, (self.width() - 42) / weeks)
        row = min(18, step)
        muted = QColor(palette_color("muted"))
        p.setPen(muted)
        weekdays = t("ins.weekdays").split(",")
        if not self.short:
            for i, label in enumerate(weekdays):
                if i % 2 == 0:
                    p.drawText(QRectF(0, 22 + row * i, 34, row), Qt.AlignVCenter, label)
        last_x = -100
        count = (self.end - self.start).days + 1
        for offset in range(count):
            day = self.start + offset * DAY
            if self.short:
                width = min(110, self.width() / count)
                x = offset * width
                label = f"{weekdays[day.weekday()]} {day.day}" if width > 55 else str(day.day)
                p.setPen(muted)
                p.drawText(QRectF(x, 0, width - 3, 20), Qt.AlignCenter, label)
                rect = QRectF(x + 1, 24, width - 4, 32)
            else:
                x = 38 + ((day - monday).days // 7) * step
                if (day.day == 1 or day == self.start) and x - last_x > 35 and x + 24 <= self.width():
                    p.setPen(muted)
                    p.drawText(QRectF(x, 0, 35, 19), Qt.AlignLeft | Qt.AlignVCenter, months[day.month-1].strip())
                    last_x = x
                rect = QRectF(x, 22 + day.weekday() * row, step - 2, row - 2)
            self.cells.append((rect, day))
            record = self.report.days.get(day)
            color = QColor(palette_color("recess"))
            if record and record.active:
                color = QColor(palette_color("accent"))
                color.setAlpha(min(255, 60 + int((record.seconds + record.audio) / 18)))
            elif record and (record.legacy or record.legacy_seconds or record.manual or record.finished):
                color = QColor(palette_color("warning"))
                color.setAlpha(120)
            p.setPen(QPen(muted, 1) if day == self.report.today else Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(rect, 2, 2)
        p.end()
