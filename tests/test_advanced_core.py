"""Stages 7–9 actual local outputs; native OCR injected for portable tests."""
from io import BytesIO
from unittest.mock import Mock
import pytest
from PIL import Image,PngImagePlugin
import pymupdf as pdf
from localshift_py.core.settings import Settings
from localshift_py.core.errors import ConversionError,InvalidInputError,SafetyLimitError,OutputError
from localshift_py.core.edit import edit_image,transform
from localshift_py.core.compress import compress_image
from localshift_py.core.pdf_advanced import organize_pdf,merge_pdfs,raster_copy,page_list,split_groups
from localshift_py.core.protect import password_pdf
from localshift_py.core.ocr import recognize_file
from localshift_py.core.preview import PreviewCache
from localshift_py.core.workspace_jobs import run_jobs,operations

@pytest.fixture
def image(tmp_path):
    p=tmp_path/'source.png'; info=PngImagePlugin.PngInfo(); info.add_text('private','HIDDEN_METADATA')
    with Image.new('RGB',(120,80),'white') as im:
        im.paste((255,0,0),(0,0,60,80)); im.save(p,pnginfo=info)
    return p

@pytest.fixture
def document(tmp_path):
    p=tmp_path/'source.pdf'
    with pdf.open() as d:
        for i in range(1,5):
            page=d.new_page(width=200,height=160); page.insert_text((20,40),f'SECRET_PAGE_{i}',fontsize=12)
        d.set_metadata({'author':'HIDDEN_METADATA'}); d.save(p)
    return p



def test_image_redaction(image):
    result=edit_image(image,'image_redact',{'redact':True,'rect':(0,0,50,100)})
    with Image.open(result) as im:
        assert im.crop((0,0,60,80)).getextrema()==((0,0),(0,0),(0,0))
        assert im.getpixel((61,40))==(255,255,255) and 'private' not in im.info
    assert b'HIDDEN_METADATA' not in result.read_bytes()
    with Image.open(image) as im: assert im.getpixel((0,0))==(255,0,0)

def test_clean_image(image):
    out=edit_image(image,'clean_image')
    with Image.open(out) as im,Image.open(image) as source:
        assert im.tobytes()==source.tobytes() and not im.info

def test_invalid_edit_options(image):
    for op,opts in [('image_redact',{'redact':True,'rect':(95,0,10,100)}),('image_redact',{})]:
        with pytest.raises(InvalidInputError): edit_image(image,op,opts)
    with pytest.raises(SafetyLimitError): edit_image(image,'image_redact',{'redact':True,'rect':(0,0,50,100)},Settings(max_image_pixels=1000))
    assert list(image.parent.glob('*.png'))==[image]

def test_compression_and_target(tmp_path):
    p=tmp_path/'noise.png'; Image.effect_noise((500,500),100).convert('RGB').save(p,compress_level=0)
    data=p.read_bytes(); out=compress_image(p,Settings(image_quality=20)); target=compress_image(p,target_kb=5)
    assert out.stat().st_size<len(data) and target.stat().st_size<=5000 and p.read_bytes()==data
    with Image.open(target) as im: im.load(); assert im.format=='PNG'
    with pytest.raises(InvalidInputError): compress_image(p,target_kb=0)

def texts(path):
    with pdf.open(path) as d: return [p.get_text().strip() for p in d]

def test_pdf_page_operations(document):
    original=document.read_bytes()
    assert texts(merge_pdfs([document,document]))==texts(document)*2
    assert texts(organize_pdf(document,'extract',{'pages':'3,1'})[0])==['SECRET_PAGE_3','SECRET_PAGE_1']
    assert texts(organize_pdf(document,'reorder',{'pages':'4,3,2,1'})[0])==texts(document)[::-1]
    parts=organize_pdf(document,'split',{'groups':'1,3;2','remaining':True}); assert [texts(x) for x in parts]==[['SECRET_PAGE_1','SECRET_PAGE_3'],['SECRET_PAGE_2'],['SECRET_PAGE_4']]
    assert len(organize_pdf(document,'split',{'every_page':True}))==4
    assert original==document.read_bytes()

@pytest.mark.parametrize('value',['','0','5','2-1','1,1','1,1-3','1,','a'])
def test_invalid_page_selections(value):
    with pytest.raises(InvalidInputError): page_list(value,4)

def test_pdf_limits_and_invalid_options(document):
    with pytest.raises(SafetyLimitError): merge_pdfs([document,document],Settings(max_pdf_pages=4))
    for op,opts in [('reorder',{'pages':'1'}),('split',{'groups':'1,2;2,3'})]:
        with pytest.raises(InvalidInputError): organize_pdf(document,op,opts)
    assert list(document.parent.glob('*.pdf'))==[document]



def test_pdf_redaction_destroys_underlying_content(tmp_path):
    p=tmp_path/'private.pdf'
    with pdf.open() as d:
        page=d.new_page(width=100,height=100); page.insert_text((10,20),'SECRET'); page.draw_rect(pdf.Rect(0,0,50,50),fill=(1,0,0)); page.insert_text((10,30),'HIDDEN'); page.add_text_annot((10,10),'PRIVATE_ANNOTATION')
        # Add original embedded image containing sensitive red pixels, under the black area.
        with BytesIO() as b:
            Image.new('RGB',(10,10),'red').save(b,format='PNG'); page.insert_image(pdf.Rect(5,5,35,35),stream=b.getvalue())
        d.embfile_add('secret.txt',b'SECRET_ATTACHMENT'); d.set_metadata({'author':'PRIVATE_AUTHOR'}); d.save(p)
    original=p.read_bytes(); out=raster_copy(p,'pdf_redact',{'redact':True,'rect':(0,0,50,50)},Settings(pdf_dpi=72))
    with pdf.open(out) as d:
        page=d[0]; assert not page.get_text().strip() and not list(page.annots() or []) and not page.get_links() and not d.embfile_names()
        assert not d.metadata['author'] and len(page.get_images())==1
        raw=d.extract_image(page.get_images()[0][0])['image']
        with Image.open(BytesIO(raw)) as im: assert im.crop((0,0,50,50)).getextrema()==((0,0),(0,0),(0,0))
        streams=b' '.join(d.xref_stream(x) or b'' for x in range(1,d.xref_length()) if d.xref_is_stream(x))
        assert all(secret not in streams+out.read_bytes() for secret in (b'SECRET',b'HIDDEN',b'PRIVATE_AUTHOR',b'PRIVATE_ANNOTATION'))
    assert p.read_bytes()==original

def test_clean_pdf_and_compression(tmp_path,document):
    cleaned=raster_copy(document,'clean_pdf',settings=Settings(pdf_dpi=72))
    with pdf.open(cleaned) as d: assert not d.metadata['author'] and not any(p.get_text() for p in d)
    source=tmp_path/'big.pdf'
    with pdf.open() as d,BytesIO() as data:
        Image.effect_noise((1200,1200),100).convert('RGB').save(data,format='PNG'); p=d.new_page(width=300,height=300); p.insert_image(p.rect,stream=data.getvalue()); d.save(source)
    out=raster_copy(source,'pdf_compress',settings=Settings(pdf_dpi=72,image_quality=20)); assert out.stat().st_size<source.stat().st_size
    with pytest.raises(OutputError): raster_copy(document,'pdf_compress')
    with pytest.raises(SafetyLimitError): raster_copy(document,'clean_pdf',settings=Settings(max_total_pdf_pixels=500))

def test_password_protect_unlock(document):
    original=document.read_bytes(); locked=password_pdf(document,'protect_pdf','StrongPass123')
    with pdf.open(locked) as d: assert d.needs_pass and not d.authenticate('incorrect') and d.authenticate('StrongPass123')
    with pytest.raises(InvalidInputError): password_pdf(locked,'unlock_pdf','incorrect')
    with pytest.raises(InvalidInputError): password_pdf(document,'protect_pdf','short')
    unlocked=password_pdf(locked,'unlock_pdf','StrongPass123'); assert texts(unlocked)==texts(document) and original==document.read_bytes()

def test_unlock_copy_permission(document,tmp_path):
    restricted=tmp_path/'restricted.pdf'
    with pdf.open(document) as d: d.save(restricted,encryption=pdf.PDF_ENCRYPT_AES_256,user_pw='userpass',owner_pw='ownerpass',permissions=0)
    with pytest.raises(InvalidInputError): password_pdf(restricted,'unlock_pdf','userpass')
    assert texts(password_pdf(restricted,'unlock_pdf','ownerpass'))==texts(document)

def test_preview_cache(image,monkeypatch):
    import localshift_py.core.preview as m
    decode=Mock(wraps=m.read_edit_image); monkeypatch.setattr(m,'read_edit_image',decode)
    cache=PreviewCache(); a,b=cache.render(image,'image_redact',{'redact':True,'rect':(0,0,50,100)}); c,d=cache.render(image,'image_redact',{'redact':True,'rect':(50,0,50,100)})
    assert a==c and b!=d and decode.call_count==1
    with Image.open(BytesIO(b)) as result: assert result.size==(120,80)
    Image.new('RGB',(30,30)).save(image); cache.render(image,'image_redact',{'redact':True,'rect':(0,0,50,100)}); assert decode.call_count==2; cache.clear()


def test_offline_ocr_mock_image_and_mixed_pdf(image,document,tmp_path):
    recognizer=Mock(return_value='Recognized scan')
    out=recognize_file(image,recognizer); assert 'Recognized scan' in out.read_text()
    with Image.open(BytesIO(recognizer.call_args.args[0])) as im: assert im.format=='PNG'
    mixed=tmp_path/'mixed.pdf'
    with pdf.open(document) as d: d.new_page(width=100,height=100); d.save(mixed)
    recognizer.reset_mock(); out=recognize_file(mixed,recognizer,scanned_only=True)
    assert 'SECRET_PAGE_1' in out.read_text() and 'Page 5\nRecognized scan' in out.read_text() and recognizer.call_count==1
    with pytest.raises(ConversionError): recognize_file(image,None)
    with pytest.raises(OutputError): recognize_file(image,lambda _: '')

def test_dispatch_all_new_groups(image,document):
    for group in ('compress','organize','protect'): assert operations(group)
    result=run_jobs([image],'image_redact',Settings(),options={'redact':True,'rect':(0,0,50,50)})[0]; assert result.success and result.outputs
    result=run_jobs([document],'ocr',Settings(),recognize=lambda _: 'OCR text')[0]; assert result.success
    assert not run_jobs([document],'unlock_pdf',Settings(),options={'password':'not logged'})[0].success

@pytest.mark.parametrize('visible,minimized,inside,expected',[(True,False,True,True),(True,False,False,False),(False,False,True,False),(True,True,True,False)])
def test_workspace_guard(visible,minimized,inside,expected):
    from localshift_py.ui.workspace.guard import blocks_wheel
    w=Mock(); w.isVisible.return_value=visible; w.isMinimized.return_value=minimized; w.rect.return_value.contains.return_value=inside
    assert blocks_wheel(w,(10,10),Mock(return_value=True)) is expected
    assert not blocks_wheel(None,(10,10))
    if visible and not minimized: w.mapFromGlobal.assert_called_once_with((10,10))


def test_split_rollback(document,monkeypatch):
    import localshift_py.core.pdf_advanced as module
    original=module.save_document; count=0
    def fail(*args,**kwargs):
        nonlocal count
        count+=1
        if count==2: raise OutputError('simulated second output failure')
        return original(*args,**kwargs)
    monkeypatch.setattr(module,'save_document',fail)
    existing=document.with_name('source-split-1.pdf'); existing.write_bytes(b'existing')
    with pytest.raises(OutputError): organize_pdf(document,'split',{'every_page':True})
    assert set(document.parent.glob('*.pdf'))=={document,existing} and existing.read_bytes()==b'existing'


def test_redaction_rotated_page(document):
    rotated=document.with_name('rotated-fixture.pdf')
    with pdf.open(document) as d:
        d[0].set_rotation(90)
        d.save(rotated)
    out=raster_copy(rotated,'pdf_redact',{'redact':True,'rect':(0,0,50,50)},Settings(pdf_dpi=72))
    with pdf.open(out) as d:
        page=d[0]; assert (page.rect.width,page.rect.height)==(160,200) and page.rotation==0
        raw=d.extract_image(page.get_images()[0][0])['image']
        with Image.open(BytesIO(raw)) as im: assert im.crop((0,0,80,100)).getextrema()==((0,0),(0,0),(0,0))


@pytest.mark.parametrize('op,opts',[
    ('compress_image',{}),('target',{'target_kb':5}),('clean_image',{}),('image_redact',{'redact':True,'rect':(0,0,50,50)}),('ocr',{})])
def test_image_dispatch(image,op,opts):
    if op in ('compress_image','target'):
        with Image.open(image) as im: im.load(); im.save(image,compress_level=0)
    job=run_jobs([image],op,Settings(),options=opts,recognize=lambda _: 'OCR test')[0]
    assert job.success and job.outputs and all(p.is_file() for p in job.outputs)


@pytest.mark.parametrize('op,opts',[
    ('merge',{}),('split',{'every_page':True}),('extract',{'pages':'2'}),('reorder',{'pages':'4,3,2,1'}),('protect_pdf',{'password':'LongPassword'}),('pdf_redact',{'redact':True,'rect':(0,0,50,50)}),('clean_pdf',{})])
def test_pdf_dispatch(document,op,opts):
    job=run_jobs([document],op,Settings(),options=opts)[0]
    assert job.success and job.outputs and all(p.is_file() for p in job.outputs),job.text


def test_workspace_guard_appkit_style_multi_monitor_fixture():
    """AppKit native points are test input only: Qt supplies Qt global coordinates.

    Simulate primary (0,0,1440,900), left (-1280,0,1280,800), and above
    (0,900,1920,1080) in AppKit's bottom-left coordinates. Qt global Y is
    relative to the primary screen's top edge, not the entire desktop height.
    """
    from localshift_py.ui.workspace.guard import blocks_wheel
    primary_top=900
    w=Mock(); w.isVisible.return_value=True; w.isMinimized.return_value=False
    def check_window(origin, size, cases):
        w.mapFromGlobal.side_effect=lambda p:(p[0]-origin[0],p[1]-origin[1])
        w.rect.return_value.contains.side_effect=lambda p:0<=p[0]<size[0] and 0<=p[1]<size[1]
        for native, expected in cases:
            # Stand-in for QCursor.pos() on macOS, NOT a production transform.
            qt_point=(native[0],primary_top-native[1])
            assert blocks_wheel(w,qt_point,Mock(return_value=True)) is expected
    check_window((-1100,180),(800,500),[((-900,500),True),((100,500),False),((-900,800),False),((-900,1000),False)])
    check_window((100,-800),(900,600),[((200,1500),True),((200,500),False),((-800,1500),False),((200,1900),False)])


@pytest.mark.parametrize('op',['crop','resize','image_rotate','flip'])
def test_removed_image_operations_rejected(image,op):
    from localshift_py.core.errors import UnsupportedFormatError
    original=image.read_bytes()
    assert not operations('edit')
    with pytest.raises(UnsupportedFormatError):
        run_jobs([image],op,Settings())
    with pytest.raises(InvalidInputError):
        edit_image(image,op)
    with pytest.raises(InvalidInputError):
        PreviewCache().render(image,op,{})
    with Image.open(image) as im, pytest.raises(InvalidInputError):
        transform(im,op,{},Settings())
    assert image.read_bytes()==original
    assert list(image.parent.glob('*.png'))==[image]


@pytest.mark.parametrize('op',['watermark','pdf_rotate'])
def test_removed_pdf_operations_rejected(document,op):
    from localshift_py.core.errors import UnsupportedFormatError
    from localshift_py.core import pdf_advanced

    original=document.read_bytes()
    assert op not in dict(operations('organize'))
    assert not hasattr(pdf_advanced,'apply_watermark')
    assert not hasattr(pdf_advanced,'rotation_map')

    with pytest.raises(UnsupportedFormatError):
        run_jobs([document],op,Settings())

    with pytest.raises(InvalidInputError):
        organize_pdf(document,op)

    with pytest.raises(InvalidInputError):
        PreviewCache().render(document,op,{})

    assert document.read_bytes()==original
    assert list(document.parent.glob('*.pdf'))==[document]


def test_split_preview_preserved(document):
    before,after=PreviewCache().render(
        document,'split',{'preview_page':1}
    )
    assert before==after
    assert list(document.parent.glob('*.pdf'))==[document]
