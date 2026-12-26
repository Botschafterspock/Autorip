# Ripper

A JavaFX application for reading and converting DVDs and Blu-rays on Windows. The interface detects optical drives, lets you select multiple drives, and shows status, progress, and a log.

## Features

- DVDs are scanned directly with HandBrakeCLI and converted to MKV files.
- Blu-rays are read with MakeMKV; the resulting titles are then converted with HandBrakeCLI.
- Movie and series content is automatically categorized based on the disc titles.
- Up to two episodes can be encoded in parallel.
- Existing output files are not overwritten.
- The interface and status messages are available in German and English.

## Requirements

- Windows
- Java 17 or newer
- Python 3, installed and available via `PATH`
- Maven 3.9 or newer to build from source
- HandBrakeCLI
- MakeMKV CLI for Blu-ray processing
- An optical drive with a readable DVD or Blu-ray

HandBrakeCLI and MakeMKV CLI are not included. Enter their paths in the application or make sure they can be found via `PATH`. MakeMKV is only required for Blu-rays. AnyDVD is not included either and is not needed for DVDs that HandBrake can read. If HandBrake cannot read a disc and a separate access solution is required, users must provide it themselves and in compliance with applicable laws. Only use the software and discs if you have the appropriate authorization.

## Running

### From Eclipse

Import the project as a Maven project and run `com.ripper.App`.

### With Maven

Run the following in the project directory:

```powershell
mvn javafx:run
```

### In the application

1. Click **Refresh** to search for optical drives.
2. Select a drive. Hold Ctrl to select multiple drives.
3. Choose an output folder.
4. Check the paths to HandBrakeCLI and, for Blu-rays, MakeMKV CLI.
5. Enter the desired HandBrake preset and click **Start conversion**.

## Building

For the Maven build:

```powershell
mvn clean package
```

The project uses Java 17 and JavaFX 17.0.2. The Windows script `build.bat` additionally builds an installer. It currently contains local Java, Maven, and WiX paths and may need to be adapted to your own machine.

## Output structure

Movies are saved as `OutputFolder/MovieName/MovieName.mkv`. Series are stored as `OutputFolder/SeriesName/Season 01/...mkv`. The season and episode numbers are derived from the disc information. Existing files are not overwritten; in this case, processing is aborted.

## Tests

The Python tests can be run using the standard library:

```powershell
python python\test_ripper.py
```

## Calling Python directly

The Python script can also be run without the JavaFX interface:

```powershell
python python/ripper.py --drive E:\ --output D:\Videos
```

Optional arguments are `--handbrake`, `--makemkv`, `--preset`, `--jobs` (1 or 2), and `--language` (`de` or `en`). HandBrakeCLI is used directly for DVDs; `--makemkv` is only relevant for Blu-rays.
