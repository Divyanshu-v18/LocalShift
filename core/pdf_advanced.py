"""Ordered page operations and raster-only privacy copies."""
import math
from contextlib import ExitStack
from io import BytesIO
from PIL import Image, ImageDraw
from .converter import _input_path,_destination,_publish,_rollback,_pixel_limit,_save_pdf
from .pdf_tools import open_pdf
from .pdf_runtime import require_pymupdf
from .settings import Settings
from .errors import InvalidInputError,SafetyLimitError,OutputError
from .edit import pixel_rect
from .compress import jpeg_bytes


def page_list(text,count):
    result=[]
    for part in text.split(','):
        try:
            v=[int(x.strip()) for x in part.split('-')]
            if len(v) not in (1,2) or not 1<=v[0]<=v[-1]<=count: raise ValueError()
        except ValueError: raise InvalidInputError('Invalid page selection; use numbers or ranges, e.g. 3,1,4-6.') from None
        result.extend(range(v[0]-1,v[-1]))
        if len(result)>count or len(result)!=len(set(result)): raise InvalidInputError('Use unique page numbers.')
    return result


def split_groups(options,count):
    if options.get('every_page'): return [[i] for i in range(count)]
    groups=[page_list(x,count) for x in options.get('groups','').split(';')]
    flat=[i for group in groups for i in group]
    if len(flat)!=len(set(flat)): raise InvalidInputError('A page may appear in only one split group.')
    rest=[i for i in range(count) if i not in flat]
    if options.get('remaining') and rest: groups.append(rest)
    return groups




def _strip_pdf_actions(doc):
    """Strip /JavaScript, /JS, /OpenAction, /AA, and /Launch actions before saving."""
    cat = doc.pdf_catalog()
    for key in ('OpenAction', 'AA', 'JavaScript', 'JS'):
        if doc.xref_get_key(cat, key)[0] != 'null':
            doc.xref_set_key(cat, key, 'null')
    for page in doc:
        if doc.xref_get_key(page.xref, 'AA')[0] != 'null':
            doc.xref_set_key(page.xref, 'AA', 'null')
    for xref in range(1, doc.xref_length()):
        try:
            keys = doc.xref_get_keys(xref)
        except Exception:
            continue
        for key in ('OpenAction', 'AA', 'JavaScript', 'JS'):
            if key in keys:
                doc.xref_set_key(xref, key, 'null')
        if 'A' in keys:
            a_kind, a_val = doc.xref_get_key(xref, 'A')
            if a_kind == 'dict' and ('/JavaScript' in a_val or '/Launch' in a_val):
                doc.xref_set_key(xref, 'A', 'null')
        if 'S' in keys and doc.xref_get_key(xref, 'S') in (('name', '/JavaScript'), ('name', '/Launch')):
            for key in ('S', 'JS', 'JavaScript', 'F', 'Win', 'Mac', 'Unix'):
                if key in keys:
                    doc.xref_set_key(xref, key, 'null')


def save_document(doc,source,settings,suffix,*,published=None,**kwargs):
    pdf = require_pymupdf()
    if not 1<=doc.page_count<=settings.max_pdf_pages: raise SafetyLimitError('Output exceeds the PDF page limit.')
    _strip_pdf_actions(doc)
    def write(dest):
        _save_pdf(doc,dest,garbage=4,deflate=True,**kwargs)
        with pdf.open(str(dest)) as check:
            if check.is_repaired or check.page_count!=doc.page_count: raise OutputError('PDF verification failed.')
    return _publish(_destination(source,None,settings),source.stem+suffix,'.pdf',write,published=published)


def merge_pdfs(paths,settings=None,progress=lambda n:None):
    settings=settings or Settings(); paths=tuple(paths)
    if not paths: raise InvalidInputError('Choose PDFs first.')
    source=_input_path(paths[0],settings)
    pdf = require_pymupdf()
    with pdf.open() as out:
        for i,path in enumerate(paths,1):
            with open_pdf(path,settings) as doc:
                if out.page_count+doc.page_count>settings.max_pdf_pages: raise SafetyLimitError('Merged PDF exceeds page limit.')
                out.insert_pdf(doc)
            progress(i)
        return save_document(out,source,settings,'-merged')


def subset(doc,indices):
    pdf = require_pymupdf()
    out=pdf.open()
    try:
        for i in indices: out.insert_pdf(doc,from_page=i,to_page=i)
        return out
    except Exception: out.close(); raise


def organize_pdf(path,operation,options=None,settings=None):
    options=options or {}; settings=settings or Settings(); source=_input_path(path,settings)
    with open_pdf(source,settings) as doc:
        if operation=='split': groups=split_groups(options,doc.page_count)
        elif operation in ('reorder','extract'):
            indices=page_list(options.get('pages',''),doc.page_count)
            if operation=='reorder' and len(indices)!=doc.page_count: raise InvalidInputError('Reorder must include every page exactly once.')
            groups=[indices]
        else: raise InvalidInputError('Unknown PDF operation.')
        outputs=[]
        try:
            for i,group in enumerate(groups,1):
                with subset(doc,group) as out:
                    save_document(out,source,settings,f'-split-{i}' if operation=='split' else '-'+('reordered' if operation=='reorder' else 'extracted'),published=outputs)
            return tuple(p for p,_ in outputs)
        except BaseException: _rollback(outputs); raise


def raster_page(page,settings,edge=3200):
    pdf = require_pymupdf()
    r=page.rect
    if not all(math.isfinite(v) and v>0 for v in (r.width,r.height)): raise InvalidInputError('Invalid PDF dimensions.')
    scale=min(settings.pdf_dpi/72,edge/max(r.width,r.height)); matrix=pdf.Matrix(scale,scale)
    bounds=(r*matrix).irect; _pixel_limit(bounds.width,bounds.height,settings)
    pix=page.get_pixmap(matrix=matrix,colorspace=pdf.csRGB,alpha=False)
    return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)


def raster_copy(path,operation,options=None,settings=None):
    options=options or {}; settings=settings or Settings(); source=_input_path(path,settings)
    if operation not in ('pdf_compress','pdf_redact','clean_pdf'): raise InvalidInputError('Unknown raster operation.')
    if operation=='pdf_redact' and not options.get('redact'): raise InvalidInputError('Choose and verify a redaction area first.')
    pdf = require_pymupdf()
    def write(dest):
        total=0
        with open_pdf(source,settings) as doc,pdf.open() as out:
            for page in doc:
                with raster_page(page,settings) as image:
                    total+=image.width*image.height
                    if total>settings.max_total_pdf_pixels: raise SafetyLimitError('PDF exceeds total rendering pixel limit.')
                    if operation=='pdf_redact':
                        x,y,r,b=pixel_rect(options['rect'],image.size); ImageDraw.Draw(image).rectangle((x,y,r-1,b-1),fill='black')
                    with BytesIO() as data:
                        if operation=='pdf_compress': payload=jpeg_bytes(image,settings.image_quality)
                        else: image.save(data,format='PNG'); payload=data.getvalue()
                        new=out.new_page(width=page.rect.width,height=page.rect.height); new.insert_image(new.rect,stream=payload)
            _save_pdf(out,dest,garbage=4,deflate=True)
            with pdf.open(str(dest)) as check:
                if check.is_repaired or check.page_count!=doc.page_count or any(p.get_text().strip() or len(p.get_images())!=1 for p in check): raise OutputError('Raster copy failed verification.')
        if operation=='pdf_compress' and dest.stat().st_size>=source.stat().st_size: raise OutputError('Rasterized PDF is not smaller; no output written. Try lower DPI or quality.')
    suffix={'pdf_compress':'-compressed','pdf_redact':'-redacted','clean_pdf':'-clean'}[operation]
    return _publish(_destination(source,None,settings),source.stem+suffix,'.pdf',write)
