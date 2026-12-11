"""DeviceDesk in sottofondo: avvio con Windows, icona vicino all'orologio e notifiche."""

import logging
import os
import sys

NOME_RUN = "DeviceDesk"
CHIAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
ARG_SFONDO = "--sfondo"


# --------------------------------------------------------------------------- avvio con Windows
def comando_avvio():
    """Comando che Windows esegue all'accesso: parte nascosto, solo con l'icona vicino all'orologio."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {ARG_SFONDO}'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    script = os.path.abspath(sys.argv[0])
    return f'"{pyw}" "{script}" {ARG_SFONDO}'


def avvio_attivo():
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHIAVE_RUN) as k:
            valore, _ = winreg.QueryValueEx(k, NOME_RUN)
            return bool(valore)
    except OSError:
        return False


def imposta_avvio(attivo):
    if os.name != "nt":
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CHIAVE_RUN) as k:
        if attivo:
            winreg.SetValueEx(k, NOME_RUN, 0, winreg.REG_SZ, comando_avvio())
        else:
            try:
                winreg.DeleteValue(k, NOME_RUN)
            except OSError:
                pass


def avviato_in_sfondo():
    return ARG_SFONDO in sys.argv


# --------------------------------------------------------------------------- icona vicino all'orologio
class Icona:
    """Icona nell'area di notifica. Le voci di menu richiamano funzioni nel thread della finestra (via esegui)."""

    def __init__(self, percorso_icona, esegui, apri, sincronizza, esci):
        self.icona = None
        try:
            import pystray
            from PIL import Image
        except Exception:
            logging.info("pystray non disponibile: niente icona vicino all'orologio")
            return
        try:
            img = Image.open(percorso_icona) if percorso_icona and os.path.exists(percorso_icona) else \
                Image.new("RGB", (64, 64), "#4b5cf0")
            menu = pystray.Menu(
                pystray.MenuItem("Apri DeviceDesk", lambda: esegui(apri), default=True),
                pystray.MenuItem("Sincronizza ora", lambda: esegui(sincronizza)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Esci", lambda: esegui(esci)))
            self.icona = pystray.Icon("DeviceDesk", img, "DeviceDesk", menu)
            self.icona.run_detached()
        except Exception:
            logging.exception("icona area di notifica")
            self.icona = None

    @property
    def attiva(self):
        return self.icona is not None

    def notifica(self, titolo, testo):
        if not self.icona:
            return False
        try:
            self.icona.notify(testo, titolo)
            return True
        except Exception:
            logging.debug("notifica", exc_info=True)
            return False

    def chiudi(self):
        if self.icona:
            try:
                self.icona.stop()
            except Exception:
                pass
            self.icona = None


# --------------------------------------------------------------------------- una sola copia aperta
PORTA = 47653
_server = None


def istanza_unica(mostra):
    """Se DeviceDesk è già aperto (es. partito con Windows) e lo riapri, la nuova copia chiede alla prima di
    mostrarsi e si chiude. Restituisce False se un'altra copia era già aperta."""
    import socket
    global _server
    try:
        with socket.create_connection(("127.0.0.1", PORTA), timeout=0.5) as c:
            c.sendall(b"mostra")
        os._exit(0)
    except OSError:
        pass
    try:
        _server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _server.bind(("127.0.0.1", PORTA))
        _server.listen(2)
    except OSError:
        _server = None
        return True

    def ascolta():
        while _server:
            try:
                conn, _ = _server.accept()
                with conn:
                    if conn.recv(16).startswith(b"mostra"):
                        mostra()
            except OSError:
                return
    import threading
    threading.Thread(target=ascolta, daemon=True).start()
    return True


def chiudi_istanza():
    global _server
    if _server:
        try:
            _server.close()
        except OSError:
            pass
        _server = None
