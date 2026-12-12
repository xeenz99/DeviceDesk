"""Anteprime delle foto create in background e tenute in memoria."""

import threading

import customtkinter as ctk
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass


VIDEO = {".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv", ".webm"}


def fotogramma_video(path, secondo=1.0):
    """Un fotogramma del video (con OpenCV), oppure None."""
    try:
        import os

        import cv2
        if os.path.splitext(path)[1].lower() not in VIDEO:
            return None
        cap = cv2.VideoCapture(path)
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 30
            n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            cap.set(cv2.CAP_PROP_POS_FRAMES, min(int(fps * secondo), max(0, int(n) - 1)))
            ok, frame = cap.read()
        finally:
            cap.release()
        if not ok:
            return None
        return Image.fromarray(frame[:, :, ::-1])
    except Exception:
        return None


class Miniature:
    def __init__(self, root, massimo=600):
        self.root, self.cache, self.massimo = root, {}, massimo
        self._sem = threading.Semaphore(4)

    def carica(self, path, lato, callback, adatta=True):
        chiave = (path, lato, adatta)
        if chiave in self.cache:
            return callback(self.cache[chiave])

        def lavora():
            with self._sem:
                try:
                    im = fotogramma_video(path)
                    if im is None:
                        with Image.open(path) as aperta:
                            im = ImageOps.exif_transpose(aperta)
                            im.load()
                    im.thumbnail((lato * 2, lato * 2))
                    im = im.convert("RGB")
                    im = ImageOps.fit(im, (lato, lato)) if adatta else im
                except Exception:
                    return

            def fatto():
                if adatta:
                    size = (lato, lato)
                else:  # foto intera, senza ritagli, dentro un quadrato di lato «lato»
                    k = lato / max(im.size)
                    size = (max(1, round(im.width * k)), max(1, round(im.height * k)))
                ci = ctk.CTkImage(light_image=im, dark_image=im, size=size)
                if len(self.cache) > self.massimo:
                    self.cache.clear()
                self.cache[chiave] = ci
                try:
                    callback(ci)
                except Exception:
                    pass
            try:
                self.root.after(0, fatto)
            except Exception:
                pass
        threading.Thread(target=lavora, daemon=True).start()
