# rksvWebPrueftool
RKSV Web Prüftool ist eine webbasierte Benutzeroberfläche (Frontend), die den Zugang zu den offiziellen Validierungswerkzeugen des Bundesministeriums für Finanzen (BMF) Österreich vereinfacht. Dieses Tool führt selbst keine Validierung durch, sondern nutzt die zertifizierten BMF-Validierungsbibliotheken zur Überprüfung von DEP-Exporten und QR-Code-Belegen nach der österreichischen Registrierkassen-Sicherheitsverordnung (RKSV).
Was macht dieses Interface?

Dieses Tool bietet eine benutzerfreundliche Oberfläche für:

-Einfaches Hochladen von DEP-Export und QR-Code Dateien
-Verwaltung von kryptographischen Materialien (als Datei oder manuelle Eingabe)
-Automatisches Starten der BMF-Validierungsprozesse
-Übersichtliche Darstellung von Validierungsergebnissen
-Download von detaillierten Prüfberichten und Logs
-Verwaltung des Validierungsverlaufs

# Installation
Docker und Compose müssen auf dem System installiert sein.
Repository lokal speichern.

```
chmod +x setup.sh
./setup.sh
```

Beim Ersten Start werden die Prüftools von https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode heruntergeladen.
Anschließend nochmal:

```
./setup.sh
```

Anschließend sollte das Webinterface über http://[IP-Adresse]:8080 erreichbar sein



# Screenshots
<img width="1920" height="988" alt="Image" src="https://github.com/user-attachments/assets/b7c44053-52b3-42ed-a0c4-15b63916f28e" />
<img width="1920" height="1153" alt="Image" src="https://github.com/user-attachments/assets/29cac774-b4c3-4ec1-926a-a153ec7bf8b7" />
<img width="1920" height="933" alt="Image" src="https://github.com/user-attachments/assets/9ddd7d9a-3c2e-402e-98d0-90e1634a3a9f" />

