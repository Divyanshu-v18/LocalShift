"""Pure batch dispatcher with per-file results and injected local-path checks."""
from dataclasses import dataclass
from pathlib import Path
from .formats import capabilities, IMAGE_FORMATS
from .workspace_convert import convert_image
from .pdf_tools import images_to_pdf, pdf_to_pictures
from .info import inspect_file, export_report
from .errors import InvalidInputError, UnsupportedFormatError, friendly_error
from .edit import edit_image
from .compress import compress_image
from .pdf_advanced import merge_pdfs, organize_pdf, raster_copy
from .protect import password_pdf
from .ocr import recognize_file
from .windows_paths import selection_key, source_key

ADVANCED = {
    'compress': (('compress_image','Compress image'),('target','Set image file size'),('pdf_compress','Compress PDF')),
    'organize': (('merge','Merge PDFs'),('split','Split PDF'),('extract','Extract PDF pages'),('reorder','Reorder PDF pages')),
    'protect': (('protect_pdf','Password protect PDF'),('unlock_pdf','Unlock PDF'),('pdf_redact','Redact PDF'),('image_redact','Redact image'),('clean_image','Remove image metadata'),('clean_pdf','Remove PDF metadata')),
}
PDF_OPS = {'pdf_compress','merge','split','extract','reorder','protect_pdf','unlock_pdf','pdf_redact','clean_pdf'}


@dataclass(frozen=True)
class JobResult:
    name: str
    text: str
    outputs: tuple[Path, ...] = ()
    success: bool = True
    sources: tuple[Path, ...] = ()


def operations(group):
    caps = capabilities()
    if group == 'convert':
        return tuple((fmt, 'Convert to '+fmt) for fmt in
                     ('JPG','JPEG','PNG','HEIC','HEIF','GIF','SVG','WEBP','AVIF','TIFF','BMP') if caps[fmt].can_write)
    if group == 'pdf':
        return (('combined','Images to one PDF'),('separate','Images to separate PDFs'),
                ('pdf:JPG','PDF to JPG'),('pdf:JPEG','PDF to JPEG'),('pdf:PNG','PDF to PNG'))
    if group == 'info':
        return (('info','File information'),('metadata','View metadata'),('ocr','Read text from files'))
    return ADVANCED.get(group,())


def input_kind(operation):
    if operation in ('info','metadata'): return 'any'
    if operation.startswith('pdf:') or operation in PDF_OPS: return 'pdf'
    if operation=='ocr': return 'either'
    return 'image'


def run_jobs(paths, operation, settings, report='VIEW', *, validate_local=lambda path, directory=False: None,
             progress=lambda n: None, options=None, recognize=None):
    options = options or {}
    distinct = {source_key(p): p for p in (Path(p).expanduser().absolute() for p in paths)}
    if not distinct:
        raise InvalidInputError('Choose a file first.')
    if operation not in {op for group in ('convert','pdf','info',*ADVANCED) for op,_ in operations(group)}:
        raise UnsupportedFormatError('This workspace operation is unavailable.')
    if report not in ('VIEW','TXT','PDF'):
        raise ValueError('Unknown report format.')
    grouped = {}
    for path in distinct.values():
        grouped.setdefault(selection_key(path), []).append(path)
    groups = tuple(tuple(group) for group in grouped.values())

    def check(p):
        validate_local(p)
        if operation not in ('info','metadata') or report != 'VIEW':
            validate_local(settings.output_dir or p.parent, directory=True)
    if operation in ('combined','merge'):
        paths = tuple(group[0] for group in groups)
        sources = tuple(distinct.values())
        try:
            for p in paths: validate_local(p)
            validate_local(settings.output_dir or paths[0].parent, directory=True)
            output = (images_to_pdf if operation=='combined' else merge_pdfs)(paths, settings, progress=progress)
            return (JobResult('Images to one PDF' if operation=='combined' else 'Merge PDFs', output.name, (output,), sources=sources),)
        except Exception as exc:
            return (JobResult('Images to one PDF' if operation=='combined' else 'Merge PDFs', friendly_error(exc), success=False, sources=sources),)
    results = []
    for i, sources in enumerate(groups, 1):
        p = sources[0]
        try:
            check(p)
            if operation in ('info','metadata'):
                if report == 'VIEW':
                    results.append(JobResult(p.name, inspect_file(p, operation=='metadata', settings), sources=sources))
                    continue
                outputs = (export_report(p, operation=='metadata', report, settings),)
            elif operation.startswith('pdf:'):
                outputs = tuple(pdf_to_pictures(p,operation.split(':')[1],settings))
            elif operation=='ocr': outputs=(recognize_file(p,recognize,settings),)
            elif operation in ('image_redact','clean_image'): outputs=(edit_image(p,operation,options,settings),)
            elif operation in ('compress_image','target'): outputs=(compress_image(p,settings,options.get('target_kb',500) if operation=='target' else None),)
            elif operation in ('pdf_compress','pdf_redact','clean_pdf'): outputs=(raster_copy(p,operation,options,settings),)
            elif operation in ('split','extract','reorder'): outputs=organize_pdf(p,operation,options,settings)
            elif operation in ('protect_pdf','unlock_pdf'): outputs=(password_pdf(p,operation,options.get('password',''),settings),)
            else: outputs = (convert_image(p, 'PDF' if operation=='separate' else operation, settings),)
            results.append(JobResult(p.name, '\n'.join(x.name for x in outputs), outputs, sources=sources))
        except Exception as exc:
            results.append(JobResult(p.name, friendly_error(exc), success=False, sources=sources))
        finally:
            progress(i)
    return tuple(results)


def summarize_results(paths, results, *, inspection=False):
    """Summarize the current run by source path, never by display name/output count."""
    completed = set()
    failed = set()
    errors = []
    by_key = {source_key(p): p for p in paths}
    for result in results:
        sources = tuple(key for p in result.sources if (key := source_key(p)) in by_key)
        if result.success:
            completed.update(sources)
        else:
            # A startup/worker-wide failure has no source attribution.
            affected = sources or by_key
            failed.update(affected)
            errors.extend(f'{by_key[key].name}: {result.text}' for key in affected)
    completed.difference_update(failed)
    missing = set(by_key)-completed-failed
    if missing:
        failed.update(missing)
        errors.extend(f'{p.name}: No result returned for this file.' for key, p in by_key.items() if key in missing)
    verb = 'inspected' if inspection else 'converted'
    count = len(completed)
    status = f'{count} {verb}, {len(failed)} failed' if failed else f'{count} {"file" if count==1 else "files"} {verb}'
    return status, errors, completed
