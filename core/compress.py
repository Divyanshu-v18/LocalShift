"""Same-format workspace compression. All publications are smaller than the input."""
from io import BytesIO
from PIL import Image, ImageChops
from .converter import _input_path, _destination, _publish, _flatten
from .workspace_convert import read_first_image
from .formats import input_format, capabilities, PIL_FORMATS, IMAGE_FORMATS
from .settings import Settings
from .errors import InvalidInputError, OutputError, CodecUnavailableError, UnsupportedFormatError

QUALITY_FORMATS = frozenset(('JPG', 'JPEG', 'WEBP', 'HEIC', 'HEIF', 'AVIF'))


def jpeg_bytes(image, quality):
    """Existing PDF raster-compression encoder; unchanged behavior."""
    with _flatten(image) as flat, BytesIO() as buffer:
        flat.save(buffer, format="JPEG", quality=quality, optimize=True)
        return buffer.getvalue()


def _gif_image(image):
    """Reserve a palette index for transparent pixels, without flattening them."""
    if image.mode != 'RGBA':
        return image.quantize(colors=256)
    with image.getchannel('A') as alpha:
        # GIF supports only binary alpha. Never silently drop partial transparency.
        if any(alpha.histogram()[1:255]):
            raise OutputError('GIF cannot preserve partial transparency.')
        with image.convert('RGB') as rgb:
            result = rgb.quantize(colors=255)
        with alpha.point(lambda a: 255 if a == 0 else 0) as mask:
            result.paste(255, mask=mask)
        result.info['transparency'] = 255
        return result


def _encode(image, fmt, quality):
    codec = PIL_FORMATS[fmt]
    options = {}
    prepared = image.copy()
    try:
        if fmt in QUALITY_FORMATS:
            options['quality'] = quality
            if fmt in ('JPG', 'JPEG'):
                options['optimize'] = True
            if fmt == 'WEBP':
                options.update(method=6, alpha_quality=100)
        elif fmt == 'PNG':
            options.update(optimize=True, compress_level=9)
        elif fmt == 'TIFF':
            options['compression'] = 'tiff_deflate'
        elif fmt == 'GIF':
            prepared.close(); prepared = _gif_image(image)
            options['optimize'] = True
        elif fmt == 'BMP':
            # Pillow has no BMP RLE writer. Use a smaller exact palette when possible.
            if image.mode == 'RGB' and image.getcolors(256) is not None:
                prepared.close(); prepared = image.quantize(colors=256, dither=Image.Dither.NONE)
        if fmt in ('JPG', 'JPEG', 'BMP') and image.mode == 'RGBA':
            raise OutputError(f'{fmt} encoder cannot safely preserve transparency.')
        with BytesIO() as buffer:
            prepared.save(buffer, format=codec, **options)
            data = buffer.getvalue()
        with Image.open(BytesIO(data)) as check:
            check.load()
            if check.format != codec or check.size != image.size:
                raise OutputError('Compressed image failed format or dimension verification.')
            if image.mode == 'RGBA':
                with image.getchannel('A') as expected, check.convert('RGBA') as rgba, rgba.getchannel('A') as actual:
                    # Lossless and binary formats must retain alpha exactly. For lossy
                    # codecs allow minor alpha quantization, but never lost transparency.
                    with ImageChops.difference(expected, actual) as diff:
                        tolerance = 8 if fmt in QUALITY_FORMATS else 0
                        if diff.getextrema()[1] > tolerance:
                            raise OutputError(f'{fmt} encoder could not preserve transparency at this quality.')
                    if expected.getextrema()[0] < 255 and actual.getextrema()[0] == 255:
                        raise OutputError(f'{fmt} encoder discarded transparency.')
                    if expected.getextrema()[1] > 0 and actual.getextrema()[1] == 0:
                        raise OutputError(f'{fmt} encoder discarded visible content.')
        return data
    except (OSError, ValueError, RuntimeError) as exc:
        raise OutputError(f'{fmt} encoder failed: {exc}') from exc
    finally:
        prepared.close()


def _smaller_dimensions(image, fmt):
    w, h = image.size
    edge = max(w,h)
    new_edge = max(16, min(edge-1, int(edge*.75)))
    size = (max(1, round(w*new_edge/edge)), max(1, round(h*new_edge/edge)))
    result = image.resize(size, Image.Resampling.LANCZOS)
    if fmt == 'GIF' and image.mode == 'RGBA':
        # Keep a binary alpha mask for GIF; never introduce unsupported alpha.
        with image.getchannel('A') as alpha, alpha.resize(size, Image.Resampling.NEAREST) as mask:
            result.putalpha(mask)
    return result


def _target_bytes(image, fmt, limit):
    work = image.copy()
    try:
        while True:
            if fmt in ('JPG', 'JPEG'):
                # JPEG has no alpha search failures. Test the smallest quality
                # first to avoid expensive high-quality encodes when a large
                # camera image necessarily needs smaller dimensions.
                data = _encode(work, fmt, 1)
                if len(data) <= limit:
                    best = data
                    lo, hi = 2, 100
                    while lo <= hi:
                        mid = (lo + hi) // 2
                        candidate = _encode(work, fmt, mid)
                        if len(candidate) <= limit:
                            best = candidate; lo = mid + 1
                        else:
                            hi = mid - 1
                    return best
            elif fmt in QUALITY_FORMATS:
                best = None
                # A transparency failure at a low quality need not preclude higher quality.
                # Probe several points, then refine the highest known fitting quality.
                fitting = []
                for q in (1, 25, 50, 75, 100):
                    try: data = _encode(work, fmt, q)
                    except OutputError: continue
                    if len(data) <= limit: fitting.append(q); best = data
                if fitting:
                    lo = max(fitting)+1
                    hi = min(100, lo+24)
                    while lo <= hi:
                        mid = (lo+hi)//2
                        try: candidate = _encode(work, fmt, mid)
                        except OutputError:
                            hi = mid-1; continue
                        if len(candidate) <= limit: best = candidate; lo = mid+1
                        else: hi = mid-1
                    return best
            else:
                data = _encode(work, fmt, 100)
                if len(data) <= limit: return data
            if max(work.size) <= 16: break
            resized = _smaller_dimensions(work, fmt)
            if image.mode=='RGBA':
                with image.getchannel('A') as original_alpha, resized.getchannel('A') as resized_alpha:
                    original_min,original_max=original_alpha.getextrema()
                    resized_min,resized_max=resized_alpha.getextrema()
                if (original_min<255 and resized_min==255) or (original_max>0 and resized_max==0):
                    resized.close(); break
            work.close(); work = resized
    finally:
        work.close()
    raise OutputError(f'Could not reach the target size in {fmt} while preserving the format and transparency. No output written.')


def compress_image(path, settings=None, target_kb=None):
    settings = settings or Settings()
    if target_kb is not None and (type(target_kb) is not int or not 1 <= target_kb <= 100000):
        raise InvalidInputError('Target must be 1–100000 KB.')
    source = _input_path(path, settings); fmt = input_format(source)
    if fmt not in IMAGE_FORMATS: raise UnsupportedFormatError('Choose a supported image.')
    cap = capabilities()[fmt]
    if not cap.can_read or not cap.can_write: raise CodecUnavailableError(f'{fmt} codec unavailable.')
    original_size = source.stat().st_size
    folder = _destination(source, None, settings)
    with read_first_image(source, settings) as image:
        # A single-frame re-encode would silently discard animation / additional pages.
        with Image.open(source) as original:
            if original.format != 'MPO' and getattr(original, 'n_frames', 1) != 1:
                raise UnsupportedFormatError('Compression of multi-frame images is not supported; all frames are preserved in your original.')
        def write(dest):
            if target_kb is None:
                data = _encode(image, fmt, settings.image_quality)
            else:
                data = _target_bytes(image, fmt, min(target_kb*1000, original_size-1))
            if len(data) >= original_size:
                raise OutputError(f'The compressed {fmt} is not smaller than the original. No output written.')
            dest.write_bytes(data)
        return _publish(folder, source.stem+('-compressed' if target_kb is None else '-target'), source.suffix, write)
