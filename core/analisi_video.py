"""Uno sguardo dentro il video: quanto dura e se è animazione (cartone/anime) o ripreso dal vero.

Serve come controllo in più nella Raccolta: un «episodio» da 5 minuti o un «film» da 20 è sospetto.
Non riconosce QUALE serie o film sia: per quello c'è la verifica online del nome.
"""


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        return None


def durata_minuti(percorso):
    """Durata in minuti (None se non si riesce a leggere)."""
    cv2 = _cv2()
    if cv2 is None:
        return None
    cap = cv2.VideoCapture(percorso)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        if fps <= 0 or n <= 0:
            return None
        return n / fps / 60
    finally:
        cap.release()


def stima_animazione(percorso, campioni=8):
    """Da 0 (ripreso dal vero) a 1 (animazione). None se non si riesce.

    L'animazione ha grandi zone di colore piatto, pochi colori e bordi netti; le riprese dal vero hanno
    grana e sfumature ovunque. Guardo qualche fotogramma sparso (non l'inizio e la fine, con le sigle)."""
    cv2 = _cv2()
    if cv2 is None:
        return None
    import numpy as np
    cap = cv2.VideoCapture(percorso)
    try:
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if n < 100:
            return None
        punti = []
        for i in range(campioni):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (0.15 + 0.7 * i / max(campioni - 1, 1))))
            ok, f = cap.read()
            if not ok or f is None:
                continue
            f = cv2.resize(f, (320, 180), interpolation=cv2.INTER_AREA)
            if f.mean() < 20:   # fotogramma quasi nero: non dice niente
                continue
            # 1) zone piatte: differenza tra il fotogramma e una sua versione leggermente sfocata
            liscio = cv2.bilateralFilter(f, 7, 40, 40)
            piatto = (np.abs(f.astype(np.int16) - liscio.astype(np.int16)).max(axis=2) < 6).mean()
            # 2) pochi colori: quanti colori (ridotti a 4 bit per canale) coprono il 90% dell'immagine
            q = (f >> 4).reshape(-1, 3)
            codici = q[:, 0].astype(np.int32) * 256 + q[:, 1].astype(np.int32) * 16 + q[:, 2]
            conteggi = np.sort(np.bincount(codici, minlength=4096))[::-1]
            pochi = 1 - min(np.searchsorted(np.cumsum(conteggi), 0.9 * codici.size) / 300, 1)
            punti.append(0.6 * piatto + 0.4 * pochi)
        if not punti:
            return None
        valore = float(np.median(punti))
        # tarato a occhio: sotto ~0.45 dal vero, sopra ~0.6 animazione
        return max(0.0, min(1.0, (valore - 0.4) / 0.3))
    finally:
        cap.release()


def descrivi(percorso):
    """{"durata": minuti, "animazione": 0..1, "sembra": "film"|"episodio"|"anime/cartone"|None}"""
    d = durata_minuti(percorso)
    a = stima_animazione(percorso)
    sembra = None
    if a is not None and a >= 0.7:
        sembra = "anime/cartone"
    elif d is not None:
        sembra = "film" if d >= 70 else "episodio" if 15 <= d < 70 else None
    return {"durata": d, "animazione": a, "sembra": sembra}
