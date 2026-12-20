"""PDF passwords: authenticate once, respect copying permissions, no bypass."""
from .converter import _input_path,_destination,_publish,_save_pdf
from .pdf_tools import open_pdf
from .pdf_runtime import require_pymupdf
from .formats import input_format
from .settings import Settings
from .errors import InvalidInputError,OutputError,CorruptFileError,SafetyLimitError


def password_pdf(path,operation,password,settings=None):
    settings=settings or Settings(); source=_input_path(path,settings)
    if input_format(source)!='PDF': raise InvalidInputError('Choose a PDF file.')
    if operation not in ('protect_pdf','unlock_pdf'): raise InvalidInputError('Unknown password operation.')
    if operation=='protect_pdf' and not (8<=len(password)<=32 and all(32<=ord(c)<=126 for c in password)):
        raise InvalidInputError('Use an 8–32 character printable ASCII password.')
    if not password: raise InvalidInputError('Enter an authorized password.')
    pdf = require_pymupdf()
    def write(dest):
        if operation=='protect_pdf':
            with open_pdf(source,settings) as doc:
                try: _save_pdf(doc,dest,encryption=pdf.PDF_ENCRYPT_AES_256,user_pw=password,owner_pw=password,garbage=4,deflate=True)
                except Exception: raise OutputError('Could not encrypt PDF.') from None
                count=doc.page_count
            with pdf.open(str(dest)) as check:
                if not check.needs_pass or not check.authenticate(password) or check.page_count!=count: raise OutputError('PDF encryption verification failed.')
        else:
            with pdf.open(str(source)) as doc:
                if not doc.is_pdf or doc.is_repaired: raise CorruptFileError('Input is not an intact PDF.')
                if not (doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get('encryption')): raise InvalidInputError('Choose an encrypted PDF.')
                auth=doc.authenticate(password)
                if not auth or doc.is_encrypted or (not auth&4 and not doc.permissions&pdf.PDF_PERM_COPY): raise InvalidInputError('Authorized password with copying permission required; use the owner password.')
                if not 1<=doc.page_count<=settings.max_pdf_pages: raise SafetyLimitError('PDF exceeds the page limit.')
                count=doc.page_count
                try: _save_pdf(doc,dest,encryption=pdf.PDF_ENCRYPT_NONE,garbage=4,deflate=True)
                except Exception: raise OutputError('Could not save unlocked PDF.') from None
            with pdf.open(str(dest)) as check:
                if check.needs_pass or check.is_repaired or check.page_count!=count or (check.metadata or {}).get('encryption'): raise OutputError('Unlock verification failed.')
    return _publish(_destination(source,None,settings),source.stem+('-protected' if operation=='protect_pdf' else '-unlocked'),'.pdf',write)
