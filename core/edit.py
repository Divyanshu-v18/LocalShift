"""Image transformations shared by export and preview; no UI dependencies."""
import math
import struct
from io import BytesIO
from PIL import Image, ImageOps, ImageDraw
from .converter import _input_path, _destination, _publish, _pixel_limit, _read_image, _flatten
from .formats import input_format, capabilities, IMAGE_FORMATS, PIL_FORMATS
from .compress import _encode, _gif_image
from .image_metadata import strip_jpeg, strip_webp, strip_png, strip_bmff, bmff_is_eight_bit
from .errors import InvalidInputError, UnsupportedFormatError, CodecUnavailableError, OutputError, SafetyLimitError
from .settings import Settings


def pixel_rect(rect, size):
    x,y,w,h = map(float,rect)
    if not all(math.isfinite(v) for v in (x,y,w,h)) or min(x,y)<0 or min(w,h)<=0 or x+w>100 or y+h>100:
        raise InvalidInputError('Rectangle must fit inside 0–100% of the image or page.')
    a,b=size
    return (math.floor(x*a/100),math.floor(y*b/100),min(a,math.ceil((x+w)*a/100)),min(b,math.ceil((y+h)*b/100)))


def transform(image, operation, options, settings):
    if operation=='image_redact':
        if not options.get('redact'): raise InvalidInputError('Choose and verify a redaction area first.')
        x,y,r,b=pixel_rect(options['rect'],image.size)
        result=image.copy(); ImageDraw.Draw(result).rectangle((x,y,r-1,b-1),fill=(0,0,0,255) if result.mode=='RGBA' else (0,0,0))
    elif operation=='clean_image': result=image.copy()
    else: raise InvalidInputError('Unknown image transformation.')
    try: _pixel_limit(*result.size,settings)
    except Exception: result.close(); raise
    result.info.clear()
    return result


def edit_format(source):
    fmt = input_format(source)
    if fmt not in IMAGE_FORMATS:
        raise UnsupportedFormatError('Choose a supported image.')
    cap = capabilities()[fmt]
    if not cap.can_read or not cap.can_write:
        raise CodecUnavailableError(f'{fmt} codec unavailable; cannot read or write the original format.')
    return fmt


def read_edit_image(source, settings):
    """Reuse strict content/size/orientation validation without modifying radial code."""
    fmt = edit_format(source)
    try:
        return _read_image(source, fmt, settings)
    except UnsupportedFormatError as exc:
        raise UnsupportedFormatError('Animated or multi-frame images are not supported for this operation; your original is unchanged.') from exc


def encode_edit(image, fmt, operation, options, settings):
    """The same transform and encode path is used by previews and exports."""
    with transform(image, operation, options, settings) as transformed:
        result = transformed
        try:
            if fmt in ('JPG','JPEG','BMP') and result.mode == 'RGBA':
                if image.mode == 'RGBA':
                    with image.getchannel('A') as alpha:
                        if alpha.getextrema()[0] < 255:
                            raise OutputError(f'{fmt} cannot safely preserve the original transparency.')
                result = _flatten(result)
            elif fmt == 'GIF' and result.mode == 'RGBA':
                # GIF alpha is binary.
                # quantize only the mask, never flatten original transparency.
                result = result.copy()
                with result.getchannel('A') as alpha, alpha.point(lambda a: 255 if a >= 128 else 0) as mask:
                    result.putalpha(mask)
            return _encode(result, fmt, settings.image_quality)
        finally:
            if result is not transformed: result.close()


def _pixel_equal(a,b):
    if a.size != b.size: return False
    # Palette images are compared by decoded pixels, not palette index numbers.
    if a.mode in ('1','L','LA','P','PA','RGB','RGBA') and b.mode in ('1','L','LA','P','PA','RGB','RGBA'):
        with a.convert('RGBA') as aa,b.convert('RGBA') as bb:
            return aa.tobytes()==bb.tobytes()
    return a.mode==b.mode and a.tobytes()==b.tobytes()


def _verify_clean(data, source_pixels, fmt, *, structural_orientation=False):
    with Image.open(BytesIO(data)) as check:
        if check.format != PIL_FORMATS[fmt] or getattr(check,'n_frames',1)!=1:
            raise OutputError('Metadata removal failed output format verification.')
        check.load()
        with ImageOps.exif_transpose(check) as oriented:
            if not _pixel_equal(source_pixels, oriented):
                raise OutputError(f'{fmt} metadata cannot be removed with this codec without changing decoded pixels or orientation.')
        # TIFF's IFD contains required structural tags; reject private and
        # descriptive tags rather than mistaking the whole IFD for EXIF metadata.
        exif=check.getexif()
        if fmt=='TIFF':
            allowed={256,257,258,259,262,266,273,277,278,279,284,317,320,322,323,324,325,338,339}
            if set(exif)-allowed: raise OutputError('TIFF output retains nonstructural metadata.')
        # Pillow can synthesize an EXIF Orientation tag from a native BMFF
        # irot/imir property. The strict stripper removed the physical Exif
        # item; retain only this structural orientation, not private metadata.
        elif exif and not (structural_orientation and set(exif)=={274} and exif[274] in range(1,9)):
            raise OutputError(f'{fmt} output retains EXIF metadata.')
        for key,value in check.info.items():
            if key=='exif' and structural_orientation and set(exif)=={274} and exif[274] in range(1,9): continue
            if value and (str(key).lower() in ('exif','xmp','gps','comment','description','icc_profile','xml:com.adobe.xmp','metadata') or 'xmp' in str(key).lower()):
                raise OutputError(f'{fmt} output retains metadata ({key}).')
        if getattr(check,'text',{}): raise OutputError('Output retains embedded text metadata.')
    return data


def clean_image_bytes(source, fmt, settings):
    # Strict decoding already rejects animation, mismatched types and oversize
    # input before this function is called. Use original native pixel modes for
    # verification, so a high-bit-depth image cannot silently become 8-bit.
    with Image.open(source) as original, ImageOps.exif_transpose(original) as oriented:
        original.load(); oriented.load()
        _pixel_limit(*oriented.size,settings)
        # Keep compressed image data intact wherever possible (JPEG, WebP, PNG,
        # AVIF/HEIF). This avoids generational loss and verifies exact pixels.
        stripper={'JPG':strip_jpeg,'JPEG':strip_jpeg,'WEBP':strip_webp,'PNG':strip_png,
                  'AVIF':strip_bmff,'HEIC':strip_bmff,'HEIF':strip_bmff}.get(fmt)
        raw = source.read_bytes() if stripper else None
        if stripper:
            try:
                return _verify_clean(stripper(raw),oriented,fmt,structural_orientation=stripper is strip_bmff)
            except (OutputError, OSError, ValueError, IndexError, OverflowError, struct.error):
                # A nonidentity EXIF orientation or unsupported container may
                # need a fresh lossless encoding. Never publish lossy cleanup.
                pass
        if fmt in ('JPG','JPEG'):
            raise OutputError('JPEG metadata cannot be removed without changing pixels or orientation for this file. No output written.')
        # A decoder may expose only 8-bit samples from higher-bit-depth
        # containers. Exact verification of a fallback is then impossible.
        if fmt in ('AVIF','HEIC','HEIF') and not bmff_is_eight_bit(raw):
            raise OutputError(f'{fmt} metadata cannot be removed safely: the original bit depth cannot be verified for a fresh encoding. No output written.')
        if fmt=='PNG' and raw[24]>8 and oriented.mode not in ('I','I;16','I;16B','I;16L'):
            raise OutputError('Cannot safely re-encode high-bit-depth PNG metadata without changing pixels. No output written.')
        if fmt=='TIFF':
            bits=original.tag_v2.get(258,())
            if isinstance(bits,int): bits=(bits,)
            if any(n>8 for n in bits) and oriented.mode not in ('I','I;16','I;16B','I;16L','F'):
                raise OutputError('Cannot safely re-encode high-bit-depth TIFF metadata without changing pixels. No output written.')
        with oriented.copy() as prepared:
            transparency=oriented.info.get('transparency')
            prepared.info.clear()
            if transparency is not None: prepared.info['transparency']=transparency
            opts={}
            if fmt=='PNG': opts={'optimize':True}
            elif fmt=='TIFF': opts={'compression':'tiff_deflate'}
            elif fmt=='WEBP': opts={'lossless':True,'exact':True,'method':6}
            elif fmt in ('HEIC','HEIF'): opts={'quality':-1,'chroma':444,'matrix_coefficients':0}
            elif fmt=='AVIF': opts={'quality':100,'subsampling':'4:4:4'}
            elif fmt=='GIF': opts={'optimize':False}
            if fmt=='GIF' and prepared.mode not in ('P','L','1'):
                with prepared.convert('RGBA') as rgba, _gif_image(rgba) as palette, BytesIO() as buf:
                    palette.save(buf,format='GIF',**opts); data=buf.getvalue()
            else:
                try:
                    with BytesIO() as buf:
                        prepared.save(buf,format=PIL_FORMATS[fmt],**opts); data=buf.getvalue()
                except (OSError,ValueError,RuntimeError) as exc:
                    raise OutputError(f'{fmt} cannot be cleaned losslessly with the available encoder: {exc}') from exc
        return _verify_clean(data,oriented,fmt)


def edit_image(path,operation,options=None,settings=None):
    if operation not in ('image_redact','clean_image'): raise InvalidInputError('Unknown image transformation.')
    settings=settings or Settings(); source=_input_path(path,settings); fmt=edit_format(source); folder=_destination(source,None,settings)
    with read_edit_image(source,settings) as image:
        suffix={'clean_image':'-clean','image_redact':'-redacted'}[operation]
        def write(dest):
            data = clean_image_bytes(source,fmt,settings) if operation=='clean_image' else encode_edit(image,fmt,operation,options or {},settings)
            if len(data)>settings.max_input_bytes:
                raise SafetyLimitError('Edited output exceeds the configured file-size limit.')
            dest.write_bytes(data)
        return _publish(folder,source.stem+suffix,source.suffix,write)
