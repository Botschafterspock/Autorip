# Ripper

Eine JavaFX-Anwendung zum Einlesen und Konvertieren von DVDs und Blu-rays unter Windows. Die Oberfläche erkennt optische Laufwerke, lässt mehrere Laufwerke auswählen und zeigt Status, Fortschritt und Protokoll an.

## Funktionen

- DVDs werden direkt mit HandBrakeCLI gescannt und in MKV-Dateien umgewandelt.
- Blu-rays werden mit MakeMKV ausgelesen; die resultierenden Titel werden anschließend mit HandBrakeCLI konvertiert.
- Film- und Serieninhalte werden anhand der Disc-Titel automatisch eingeordnet.
- Bis zu zwei Episoden können parallel encodiert werden.
- Vorhandene Ausgabedateien werden nicht überschrieben.
- Oberfläche und Statusmeldungen sind auf Deutsch und Englisch verfügbar.

## Voraussetzungen

- Windows
- Java 17 oder neuer
- Python 3, installiert und über `PATH` erreichbar
- Maven 3.9 oder neuer zum Bauen aus dem Quellcode
- HandBrakeCLI
- MakeMKV CLI für Blu-ray-Verarbeitung
- Ein optisches Laufwerk mit einer lesbaren DVD oder Blu-ray

HandBrakeCLI und MakeMKV CLI werden nicht mitgeliefert. Trage ihre Pfade in der Anwendung ein oder stelle sicher, dass sie über `PATH` gefunden werden. MakeMKV wird nur für Blu-rays benötigt. AnyDVD ist ebenfalls nicht enthalten und für DVDs, die HandBrake lesen kann, nicht erforderlich. Falls HandBrake eine Disc nicht lesen kann und eine separate Zugriffslösung nötig ist, muss der Nutzer diese selbst und im Rahmen der geltenden Gesetze bereitstellen. Verwende die Software und Datenträger nur mit entsprechender Berechtigung.

## Starten

### Aus Eclipse

Das Projekt als Maven-Projekt importieren und `com.ripper.App` starten.

### Mit Maven

Im Projektverzeichnis ausführen:

```powershell
mvn javafx:run
```

### In der Anwendung

1. Mit **Refresh** die optischen Laufwerke suchen.
2. Ein Laufwerk auswählen. Mit Strg können mehrere Laufwerke markiert werden.
3. Einen Zielordner auswählen.
4. Die Pfade zu HandBrakeCLI und – für Blu-rays – MakeMKV CLI prüfen.
5. Das gewünschte HandBrake-Preset eintragen und **Start conversion** wählen.

## Bauen

Für den Maven-Build:

```powershell
mvn clean package
```

Das Projekt verwendet Java 17 und JavaFX 17.0.2. Das Windows-Skript `build.bat` baut zusätzlich einen Installer. Es enthält derzeit lokale Java-, Maven- und WiX-Pfade und muss gegebenenfalls an den eigenen Rechner angepasst werden.

## Ausgabestruktur

Filme werden als `Zielordner/Filmname/Filmname.mkv` gespeichert. Serien werden als `Zielordner/Serienname/Season 01/...mkv` abgelegt. Die Staffel und Episodennummer werden aus den Disc-Informationen abgeleitet. Bereits vorhandene Dateien werden nicht überschrieben; in diesem Fall wird die Verarbeitung abgebrochen.

## Tests

Die Python-Tests lassen sich mit der Standardbibliothek ausführen:

```powershell
python python\test_ripper.py
```

## Direkter Python-Aufruf

Das Python-Skript kann auch ohne JavaFX-Oberfläche gestartet werden:

```powershell
python python/ripper.py --drive E:\ --output D:\Videos
```

Optionale Argumente sind `--handbrake`, `--makemkv`, `--preset`, `--jobs` (1 oder 2) und `--language` (`de` oder `en`). Für DVDs wird HandBrakeCLI direkt verwendet; `--makemkv` ist nur für Blu-rays relevant.
