import fitz  # PyMuPDF
from PySide6.QtGui import QImage


class RenderService:
    @staticmethod
    def render_cover_image(file_path, target_height: int = 520) -> QImage:
        doc = fitz.open(file_path)
        if len(doc) == 0:
            doc.close()
            return QImage()

        page = doc.load_page(0)
        rect_h = max(1.0, page.rect.height)
        scale = max(0.5, min(2.2, target_height / rect_h))

        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
        qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        doc.close()

        return RenderService._trim_white_borders(qimg)

    @staticmethod
    def _trim_white_borders(qimg: QImage) -> QImage:
        """PDF kapaklarının etrafındaki gereksiz beyaz sayfa kenar boşluklarını kırpar."""
        if qimg.isNull():
            return qimg

        img = qimg if qimg.format() == QImage.Format_RGB888 else qimg.convertToFormat(QImage.Format_RGB888)
        w, h = img.width(), img.height()
        if w < 60 or h < 80:
            return img

        buf = img.constBits()
        bpl = img.bytesPerLine()
        max_trim_x = int(w * 0.16)
        max_trim_y = int(h * 0.16)

        def is_white_row(y: int) -> bool:
            row_off = y * bpl
            white_px = 0
            total_px = 0
            for x in range(0, w, 2):
                idx = row_off + x * 3
                if buf[idx] >= 236 and buf[idx + 1] >= 236 and buf[idx + 2] >= 236:
                    white_px += 1
                total_px += 1
            return total_px > 0 and (white_px / total_px) >= 0.97

        top = 0
        while top < max_trim_y and is_white_row(top):
            top += 1

        bottom = h - 1
        min_bottom = h - 1 - max_trim_y
        while bottom > min_bottom and is_white_row(bottom):
            bottom -= 1

        def is_white_col(x: int) -> bool:
            x_off = x * 3
            white_px = 0
            total_px = 0
            for y in range(top, bottom + 1, 2):
                idx = y * bpl + x_off
                if buf[idx] >= 236 and buf[idx + 1] >= 236 and buf[idx + 2] >= 236:
                    white_px += 1
                total_px += 1
            return total_px > 0 and (white_px / total_px) >= 0.97

        left = 0
        while left < max_trim_x and is_white_col(left):
            left += 1

        right = w - 1
        min_right = w - 1 - max_trim_x
        while right > min_right and is_white_col(right):
            right -= 1

        new_w = right - left + 1
        new_h = bottom - top + 1

        if (left >= 3 or top >= 3 or (w - 1 - right) >= 3 or (h - 1 - bottom) >= 3):
            if new_w >= int(w * 0.65) and new_h >= int(h * 0.65):
                return img.copy(left, top, new_w, new_h)

        return img

    @staticmethod
    def render_page_image(pdf_service, page_num, zoom, text_color, bg_color, dpr=1.0) -> QImage:
        with pdf_service.lock:
            if not pdf_service.doc or not (0 <= page_num < len(pdf_service.doc)):
                return QImage()
            page = pdf_service.doc.load_page(page_num)
            mat = fitz.Matrix(zoom * dpr, zoom * dpr)
            pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
            pix.tint_with(text_color, bg_color)
            qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            return qimg