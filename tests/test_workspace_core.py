from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
import pytest
from PIL import Image, PngImagePlugin
import pymupdf
from localshift_py.core.settings import Settings
from localshift_py.core.errors import (ConversionError, SafetyLimitError, CorruptFileError,
                                       UnsupportedFormatError, InvalidInputError)
from localshift_py.core.workspace_convert import convert_image
from localshift_py.core.pdf_tools import images_to_pdf, pdf_to_text, pdf_to_pictures
from localshift_py.core.info import inspect_file, export_report
from localshift_py.core.workspace_jobs import run_jobs, operations
from localshift_py.presentation import tray_actions
from localshift_py.preferences import Preferences


@pytest.fixture
def png(tmp_path):
    p=tmp_path/'test.png'; metadata=PngImagePlugin.PngInfo(); metadata.add_text('Comment','private note café')
    with Image.new('RGB',(31,17),'red') as im: im.save(p,pnginfo=metadata)
    return p

@pytest.fixture
def pdf(tmp_path):
    p=tmp_path/'test.pdf'
    with pymupdf.open() as doc:
        for text in ('First page','Second page'):
            page=doc.new_page(width=100,height=200); page.insert_text((10,20),text)
        doc.set_metadata({'title':'Local test title','author':'Private author'}); doc.save(p)
    return p

@pytest.mark.parametrize('target',['JPG','JPEG','PNG','GIF','SVG','WEBP','AVIF','TIFF','BMP','HEIC','HEIF','PDF'])
def test_workspace_image_conversion(png,target):
    from localshift_py.core.formats import capabilities
    if not capabilities()[target].can_write: pytest.skip('Optional workspace codec unavailable')
    original=png.read_bytes(); out=convert_image(png,target); second=convert_image(png,target)
    assert out!=second and out.exists() and second.exists() and png.read_bytes()==original
    if target=='PDF':
        with pymupdf.open(out) as doc: assert doc.page_count==1
    elif target=='SVG': assert 'data:image/png;base64,' in out.read_text()
    else:
        with Image.open(out) as im: im.load(); assert im.size==(31,17) and 'Comment' not in im.info


def test_first_frame_only(tmp_path):
    p=tmp_path/'animated.gif'
    with Image.new('RGB',(20,20),'red') as a, Image.new('RGB',(20,20),'blue') as b:
        a.save(p,save_all=True,append_images=[b],duration=100)
    out=convert_image(p,'PNG')
    with Image.open(out) as im: assert im.getpixel((0,0))==(255,0,0)
    with Image.open(p) as im: assert im.n_frames==2


def test_combined_order_and_collision(png,tmp_path):
    second=tmp_path/'two.png'; Image.new('RGB',(50,20),'blue').save(second)
    count=[]; out=images_to_pdf([second,png],progress=count.append); another=images_to_pdf([png,second])
    assert count==[1,2] and another!=out
    with pymupdf.open(out) as doc:
        assert doc.page_count==2
        assert doc[0].rect.width==37.5 and doc[1].rect.width==23.25


def test_combined_limits_and_rollback(png,tmp_path):
    corrupt=tmp_path/'bad.png'; corrupt.write_bytes(b'not an image')
    with pytest.raises(CorruptFileError): images_to_pdf([png,corrupt])
    with pytest.raises(SafetyLimitError): images_to_pdf([png,png],Settings(max_pdf_pages=1))
    with pytest.raises(SafetyLimitError): images_to_pdf([png,png],Settings(max_total_pdf_pixels=600))
    assert not list(tmp_path.glob('*.pdf')) and not list(tmp_path.glob('.localshift-*'))


def test_pdf_text(pdf):
    before=pdf.read_bytes(); out=pdf_to_text(pdf)
    assert 'First page' in out.read_text() and 'Second page' in out.read_text()
    assert pdf.read_bytes()==before and pdf_to_text(pdf)!=out


def test_pdf_text_blank_and_locked(tmp_path):
    p=tmp_path/'blank.pdf'; locked=tmp_path/'locked.pdf'
    with pymupdf.open() as doc:
        doc.new_page(); doc.save(p); doc.save(locked,encryption=pymupdf.PDF_ENCRYPT_AES_256,owner_pw='owner123',user_pw='secret123')
    with pytest.raises(UnsupportedFormatError,match='OCR'): pdf_to_text(p)
    with pytest.raises(UnsupportedFormatError,match='Unlock'): pdf_to_text(locked)
    assert not list(tmp_path.glob('*.txt'))
    assert 'Locked / encrypted: True' in inspect_file(locked,True)

@pytest.mark.parametrize('target',['JPG','JPEG','PNG'])
def test_pdf_pictures(pdf,target):
    paths=pdf_to_pictures(pdf,target,Settings(pdf_dpi=72))
    assert len(paths)==2
    with Image.open(paths[0]) as im: assert im.size==((200,400) if target=='PNG' else (100,200))


def test_pdf_render_cap_and_limits(tmp_path,pdf):
    p=tmp_path/'large.pdf'
    with pymupdf.open() as doc: doc.new_page(width=4000,height=1000); doc.save(p)
    for fmt,cap in [('PNG',2400),('JPG',3200)]:
        out=pdf_to_pictures(p,fmt,Settings(pdf_dpi=240))[0]
        with Image.open(out) as im: assert max(im.size)<=cap
    with pytest.raises(SafetyLimitError): pdf_to_pictures(pdf,'PNG',Settings(max_total_pdf_pixels=100))
    assert not list(tmp_path.glob('test-page*'))


def test_pdf_render_rollback(pdf,monkeypatch):
    import localshift_py.core.pdf_tools as module
    first=module._write_image
    calls=[]
    def fail(*args):
        calls.append(1)
        if len(calls)==2: raise OSError('simulated error')
        return first(*args)
    monkeypatch.setattr(module,'_write_image',fail)
    existing=pdf.with_name('test-page-1.png'); existing.write_bytes(b'preserve')
    with pytest.raises(ConversionError): pdf_to_pictures(pdf,'PNG')
    assert list(pdf.parent.glob('*.png'))==[existing] and existing.read_bytes()==b'preserve'


def test_file_details_metadata(png,pdf,tmp_path):
    plain=inspect_file(png); meta=inspect_file(png,True)
    assert 'Dimensions: 31 × 17' in plain and 'private note' not in plain and 'private note café' in meta
    assert 'Pages: 2' in inspect_file(pdf) and 'Private author' in inspect_file(pdf,True)
    unknown=tmp_path/'a.txt'; unknown.touch(); assert 'Size: 0 bytes' in inspect_file(unknown)
    with pytest.raises(InvalidInputError): inspect_file(tmp_path)
    link=tmp_path/'link.png'; link.symlink_to(png)
    with pytest.raises(InvalidInputError): inspect_file(link)


def test_reports_and_unicode(png,tmp_path):
    dest=tmp_path/'reports'; dest.mkdir(); settings=Settings(output_dir=dest)
    a=export_report(png,True,'TXT',settings); b=export_report(png,True,'PDF',settings)
    assert a.parent==b.parent==dest and 'private note café' in a.read_text(encoding='utf-8')
    with pymupdf.open(b) as doc: assert 'private note café' in ''.join(p.get_text() for p in doc)
    assert export_report(png,True,'PDF',settings)!=b


def test_report_page_limit(png,monkeypatch):
    import localshift_py.core.info as module
    monkeypatch.setattr(module,'inspect_file',lambda *a:'long metadata line\n'*200)
    with pytest.raises(SafetyLimitError): export_report(png,True,'PDF',Settings(max_pdf_pages=1))
    assert not list(png.parent.glob('*.pdf'))


def test_invalid_and_limits(png,tmp_path):
    fake=tmp_path/'fake.jpg'; fake.write_bytes(png.read_bytes())
    with pytest.raises(CorruptFileError): convert_image(fake,'PNG')
    with pytest.raises(CorruptFileError): inspect_file(fake)
    with pytest.raises(SafetyLimitError): inspect_file(png,settings=Settings(max_image_pixels=10))
    with pytest.raises(SafetyLimitError): convert_image(png,'JPG',Settings(max_input_bytes=1))
    with pytest.raises(SafetyLimitError): inspect_file(png,settings=Settings(max_input_bytes=1))


def test_jobs_and_native_validation(png,tmp_path):
    checks=[]; progress=[]
    def validate(p,directory=False): checks.append((p,directory))
    jobs=run_jobs([png,png],'JPG',Settings(),validate_local=validate,progress=progress.append)
    assert len(jobs)==1 and jobs[0].success and len(jobs[0].outputs)==1 and progress==[1]
    assert checks==[(png,False),(png.parent,True)]
    def deny(*args,**kwargs): raise InvalidInputError('Remote volume')
    denied=run_jobs([png],'combined',Settings(),validate_local=deny)
    assert not denied[0].success and 'Remote volume' in denied[0].text
    report=run_jobs([png],'metadata',Settings(),validate_local=validate)
    assert report[0].success and not report[0].outputs and 'private note' in report[0].text
    assert checks[-1]==(png,False)


def test_tray_open_and_capability_menu():
    callbacks={key:Mock() for key in ('workspace','toggle','folder','settings','log','quit')}
    actions=tray_actions(Preferences(),callbacks); assert actions[0].title=='Open LocalShift'
    actions[0].callback(); callbacks['workspace'].assert_called_once_with()
    assert not operations('edit') and operations('protect')
    from localshift_py.core.formats import capabilities
    assert all(capabilities()[k].can_write for k,_ in operations('convert'))


def test_workspace_core_has_no_gui_or_native_imports():
    import ast
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/'core'
    forbidden={'PySide6','objc','AppKit','Foundation','Quartz','Vision','UserNotifications'}
    for path in root.glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node,ast.Import):
                assert not {a.name.split('.')[0] for a in node.names}&forbidden
            elif isinstance(node,ast.ImportFrom) and node.level==0:
                assert (node.module or '').split('.')[0] not in forbidden


def test_batch_failure_isolated_and_explicit_output(png,tmp_path):
    corrupt=tmp_path/'broken.png'; corrupt.write_bytes(b'broken')
    folder=tmp_path/'output'; folder.mkdir(); progress=[]
    jobs=run_jobs([corrupt,png],'JPG',Settings(output_dir=folder),progress=progress.append)
    assert not jobs[0].success and jobs[1].success and progress==[1,2]
    assert jobs[1].outputs[0].parent==folder and len(list(folder.iterdir()))==1


def test_current_batch_summary_by_source_path(png,tmp_path):
    from localshift_py.core.workspace_jobs import summarize_results,JobResult
    from localshift_py.core.windows_paths import source_key
    sub=tmp_path/'sub'; sub.mkdir(); corrupt=sub/png.name; corrupt.write_bytes(b'bad')
    paths=(png,corrupt)
    results=run_jobs(paths,'JPG',Settings())
    status,errors,completed=summarize_results(paths,results)
    assert status=='1 converted, 1 failed' and completed=={source_key(png)}
    assert len(errors)==1 and errors[0].startswith(corrupt.name+': ')
    assert summarize_results(paths,(JobResult('Workspace','startup failure',success=False),))[:2]==('0 converted, 2 failed',[f'{p.name}: startup failure' for p in paths])
    # Subsequent batch starts fresh; a report stays available as content, not history.
    report=run_jobs([png],'info',Settings())
    assert summarize_results((png,),report,inspection=True)==('1 file inspected',[],{source_key(png)})


def test_combined_and_merge_source_order_and_batch_attribution(png,pdf,tmp_path):
    from localshift_py.core.workspace_jobs import summarize_results
    from localshift_py.core.windows_paths import source_key
    other=tmp_path/'other.png'; Image.new('RGB',(20,40),'blue').save(other)
    paths=(other,png)
    results=run_jobs(paths,'combined',Settings())
    assert summarize_results(paths,results)==('2 files converted',[],{source_key(p) for p in paths})
    with pymupdf.open(results[0].outputs[0]) as doc:
        assert len(doc)==2 and doc[0].rect.width==15 and doc[0].rect.height==30
    second=tmp_path/'second.pdf'
    with pymupdf.open() as doc:
        page=doc.new_page(); page.insert_text((20,30),'Before'); doc.save(second)
    paths=(second,pdf)
    results=run_jobs(paths,'merge',Settings())
    assert summarize_results(paths,results)==('2 files converted',[],{source_key(p) for p in paths})
    with pymupdf.open(results[0].outputs[0]) as doc:
        assert len(doc)==3 and 'Before' in doc[0].get_text() and 'First page' in doc[1].get_text()
    corrupt=tmp_path/'bad.pdf'; corrupt.write_bytes(b'bad')
    paths=(pdf,corrupt); results=run_jobs(paths,'merge',Settings())
    status,errors,completed=summarize_results(paths,results)
    assert status=='0 converted, 2 failed' and not completed and len(errors)==2


def test_pdf_text_not_in_workspace_but_ocr_remains(pdf):
    assert 'text' not in dict(operations('pdf'))
    assert 'ocr' in dict(operations('info'))
    with pytest.raises(UnsupportedFormatError): run_jobs([pdf],'text',Settings())
