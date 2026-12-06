"""Real same-format exports, destructive image redaction, and pixel-exact metadata cleanup."""
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import pytest
from PIL import Image, ImageDraw, ImageOps, PngImagePlugin, TiffImagePlugin
from localshift_py.core.edit import edit_image, read_edit_image, edit_format, encode_edit
from localshift_py.core.formats import PIL_FORMATS, capabilities
from localshift_py.core.preview import PreviewCache
from localshift_py.core.settings import Settings
from localshift_py.core.errors import CodecUnavailableError, UnsupportedFormatError, OutputError, SafetyLimitError

FORMATS=[('JPG','.jpg'),('JPEG','.jpeg'),('PNG','.png'),('WEBP','.webp'),('HEIC','.heic'),('HEIF','.heif'),('AVIF','.avif'),('TIFF','.tiff'),('TIFF','.tif'),('GIF','.gif'),('BMP','.bmp')]
SECRET='LOCALSHIFT_PRIVATE_TEST_71A9'
XMP=f'<x:xmpmeta xmlns:x="adobe:ns:meta/">{SECRET}</x:xmpmeta>'.encode()
ALPHA_FORMATS={'PNG','WEBP','HEIC','HEIF','AVIF','TIFF','GIF'}


def fixture_image(tmp_path,fmt,ext,alpha=True):
    cap=capabilities()[fmt]
    if not cap.can_read or not cap.can_write: pytest.skip(f'{fmt} codec unavailable: {cap.detail}')
    path=tmp_path/('input'+ext)
    mode='RGBA' if alpha and fmt in ALPHA_FORMATS else 'RGB'
    with Image.new(mode,(128,96),'white') as im:
        draw=ImageDraw.Draw(im)
        draw.rectangle((0,0,63,95), fill=(240,20,30,255) if mode=='RGBA' else (240,20,30))
        draw.rectangle((16,16,40,40), fill=(20,240,40,255) if mode=='RGBA' else (20,240,40))
        if mode=='RGBA':
            draw.rectangle((90,0,127,31),fill=(0,0,0,0))
            if fmt!='GIF': draw.rectangle((90,32,127,63),fill=(40,90,200,128))
        exif=Image.Exif(); exif[315]=SECRET; exif[270]=SECRET
        # EXIF GPS IFD with genuine rational coordinates.
        from PIL.TiffImagePlugin import IFDRational
        exif[34853]={1:'N',2:(IFDRational(22),IFDRational(10),IFDRational(0)),3:'E',4:(IFDRational(73),IFDRational(20),IFDRational(0))}
        kwargs={}
        if fmt in ('JPG','JPEG','WEBP','AVIF','HEIC','HEIF'):
            kwargs={'exif':exif,'xmp':XMP,'quality':90}
            if fmt in ('JPG','JPEG'): kwargs.update(comment=SECRET.encode(),progressive=True)
        elif fmt=='PNG':
            info=PngImagePlugin.PngInfo(); info.add_text('Private',SECRET); info.add_itxt('XML:com.adobe.xmp',XMP.decode()); kwargs={'pnginfo':info,'exif':exif}
        elif fmt=='TIFF':
            info=TiffImagePlugin.ImageFileDirectory_v2(); info[270]=SECRET; info[315]=SECRET; info[700]=XMP; kwargs={'tiffinfo':info}
        elif fmt=='GIF': kwargs={'comment':SECRET.encode()}
        if fmt=='GIF' and mode=='RGBA':
            from localshift_py.core.compress import _gif_image
            with _gif_image(im) as palette: palette.save(path,format=PIL_FORMATS[fmt],**kwargs)
        else: im.save(path,format=PIL_FORMATS[fmt],**kwargs)
    if fmt=='BMP':
        # BMP has no standard EXIF/XMP/comment field in Pillow. A trailing
        # private payload must still not survive the fresh metadata-clean copy.
        with path.open('ab') as f: f.write(SECRET.encode())
    assert SECRET.encode() in path.read_bytes(), f'{fmt} fixture did not contain metadata'
    return path


def decoded(path):
    with Image.open(path) as im, ImageOps.exif_transpose(im) as oriented:
        oriented.load(); return oriented.convert('RGBA')


@pytest.mark.parametrize('fmt,ext',FORMATS)
@pytest.mark.parametrize('op,options,size',[
    ('image_redact',{'redact':True,'rect':(0,0,50,100)},(128,96)),
])
def test_same_format_edits(tmp_path,fmt,ext,op,options,size):
    path=fixture_image(tmp_path,fmt,ext); original=path.read_bytes()
    output=edit_image(path,op,options)
    assert output.suffix==ext and output!=path and path.read_bytes()==original
    with Image.open(output) as check:
        check.load(); assert check.format==PIL_FORMATS[fmt] and check.size==size
        assert getattr(check,'n_frames',1)==1
        if op=='image_redact':
            assert not check.getexif().get(315) and not check.getexif().get(34853)
            assert not check.info.get('xmp') and not check.info.get('comment') and not getattr(check,'text',{})
    with decoded(output) as result:
        if fmt in ALPHA_FORMATS:
            # All transformations retain the transparent region in this fixture.
            assert result.getchannel('A').getextrema()[0]<10
            assert result.getchannel('A').getextrema()[1]>245
            if fmt!='GIF': assert sum(result.getchannel('A').histogram()[110:146])>0
        if op=='image_redact':
            # Secret green/red pixels are destroyed before the fresh encoder.
            # Interior pixels avoid lossy ringing at the redaction boundary.
            with result.crop((18,18,38,38)).convert('RGB') as redacted:
                assert max(hi for lo,hi in redacted.getextrema())<=15
            assert result.getpixel((28,28))[3]>=245
            with decoded(path) as before: assert before.getpixel((28,28))[1]>180
            assert SECRET.encode() not in output.read_bytes()
            assert result.getpixel((80,75))[0]>200
    # Preview after-image must be the real decoded export, not a PNG-only
    # transformation of an already reduced thumbnail.
    cache=PreviewCache()
    try:
        _,preview=cache.render(path,op,options)
        with Image.open(BytesIO(preview)) as preview_image, decoded(output) as result:
            assert preview_image.convert('RGBA').tobytes()==result.tobytes()
    finally: cache.clear()


@pytest.mark.parametrize('fmt,ext',FORMATS)
def test_clean_same_format_exact_pixels_and_metadata_gone(tmp_path,fmt,ext):
    path=fixture_image(tmp_path,fmt,ext); original=path.read_bytes()
    with Image.open(path) as src:
        if fmt in ('JPG','JPEG','PNG','WEBP','AVIF','HEIC','HEIF'):
            assert src.getexif().get(315)==SECRET
            assert src.getexif().get_ifd(34853)
    output=edit_image(path,'clean_image')
    assert output.suffix==ext and output!=path and path.read_bytes()==original
    assert SECRET.encode() not in output.read_bytes()
    with Image.open(output) as im,decoded(path) as before, decoded(output) as after:
        im.load(); assert im.format==PIL_FORMATS[fmt]
        assert before.size==after.size and before.tobytes()==after.tobytes()
        assert not im.getexif().get(315) and not im.getexif().get(270) and not im.getexif().get(34853)
        assert not im.getexif().get(700)
        assert not im.info.get('xmp') and not im.info.get('comment') and not getattr(im,'text',{})


@pytest.mark.parametrize('ext,codec',[('.gif','GIF'),('.tiff','TIFF'),('.webp','WEBP'),('.png','PNG')])
def test_multiframe_rejected_by_protection_operations(tmp_path,ext,codec):
    path=tmp_path/('multi'+ext)
    with Image.new('RGB',(40,40),'red') as a,Image.new('RGB',(40,40),'blue') as b:
        a.save(path,format=codec,save_all=True,append_images=[b],duration=100)
    original=path.read_bytes()
    for op in ('image_redact','clean_image'):
        with pytest.raises(UnsupportedFormatError,match='Animated or multi-frame'):
            edit_image(path,op,{'redact':True,'rect':(0,0,50,50)})
    assert path.read_bytes()==original and list(tmp_path.iterdir())==[path]
    with pytest.raises(UnsupportedFormatError,match='Animated or multi-frame'):
        PreviewCache().render(path,'image_redact',{'redact':True,'rect':(0,0,50,50)})


def test_missing_encoder_never_falls_back(tmp_path):
    from dataclasses import replace
    path=tmp_path/'input.png'; Image.new('RGB',(40,40)).save(path)
    caps=capabilities(); caps['PNG']=replace(caps['PNG'],can_write=False)
    with patch('localshift_py.core.edit.capabilities',return_value=caps):
        with pytest.raises(CodecUnavailableError,match='PNG codec unavailable'):
            edit_image(path,'image_redact',{'redact':True,'rect':(0,0,50,50)})
    assert list(tmp_path.iterdir())==[path]


@pytest.mark.parametrize('fmt,ext',[('JPG','.JPG'),('WEBP','.webp'),('PNG','.png'),('AVIF','.avif')])
def test_orientation_of_edits_and_exact_clean_or_clear_rejection(tmp_path,fmt,ext):
    path=tmp_path/('oriented'+ext)
    exif=Image.Exif(); exif[274]=6; exif[315]=SECRET
    with Image.new('RGB',(80,40),'white') as im:
        ImageDraw.Draw(im).rectangle((0,0,30,15),fill='red')
        im.save(path,format=PIL_FORMATS[fmt],exif=exif)
    original=path.read_bytes()
    with decoded(path) as oriented:
        size=oriented.size
        output=edit_image(path,'image_redact',{'redact':True,'rect':(0,0,50,50)})
        with Image.open(output) as check: assert check.size==size and output.suffix==ext and check.getexif().get(274,1)==1
        if fmt=='JPG':
            # A rotated JPEG needs coefficient-domain rotation to remove its
            # orientation tag without changing pixels. Never silently re-encode.
            with pytest.raises(OutputError,match='without changing pixels or orientation'):
                edit_image(path,'clean_image')
        else:
            clean=edit_image(path,'clean_image')
            with decoded(clean) as result: assert result.size==size and result.tobytes()==oriented.tobytes()
        assert path.read_bytes()==original


def test_16_bit_png_clean_preserves_native_samples(tmp_path):
    path=tmp_path/'depth.png'; info=PngImagePlugin.PngInfo(); info.add_text('private',SECRET)
    with Image.new('I;16',(12,12)) as im:
        im.putdata([1000+i*311 for i in range(144)]); im.save(path,pnginfo=info)
    output=edit_image(path,'clean_image')
    with Image.open(path) as before, Image.open(output) as after:
        assert before.mode==after.mode and before.tobytes()==after.tobytes() and not after.info






def test_preview_large_image_uses_common_scale_after_real_export(tmp_path):
    path=tmp_path/'large.png'; Image.new('RGB',(2000,1200),'blue').save(path)
    cache=PreviewCache()
    try:
        before,after=cache.render(path,'image_redact',{'redact':True,'rect':(0,0,50,50)})
        with Image.open(BytesIO(before)) as a,Image.open(BytesIO(after)) as b:
            assert a.size==(1200,720) and b.size==(1200,720)
    finally: cache.clear()


def test_protection_output_size_limit_no_publication(tmp_path, monkeypatch):
    path=tmp_path/'input.png'
    Image.new('RGB',(100,100),'white').save(path)
    original=path.read_bytes()
    monkeypatch.setattr(
        'localshift_py.core.edit.encode_edit',
        lambda *a: b'x'*(len(original)+1)
    )
    with pytest.raises(SafetyLimitError):
        edit_image(
            path,'image_redact',
            {'redact':True,'rect':(0,0,50,50)},
            Settings(max_input_bytes=len(original))
        )
    assert list(tmp_path.iterdir())==[path]
    assert path.read_bytes()==original
