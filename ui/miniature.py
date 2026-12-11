"""Anteprime delle foto create in background e tenute in memoria."""

import threading

import customtkinter as ctk
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass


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
                    with Image.open(path) as im:
                        im = ImageOps.exif_transpose(im)
                        im.thumbnail((lato * 2, lato * 2))
                        im = im.convert("RGB")
                        im = ImageOps.fit(im, (lato, lato)) if adatta else im
                except Exception:
                    return

            def fatto():
                ci = ctk.CTkImage(light_image=im, dark_image=im, size=im.size if not adatta else (lato, lato))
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
