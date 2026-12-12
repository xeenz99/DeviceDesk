# DeviceDesk

Programma per Windows che:

- **Riepilogo** all'apertura: come stanno PC e telefoni, con i consigli più utili.
- **Aspetto**: tema scuro o chiaro (pulsante in basso a sinistra o Impostazioni) e barra del titolo integrata
  nell'app. Se la barra integrata dà problemi, in Impostazioni si torna a quella classica di Windows.
- **In sottofondo**: può partire con Windows (Impostazioni › Avvia con Windows) e restare vicino
  all'orologio. Notifiche di Windows a fine backup, con disco quasi pieno e quando c'è un aggiornamento.

- **Diagnostica il PC** (sezione «Questo PC»): spazio e salute dei dischi (SSD/HDD: stato, usura,
  temperatura, errori), RAM, scheda video con temperatura e data del driver, aggiornamenti di Windows,
  antivirus, spegnimenti improvvisi ed errori hardware degli ultimi 14 giorni, programmi all'avvio,
  file temporanei, piano energetico e ping. Con voto, consigli e azioni rapide (pulizia temporanei,
  app all'avvio, Windows Update, ottimizzazione unità). Alcuni dati dei dischi compaiono solo
  avviando DeviceDesk come amministratore. Schede in più:
  - **Temperature**: carico CPU, RAM, temperatura, uso e ventola della scheda video NVIDIA in tempo reale,
    con grafico degli ultimi 5 minuti (utile per capire le ventole che salgono e scendono a PC fermo).
  - **Dischi**: salute SMART, vita residua degli SSD, temperatura e ore di accensione.
  - **Avvio**: i programmi che partono con Windows, con un interruttore per ognuno (come Gestione attività).
  - **Driver**: data del driver video con link alla pagina ufficiale, dispositivi con problemi, driver molto vecchi.
  - **Spazio**: cosa occupa di più su un disco o in una cartella; clic per entrare nelle cartelle.

- **Ottimizza per il gaming** (sezione «Gaming»): Modalità gioco, niente registrazione in background
  della Game Bar, pianificazione GPU con accelerazione hardware, ottimizzazione dei giochi in finestra,
  mouse senza accelerazione, piano «Prestazioni elevate». Solo impostazioni ufficiali: i valori originali
  vengono salvati e «Ripristina» rimette tutto com'era. Controlla anche che i monitor vadano alla
  frequenza massima e che la RAM vada alla velocità dichiarata (XMP).
- **Diagnostica i telefoni** Android e iPhone: salute e cicli della batteria, temperatura,
  memoria libera e cosa la occupa, app più pesanti, RAM, aggiornamenti di sicurezza,
  con un voto da 0 a 100 e i consigli. Salva anche un report.
- **Ottimizza Android** (debloat): toglie le app preinstallate inutili senza root, in modo
  reversibile (pulsante «Ripristina»). Le app di sistema importanti sono protette.
- **Importa foto e video** dal telefono al PC, anche le foto di WhatsApp su Android.
- **Backup sul PC**: Android → foto, video, documenti, media e backup delle chat di WhatsApp (copia solo i file
  nuovi), più contatti (.vcf), SMS e chiamate (.csv) quando il telefono li concede. iPhone → backup completo
  nello stesso formato di iTunes/Apple Devices.
- **Libera memoria sul telefono** (Android): doppioni, screenshot, media inviati di WhatsApp, download vecchi,
  video enormi, cestino e miniature della Galleria, direttamente sul telefono. Si può copiare sul PC prima di eliminare.
- **Schermo sul PC** (Android): vedi e comandi il telefono con mouse e tastiera (scrcpy, scaricato la prima volta).
- **Cerca e persone**: trova le foto scrivendo cosa c'è dentro («cane in spiaggia», «scontrino») con l'IA locale
  (Ollama), oppure raggruppate per persona riconoscendo i volti (modelli OpenCV, sul PC, senza internet dopo
  il primo download). Si possono dare i nomi alle persone e copiare le loro foto in una cartella.
- **Converti**: foto HEIC dell'iPhone in JPG e video compressi in H.265/H.264 (con la scheda NVIDIA è molto più
  veloce). Il nuovo file si tiene solo se è più piccolo; gli originali, se vuoi, vanno nel Cestino.
- **Foto**: un unico percorso in tre passi.
  1. **Analizza** la cartella (nessun file viene toccato).
  2. **Controlla**: doppioni e foto simili a gruppi, affiancati, con la migliore segnata;
     video brevi, Live Photo e screenshot. Clic su una foto = anteprima, secondo clic = tieni/elimina.
  3. **Conferma**: i file scartati vanno nel Cestino di Windows (recuperabili). Gli altri, a scelta:
     **Sposta** o **Copia** nella cartella finale ordinati per anno e mese, oppure **Lascia dove sono**.
     Puoi usare anche la stessa cartella per entrambi i campi.

### Cosa cercare
Prima di «Analizza» accendi uno o più bottoni nel riquadro **Cosa cercare** (doppioni, simili,
sfocate, mosse, scure, ricevute, screenshot, video brevi, soggetti con IA…): l'analisi cerca solo quelle.
Dopo l'analisi il riquadro si riduce a una riga: «Cambia cosa cercare» lo riapre.
Ogni foto segnalata mostra il motivo (es. «nitidezza 1.2», «400×300», «quasi nera»); le schede mettono
prima i casi più evidenti. Con «Lascia dove sono», dopo «Conferma» si può continuare con le altre schede.

### Foto e video forse inutili (sempre da verificare, di default si tengono)
- **Automatici**: sfocate, mosse, scure o vuote, bassa qualità (foto della fotocamera sotto 0,3 megapixel),
  ricevute o salvate (immagini senza dati della fotocamera: WhatsApp, Telegram, internet, sticker),
  registrazioni dello schermo, video ricevuti. Le **miniature e il cestino della Galleria** copiati dal
  telefono sono segnati da eliminare. Gli screenshot vengono riconosciuti anche senza «Screenshot» nel nome.
- **🤖 Soggetti (IA)**: un'IA che gira sul tuo PC (Ollama, gratuito: ollama.com) guarda le foto e
  segnala documenti e scontrini, schermi fotografati, oggetti e promemoria, scatti accidentali e foto
  senza valore. Una foto viene segnalata **solo se non ci sono persone e non contiene niente che valga
  la pena conservare** (animali, paesaggi, viaggi, eventi, oggetti di valore…). Le foto non escono dal PC.
  La prima volta scarica il modello (circa 3 GB). Circa 1 secondo a foto; si può interrompere.

### Film, serie e anime

Libreria, uscite, consigli, raccolta dai download, streaming sulla TV e copia sul telefono sono ora in un
programma a sé: **MyCinema** (github.com/xeenz99/MyCinema).

## Provarlo subito

Doppio clic su **`prova_subito.bat`** (serve Python installato).

## Creare l'installer

- **Sul PC**: doppio clic su **`crea_installer.bat`** → trovi l'installer in `dist`.
  Installa da solo quello che serve (anche Inno Setup, il programma che crea l'installer).
- **Su GitHub**: carica la cartella in un repository; nella scheda **Actions** trovi l'installer
  pronto in "Artifacts" (consigliato se sul PC qualcosa non va: usa una versione di Python già testata).

L'installer mette DeviceDesk nel menu Start, crea l'icona sul desktop e si disinstalla
da Impostazioni › App.

## Aggiornamenti automatici
DeviceDesk controlla da solo all'avvio se c'è una versione nuova (o dal pulsante in basso a sinistra)
e, con un clic, la scarica e la installa. Le versioni arrivano da github.com/xeenz99/DeviceDesk:
quando su `main` cambia il numero in `core/versione.py`, GitHub crea da solo installer e Release
(con le note di `NOVITA.md`). Sui rami di sviluppo GitHub prova invece l'app su un PC Windows vero
(`prove/`), con uno screenshot di ogni pagina nel ramo `risultati-prove`.

## Collegare i telefoni

**Android (Samsung e altri)**
1. Impostazioni › Info sul telefono › Informazioni software › tocca 7 volte **Numero build**.
2. Impostazioni › **Opzioni sviluppatore** › attiva **Debug USB**.
3. Collega un **cavo dati** e accetta "Consentire debug USB?" sul telefono.

La prima volta DeviceDesk scarica gli strumenti ufficiali di Google per Android (ADB, circa 7 MB).

**iPhone**
1. Installa l'app **Apple Devices** dal Microsoft Store (oppure iTunes): installa il driver USB di Apple.
2. Collega l'iPhone, sbloccalo e tocca **Autorizza**.

Su iPhone la diagnostica mostra batteria (salute, cicli, temperatura), spazio e versione di iOS.
Apple non permette di leggere da PC il dettaglio delle app più pesanti.

## Dove salva i dati

- Report diagnosi: `Documenti\DeviceDesk`
- Registro, impostazioni e strumenti scaricati (ADB, scrcpy, FFmpeg, modelli dei volti):
  `%LOCALAPPDATA%\DeviceDesk` (lì c'è anche `devicedesk.log`, utile se qualcosa non va)
- Backup dei telefoni: `Documenti\DeviceDesk\Backup` (o la cartella che scegli)
- Riordino: nella cartella di destinazione scelta trovi `report.html` e `registro_spostamenti.csv`
