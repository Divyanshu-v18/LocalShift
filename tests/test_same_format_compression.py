"""Real format-preserving outputs, input safety, transparency and size targets."""
from PIL import Image, ImageDraw
import pytest
from localshift_py.core.compress import compress_image, QUALITY_FORMATS
from localshift_py.core.formats import capabilities, PIL_FORMATS, input_format
from localshift_py.core.settings import Settings
from localshift_py.core.errors import OutputError, ConversionError, SafetyLimitError

EXTENSIONS=['.jpg','.jpeg','.png','.webp','.heic','.heif','.avif','.tiff','.tif','.gif','.bmp']
ALPHA={'.png','.webp','.heic','.heif','.avif','.tiff','.tif','.gif'}

def source_file(tmp_path,ext):
    path=tmp_path/('source'+ext); fmt=input_format(path); cap=capabilities()[fmt]
    if not (cap.can_read and cap.can_write): pytest.skip(f'{fmt} unavailable: {cap.detail}')
    # Flat blocks allow palette compression for BMP; alpha-capable formats have
    # distinct transparent and opaque regions (and partial alpha except GIF).
    mode='RGBA' if ext in ALPHA else 'RGB'
    with Image.new(mode,(256,192),(220,60,40,255) if mode=='RGBA' else (220,60,40)) as im:
        d=ImageDraw.Draw(im)
        d.rectangle((0,0,127,191),fill=(20,100,200,0) if mode=='RGBA' else (20,100,200))
        if mode=='RGBA' and ext!='.gif': d.rectangle((128,96,255,191),fill=(50,160,90,128))
        options={}
        if fmt in QUALITY_FORMATS:
            options['quality']=100
            # A detailed area makes a realistic, reducible high-quality source.
            # The other regions retain the alpha test pattern.
            with Image.effect_noise((128,96),70).convert('RGB') as noise:
                im.paste(noise,(128,0))
        if fmt=='WEBP': options['lossless']=True
        if fmt=='PNG': options['compress_level']=0
        if fmt=='GIF': options.update(optimize=False,comment=b'large metadata '*1000)
        im.save(path,format=PIL_FORMATS[fmt],**options)
    return path

@pytest.mark.parametrize('ext',EXTENSIONS)
def test_target_same_format(tmp_path,ext):
    p=source_file(tmp_path,ext); original=p.read_bytes(); fmt=input_format(p)
    with Image.open(p) as src: src.load(); has_alpha='A' in src.getbands() or 'transparency' in src.info
    out=compress_image(p,target_kb=5)
    assert out.suffix==p.suffix and out.stat().st_size<min(len(original),5001)
    assert p.read_bytes()==original
    with Image.open(out) as im:
        im.load(); assert im.format==PIL_FORMATS[fmt]
        if has_alpha:
            with im.convert('RGBA') as rgba:
                assert rgba.getpixel((max(0,im.width//4),im.height//4))[3]<=8
                assert rgba.getpixel((3*im.width//4,im.height//4))[3]>=247
                if ext!='.gif': assert abs(rgba.getpixel((3*im.width//4,3*im.height//4))[3]-128)<=12

@pytest.mark.parametrize('ext',EXTENSIONS)
def test_compress_same_format(tmp_path,ext):
    p=source_file(tmp_path,ext); fmt=input_format(p)
    # Enlarge real metadata for lossy codecs that may otherwise already be optimal.
    # Use a sufficiently detailed, high-quality source with alpha where supported.
    if fmt in QUALITY_FORMATS:
        with Image.effect_noise((384,256),70).convert('RGB') as im:
            if ext in ALPHA:
                im.putalpha(255); d=ImageDraw.Draw(im); d.rectangle((0,0,191,255),fill=(20,100,200,0))
            im.save(p,format=PIL_FORMATS[fmt],quality=100)
    original=p.read_bytes()
    out=compress_image(p,Settings(image_quality=35))
    assert out.suffix==p.suffix and out.stat().st_size<len(original) and p.read_bytes()==original
    with Image.open(out) as im:
        im.load(); assert im.format==PIL_FORMATS[fmt]
        if ext in ALPHA:
            with im.convert('RGBA') as rgba:
                assert rgba.getpixel((im.width//4,im.height//4))[3]<=8
                assert rgba.getpixel((3*im.width//4,im.height//4))[3]>=247


def test_png_quality_no_effect_and_reject_non_smaller(tmp_path):
    p=source_file(tmp_path,'.png'); a=compress_image(p,Settings(image_quality=10)); b=compress_image(p,Settings(image_quality=100))
    assert a.read_bytes()==b.read_bytes()
    before=a.read_bytes(); files=set(tmp_path.iterdir())
    with pytest.raises(OutputError,match='not smaller'): compress_image(a)
    assert set(tmp_path.iterdir())==files and a.read_bytes()==before
    with pytest.raises(SafetyLimitError): compress_image(p,Settings(max_image_pixels=5))


def test_orientation_and_collision(tmp_path):
    p=tmp_path/'source.jpeg'; exif=Image.Exif(); exif[274]=6
    with Image.effect_noise((300,200),70).convert('RGB') as im: im.save(p,quality=100,exif=exif)
    a=compress_image(p,Settings(image_quality=40)); b=compress_image(p,Settings(image_quality=40)); assert a!=b
    with Image.open(a) as im: assert im.size==(200,300) and im.getexif().get(274,1)==1


def test_impossible_target_and_multiframe_no_output(tmp_path):
    p=tmp_path/'tiny.bmp'; Image.new('RGB',(1,1),'red').save(p)
    with pytest.raises(OutputError,match='target size in BMP'): compress_image(p,target_kb=1)
    gif=tmp_path/'animated.gif'; a=Image.new('RGB',(20,20),'red'); b=Image.new('RGB',(20,20),'blue')
    a.save(gif,save_all=True,append_images=[b],duration=100); a.close(); b.close()
    with pytest.raises(ConversionError,match='multi-frame'): compress_image(gif)
    assert set(tmp_path.iterdir())=={p,gif}
