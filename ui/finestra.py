"""Barra del titolo integrata nell'app (Windows 10/11).

Come funziona: la finestra resta una normale finestra di Windows (con bordi, ombra, angoli arrotondati,
Snap, Win+frecce, ridimensionamento), ma la sua «barra del titolo» viene tolta intercettando il messaggio
WM_NCCALCSIZE: così l'area dell'app arriva fino in cima e la barra la disegniamo noi, con i colori dell'app.
Trascinando la nostra barra si chiede a Windows di spostare la finestra (WM_NCLBUTTONDOWN + HTCAPTION),
quindi trascinamento, Aero Snap e doppio clic funzionano come nelle app native.

Se qualcosa non va (Windows vecchio, errore), si torna alla barra classica di Windows colorata con i
colori dell'app (DWM), senza bloccare il programma.
"""

import logging
import os
import sys

import customtkinter as ctk

from ui import tema
from ui.tema import DIM, LINE, SIDEBAR, TXT, colore, font

WINDOWS = sys.platform == "win32"

if WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = LRESULT
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        _SetLong = user32.SetWindowLongPtrW
        _GetLong = user32.GetWindowLongPtrW
    else:  # pragma: no cover - Windows a 32 bit
        _SetLong = user32.SetWindowLongW
        _GetLong = user32.GetWindowLongW
    _SetLong.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    _SetLong.restype = ctypes.c_void_p
    _GetLong.argtypes = [wintypes.HWND, ctypes.c_int]
    _GetLong.restype = ctypes.c_void_p
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]

    class NCCALCSIZE_PARAMS(ctypes.Structure):
        _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]

GWL_WNDPROC = -4
WM_NCCALCSIZE = 0x0083
WM_NCLBUTTONDOWN = 0x00A1
WM_SYSCOMMAND = 0x0112
HTCAPTION, HTTOP = 2, 12
SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
SWP_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0020  # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED
SM_CYFRAME, SM_CXPADDEDBORDER = 33, 92
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE = 20, 33
DWMWA_BORDER_COLOR, DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR = 34, 35, 36


def _colorref(esadecimale):
    e = esadecimale.lstrip("#")
    r, g, b = int(e[0:2], 16), int(e[2:4], 16), int(e[4:6], 16)
    return r | (g << 8) | (b << 16)


def hwnd_di(finestra):
    """La vera finestra di Windows dietro la finestra Tk (Tk mette il contenuto in una finestra figlia)."""
    finestra.update_idletasks()
    return user32.GetParent(finestra.winfo_id()) or finestra.winfo_id()


def colora_cornice(finestra, barra_classica=False):
    """Bordo, angoli, modalità scura e (con la barra classica) colore della barra di Windows 11."""
    if not WINDOWS:
        return
    try:
        hwnd = hwnd_di(finestra)

        def imposta(attr, valore):
            v = ctypes.c_int(valore)
            dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
        imposta(DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if tema.scuro() else 0)
        imposta(DWMWA_WINDOW_CORNER_PREFERENCE, 2)  # angoli arrotondati
        imposta(DWMWA_BORDER_COLOR, _colorref(colore(LINE)))
        if barra_classica:
            imposta(DWMWA_CAPTION_COLOR, _colorref(colore(SIDEBAR)))
            imposta(DWMWA_TEXT_COLOR, _colorref(colore(TXT)))
    except Exception:
        logging.debug("colora_cornice", exc_info=True)


class CorniceSenzaBarra:
    """Toglie la barra del titolo di Windows mantenendo tutto il resto della finestra."""

    def __init__(self, finestra):
        self.finestra = finestra
        self.hwnd = hwnd_di(finestra)
        self._vecchia = _GetLong(self.hwnd, GWL_WNDPROC)
        self._proc = WNDPROC(self._wndproc)  # va tenuta in vita: Windows la richiama
        _SetLong(self.hwnd, GWL_WNDPROC, ctypes.cast(self._proc, ctypes.c_void_p))
        self.aggiorna()

    def aggiorna(self):
        user32.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_FLAGS)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_NCCALCSIZE and wparam:
                p = ctypes.cast(lparam, ctypes.POINTER(NCCALCSIZE_PARAMS)).contents
                sopra = p.rgrc[0].top
                ris = user32.CallWindowProcW(self._vecchia, hwnd, msg, wparam, lparam)
                # Windows ha tolto bordo sinistro, destro e inferiore (invisibili su Windows 10/11):
                # ripristino solo il bordo in alto, così la barra del titolo sparisce.
                p.rgrc[0].top = sopra
                if user32.IsZoomed(hwnd):
                    # da massimizzata la finestra sborda di qualche pixel fuori dallo schermo
                    p.rgrc[0].top += user32.GetSystemMetrics(SM_CYFRAME) + user32.GetSystemMetrics(SM_CXPADDEDBORDER)
                return ris
        except Exception:
            pass
        return user32.CallWindowProcW(self._vecchia, hwnd, msg, wparam, lparam)

    # azioni della barra
    def trascina(self, bordo_alto=False):
        user32.ReleaseCapture()
        user32.PostMessageW(self.hwnd, WM_NCLBUTTONDOWN, HTTOP if bordo_alto else HTCAPTION, 0)

    def massimizzata(self):
        return bool(user32.IsZoomed(self.hwnd))

    def minimizza(self):
        user32.ShowWindow(self.hwnd, SW_MINIMIZE)

    def massimizza_o_ripristina(self):
        user32.ShowWindow(self.hwnd, SW_RESTORE if self.massimizzata() else SW_MAXIMIZE)


# --------------------------------------------------------------------------- pulsanti della barra
def _font_icone():
    """Segoe Fluent Icons (Windows 11) o Segoe MDL2 Assets (Windows 10)."""
    try:
        import tkinter.font as tkfont
        famiglie = set(tkfont.families())
        for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
            if f in famiglie:
                return f
    except Exception:
        pass
    return None


ICONE = {"min": "", "max": "", "rip": "", "chiudi": ""}
ICONE_TESTO = {"min": "—", "max": "☐", "rip": "❐", "chiudi": "✕"}


class BarraTitolo(ctk.CTkFrame):
    """Striscia in cima alla finestra: zona di trascinamento + pulsanti riduci/ingrandisci/chiudi."""

    ALTEZZA = 38

    def __init__(self, master, app, cornice, chiudi):
        super().__init__(master, height=self.ALTEZZA, fg_color="transparent", corner_radius=0)
        self.app, self.cornice = app, cornice
        self.pack_propagate(False)
        fi = _font_icone()
        icone = ICONE if fi else ICONE_TESTO
        fnt = ctk.CTkFont(family=fi, size=10) if fi else font(12)
        self.pulsanti = {}
        for chiave, cmd, rosso in (("chiudi", chiudi, True), ("max", self.massimizza, False),
                                   ("min", self.minimizza, False)):
            b = ctk.CTkButton(self, text=icone[chiave], width=46, height=self.ALTEZZA, corner_radius=0,
                              fg_color="transparent", hover_color="#c42b1c" if rosso else tema.CARD2,
                              text_color=TXT, font=fnt, command=cmd)
            b.pack(side="right")
            if rosso:
                b.bind("<Enter>", lambda e, b=b: b.configure(text_color="#ffffff"), add="+")
                b.bind("<Leave>", lambda e, b=b: b.configure(text_color=TXT), add="+")
            self.pulsanti[chiave] = b
        self._icone = icone
        self.titolo = ctk.CTkLabel(self, text="", font=font(12), text_color=DIM)
        self.titolo.pack(side="left", padx=14)
        self.zona_trascinamento(self)
        self.zona_trascinamento(self.titolo)
        app.bind("<Configure>", lambda e: self._icona_max(), add="+")

    def zona_trascinamento(self, widget):
        """Rende un widget «afferrabile» per spostare la finestra."""
        widget.bind("<ButtonPress-1>", self._premi, add="+")
        widget.bind("<Double-Button-1>", lambda e: self.massimizza(), add="+")

    def _premi(self, e):
        if self.cornice:
            # i primi 4 pixel in alto servono a ridimensionare dall'alto (come in Windows)
            bordo = e.y_root - self.app.winfo_rooty() < 4 and not self.cornice.massimizzata()
            self.cornice.trascina(bordo_alto=bordo)

    def minimizza(self):
        if self.cornice:
            self.cornice.minimizza()
        else:
            self.app.iconify()

    def massimizza(self):
        if self.cornice:
            self.cornice.massimizza_o_ripristina()
        else:
            self.app.state("normal" if self.app.state() == "zoomed" else "zoomed")
        self.after(50, self._icona_max)

    def _icona_max(self):
        try:
            if self.cornice and self.winfo_exists():
                self.pulsanti["max"].configure(text=self._icone["rip" if self.cornice.massimizzata() else "max"])
        except Exception:
            pass  # finestra in chiusura


def integra(app, chiudi, classica=False):
    """Prova a integrare la barra del titolo. Restituisce la CorniceSenzaBarra oppure None (barra classica)."""
    if not WINDOWS or classica or os.environ.get("DEVICEDESK_BARRA_CLASSICA"):
        colora_cornice(app, barra_classica=True)
        return None
    try:
        cornice = CorniceSenzaBarra(app)
        colora_cornice(app)
        return cornice
    except Exception:
        logging.exception("barra del titolo integrata non disponibile")
        colora_cornice(app, barra_classica=True)
        return None
