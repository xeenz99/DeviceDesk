# DeviceDesk

Programma per Windows che:

- **Diagnostica il PC** (sezione «Questo PC»): spazio e salute dei dischi (SSD/HDD: stato, usura,
  temperatura, errori), RAM, scheda video con temperatura e data del driver, aggiornamenti di Windows,
  antivirus, spegnimenti improvvisi ed errori hardware degli ultimi 14 giorni, programmi all'avvio,
  file temporanei, piano energetico e ping. Con voto, consigli e azioni rapide (pulizia temporanei,
  app all'avvio, Windows Update, ottimizzazione unità). Alcuni dati dei dischi compaiono solo
  avviando DeviceDesk come amministratore.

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
- **Foto**: un unico percorso in tre passi.
  1. **Analizza** la cartella (nessun file viene toccato).
  2. **Controlla**: doppioni e foto simili a gruppi, affiancati, con la migliore segnata;
     video brevi, Live Photo e screenshot. Clic su una foto = anteprima, secondo clic = tieni/elimina.
  3. **Conferma**: i file scartati vanno nel Cestino di Windows (recuperabili). Gli altri, a scelta:
     **Sposta** o **Copia** nella cartella finale ordinati per anno e mese, oppure **Lascia dove sono**.
     Puoi usare anche la stessa cartella per entrambi i campi.

### Cosa cercare
Prima di «Analizza» puoi spuntare una o più voci nel riquadro **Cosa cercare** (doppioni, simili,
sfocate, mosse, scure, ricevute, screenshot, video brevi, soggetti con IA…): l'analisi cerca solo quelle.

### Foto e video forse inutili (sempre da verificare, di default si tengono)
- **Automatici**: sfocate, mosse, scure o vuote, bassa qualità, ricevute (WhatsApp, Telegram, download…),
  registrazioni dello schermo, video ricevuti.
- **🤖 Soggetti (IA)**: un'IA che gira sul tuo PC (Ollama, gratuito: ollama.com) guarda le foto e
  segnala documenti e scontrini, schermi fotografati, oggetti e promemoria, scatti accidentali e foto
  senza valore. Una foto viene segnalata **solo se non ci sono persone e non contiene niente che valga
  la pena conservare** (animali, paesaggi, viaggi, eventi, oggetti di valore…). Le foto non escono dal PC.
  La prima volta scarica il modello (circa 3 GB). Circa 1 secondo a foto; si può interrompere.

### Sincronizza PC → telefono (via cavo)
Scegli una cartella del PC e una del telefono (Android con Debug USB): DeviceDesk copia solo i file nuovi
o cambiati. Ogni file viene copiato con un nome temporaneo e rinominato solo a copia finita, quindi sul
telefono non compaiono mai file a metà; se stacchi il cavo, la volta dopo riprende da dove era rimasto.
- **Niente doppioni**: prima di copiare cerca su tutto il telefono file con lo stesso nome; se ce n'è uno
  con la stessa dimensione non lo ricopia (e ti dice dove si trova), se la dimensione è diversa (copia
  incompleta) copia quello del PC e ti avvisa.
- **Automatica**: con la spunta, sincronizza da sola quando colleghi il telefono o aggiungi file.
- **Togli i file cancellati dal PC**: rimuove dal telefono solo i file che DeviceDesk stesso aveva copiato.
- **Anche via Wi-Fi** (debug wireless di Android, stessa rete di casa):
  - *Attiva Wi-Fi (con cavo collegato)*: un clic col cavo attaccato, poi lo stacchi. Vale fino al riavvio del telefono.
  - *Associa senza cavo (codice)*: Opzioni sviluppatore › Debug wireless › «Associa dispositivo con codice».
    Si fa una volta; poi DeviceDesk ritrova il telefono da solo in rete.
  - Se sono collegati sia cavo che Wi-Fi usa il cavo (più veloce). Via Wi-Fi un film da 10 GB richiede qualche minuto in più.

## Provarlo subito

Doppio clic su **`prova_subito.bat`** (serve Python installato).

## Creare l'installer

- **Sul PC**: doppio clic su **`crea_installer.bat`** → trovi `dist\DeviceDesk_Setup_1.0.exe`.
  Installa da solo quello che serve (anche Inno Setup, il programma che crea l'installer).
- **Su GitHub**: carica la cartella in un repository; nella scheda **Actions** trovi l'installer
  pronto in "Artifacts" (consigliato se sul PC qualcosa non va: usa una versione di Python già testata).

L'installer mette DeviceDesk nel menu Start, crea l'icona sul desktop e si disinstalla
da Impostazioni › App.

## Aggiornamenti automatici
DeviceDesk controlla da solo all'avvio se c'è una versione nuova (o dal pulsante in basso a sinistra)
e, con un clic, la scarica e la installa. Le versioni vengono pubblicate su GitHub:
1. crea un repository (es. `DeviceDesk`) e caricaci questa cartella;
2. per pubblicare una versione: aggiorna `NOVITA.md` e crea un tag, es. `v1.2.0` (GitHub › Releases ›
   «Draft a new release» › tag `v1.2.0` › Publish). L'installer si crea da solo in pochi minuti;
3. la prima volta, in DeviceDesk premi «Aggiornamenti» e scrivi `tuonome/DeviceDesk`.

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
- Registro e strumenti: `%LOCALAPPDATA%\DeviceDesk` (lì c'è anche `devicedesk.log`, utile se qualcosa non va)
- Riordino: nella cartella di destinazione scelta trovi `report.html` e `registro_spostamenti.csv`
