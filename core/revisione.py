"""Revisione dei file da controllare: elenco, eliminazione nel Cestino e «tieni»."""

import json
import os
import shutil

from . import organizer

GRUPPI = [("Doppioni_esatti", "Doppioni"), ("Foto_simili", "Foto simili"),
          ("Video_brevi", "Video brevi"), ("LivePhoto_video", "Live Photo")]


def elenco(destinazione, gruppo):
    """File di un gruppo in _DA_CONTROLLARE, con la versione tenuta (se nota)."""
    cartella = os.path.join(destinazione, organizer.CARTELLA_CONTROLLO, gruppo)
    try:
        with open(os.path.join(destinazione, organizer.ABBINAMENTI), encoding="utf-8") as f:
            abb = json.load(f)
    except Exception:
        abb = {}
    out = []
    if os.path.isdir(cartella):
        for n in sorted(os.listdir(cartella)):
            p = os.path.join(cartella, n)
            tipo = organizer.tipo_file(n)
            if not tipo or not os.path.isfile(p):
                continue
            orig = abb.get(p)
            out.append({"path": p, "nome": n, "tipo": tipo, "dim": os.path.getsize(p),
                        "originale": orig if orig and os.path.exists(orig) else None})
    return out


def conteggi(destinazione):
    return {g: len(elenco(destinazione, g)) for g, _ in GRUPPI}


def nel_cestino(percorsi):
    """Sposta i file nel Cestino di Windows (recuperabili). Restituisce quanti ci sono finiti."""
    percorsi = [p for p in percorsi if os.path.exists(p)]
    if not percorsi:
        return 0
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
        FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
        op = SHFILEOPSTRUCTW(None, FO_DELETE, "\0".join(percorsi) + "\0\0", None,
                             FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, False, None, None)
        ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    else:  # fuori da Windows (test): cartella "Cestino" accanto
        for p in percorsi:
            cestino = os.path.join(os.path.dirname(os.path.dirname(p)), "_Cestino")
            os.makedirs(cestino, exist_ok=True)
            shutil.move(p, organizer.nome_libero(cestino, os.path.basename(p)))
    return sum(1 for p in percorsi if not os.path.exists(p))


def tieni(destinazione, percorsi):
    """Rimette i file nel catalogo normale (Foto/anno/mese)."""
    n = 0
    for p in percorsi:
        if not os.path.exists(p):
            continue
        d = organizer.data_scatto(p, organizer.tipo_file(p) or "foto")
        cartella = os.path.join(destinazione, "Foto", str(d.year), organizer.MESI[d.month - 1])
        os.makedirs(cartella, exist_ok=True)
        shutil.move(p, organizer.nome_libero(cartella, os.path.basename(p)))
        n += 1
    return n
