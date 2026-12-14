"""Real Windows icons for the boxes: large, and without the shortcut arrow.

A .lnk file is only a pointer, and Windows draws it with a little arrow.  The
boxes want the icon of the program the shortcut points at, at the size they
draw it, so we resolve the shortcut and ask the shell for the image of the
target.  Shell items (This PC, the Recycle Bin) have no file at all, so they
are asked for by their parsing name.
"""
import ctypes
import os
from ctypes import wintypes as w

ole32 = ctypes.WinDLL("ole32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

CLSID_ShellLink = "{00021401-0000-0000-C000-000000000046}"
IID_IShellLinkW = "{000214F9-0000-0000-C000-000000000046}"
IID_IPersistFile = "{0000010B-0000-0000-C000-000000000046}"
IID_IShellItemImageFactory = "{bcc18b79-ba16-442f-80c4-8a59c30c463b}"

SIIGBF_RESIZETOFIT = 0x00
SIIGBF_BIGGERSIZEOK = 0x01

SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000
SHGFI_PIDL = 0x000000008

DIB_RGB_COLORS = 0
BI_RGB = 0


class GUID(ctypes.Structure):
    _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_text(cls, text):
        text = text.strip("{}")
        parts = text.split("-")
        guid = cls()
        guid.Data1 = int(parts[0], 16)
        guid.Data2 = int(parts[1], 16)
        guid.Data3 = int(parts[2], 16)
        raw = bytes.fromhex(parts[3] + parts[4])
        for index, value in enumerate(raw):
            guid.Data4[index] = value
        return guid


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", ctypes.c_long),
                ("biHeight", ctypes.c_long), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD),
                ("biSizeImage", w.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", w.DWORD),
                ("biClrImportant", w.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", w.DWORD * 3)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD]
gdi32.CreateDIBSection.restype = ctypes.c_void_p
user32.GetDC.argtypes = [w.HWND]
user32.GetDC.restype = ctypes.c_void_p
user32.ReleaseDC.argtypes = [w.HWND, ctypes.c_void_p]
user32.DrawIconEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                              ctypes.c_int, ctypes.c_int, w.UINT, w.HANDLE, w.UINT]
user32.DestroyIcon.argtypes = [ctypes.c_void_p]

shell32.SHCreateItemFromParsingName.argtypes = [w.LPCWSTR, ctypes.c_void_p,
                                                ctypes.POINTER(GUID),
                                                ctypes.POINTER(ctypes.c_void_p)]
shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
ole32.CoInitialize(None)


def _vtable_call(pointer, index, restype, *argtypes):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(restype, *argtypes)
    return prototype(table[index])


def resolve_shortcut(path):
    """Return what a .lnk points at, so we can show the target's own icon."""
    pointer = ctypes.c_void_p()
    clsid = GUID.from_text(CLSID_ShellLink)
    iid_link = GUID.from_text(IID_IShellLinkW)
    try:
        if ole32.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                  ctypes.byref(iid_link),
                                  ctypes.byref(pointer)) != 0:
            return None
        query = _vtable_call(pointer, 0, ctypes.c_long, ctypes.c_void_p,
                             ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        iid_persist = GUID.from_text(IID_IPersistFile)
        persist = ctypes.c_void_p()
        if query(pointer, ctypes.byref(iid_persist), ctypes.byref(persist)) != 0:
            return None
        file_load = _vtable_call(persist, 5, ctypes.c_long, ctypes.c_void_p,
                                 w.LPCWSTR, w.DWORD)
        if file_load(persist, str(path), 0) != 0:
            return None
        get_path = _vtable_call(pointer, 3, ctypes.c_long, ctypes.c_void_p,
                                ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p,
                                w.DWORD)
        buffer = ctypes.create_unicode_buffer(1024)
        if get_path(pointer, buffer, 1024, None, 0) == 0 and buffer.value:
            return buffer.value
    except Exception:
        return None
    return None


def _release_com(pointer):
    if not pointer:
        return
    try:
        release = _vtable_call(pointer, 2, ctypes.c_ulong, ctypes.c_void_p)
        release(pointer)
    except Exception:
        pass


def shortcut_icon_location(path):
    """Return (icon_file, index) stored in a .lnk, or (None, 0).

    Windows shortcuts can carry their own icon (our Desktop Switch .lnk uses
    a custom .ico).  The box must honour that instead of always falling back
    to the icon of the executable the link points at.
    """
    pointer = ctypes.c_void_p()
    persist = ctypes.c_void_p()
    clsid = GUID.from_text(CLSID_ShellLink)
    iid_link = GUID.from_text(IID_IShellLinkW)
    iid_persist = GUID.from_text(IID_IPersistFile)
    try:
        if ole32.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                  ctypes.byref(iid_link),
                                  ctypes.byref(pointer)) != 0:
            return None, 0
        query = _vtable_call(pointer, 0, ctypes.c_long, ctypes.c_void_p,
                             ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        if query(pointer, ctypes.byref(iid_persist), ctypes.byref(persist)) != 0:
            return None, 0
        file_load = _vtable_call(persist, 5, ctypes.c_long, ctypes.c_void_p,
                                 w.LPCWSTR, w.DWORD)
        if file_load(persist, str(path), 0) != 0:
            return None, 0
        # IShellLinkW::GetIconLocation is vtable slot 16.
        get_icon = _vtable_call(pointer, 16, ctypes.c_long, ctypes.c_void_p,
                                ctypes.c_wchar_p, ctypes.c_int,
                                ctypes.POINTER(ctypes.c_int))
        buffer = ctypes.create_unicode_buffer(1024)
        index = ctypes.c_int(0)
        if get_icon(pointer, buffer, 1024, ctypes.byref(index)) == 0 and buffer.value:
            return buffer.value, int(index.value)
    except Exception:
        return None, 0
    finally:
        _release_com(persist)
        _release_com(pointer)
    return None, 0


class BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long),
                ("bmHeight", ctypes.c_long), ("bmWidthBytes", ctypes.c_long),
                ("bmPlanes", w.WORD), ("bmBitsPixel", w.WORD),
                ("bmBits", ctypes.c_void_p)]


gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
gdi32.GetObjectW.restype = ctypes.c_int


def _bitmap_to_image(handle):
    """Turn an HBITMAP from the shell into a PIL image."""
    from PIL import Image
    bitmap = BITMAP()
    if not gdi32.GetObjectW(handle, ctypes.sizeof(BITMAP), ctypes.byref(bitmap)):
        return None
    width = int(bitmap.bmWidth)
    height = abs(int(bitmap.bmHeight))
    if not width or not height or not bitmap.bmBits:
        return None
    raw = ctypes.string_at(bitmap.bmBits, width * height * 4)
    image = Image.frombuffer("RGBA", (width, height), raw, "raw", "BGRA", 0, 1)
    if bitmap.bmHeight > 0:
        image = image.transpose(Image.FLIP_TOP_BOTTOM)
    if image.getchannel("A").getextrema()[1] == 0:
        image = image.convert("RGB").convert("RGBA")
    return image


def shell_image(parsing_name, size):
    """A big icon for a file, a shortcut or a shell item."""
    from PIL import Image
    pointer = ctypes.c_void_p()
    iid = GUID.from_text(IID_IShellItemImageFactory)
    try:
        if shell32.SHCreateItemFromParsingName(str(parsing_name), None,
                                               ctypes.byref(iid),
                                               ctypes.byref(pointer)) != 0:
            return None
        get_image = _vtable_call(pointer, 3, ctypes.c_long, ctypes.c_void_p,
                                 SIZE, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
        handle = ctypes.c_void_p()
        requested = SIZE(int(size), int(size))
        if get_image(pointer, requested, SIIGBF_RESIZETOFIT,
                     ctypes.byref(handle)) != 0 or not handle:
            return None
        try:
            image = _bitmap_to_image(handle)
        finally:
            gdi32.DeleteObject(handle)
        if image is None:
            return None
        return image.resize((int(size), int(size)), Image.LANCZOS)
    except Exception:
        return None
    finally:
        if pointer:
            release = _vtable_call(pointer, 2, ctypes.c_ulong, ctypes.c_void_p)
            try:
                release(pointer)
            except Exception:
                pass


def small_icon(path, size):
    """Fallback: the old SHGetFileInfo icon."""
    from PIL import Image
    class SHFILEINFOW(ctypes.Structure):
        _fields_ = [("hIcon", w.HANDLE), ("iIcon", ctypes.c_int),
                    ("dwAttributes", w.DWORD), ("szDisplayName", w.WCHAR * 260),
                    ("szTypeName", w.WCHAR * 80)]
    info = SHFILEINFOW()
    if not shell32.SHGetFileInfoW(str(path), 0, ctypes.byref(info),
                                  ctypes.sizeof(info), SHGFI_ICON | SHGFI_LARGEICON):
        return None
    if not info.hIcon:
        return None
    try:
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = int(size)
        bmi.bmiHeader.biHeight = -int(size)
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bits = ctypes.c_void_p()
        bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(bmi), 0,
                                        ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(memory, bitmap)
        try:
            user32.DrawIconEx(memory, 0, 0, info.hIcon, int(size), int(size),
                              0, None, 3)
            raw = ctypes.string_at(bits, int(size) * int(size) * 4)
        finally:
            gdi32.SelectObject(memory, old)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)
        image = Image.frombuffer("RGBA", (int(size), int(size)), raw,
                                 "raw", "BGRA", 0, 1)
        if image.getchannel("A").getextrema()[1] == 0:
            image = image.convert("RGB").convert("RGBA")
        return image
    finally:
        user32.DestroyIcon(info.hIcon)


SHELL_ITEMS = {
    "::recycle": "::{645FF040-5081-101B-9F08-00AA002F954E}",
    "::computer": "::{20D04FE0-3AEA-1069-A2D8-08002B30309D}",
    "::network": "::{F02C1A0D-BE21-4350-88B0-7367FC96EF3C}",
    "::control": "::{26EE0668-A00A-44D7-9371-BEB064C98683}",
}

SHELL_TARGETS = {
    "::recycle": "shell:RecycleBinFolder",
    "::computer": "shell:MyComputerFolder",
    "::network": "shell:NetworkPlacesFolder",
    "::control": "shell:ControlPanelFolder",
}


def image_for(path, size):
    """Best icon for a file/shortcut/shell item, without the arrow overlay."""
    import pathlib
    text = str(path)
    if text in SHELL_ITEMS:
        return shell_image(SHELL_ITEMS[text], size)
    file_path = pathlib.Path(text)
    source = file_path
    if file_path.suffix.lower() == ".lnk":
        # A custom icon set on the shortcut wins over the target's icon.
        # We only honour .ico here: system DLL/exe icon indices need
        # ExtractIconEx and must keep the old target-based behaviour.
        icon_file, _index = shortcut_icon_location(file_path)
        if icon_file and icon_file.lower().endswith(".ico"):
            icon_path = pathlib.Path(os.path.expandvars(icon_file))
            if icon_path.is_file():
                source = icon_path
        if source == file_path:
            target = resolve_shortcut(file_path)
            if target and pathlib.Path(os.path.expandvars(target)).exists():
                source = pathlib.Path(os.path.expandvars(target))
    image = shell_image(str(source), size)
    if image is None:
        image = small_icon(str(file_path), size)
    return image
