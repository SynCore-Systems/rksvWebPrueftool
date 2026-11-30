# RKSV Web Prüftool 🇦🇹

> **🇩🇪 Deutsch zuerst | 🇺🇸 English below**  
> **Hinweis:** Dieses Tool führt keine Validierung selbst durch. Es verpackt die zertifizierten [BMF-RKSV-Technik](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode) Java-Bibliotheken in eine benutzerfreundliche Weboberfläche.

## 🇩🇪 Deutsch

### Features
- Hochladen und Validieren von **DEP-Export** JSON-Dateien
- Hochladen oder Einfügen von **QR-Code**-Belegen zur Validierung (mehrere Codes, einer pro Zeile)
- Bereitstellung von kryptografischem Material als JSON-Datei oder durch manuelle Formulareingabe
- Eindeutiges Ergebnis (bestanden / fehlgeschlagen) inkl. der konkreten Fehlerursachen aus dem BMF-Prüfbericht
- Wählbare Zeitzone der Belegerstellung (Standard `Europe/Vienna`)
- Anzeige der Validierungsergebnisse mit paginierter Log-Ausgabe
- Herunterladen vollständiger Prüfberichte als ZIP-Archive
- Durchsuchen der Validierungshistorie mit Status und Fehlerursache pro Job
- Optionale automatische Löschung alter Jobs (`RETENTION_DAYS`)

### Screenshots
<img width="1920" height="988" alt="DEP Export Validierung" src="https://github.com/user-attachments/assets/b7c44053-52b3-42ed-a0c4-15b63916f28e" />
<img width="1920" height="1153" alt="QR Code Validierung" src="https://github.com/user-attachments/assets/29cac774-b4c3-4ec1-926a-a153ec7bf8b7" />
<img width="1920" height="933" alt="Validierungshistorie" src="https://github.com/user-attachments/assets/9ddd7d9a-3c2e-402e-98d0-90e1634a3a9f" />

### Voraussetzungen
- [Docker](https://docs.docker.com/get-docker/) und [Docker Compose](https://docs.docker.com/compose/install/)

### Installation
```bash
git clone https://github.com/SynCore-Systems/rksvWebPrueftool.git
cd rksvWebPrueftool
chmod +x setup.sh
./setup.sh
```

Beim ersten Lauf lädt das Setup-Skript die offiziellen BMF-Prüftools von den [BMF-RKSV-Technik Releases](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode/releases) herunter. Nach dem Download erneut ausführen:

```bash
./setup.sh
```

Die Weboberfläche ist dann unter **http://localhost:2780** verfügbar.

Der Port ist standardmäßig nur an `127.0.0.1` gebunden. Für den Zugriff im Netzwerk einen Reverse Proxy (TLS, Zugriffskontrolle) davorschalten, siehe [Betrieb & Sicherheit](#betrieb--sicherheit).

### Architektur
```
Browser  ──▶  Flask (Python)  ──▶  Java JAR (BMF Validierung)
                  │
                  ├── /api/verify/dep       POST  DEP-Export validieren
                  ├── /api/verify/receipts  POST  QR-Belege validieren
                  ├── /api/log/:id          GET   Prüfprotokoll herunterladen
                  ├── /api/log/:id/page     GET   Prüfprotokoll seitenweise lesen
                  ├── /api/download/:id     GET   Ergebnisse-ZIP herunterladen
                  ├── /api/jobs             GET   Alle vergangenen Jobs auflisten
                  └── /api/cleanup          POST  Alle gespeicherten Daten löschen (Header X-Requested-With: rksv)
```

| Ebene              | Technologie                                  |
|--------------------|----------------------------------------------|
| Frontend           | HTML5, CSS3, vanilla JavaScript              |
| Backend            | Python 3.14, Flask, waitress                 |
| Validierungsengine | Offizielle BMF Java JARs (OpenJDK 8)         |
| Container          | Docker (Alpine Linux)                        |

### Konfiguration
| Umgebungsvariable              | Standard     | Beschreibung                                                        |
|--------------------------------|--------------|---------------------------------------------------------------------|
| `RKSV_BIND`                    | `127.0.0.1`  | Host-Adresse für Port 2780 (`0.0.0.0` = im Netzwerk erreichbar)     |
| `MAX_UPLOAD_SIZE`              | `536870912`  | Max Upload-Größe in Bytes (512 MB)                                  |
| `MAX_CONCURRENT_VERIFICATIONS` | `2`          | Gleichzeitige Prüfungen (je eine JVM mit `-Xmx2g`)                  |
| `QUEUE_TIMEOUT`                | `60`         | Max. Wartezeit in Sekunden auf einen freien Prüfplatz, danach HTTP 503 |
| `VERIFY_TIMEOUT`               | `1200`       | Max. Laufzeit einer Prüfung in Sekunden, danach HTTP 504            |
| `RETENTION_DAYS`               | *(leer)*     | Jobs älter als N Tage automatisch löschen; leer = nie löschen       |
| `PYTHONUNBUFFERED`             | `1`          | Python-Ausgabepufferung deaktivieren                                |

Die Variablen können in einer `.env`-Datei neben `docker-compose.yml` gesetzt werden. Danach `docker compose up -d` ausführen.

### Betrieb & Sicherheit
- Das Tool hat **keine eigene Anmeldung** und ist für den internen Einsatz gedacht. Gespeicherte Jobs enthalten das kryptografische Material inkl. AES-Schlüssel und sind für jeden mit Zugriff auf die Oberfläche abrufbar.
- Daher ist Port 2780 standardmäßig nur lokal gebunden. Im Netzwerk einen Reverse Proxy mit TLS und ggf. Zugriffskontrolle davorschalten, z.B. Apache:
  ```apache
  Timeout          1320
  ProxyTimeout     1320
  ProxyPass        / http://127.0.0.1:2780/
  ProxyPassReverse / http://127.0.0.1:2780/
  ProxyPreserveHost On
  ```
- `QUEUE_TIMEOUT + VERIFY_TIMEOUT` muss kleiner als das Proxy-Timeout sein. Der Apache-Standard (300 s) reicht dafür nicht, daher im vHost `Timeout`/`ProxyTimeout` setzen (z.B. 1320 s = 60 + 1200 + Reserve).
- Der Container läuft als uid/gid `1003` ohne Capabilities; `./data` muss für diese uid beschreibbar sein (`setup.sh` erledigt das).
- Das Setup prüft die SHA-256-Prüfsumme des heruntergeladenen BMF-Archivs.
- Die BMF-Prüfung ist zeitabhängig: Belege, deren Zeitstempel in der Zukunft liegt, schlagen fehl. Deshalb muss die gewählte Zeitzone der Zeitzone der Belegerstellung entsprechen.

### Credits
Die eigentliche Validierung erfolgt durch die offiziellen BMF-RKSV-Technik-Bibliotheken:

- `regkassen-verification-depformat-1.1.1.jar`
- `regkassen-verification-receipts-1.1.1.jar`

Quelle: [BMF-RKSV-Technik/at-registrierkassen-mustercode](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode)

### Lizenz
Dieses Projekt ist unter der [Apache License 2.0](LICENSE) lizenziert.

Entwickelt von [SynCore Systems](https://www.SynCore.at).

---

## 🇺🇸 English

# RKSV Web Prüftool

A web-based interface for validating Austrian cash register data (DEP exports and QR-code receipts) using the official BMF validation libraries.

> **Note:** This tool does not perform validation itself. It wraps the certified [BMF-RKSV-Technik](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode) Java libraries to provide a user-friendly web UI.

## Features
- Upload and validate **DEP-Export** JSON files
- Upload or paste **QR-Code** receipt strings for validation (several codes, one per line)
- Provide cryptographic material as a JSON file or via manual form input
- Clear verdict (pass / fail) including the specific failure causes from the BMF report
- Selectable timezone of receipt creation (default `Europe/Vienna`)
- View validation results with paginated log output
- Download full verification reports as ZIP archives
- Browse validation history with per-job status and failure cause
- Optional automatic deletion of old jobs (`RETENTION_DAYS`)

## Screenshots
<img width="1920" height="988" alt="DEP Export validation" src="https://github.com/user-attachments/assets/b7c44053-52b3-42ed-a0c4-15b63916f28e" />
<img width="1920" height="1153" alt="QR Code validation" src="https://github.com/user-attachments/assets/29cac774-b4c3-4ec1-926a-a153ec7bf8b7" />
<img width="1920" height="933" alt="Validation history" src="https://github.com/user-attachments/assets/9ddd7d9a-3c2e-402e-98d0-90e1634a3a9f" />

## Requirements
- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/)

## Installation
```bash
git clone https://github.com/SynCore-Systems/rksvWebPrueftool.git
cd rksvWebPrueftool
chmod +x setup.sh
./setup.sh
```

On the first run, the setup script downloads the official BMF verification tools from the [BMF-RKSV-Technik releases](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode/releases). After the download completes, run the setup again:

```bash
./setup.sh
```

The web interface will be available at **http://localhost:2780**.

By default the port is bound to `127.0.0.1` only. For network access, put a reverse proxy (TLS, access control) in front, see [Operation & security](#operation--security).

## Architecture
```
Browser  ──▶  Flask (Python)  ──▶  Java JAR (BMF validation)
                  │
                  ├── /api/verify/dep       POST  Validate DEP export
                  ├── /api/verify/receipts  POST  Validate QR receipts
                  ├── /api/log/:id          GET   Download verification log
                  ├── /api/log/:id/page     GET   Read verification log page by page
                  ├── /api/download/:id     GET   Download results ZIP
                  ├── /api/jobs             GET   List all past jobs
                  └── /api/cleanup          POST  Delete all stored data (header X-Requested-With: rksv)
```

| Layer              | Technology                                  |
|--------------------|---------------------------------------------|
| Frontend           | HTML5, CSS3, vanilla JavaScript             |
| Backend            | Python 3.14, Flask, waitress                |
| Validation engine  | Official BMF Java JARs (OpenJDK 8)          |
| Container          | Docker (Alpine Linux)                       |

## Configuration
| Environment variable           | Default      | Description                                                    |
|--------------------------------|--------------|----------------------------------------------------------------|
| `RKSV_BIND`                    | `127.0.0.1`  | Host address for port 2780 (`0.0.0.0` = reachable on the network) |
| `MAX_UPLOAD_SIZE`              | `536870912`  | Max upload size in bytes (512 MB)                              |
| `MAX_CONCURRENT_VERIFICATIONS` | `2`          | Concurrent verifications (one JVM with `-Xmx2g` each)          |
| `QUEUE_TIMEOUT`                | `60`         | Max seconds to wait for a free verification slot, then HTTP 503 |
| `VERIFY_TIMEOUT`               | `1200`       | Max runtime of one verification in seconds, then HTTP 504      |
| `RETENTION_DAYS`               | *(empty)*    | Delete jobs older than N days; empty = never delete            |
| `PYTHONUNBUFFERED`             | `1`          | Disable Python output buffering                                |

Set the variables in a `.env` file next to `docker-compose.yml`, then run `docker compose up -d`.

## Operation & security
- The tool has **no login of its own** and is meant for internal use. Stored jobs contain the cryptographic material, including the AES key, and anyone with access to the UI can download them.
- That is why port 2780 is bound to localhost by default. For network access, put a reverse proxy with TLS and, if needed, access control in front, e.g. Apache:
  ```apache
  Timeout          1320
  ProxyTimeout     1320
  ProxyPass        / http://127.0.0.1:2780/
  ProxyPassReverse / http://127.0.0.1:2780/
  ProxyPreserveHost On
  ```
- `QUEUE_TIMEOUT + VERIFY_TIMEOUT` must stay below the proxy timeout. The Apache default (300 s) is too low for that, so set `Timeout`/`ProxyTimeout` in the vhost (e.g. 1320 s = 60 + 1200 + margin).
- The container runs as uid/gid `1003` without capabilities; `./data` must be writable by that uid (`setup.sh` takes care of it).
- Setup verifies the SHA-256 checksum of the downloaded BMF archive.
- The BMF check depends on the current time: receipts whose timestamp lies in the future fail. So the selected timezone must match the timezone in which the receipts were created.

## Credits
The actual validation is performed by the official BMF-RKSV-Technik libraries:

- `regkassen-verification-depformat-1.1.1.jar`
- `regkassen-verification-receipts-1.1.1.jar`

Source: [BMF-RKSV-Technik/at-registrierkassen-mustercode](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode)

## License
This project is licensed under the [Apache License 2.0](LICENSE).

Developed by [SynCore Systems](https://www.SynCore.at).
