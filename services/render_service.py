from config.formats import book_format
from services.epub_service import open_epub, read_cover
import fitz  # PyMuPDF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import QRectF, Qt


class RenderService:
    @staticmethod
    def render_cover_image(file_path, target_height: int = 520) -> QImage:
        if book_format(file_path) == "epub":
            image = read_cover(file_path)
            if not image.isNull():
                return image.scaledToHeight(target_height, Qt.SmoothTransformation)
        doc = open_epub(file_path) if book_format(file_path) == "epub" else fitz.open(file_path)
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
        """Trim whitespace around PDF cover images."""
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
    def _collect_preservable_image_rects(page, scale: float, page_num: int = 0) -> list[QRectF]:
        """Return image bounds in pixels, excluding near-full-page scans on interior pages."""
        page_rect = page.rect
        page_area = max(1.0, page_rect.width * page_rect.height)
        max_area_ratio = 1.05 if page_num == 0 else 0.82
        rects: list[QRectF] = []

        try:
            img_infos = page.get_image_info(xrefs=False)
        except Exception:
            img_infos = []

        bboxes = [info.get("bbox") for info in img_infos if info.get("bbox")]
        if not bboxes and page.parent.is_pdf:
            for img in page.get_images(full=True):
                xref = img[0]
                for r in page.get_image_rects(xref):
                    bboxes.append((r.x0, r.y0, r.x1, r.y1))

        for bbox in bboxes:
            r = fitz.Rect(bbox) & page_rect
            if r.is_empty or r.width < 16.0 or r.height < 16.0:
                continue

            # Preserve the full cover; ignore near-full-page scans above 82% on later pages.
            if ((r.width * r.height) / page_area) >= max_area_ratio:
                continue

            qx = (r.x0 - page_rect.x0) * scale
            qy = (r.y0 - page_rect.y0) * scale
            qw = r.width * scale
            qh = r.height * scale
            rects.append(QRectF(qx, qy, qw, qh))

        return rects

    @staticmethod
    def render_page_image(
        pdf_service,
        page_num: int,
        zoom: float,
        text_color: int,
        bg_color: int,
        dpr: float = 1.0,
        preserve_images: bool = True,
        *,
        target_path: str = "",
    ) -> QImage:
        with pdf_service.lock:
            if (not pdf_service.doc or (target_path and pdf_service.current_path != target_path)
                    or not (0 <= page_num < len(pdf_service.doc))):
                return QImage()

            page = pdf_service.doc.load_page(page_num)
            scale = zoom * dpr
            mat = fitz.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)

            is_default_white = (text_color == 0x000000 and bg_color == 0xFFFFFF)
            image_rects = (
                RenderService._collect_preservable_image_rects(page, scale, page_num)
                if (preserve_images and not is_default_white)
                else []
            )

            orig_qimg = None
            if image_rects:
                orig_qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()

            pix.tint_with(text_color, bg_color)
            qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()

            if orig_qimg is not None and not orig_qimg.isNull():
                painter = QPainter(qimg)
                bounds = QRectF(0.0, 0.0, float(qimg.width()), float(qimg.height()))
                for rect in image_rects:
                    clipped = rect.intersected(bounds)
                    if clipped.width() >= 2.0 and clipped.height() >= 2.0:
                        painter.drawImage(clipped, orig_qimg, clipped)
                painter.end()

            return qimg
