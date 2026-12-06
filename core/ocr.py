"""Text extraction with injected offline recognizer; no native imports."""
from dataclasses import replace
from io import BytesIO
from .converter import _input_path,_destination,_publish
from .pdf_tools import open_pdf
from .pdf_advanced import raster_page
from .workspace_convert import read_first_image
from .formats import input_format
from .settings import Settings
from .errors import UnsupportedFormatError,SafetyLimitError,OutputError


def recognize_file(path,recognize,settings=None,*,scanned_only=False):
    settings=settings or Settings(); source=_input_path(path,settings)
    def read(image):
        if recognize is None: raise UnsupportedFormatError('Offline OCR requires Apple Vision on macOS.')
        with BytesIO() as data:
            image.save(data,format='PNG'); return recognize(data.getvalue())
    def write(dest):
        any_text=False; total=0; length=0
        with dest.open('w',encoding='utf-8') as stream:
            def emit(text,heading=''):
                nonlocal any_text,length
                text=text.strip(); any_text=any_text or bool(text); length+=len(text)+len(heading)
                if length>10_000_000: raise SafetyLimitError('Extracted text exceeds safety limit.')
                stream.write(heading+text+'\n\n')
            if input_format(source)=='PDF':
                with open_pdf(source,settings) as doc:
                    for i,page in enumerate(doc,1):
                        text=page.get_text() if scanned_only else ''
                        if not text.strip():
                            with raster_page(page,replace(settings,pdf_dpi=180)) as image:
                                total+=image.width*image.height
                                if total>settings.max_total_pdf_pixels: raise SafetyLimitError('OCR exceeds total PDF pixel limit.')
                                text=read(image)
                        emit(text,f'Page {i}\n')
            else:
                with read_first_image(source,settings) as image: emit(read(image))
        if not any_text: raise OutputError('No text recognized. No output written.')
    return _publish(_destination(source,None,settings),source.stem+('-text' if scanned_only else '-ocr'),'.txt',write)
