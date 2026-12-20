"""Bounded one-image cache, shared transformation rules for offline previews.
Only accessed from the serialized workspace worker pool.
"""
from io import BytesIO
from PIL import Image
from .converter import _input_path
from .edit import transform, read_edit_image, edit_format, encode_edit
from .pdf_tools import open_pdf
from .pdf_advanced import raster_page,subset
from .errors import InvalidInputError
from .settings import Settings
from .windows_paths import source_key


def png(image):
    with BytesIO() as data:
        image.save(data,format='PNG'); return data.getvalue()


class PreviewCache:
    def __init__(self): self.key=None; self.image=None
    def clear(self):
        if self.image is not None: self.image.close()
        self.image=None; self.key=None
    def load(self,path,settings):
        source=_input_path(path,settings); stat=source.stat()
        key=(source_key(source),stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,settings.max_image_pixels)
        if key!=self.key:
            self.clear(); self.image=read_edit_image(source,settings); self.size=self.image.size; self.key=key
        return self.image.copy()

    def render(self,path,operation,options,settings=None):
        if operation not in ('split','pdf_redact','image_redact'):
            raise InvalidInputError('This preview operation is unavailable.')
        settings=settings or Settings()
        if operation in ('split','pdf_redact'):
            with open_pdf(path,settings) as doc:
                i=int(options.get('preview_page',1))-1
                if not 0<=i<doc.page_count: raise InvalidInputError(f'Choose a preview page from 1 to {doc.page_count}.')
                with raster_page(doc[i],settings,edge=800) as before:
                    if operation=='pdf_redact':
                        with transform(before,'image_redact',options,settings) as after: return png(before),png(after)
                    with subset(doc,[i]) as copy:
                        with raster_page(copy[0],settings,edge=800) as after: return png(before),png(after)
        with self.load(path,settings) as before:
            # Decode the actual would-be export, including the original codec's
            # lossy artifacts/padding. Scale both equally only after encoding.
            data=encode_edit(before,edit_format(path),operation,options,settings)
            with Image.open(BytesIO(data)) as decoded:
                decoded.load()
                with decoded.convert('RGBA' if decoded.has_transparency_data else 'RGB') as after:
                    scale=min(1,1200/max(*before.size,*after.size))
                    if scale<1:
                        with before.resize((max(1,round(before.width*scale)),max(1,round(before.height*scale))),Image.Resampling.LANCZOS) as small_before, after.resize((max(1,round(after.width*scale)),max(1,round(after.height*scale))),Image.Resampling.LANCZOS) as small_after:
                            return png(small_before),png(small_after)
                    return png(before),png(after)
