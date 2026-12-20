"""Publication compatibility, real camera files, and save-location regression tests."""
import errno
from io import BytesIO
from pathlib import Path
import hashlib
import os
import pytest
from PIL import Image, ImageDraw, ImageChops
import pymupdf
from localshift_py.core import converter
from localshift_py.core.converter import convert
from localshift_py.core.formats import capabilities, input_format
from localshift_py.core.workspace_convert import convert_image
from localshift_py.core.compress import compress_image
from localshift_py.core.edit import edit_image
from localshift_py.core.info import inspect_file
from localshift_py.core.workspace_jobs import run_jobs
from localshift_py.core.settings import Settings
from localshift_py.core.errors import CorruptFileError, friendly_error
from localshift_py.preferences import Preferences, validate_output_folder


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


@pytest.mark.parametrize('code',[errno.EPERM, errno.ENOTSUP])
def test_all_workspace_publications_without_hard_links(tmp_path, monkeypatch, code):
    def no_link(*args, **kwargs):
        raise OSError(code, 'No hard links supported')
    monkeypatch.setattr(converter.os,'link',no_link)
    source=tmp_path/'photo.png'
    with Image.effect_noise((900,700),35).convert('RGB') as image:
        image.save(source,compress_level=0)
    docpath=tmp_path/'document.pdf'
    with pymupdf.open() as doc:
        p=doc.new_page(width=240,height=180)
        p.insert_image(p.rect,filename=str(source)); p.insert_text((15,25),'PRIVATE TEXT')
        p=doc.new_page(width=240,height=180); p.insert_text((15,25),'PAGE TWO')
        doc.save(docpath)
    out=tmp_path/'out'; out.mkdir()
    prefs=Preferences(output_folder=validate_output_folder(out),image_quality=30)
    settings=prefs.converter_settings()
    # Both radial and workspace conversions use the shared publisher and preference.
    radial,=convert(source,'JPG',settings=settings)
    assert radial.parent==out
    before={p:digest(p) for p in (source,docpath)}
    def job(paths,op,options=None,report='VIEW'):
        results=run_jobs(paths,op,settings,report,options=options,recognize=lambda _: 'recognized locally')
        assert all(r.success for r in results),[(op,r.text) for r in results]
        outputs=[p for r in results for p in r.outputs]
        assert outputs and all(p.parent==out and p.stat().st_size>0 for p in outputs)
        assert not list(out.glob('.localshift-*'))
        for p in outputs:
            if p.suffix.lower()=='.pdf':
                with pymupdf.open(p) as d: assert d.page_count>0 and not d.is_repaired
            elif p.suffix.lower()=='.txt': assert p.read_text().strip()
            elif p.suffix.lower() not in ('.svg',):
                with Image.open(p) as im: im.load()
        return outputs
    for op,opts in [('JPG',{}),('PNG',{}),('WEBP',{}),('SVG',{}),('separate',{}),('combined',{}),('compress_image',{}),('target',{'target_kb':50}),('image_redact',{'redact':True,'rect':(0,0,50,50)}),('clean_image',{}),('ocr',{})]:
        job([source],op,opts)
    # All additional image encoders available on this machine also publish
    # under the simulated hard-link restriction.
    for fmt in ('JPEG','GIF','AVIF','TIFF','BMP','HEIC','HEIF'):
        if capabilities()[fmt].can_write: job([source],fmt)
    for op,opts in [('pdf:PNG',{}),('pdf:JPG',{}),('pdf:JPEG',{}),('merge',{}),('split',{'every_page':True}),('extract',{'pages':'2'}),('reorder',{'pages':'2,1'}),('pdf_compress',{}),('pdf_redact',{'redact':True,'rect':(0,0,50,50)}),('clean_pdf',{}),('ocr',{})]:
        job([docpath],op,opts)
    locked,=job([docpath],'protect_pdf',{'password':'StrongPass123'})
    job([locked],'unlock_pdf',{'password':'StrongPass123'})
    for report in ('TXT','PDF'):
        job([source],'info',report=report); job([docpath],'metadata',report=report)
    assert all(digest(p)==value for p,value in before.items())
    assert not list(tmp_path.rglob('.localshift-*'))


@pytest.fixture(scope='module')
def camera_originals(tmp_path_factory):
    root=tmp_path_factory.mktemp('camera-originals')
    exif=Image.Exif(); exif[315]='PRIVATE_CAMERA_AUTHOR'; exif[274]=1
    with Image.effect_noise((6000,4000),25).convert('RGB') as primary, Image.new('RGB',(90,80),'magenta') as secondary:
        ImageDraw.Draw(primary).rectangle((0,0,300,300),fill='red')
        secondary.info['comment']=b'PRIVATE_SECONDARY_FRAME'
        for fmt in ('JPEG','MPO'):
            target=root/(fmt+'.jpg')
            args={'quality':65,'exif':exif}
            if fmt=='MPO': args.update(save_all=True,append_images=[secondary])
            primary.save(target,format=fmt,**args)
            with Image.open(target) as check:
                assert check.format==fmt and check.size==(6000,4000)
                if fmt=='MPO':
                    assert check.n_frames==2
                    check.seek(1); assert check.size==(90,80)
                    assert b'PRIVATE_SECONDARY_FRAME' in target.read_bytes()
            assert 5_000_000 < target.stat().st_size < 9_000_000
    return root


@pytest.mark.parametrize('fmt',['JPEG','MPO'])
@pytest.mark.parametrize('ext',['.jpg','.JPG'])
def test_large_camera_all_operations(tmp_path,camera_originals,fmt,ext):
    source=tmp_path/('DSC_0151'+ext); source.write_bytes((camera_originals/(fmt+'.jpg')).read_bytes()); before=digest(source)
    def jpeg_output(output,expected_size=None):
        assert output.suffix==ext and output!=source
        with Image.open(output) as im:
            assert im.format=='JPEG' and getattr(im,'n_frames',1)==1
            im.load()
            if expected_size: assert im.size==expected_size
        assert b'PRIVATE_SECONDARY_FRAME' not in output.read_bytes()
    result=compress_image(source,Settings(image_quality=35)); jpeg_output(result,(6000,4000)); assert result.stat().st_size<source.stat().st_size
    for kb in (100,500,1000):
        result=compress_image(source,target_kb=kb); jpeg_output(result); assert result.stat().st_size<=kb*1000
    for operation,options,size in [('image_redact',{'redact':True,'rect':(0,0,50,50)},(6000,4000)),('clean_image',{},(6000,4000))]:
        result=edit_image(source,operation,options,Settings(image_quality=45)); jpeg_output(result,size)
        if operation in ('image_redact','clean_image'):
            assert b'PRIVATE_CAMERA_AUTHOR' not in result.read_bytes()
            assert b'MPF\x00' not in result.read_bytes()
            with Image.open(result) as im:
                assert not im.getexif()
                if operation=='image_redact': assert max(im.getpixel((150,150)))<=10
                else:
                    with Image.open(source) as original:
                        assert ImageChops.difference(original.convert('RGB'),im.convert('RGB')).getbbox() is None
    assert '6000 × 4000' in inspect_file(source,True)
    # Exercise both callers across the uppercase/lowercase matrix without
    # duplicating four expensive full-resolution encodes per case.
    for target in ('PNG','WEBP'):
        settings=Settings(image_quality=30)
        use_radial = (target=='PNG') == (ext=='.JPG')
        result=convert(source,target,settings=settings)[0] if use_radial else convert_image(source,target,settings)
        with Image.open(result) as im: assert im.format==target and im.size==(6000,4000)
    assert digest(source)==before
    assert not list(tmp_path.glob('.localshift-*'))


@pytest.mark.parametrize('fmt',['JPEG','MPO'])
@pytest.mark.parametrize('ext',['.jpg','.JPG'])
def test_camera_heic_conversion(tmp_path,camera_originals,fmt,ext):
    if not capabilities()['HEIC'].can_write: pytest.skip('HEIC codec unavailable')
    source=tmp_path/('camera'+ext); source.write_bytes((camera_originals/(fmt+'.jpg')).read_bytes()); before=digest(source)
    for result in (convert_image(source,'HEIC'),convert(source,'HEIC')[0]):
        with Image.open(result) as im: assert im.format=='HEIF' and im.size==(6000,4000)
    assert digest(source)==before


@pytest.mark.parametrize('suffix',['.JPE','.jpeg','.MPO','.mpo'])
def test_camera_aliases(tmp_path,suffix):
    path=tmp_path/('camera'+suffix)
    Image.new('RGB',(30,20),'red').save(path,format='JPEG')
    out=edit_image(path,'image_redact',{'redact':True,'rect':(0,0,50,50)})
    with Image.open(out) as im: assert im.format=='JPEG' and out.suffix==suffix


def test_camera_mismatch_all_tools(tmp_path):
    path=tmp_path/'fake.JPG'; Image.new('RGB',(10,10)).save(path,format='PNG')
    for fn in (lambda:convert(path,'PNG'),lambda:convert_image(path,'WEBP'),lambda:compress_image(path),lambda:compress_image(path,target_kb=100),lambda:edit_image(path,'image_redact'),lambda:edit_image(path,'clean_image'),lambda:inspect_file(path)):
        with pytest.raises(CorruptFileError,match=r'named \.JPG but is really a PNG'): fn()
    assert list(tmp_path.iterdir())==[path]


def test_embedded_jpeg_thumbnail_removed(tmp_path):
    p=tmp_path/'thumb.JPG'; Image.new('RGB',(40,40),'red').save(p,format='JPEG')
    # A real 2x2 RGB JFIF thumbnail embedded in the APP0 marker.
    raw=p.read_bytes(); assert raw[2:4]==b'\xff\xe0' and raw[6:11]==b'JFIF\0'
    n=int.from_bytes(raw[4:6],'big'); end=4+n
    marker=b'THUMBSECRET!'; assert len(marker)==12
    payload=raw[6:end]; payload=payload[:12]+b'\x02\x02'+marker
    p.write_bytes(raw[:4]+(len(payload)+2).to_bytes(2,'big')+payload+raw[end:]); original=p.read_bytes()
    for op in ('clean_image','image_redact'):
        out=edit_image(p,op,{'redact':True,'rect':(0,0,50,50)})
        assert marker not in out.read_bytes()
        with Image.open(out) as im: assert im.format=='JPEG' and im.size==(40,40)
    assert p.read_bytes()==original


def test_save_folder_validation_and_fallback(tmp_path,monkeypatch):
    folder=tmp_path/'destination'; folder.mkdir()
    assert validate_output_folder(folder)==str(folder)
    assert not list(folder.iterdir())
    prefs=Preferences(output_folder=str(folder)); path=tmp_path/'prefs.json'; prefs.save(path)
    assert Preferences.load(path).converter_settings().output_dir==folder
    folder.rmdir(); assert prefs.output_folder_warning() and prefs.converter_settings().output_dir is None
    missing_message = 'does not exist' if os.name == 'nt' else 'existing folder'
    with pytest.raises(ValueError,match=missing_message): validate_output_folder(folder)
    source=tmp_path/'photo.png'; Image.new('RGB',(20,20)).save(source)
    result,=convert(source,'JPG',settings=prefs.converter_settings()); assert result.parent==tmp_path
    folder.mkdir()
    import localshift_py.preferences as pref_module
    def denied(*a,**kw): raise PermissionError(errno.EACCES,'blocked')
    monkeypatch.setattr(pref_module.tempfile,'NamedTemporaryFile',denied)
    with pytest.raises(ValueError,match='not writable'): validate_output_folder(folder)
    assert Preferences.load(path)==prefs


def test_friendly_error_keeps_diagnostics_in_log(caplog):
    message=friendly_error(PermissionError(errno.EPERM,'Operation not permitted','/private/path'))
    assert 'Errno' not in message and '/private/path' not in message and 'permissions' in message
    assert 'Operation not permitted' in caplog.text
