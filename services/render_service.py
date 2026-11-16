import fitz  # PyMuPDF
from PySide6.QtGui import QImage


class RenderService:
    @staticmethod
    def render_cover_image(file_path, scale=0.45) -> QImage:
        doc = fitz.open(file_path)
        if len(doc) == 0:
            doc.close()
            return QImage()
        page = doc.load_page(0)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
        qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        doc.close()
        return qimg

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