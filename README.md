# RKSV Web Prüftool 🇦🇹

> **🇩🇪 Deutsch zuerst | 🇺🇸 English below**  
> **Hinweis:** Dieses Tool führt keine Validierung selbst durch. Es verpackt die zertifizierten [BMF-RKSV-Technik](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode) Java-Bibliotheken in eine benutzerfreundliche Weboberfläche.

## 🇩🇪 Deutsch

### Features
- Hochladen und Validieren von **DEP-Export** JSON-Dateien
- Hochladen oder Einfügen von **QR-Code**-Belegen zur Validierung
- Bereitstellung von kryptografischem Material als JSON-Datei oder durch manuelle Formulareingabe
- Anzeige der Validierungsergebnisse mit paginierter Log-Ausgabe
- Herunterladen vollständiger Prüfberichte als ZIP-Archive
- Durchsuchen der Validierungshistorie mit Status pro Job

### Screenshots
<img width="1920" height="988" alt="DEP Export Validierung" src="https://github.com/user-attachments/assets/b7c44053-52b3-42ed-a0c4-15b63916f28e" />
<img width="1920" height="1153" alt="QR Code Validierung" src="https://github.com/user-attachments/assets/29cac774-b4c3-4ec1-926a-a153ec7bf8b7" />
<img width="1920" height="933" alt="Validierungshistorie" src="https://github.com/user-attachments/assets/9ddd7d9a-3c2e-402e-98d0-90e1634a3a9f" />

### Voraussetzungen
- [Docker](https://docs.docker.com/get-docker/) und [Docker Compose](https://docs.docker.com/compose/install/)

### Installation
```bash
git clone https://github.com/your-username/rksvWebPrueftool.git
cd rksvWebPrueftool
chmod +x setup.sh
./setup.sh
```

Beim ersten Lauf lädt das Setup-Skript die offiziellen BMF-Prüftools von den [BMF-RKSV-Technik Releases](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode/releases) herunter. Nach dem Download erneut ausführen:

```bash
./setup.sh
```

Die Weboberfläche ist dann unter **http://localhost:2780** verfügbar.

### Architektur
```
Browser  ──▶  Flask (Python)  ──▶  Java JAR (BMF Validierung)
                  │
                  ├── /api/verify/dep       POST  DEP-Export validieren
                  ├── /api/verify/receipts  POST  QR-Belege validieren
                  ├── /api/log/:id          GET   Prüfprotokoll herunterladen
                  ├── /api/download/:id     GET   Ergebnisse-ZIP herunterladen
                  ├── /api/jobs             GET   Alle vergangenen Jobs auflisten
                  └── /api/cleanup          POST  Alle gespeicherten Daten löschen
```

| Ebene              | Technologie                                  |
|--------------------|----------------------------------------------|
| Frontend           | HTML5, CSS3, vanilla JavaScript              |
| Backend            | Python 3.11, Flask                           |
| Validierungsengine | Offizielle BMF Java JARs (OpenJDK 8)         |
| Container          | Docker (Alpine Linux)                        |

### Konfiguration
| Umgebungsvariable  | Standard       | Beschreibung                             |
|--------------------|----------------|------------------------------------------|
| `MAX_UPLOAD_SIZE`  | `536870912`    | Max Upload-Größe in Bytes (512 MB)       |
| `PYTHONUNBUFFERED` | `1`            | Python-Ausgabepufferung deaktivieren     |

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
- Upload or paste **QR-Code** receipt strings for validation
- Provide cryptographic material as a JSON file or via manual form input
- View validation results with paginated log output
- Download full verification reports as ZIP archives
- Browse validation history with per-job status

## Screenshots
<img width="1920" height="988" alt="DEP Export validation" src="https://github.com/user-attachments/assets/b7c44053-52b3-42ed-a0c4-15b63916f28e" />
<img width="1920" height="1153" alt="QR Code validation" src="https://github.com/user-attachments/assets/29cac774-b4c3-4ec1-926a-a153ec7bf8b7" />
<img width="1920" height="933" alt="Validation history" src="https://github.com/user-attachments/assets/9ddd7d9a-3c2e-402e-98d0-90e1634a3a9f" />

## Requirements
- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/)

## Installation
```bash
git clone https://github.com/your-username/rksvWebPrueftool.git
cd rksvWebPrueftool
chmod +x setup.sh
./setup.sh
```

On the first run, the setup script downloads the official BMF verification tools from the [BMF-RKSV-Technik releases](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode/releases). After the download completes, run the setup again:

```bash
./setup.sh
```

The web interface will be available at **http://localhost:2780**.

## Architecture
```
Browser  ──▶  Flask (Python)  ──▶  Java JAR (BMF validation)
                  │
                  ├── /api/verify/dep       POST  Validate DEP export
                  ├── /api/verify/receipts  POST  Validate QR receipts
                  ├── /api/log/:id          GET   Download verification log
                  ├── /api/download/:id     GET   Download results ZIP
                  ├── /api/jobs             GET   List all past jobs
                  └── /api/cleanup          POST  Delete all stored data
```

| Layer              | Technology                                  |
|--------------------|---------------------------------------------|
| Frontend           | HTML5, CSS3, vanilla JavaScript             |
| Backend            | Python 3.11, Flask                          |
| Validation engine  | Official BMF Java JARs (OpenJDK 8)          |
| Container          | Docker (Alpine Linux)                       |

## Configuration
| Environment variable | Default       | Description                  |
|----------------------|---------------|------------------------------|
| `MAX_UPLOAD_SIZE`    | `536870912`   | Max upload size in bytes (512 MB) |
| `PYTHONUNBUFFERED`   | `1`           | Disable Python output buffering  |

## Credits
The actual validation is performed by the official BMF-RKSV-Technik libraries:

- `regkassen-verification-depformat-1.1.1.jar`
- `regkassen-verification-receipts-1.1.1.jar`

Source: [BMF-RKSV-Technik/at-registrierkassen-mustercode](https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode)

## License
This project is licensed under the [Apache License 2.0](LICENSE).

Developed by [SynCore Systems](https://www.SynCore.at).
