Buildschmiede Runbook - Velopack-Build
======================================

Diese Skripte bauen das Runbook als Velopack-Paket:
- Windows: Setup.exe (Installation pro Benutzer, ohne Adminrechte), portables ZIP, Update-Pakete
- Linux:   selbstaktualisierendes AppImage

Voraussetzungen
---------------
- Python 3.10 oder neuer mit Tkinter (Windows: python.org-Installer mit Tcl/Tk)
- .NET SDK 8 oder neuer (fuer das Packwerkzeug vpk, wird lokal ueber .config/dotnet-tools.json geholt)

PyInstaller und velopack installieren die Skripte selbst in Velopack/.venv.
velopack (requirements-build.txt) und vpk (.config/dotnet-tools.json) muessen dieselbe Version haben.

Bauen
-----
Windows (PowerShell):
    .\Velopack\build-windows.ps1

Linux:
    sh Velopack/build-linux.sh

Ergebnis liegt in Velopack/Releases. Dieselbe Version noch einmal bauen: -Clean (Linux: --clean) leert den Ordner
vorher, sonst lehnt vpk eine Version ab, die dort schon liegt.

Mit Delta-Updates bauen und auf GitHub hochladen (als Entwurf):
    $env:GITHUB_TOKEN = '<Token mit Schreibrecht auf Releases>'
    .\Velopack\build-windows.ps1 -Delta -Upload -Pre

    GITHUB_TOKEN=... sh Velopack/build-linux.sh --delta --upload --pre

Windows und Linux landen im selben GitHub-Release (Tag v<Version>).

Wichtig
-------
- Beim Start installiert die App ein neues Update selbst, bevor das Fenster aufgeht, und startet neu
  (app/plattform/companion_update_velopack.py). Dauert der Download laenger als 10 Sekunden, laeuft er im
  Hintergrund weiter und das Update wird beim naechsten Start installiert.
- Waehrend die App laeuft, sucht sie stuendlich weiter. Ein dabei gefundenes Update zeigt das HUD als
  Update-Zeile; "Aktualisieren" laedt es (wenn moeglich als Delta), beendet das Runbook, installiert und
  startet es neu.
- Woher die Updates kommen, schreibt das Build-Skript in packaging.json: Standard sind die GitHub-Releases
  des Repos, auf das der git-Remote "origin" zeigt (anders mit -RepoUrl bzw. --repo). Mit -Pre sucht die App auch nach Vorabversionen. Fuer lokale Tests:
      .\Velopack\build-windows.ps1 -UpdateUrl .\Velopack\Releases
  Solche Test-Pakete nie hochladen: sie suchen Updates nur im lokalen Ordner.
- Die Velopack-Version markiert sich mit packaging.json als "velopack". Der alte Inno-Setup-Updater und der
  eigene AppImage-Updater bleiben dadurch aussen vor.
- Installationsordner: %LOCALAPPDATA%\Buildschmiede.Runbook. Einstellungen bleiben wie bisher in
  %LOCALAPPDATA%\Buildschmiede\PoE2-Companion.
- Ohne Signatur warnt Windows SmartScreen beim Setup. Signieren: -SignParams '<signtool-Parameter>'.
