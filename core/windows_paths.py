"""Windows path eligibility and identity without reading file contents."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PureWindowsPath
import logging
import re
from secrets import token_hex

from ..storage_paths import is_windows
from .errors import ConversionError, FileAccessError, InvalidInputError, OutputError

log = logging.getLogger(__name__)

_DRIVE_REMOVABLE, _DRIVE_FIXED, _DRIVE_REMOTE, _DRIVE_CDROM, _DRIVE_RAMDISK = range(2, 7)
_DRIVE_SUBSTITUTED = -1
_LOCAL_DRIVES = (_DRIVE_REMOVABLE, _DRIVE_FIXED, _DRIVE_CDROM, _DRIVE_RAMDISK)
_DIRECTORY = 0x10
_DEVICE = 0x40
_REPARSE_POINT = 0x400
# OFFLINE, RECALL_ON_OPEN and RECALL_ON_DATA_ACCESS. UNPINNED alone is not a recall flag.
_RECALL = 0x1000 | 0x40000 | 0x400000
_CLOUD_TAG = 0x9000001A
_CLOUD_TAG_MASK = 0xF000
_MAX_PATH = 259  # The terminating NUL takes the remaining MAX_PATH code unit.
_RESERVED = frozenset(('CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$',
                       *(f'{port}{digit}' for port in ('COM', 'LPT') for digit in '123456789¹²³')))
_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class _Metadata:
    attributes: int
    tag: int = 0
    size: int = 0


def _utf16_length(text):
    return len(text.encode('utf-16-le', errors='surrogatepass')) // 2


def _validate_component(name, error):
    if not name or name.endswith((' ', '.')) or _INVALID_CHARS.search(name):
        raise error('Windows filenames cannot contain invalid characters or end in spaces or dots.')
    if name.split('.', 1)[0].rstrip(' ').upper() in _RESERVED:
        raise error('The filename uses a Windows reserved device name.')
    if _utf16_length(name) > 255:
        raise error('A Windows filename or folder name exceeds 255 UTF-16 code units.')


def validate_output_name(folder, name):
    """Check the complete generated component, including extension and collision suffix."""
    _validate_component(name, OutputError)
    if _utf16_length(str(PureWindowsPath(folder) / name)) > _MAX_PATH:
        raise OutputError('The Windows output path is too long. Choose a shorter save folder or input filename.')


def validate_path(path, *, directory=False, output=False):
    """Inspect each component before traversing it. Do not open the file's data stream."""
    error = OutputError if output else InvalidInputError
    path = PureWindowsPath(path)
    if path.drive.startswith(('\\\\?\\', '\\\\.\\')):
        raise error('Windows device and extended-length paths are unsupported. Use a local drive-letter path.')
    if path.drive.startswith('\\\\'):
        raise error('Windows network shares are unsupported. Choose a file or folder on a local drive.')
    if not path.root or not re.fullmatch(r'[A-Za-z]:', path.drive):
        raise error('Choose an absolute path on a Windows drive.')
    for name in path.parts[1:]:
        if name == '..':
            raise error('Choose a Windows path without parent-directory references.')
        _validate_component(name, error)
    if _utf16_length(str(path)) > _MAX_PATH:
        raise error('The Windows path is too long. Choose a shorter file or folder path.')

    try:
        drive_type = _drive_type(path.anchor)
    except OSError as exc:
        raise FileAccessError('Cannot inspect the Windows drive. Check that it is connected and accessible.') from exc
    if drive_type == _DRIVE_REMOTE:
        raise error('Windows mapped network drives are unsupported. Choose a local drive.')
    if drive_type == _DRIVE_SUBSTITUTED:
        raise error('Substituted Windows drive letters are unsupported. Use the original path.')
    if drive_type not in _LOCAL_DRIVES:
        raise error('The Windows drive is unavailable. Check that it is connected.')
    if output and drive_type == _DRIVE_CDROM:
        raise error('The Windows save folder is on an optical drive. Choose a writable drive.')

    for component in (*reversed(path.parents), path):
        try:
            info = _metadata(component)
        except FileNotFoundError as exc:
            raise error('The file or folder does not exist. Check that the drive is connected.') from exc
        except OSError as exc:
            raise FileAccessError('Cannot inspect the file or folder. Check drive availability and permissions.') from exc
        if info.attributes & _REPARSE_POINT and info.tag & ~_CLOUD_TAG_MASK != _CLOUD_TAG:
            raise error('Windows symbolic links, junctions and unsupported reparse points cannot be used.')
        if info.attributes & _RECALL:
            raise error('This Windows cloud or offline item is not fully available locally. Download it first.')
        is_directory = bool(info.attributes & _DIRECTORY)
        if info.attributes & _DEVICE or (component != path and not is_directory):
            raise error('Choose a regular file or folder on a local Windows drive.')
    if directory is not None and is_directory != directory:
        raise error('Choose an existing Windows folder.' if directory else 'Choose a regular Windows file.')
    return info


def source_key(path):
    """Use the exact spelling for result attribution, even if a Windows file vanishes."""
    return str(path) if is_windows() else path


def selection_key(path):
    """Prefer a reliable Windows volume/file ID. Fall back to exact spelling."""
    if is_windows():
        try:
            validate_path(path)
            identity = _file_id(path)
            if identity is not None:
                return identity
        except (ConversionError, OSError):
            pass  # The actual validation error is reported through the selection or job path.
    return source_key(path)


@lru_cache(maxsize=1)
def _win32():
    from ctypes import POINTER, Structure, WinDLL, c_ubyte, c_uint64
    from ctypes.wintypes import BOOL, DWORD, FILETIME, HANDLE, LPCWSTR, LPVOID, LPWSTR, UINT, WCHAR

    class FindData(Structure):
        _fields_ = [
            ('attributes', DWORD), ('created', FILETIME), ('accessed', FILETIME), ('modified', FILETIME),
            ('size_high', DWORD), ('size_low', DWORD), ('tag', DWORD), ('reserved', DWORD),
            ('filename', WCHAR * 260), ('alternate_filename', WCHAR * 14),
        ]

    class FileId(Structure):
        _fields_ = [('volume_serial', c_uint64), ('identifier', c_ubyte * 16)]

    api = WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)  # System32.
    api.GetDriveTypeW.argtypes, api.GetDriveTypeW.restype = (LPCWSTR,), UINT
    api.QueryDosDeviceW.argtypes, api.QueryDosDeviceW.restype = (LPCWSTR, LPWSTR, DWORD), DWORD
    api.GetFileAttributesW.argtypes, api.GetFileAttributesW.restype = (LPCWSTR,), DWORD
    api.FindFirstFileW.argtypes, api.FindFirstFileW.restype = (LPCWSTR, POINTER(FindData)), HANDLE
    api.FindClose.argtypes, api.FindClose.restype = (HANDLE,), BOOL
    api.CreateFileW.argtypes = (LPCWSTR, DWORD, DWORD, LPVOID, DWORD, DWORD, HANDLE)
    api.CreateFileW.restype = HANDLE
    api.GetFileInformationByHandleEx.argtypes = (HANDLE, DWORD, LPVOID, DWORD)
    api.GetFileInformationByHandleEx.restype = BOOL
    api.SetFileInformationByHandle.argtypes = (HANDLE, DWORD, LPVOID, DWORD)
    api.SetFileInformationByHandle.restype = BOOL
    api.CloseHandle.argtypes, api.CloseHandle.restype = (HANDLE,), BOOL
    return api, FindData, FileId


def _drive_type(anchor):
    from ctypes import WinError, create_unicode_buffer, get_last_error

    api, _, _ = _win32()
    drive_type = api.GetDriveTypeW(anchor)
    if drive_type in _LOCAL_DRIVES:
        target = create_unicode_buffer(32768)
        if not api.QueryDosDeviceW(anchor[:2], target, len(target)):
            raise WinError(get_last_error())
        # A SUBST mount can mask junctions or cloud folders in the drive's real ancestry.
        namespace = r'\\(?:\?\?|DosDevices)\\'
        if re.match(namespace, target.value, re.IGNORECASE) and not re.fullmatch(
                namespace + r'Volume\{[0-9a-f-]+\}\\?', target.value, re.IGNORECASE):
            return _DRIVE_SUBSTITUTED
    return drive_type


def _metadata(path):
    from ctypes import WinError, byref, c_void_p, get_last_error

    api, FindData, _ = _win32()
    if str(path) == path.anchor:
        # FindFirstFileW cannot query a drive root with its trailing backslash.
        attributes = api.GetFileAttributesW(str(path))
        if attributes == 0xFFFFFFFF:
            raise WinError(get_last_error())
        return _Metadata(attributes)
    data = FindData()
    handle = api.FindFirstFileW(str(path), byref(data))
    if handle == c_void_p(-1).value:
        raise WinError(get_last_error())
    api.FindClose(handle)
    return _Metadata(data.attributes, data.tag, (data.size_high << 32) | data.size_low)


def _file_id(path):
    from ctypes import c_void_p

    api, _, _ = _win32()
    # Metadata-only access, share read/write/delete, OPEN_EXISTING, OPEN_REPARSE_POINT | OPEN_NO_RECALL.
    handle = api.CreateFileW(str(path), 0x80, 7, None, 3, 0x00300000, None)
    if handle == c_void_p(-1).value:
        return None
    try:
        return _handle_id(handle)
    finally:
        api.CloseHandle(handle)


def _handle_id(handle):
    from ctypes import byref, sizeof

    api, _, FileId = _win32()
    info = FileId()
    if api.GetFileInformationByHandleEx(handle, 18, byref(info), sizeof(info)):  # FileIdInfo
        if info.volume_serial and any(info.identifier):
            return info.volume_serial, bytes(info.identifier)
    return None


def _publication_id(handle):
    from ctypes import Structure, byref, c_int64, c_uint32, sizeof

    identity = _handle_id(handle)
    if identity is None:
        return None

    class BasicInfo(Structure):
        _fields_ = [('creation', c_int64), ('access', c_int64), ('write', c_int64),
                    ('change', c_int64), ('attributes', c_uint32)]

    api, _, _ = _win32()
    info = BasicInfo()
    if api.GetFileInformationByHandleEx(handle, 0, byref(info), sizeof(info)) and info.creation:
        return (*identity, info.creation)
    return None


def publication_identity(fd):
    """Identify the object behind the open descriptor, without looking up its path."""
    from msvcrt import get_osfhandle

    return _publication_id(get_osfhandle(fd))


def _mark_for_deletion(api, handle):
    from ctypes import WinError, byref, c_ubyte, get_last_error, sizeof

    disposition = c_ubyte(1)  # FILE_DISPOSITION_INFO.DeleteFile
    if not api.SetFileInformationByHandle(handle, 4, byref(disposition), sizeof(disposition)):
        raise WinError(get_last_error())


def create_output_staging(folder, extension):
    """Create staging exclusively and require a token before handing off its path."""
    from ctypes import WinError, c_void_p, get_last_error

    api, _, _ = _win32()
    for _ in range(100):
        name = f'.localshift-{token_hex(4)}{extension}'
        validate_output_name(folder, name)
        path = folder / name
        # DELETE | FILE_READ_ATTRIBUTES, no sharing, CREATE_NEW, FILE_ATTRIBUTE_NORMAL.
        handle = api.CreateFileW(str(path), 0x10080, 0, None, 1, 0x80, None)
        if handle == c_void_p(-1).value:
            code = get_last_error()
            if code in (80, 183):  # File already exists.
                continue
            raise WinError(code)
        identity = None
        try:
            identity = _publication_id(handle)
            if identity is None:
                raise OutputError('Windows could not verify ownership of the staging file. Choose a save folder on a different local drive.')
            return path, identity
        finally:
            try:
                if identity is None:
                    _mark_for_deletion(api, handle)
            except OSError:
                log.warning('Could not remove unverified Windows staging file %s through its creation handle. File retained.',
                            path, exc_info=True)
            finally:
                api.CloseHandle(handle)
    raise OutputError('Could not reserve a unique staging file in the Windows save folder.')


def remove_owned_output(path, identity):
    """Compare and delete using the same handle. Never unlink by pathname."""
    from ctypes import WinError, c_void_p, get_last_error

    if identity is None:
        return
    validate_path(path)
    api, _, _ = _win32()
    # DELETE | FILE_READ_ATTRIBUTES. Deny delete sharing while comparing and marking.
    handle = api.CreateFileW(str(path), 0x10080, 3, None, 3, 0x00300000, None)
    if handle == c_void_p(-1).value:
        raise WinError(get_last_error())
    try:
        observed = _publication_id(handle)
        if observed != identity:
            reason = 'file identity unavailable' if observed is None else 'file identity changed'
            log.warning('Windows cleanup skipped for %s (%s). File retained.', path, reason)
            return
        _mark_for_deletion(api, handle)
    finally:
        api.CloseHandle(handle)


def is_sharing_violation(error):
    return getattr(error, 'winerror', None) in (32, 33)
