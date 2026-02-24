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

The web interface will be available at **http://localhost:8080**.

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
