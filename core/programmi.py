"""I due programmi contenuti in DeviceDesk, ognuno con la sua identità.

Sono separati apposta: pagine, dati e impostazioni di ognuno stanno nei loro moduli, così un giorno
ciascuno può diventare un programma a sé (con «DeviceDesk.exe --solo media» si vede già come sarebbe).
"""

PROGRAMMI = {
    "strumenti": {
        "nome": "DeviceDesk", "motto": "PC, telefoni e riparazioni", "lettera": "D",
        "colore": ("#4b5cf0", "#7182ff"), "colore_h": ("#3a4ad6", "#5f71f2"),
        "etichetta": "🛠  Strumenti", "icona": "🛠", "prima_pagina": "riepilogo",
    },
    "media": {
        "nome": "DeviceDesk Cinema", "motto": "Film, serie e anime", "lettera": "C",
        "colore": ("#d9481f", "#ff7a45"), "colore_h": ("#bf3d17", "#f2672f"),
        "etichetta": "🎬  Cinema", "icona": "🎬", "prima_pagina": "libreria",
    },
}
