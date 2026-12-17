import os
import sys
import argparse
import ctypes
import json
import subprocess
import shutil
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor

MIN_TITLE_DURATION_SECONDS = 600
MIN_SERIES_EPISODE_DURATION_SECONDS = 1200
SERIES_RUNTIME_TOLERANCE = 0.1
SERIES_RUNTIME_MIN_TOLERANCE_SECONDS = 180
MAX_PARALLEL_ENCODINGS = 2
HANDBRAKE_PRESET = "DVD 4k"
LANGUAGE = "de"

def parse_args():
    global LANGUAGE, HANDBRAKE_PRESET
    parser = argparse.ArgumentParser(description="DVD & Blu-ray Auto Converter")
    parser.add_argument("--drive", required=True, help="Pfad zum Laufwerk, z.B. E:\\")
    parser.add_argument("--output", required=True, help="Zielverzeichnis")
    parser.add_argument("--handbrake", default="HandBrakeCLI", help="Pfad zu HandBrakeCLI")
    parser.add_argument("--makemkv", default="makemkvcon", help="Pfad zu makemkvcon")
    parser.add_argument("--preset", default=HANDBRAKE_PRESET, help="HandBrake-Preset")
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=MAX_PARALLEL_ENCODINGS,
                        help="Maximale Anzahl gleichzeitiger Encodierungen")
    parser.add_argument("--language", choices=("de", "en"), default="de",
                        help="Language for status messages")
    args = parser.parse_args()
    LANGUAGE = args.language
    HANDBRAKE_PRESET = args.preset
    return args

def tr(german, english):
    return english if LANGUAGE == "en" else german

def normalize_drive_path(drive_path):
    if re.fullmatch(r"[A-Za-z]:", drive_path.strip()):
        return drive_path.strip() + os.sep
    return drive_path

def detect_disc_type(drive_path):
    print(f"[STATUS] {tr('Überprüfe Disc-Typ...', 'Checking disc type...')}")
    sys.stdout.flush()

    drive_path = normalize_drive_path(drive_path)
    bdmv_path = os.path.join(drive_path, "BDMV")
    video_ts_path = os.path.join(drive_path, "VIDEO_TS")

    if os.path.exists(bdmv_path):
        return "BLURAY"
    elif os.path.exists(video_ts_path):
        return "DVD"
    else:
        if os.path.exists(drive_path):
            return "DVD"
        return "UNKNOWN"

def run_cmd_with_progress(cmd, progress_regex):
    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as error:
        print(f"[STATUS] {tr('Fehler: ', 'Error: ')}{cmd[0]} {tr('konnte nicht gestartet werden. Bitte das CLI-Programm installieren oder seinen Pfad angeben.', 'could not be started. Install the CLI tool or specify its path.')} ({error})")
        sys.stdout.flush()
        return 127

    for line in iter(process.stdout.readline, ''):
        line_clean = line.strip()
        if line_clean:
            print(f"[LOG] {line_clean}")
            if progress_regex:
                match = re.search(progress_regex, line_clean)
                if match:
                    val = match.group(1)
                    print(f"[PROGRESS] {val}")
            sys.stdout.flush()
    process.stdout.close()
    return process.wait()

def run_cmd_and_capture(cmd):
    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as error:
        print(f"[STATUS] {tr('Fehler: ', 'Error: ')}{cmd[0]} {tr('konnte nicht gestartet werden. Bitte das CLI-Programm installieren oder seinen Pfad angeben.', 'could not be started. Install the CLI tool or specify its path.')} ({error})")
        sys.stdout.flush()
        return "", 127

    output = []
    for line in iter(process.stdout.readline, ''):
        line_clean = line.strip()
        if line_clean:
            print(f"[LOG] {line_clean}")
            output.append(line_clean)
            sys.stdout.flush()
    process.stdout.close()
    return "\n".join(output), process.wait()

def parse_duration_seconds(value):
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})", value)
    if not match:
        return None
    hours, minutes, seconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds

def parse_handbrake_titles(output):
    titles = []
    current_title = None
    for line in output.splitlines():
        title_match = re.search(r"\+\s*title\s+(\d+):", line, re.IGNORECASE)
        if title_match:
            if current_title is not None:
                titles.append(current_title)
            current_title = [int(title_match.group(1)), None]
            continue

        duration_match = re.search(r"\+\s*duration:\s*(\d+:\d{2}:\d{2})", line, re.IGNORECASE)
        if current_title is not None and duration_match:
            current_title[1] = parse_duration_seconds(duration_match.group(1))

    if current_title is not None:
        titles.append(current_title)
    return [(title_id, duration) for title_id, duration in titles if duration is not None]

def parse_makemkv_titles(output):
    titles = []
    pattern = re.compile(r'^TINFO:(\d+),9,0,"?(\d+:\d{2}:\d{2})"?$')
    for line in output.splitlines():
        match = pattern.match(line)
        if match:
            duration = parse_duration_seconds(match.group(2))
            if duration is not None:
                titles.append((int(match.group(1)), duration))
    return titles

def parse_handbrake_title_names(output):
    names = []
    current_title = None
    for line in output.splitlines():
        title_match = re.search(r"\+\s*title\s+(\d+):", line, re.IGNORECASE)
        if title_match:
            current_title = int(title_match.group(1))
            continue

        name_match = re.search(r"\+\s*name:\s*(.+?)\s*$", line, re.IGNORECASE)
        if current_title is not None and name_match:
            names.append(name_match.group(1).strip())
    return names

def parse_makemkv_names(output):
    disc_name = None
    title_names = []
    for line in output.splitlines():
        disc_match = re.match(r'^CINFO:(?:2|30|32),0,"(.*)"$', line)
        if disc_match and not disc_name:
            disc_name = disc_match.group(1).replace(r'\"', '"').strip()
            continue

        title_match = re.match(r'^TINFO:\d+,2,0,"(.*)"$', line)
        if title_match:
            title_names.append(title_match.group(1).replace(r'\"', '"').strip())
    return disc_name, title_names

def resolve_makemkv_disc(makemkv_bin, drive):
    drive_letter = os.path.splitdrive(normalize_drive_path(drive))[0].upper()
    if not drive_letter:
        return "disc:0"

    list_cmd = [makemkv_bin, "--robot", "info", "disc:999"]
    list_output, _ = run_cmd_and_capture(list_cmd)
    for line in list_output.splitlines():
        drv_match = re.match(r'^DRV:(\d+),\d+,\d+,\d+,"[^"]*","[^"]*","([A-Za-z]:)"', line)
        if drv_match and drv_match.group(2).upper() == drive_letter:
            return f"disc:{drv_match.group(1)}"
    return "disc:0"

def get_volume_label(drive):
    if os.name != "nt":
        return None

    drive = normalize_drive_path(drive)
    volume_label = ctypes.create_unicode_buffer(261)
    volume_serial = ctypes.c_uint32()
    max_component_length = ctypes.c_uint32()
    filesystem_flags = ctypes.c_uint32()
    get_volume_information = ctypes.WinDLL("kernel32", use_last_error=True).GetVolumeInformationW
    get_volume_information.argtypes = (
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_wchar_p,
        ctypes.c_uint32,
    )
    get_volume_information.restype = ctypes.c_int

    succeeded = get_volume_information(
        drive,
        volume_label,
        len(volume_label),
        ctypes.byref(volume_serial),
        ctypes.byref(max_component_length),
        ctypes.byref(filesystem_flags),
        None,
        0,
    )
    return volume_label.value.strip() if succeeded and volume_label.value.strip() else None

def get_season_number(names):
    season_pattern = re.compile(
        r"\b(?:season|staffel)\s*[-_. ]*0*(\d{1,2})\b|\bS0*(\d{1,2})(?:(?:E|D)0*\d{1,3})?\b",
        re.IGNORECASE,
    )
    for name in names:
        if not name:
            continue
        match = season_pattern.search(name.replace("_", " "))
        if match:
            return int(match.group(1) or match.group(2))
    return 1

def clean_media_name(name):
    name = name.replace("_", " ").replace(".", " ")
    name = re.sub(
        r"\bS0*\d{1,2}D\d{1,3}\s+(?:EN|ENG|DE|GER|FR|FRA|IT|ES)\b",
        " ",
        name,
    )
    name = re.sub(r"\b(?:EN|ENG|DE|GER|FR|FRA|IT|ES)\b", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"\b(?:season|staffel)\s*[- ]*0*\d{1,2}\b", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"\bS0*\d{1,2}(?:(?:E|D)0*\d{1,3})?\b", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"\b(?:disc|disk|dvd)\s*#?\s*\d*\b", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"\b(?:blu[\s-]?ray|bdmv|video(?:\s+ts)?)\b", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"\s+", " ", name).strip(" -_")
    name = re.sub(r'[<>:"/\\|?*]', "_", name).rstrip(" .")
    return name

def resolve_media_name(drive, title_names, media_type, volume_label=None):
    if volume_label is None:
        volume_label = get_volume_label(drive)
    for candidate in [volume_label, *title_names]:
        if not candidate:
            continue
        name = clean_media_name(candidate)
        if name and not re.fullmatch(
            r"(?:title|main feature|unknown|dvd|dvd video|video|ts|disc|disk|blu[\s-]?ray)\s*\d*",
            name,
            re.IGNORECASE,
        ):
            return name

    drive_letter = os.path.splitdrive(drive)[0].rstrip(":\\/")
    fallback_name = f"{media_type} {drive_letter}".strip()
    print(f"[{tr('WARNUNG', 'WARNING')}] {tr('Kein brauchbarer Disc-/Titelnamen erkannt; verwende', 'No usable disc/title name found; using')} '{fallback_name}'.")
    sys.stdout.flush()
    return clean_media_name(fallback_name)

def get_movie_output_path(output_dir, movie_name):
    movie_dir = os.path.join(output_dir, movie_name)
    os.makedirs(movie_dir, exist_ok=True)
    return os.path.join(movie_dir, f"{movie_name}.mkv")

def get_series_output_paths(output_dir, series_name, season_number, episode_count):
    season_dir = os.path.join(output_dir, series_name, f"Season {season_number:02d}")
    os.makedirs(season_dir, exist_ok=True)
    episode_pattern = re.compile(
        rf"^{re.escape(series_name)} - S{season_number:02d}E(\d+)\.mkv$",
        re.IGNORECASE,
    )
    existing_episode_numbers = [
        int(match.group(1))
        for filename in os.listdir(season_dir)
        if (match := episode_pattern.fullmatch(filename))
    ]
    first_episode_number = max(existing_episode_numbers, default=0) + 1
    return [
        os.path.join(season_dir, f"{series_name} - S{season_number:02d}E{episode_number:02d}.mkv")
        for episode_number in range(first_episode_number, first_episode_number + episode_count)
    ]

def get_disc_key(volume_label, disc_name, title_names, disc_titles):
    for candidate in [volume_label, disc_name]:
        if candidate and candidate.strip():
            return candidate.strip().casefold()
    if title_names:
        return "|".join(name.strip().casefold() for name in title_names if name.strip())
    if disc_titles:
        return "|".join(f"{title_id}:{duration}" for title_id, duration in disc_titles)
    return None

def get_processed_disc_manifest(season_dir):
    manifest_path = os.path.join(season_dir, ".ripper-disc-progress.json")
    if not os.path.exists(manifest_path):
        return manifest_path, {}

    try:
        with open(manifest_path, encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Disc-Protokoll kann nicht gelesen werden: {manifest_path}: {error}") from error

    if not isinstance(manifest, dict) or not isinstance(manifest.get("discs"), dict):
        raise RuntimeError(f"Disc-Protokoll hat ein ungültiges Format: {manifest_path}")
    return manifest_path, manifest["discs"]

def save_processed_disc_manifest(manifest_path, processed_discs):
    season_dir = os.path.dirname(manifest_path)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=season_dir,
            prefix=".ripper-disc-progress-",
            suffix=".tmp",
            delete=False,
        ) as manifest_file:
            temp_path = manifest_file.name
            json.dump({"discs": processed_discs}, manifest_file, indent=2)
            manifest_file.write("\n")
        os.replace(temp_path, manifest_path)
    except OSError as error:
        raise RuntimeError(f"Disc-Protokoll kann nicht gespeichert werden: {manifest_path}: {error}") from error
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

def record_processed_disc(season_dir, disc_key, output_paths):
    manifest_path, processed_discs = get_processed_disc_manifest(season_dir)
    processed_discs[disc_key] = [os.path.basename(path) for path in output_paths]
    save_processed_disc_manifest(manifest_path, processed_discs)

def reorder_processed_disc_episodes(season_dir, series_name, season_number):
    manifest_path, processed_discs = get_processed_disc_manifest(season_dir)
    disc_pattern = re.compile(r"(?<![A-Z0-9])S0*(\d{1,2})D0*(\d{1,3})(?![A-Z0-9])", re.IGNORECASE)
    ordered_discs = []
    for disc_key, filenames in processed_discs.items():
        match = disc_pattern.search(disc_key)
        if not match or int(match.group(1)) != season_number:
            print(f"[{tr('WARNUNG', 'WARNING')}] {tr('Disc-Reihenfolge nicht erkennbar; lasse', 'Disc order could not be determined; keeping')} '{disc_key}' {tr('unverändert.', 'unchanged.')}")
            sys.stdout.flush()
            return
        ordered_discs.append((int(match.group(2)), disc_key, filenames))
    if len(ordered_discs) < 2:
        return
    ordered_discs.sort(key=lambda disc: (disc[0], disc[1]))

    episode_pattern = re.compile(
        rf"^{re.escape(series_name)} - S{season_number:02d}E(\d+)\.mkv$",
        re.IGNORECASE,
    )
    source_paths = []
    for _, _, filenames in ordered_discs:
        disc_paths = []
        for filename in filenames:
            match = episode_pattern.fullmatch(filename)
            path = os.path.join(season_dir, filename)
            if not match or not os.path.isfile(path):
                raise RuntimeError(f"Disc-Protokoll verweist auf eine fehlende/ungültige Folge: {path}")
            disc_paths.append((int(match.group(1)), path))
        source_paths.extend(path for _, path in sorted(disc_paths))

    if len(set(source_paths)) != len(source_paths):
        raise RuntimeError("Disc-Protokoll enthält doppelte Episodendateien; Reihenfolge wurde nicht geändert.")

    current_numbers = [
        int(match.group(1))
        for path in source_paths
        if (match := episode_pattern.fullmatch(os.path.basename(path)))
    ]
    first_episode_number = min(current_numbers)
    target_paths = [
        os.path.join(
            season_dir,
            f"{series_name} - S{season_number:02d}E{episode_number:02d}.mkv",
        )
        for episode_number in range(first_episode_number, first_episode_number + len(source_paths))
    ]
    source_set = set(source_paths)
    conflicts = [path for path in target_paths if os.path.exists(path) and path not in source_set]
    if conflicts:
        raise RuntimeError(
            "Kann Episoden nicht nach Disc-Nummer sortieren, weil nicht protokollierte Dateien "
            f"die Zielnamen belegen: {', '.join(conflicts)}"
        )
    if source_paths == target_paths:
        return

    staged_paths = {}
    installed_targets = []
    try:
        for source_path in source_paths:
            descriptor, temp_path = tempfile.mkstemp(
                prefix=".ripper-episode-sort-",
                suffix=".tmp",
                dir=season_dir,
            )
            os.close(descriptor)
            os.remove(temp_path)
            os.replace(source_path, temp_path)
            staged_paths[source_path] = temp_path

        for source_path, target_path in zip(source_paths, target_paths):
            os.replace(staged_paths[source_path], target_path)
            installed_targets.append((target_path, staged_paths[source_path]))

        updated_discs = {}
        path_to_target = dict(zip(source_paths, target_paths))
        for _, disc_key, filenames in ordered_discs:
            disc_paths = sorted(
                (os.path.join(season_dir, filename) for filename in filenames),
                key=lambda path: int(episode_pattern.fullmatch(os.path.basename(path)).group(1)),
            )
            updated_discs[disc_key] = [
                os.path.basename(path_to_target[path])
                for path in disc_paths
            ]
        save_processed_disc_manifest(manifest_path, updated_discs)
    except Exception as error:
        for target_path, temp_path in reversed(installed_targets):
            if os.path.exists(target_path):
                os.replace(target_path, temp_path)
        for source_path, temp_path in staged_paths.items():
            if os.path.exists(temp_path):
                os.replace(temp_path, source_path)
        raise RuntimeError(f"Disc-Folgen konnten nicht sicher umsortiert werden: {error}") from error

def is_disc_complete(output_dir, series_name, season_number, disc_key):
    if not disc_key:
        return False
    season_dir = os.path.join(output_dir, series_name, f"Season {season_number:02d}")
    if not os.path.isdir(season_dir):
        return False
    _, processed_discs = get_processed_disc_manifest(season_dir)
    episode_files = processed_discs.get(disc_key)
    return bool(episode_files) and all(
        os.path.isfile(os.path.join(season_dir, filename))
        for filename in episode_files
    )

def refuse_overwriting(output_paths):
    existing_paths = [path for path in output_paths if os.path.exists(path)]
    if not existing_paths:
        return False

    print(f"[STATUS] {tr('Abbruch: Diese Ausgabedatei(en) existieren bereits und werden nicht überschrieben:', 'Aborted: These output file(s) already exist and will not be overwritten:')}")
    for path in existing_paths:
        print(f"[STATUS] {path}")
    sys.stdout.flush()
    return True

def find_episode_titles(titles):
    candidates = [
        (title_id, duration)
        for title_id, duration in titles
        if duration >= MIN_TITLE_DURATION_SECONDS
    ]
    largest_group = []
    for _, center_duration in candidates:
        tolerance = max(
            SERIES_RUNTIME_MIN_TOLERANCE_SECONDS,
            int(center_duration * SERIES_RUNTIME_TOLERANCE),
        )
        group = [
            (title_id, duration)
            for title_id, duration in candidates
            if abs(duration - center_duration) <= tolerance
        ]
        is_series_group = (
            len(group) >= 2 and center_duration >= MIN_SERIES_EPISODE_DURATION_SECONDS
        ) or len(group) >= 3
        if is_series_group and len(group) > len(largest_group):
            largest_group = group
    return [title_id for title_id, _ in sorted(largest_group)]

def encode_episode(handbrake_bin, input_path, output_path, title=None):
    handbrake_cmd = [
        handbrake_bin,
        "--preset-import-gui",
        "-i", input_path,
        "-o", output_path,
        "--format", "av_mkv",
    ]
    if title is not None:
        handbrake_cmd.extend(["--title", str(title)])
    handbrake_cmd.extend(["--preset", HANDBRAKE_PRESET])
    print(f"[LOG] {tr('Ausführung:', 'Running:')} {' '.join(handbrake_cmd)}")
    sys.stdout.flush()
    return run_cmd_with_progress(handbrake_cmd, r"Encoding:.*?, ([\d\.]+) %")

def encode_episodes_parallel(handbrake_bin, episodes, max_parallel_encodings=MAX_PARALLEL_ENCODINGS):
    if not episodes:
        return 0

    worker_count = min(max_parallel_encodings, len(episodes))
    print(f"[STATUS] {tr('Konvertiere', 'Converting')} {len(episodes)} {tr('Folgen mit bis zu', 'episodes using up to')} {worker_count} {tr('parallelen Encodierungen...', 'parallel encodings...')}")
    sys.stdout.flush()
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        results = executor.map(
            lambda episode: encode_episode(
                handbrake_bin,
                episode[0],
                episode[1],
                episode[2],
            ),
            episodes,
        )
        exit_codes = list(results)
    return next((exit_code for exit_code in exit_codes if exit_code != 0), 0)

def find_handbrake_cli(executable):
    if os.path.isfile(executable) or shutil.which(executable):
        return executable

    if os.name == "nt":
        install_dirs = [
            os.environ.get("ProgramFiles(x86)"),
            os.environ.get("ProgramFiles"),
            os.environ.get("ProgramW6432"),
        ]
        for install_dir in dict.fromkeys(path for path in install_dirs if path):
            for folder in ("HandBrakeCLI", "HandBrake"):
                candidate = os.path.join(install_dir, folder, "HandBrakeCLI.exe")
                if os.path.isfile(candidate):
                    return candidate

    return executable

def find_makemkv_cli(executable):
    if os.path.isfile(executable) or shutil.which(executable):
        return executable

    if os.name == "nt":
        install_dirs = [
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("ProgramFiles", r"C:\Program Files")
        ]
        for install_dir in install_dirs:
            for name in ("makemkvcon64.exe", "makemkvcon.exe"):
                candidate = os.path.join(install_dir, "MakeMKV", name)
                if os.path.isfile(candidate):
                    return candidate

    return executable

def get_dvd_source(drive):
    drive = normalize_drive_path(drive)
    video_ts_path = os.path.join(drive, "VIDEO_TS")
    return video_ts_path if os.path.isdir(video_ts_path) else drive

def process_bluray(drive, output_dir, makemkv_bin, handbrake_bin,
                   max_parallel_encodings=MAX_PARALLEL_ENCODINGS):
    print(f"[STATUS] {tr('Blu-ray erkannt. Prüfe Disc-Titel...', 'Blu-ray detected. Checking disc titles...')}")
    sys.stdout.flush()

    drive = normalize_drive_path(drive)
    temp_mkv_dir = os.path.join(output_dir, "_temp_mkv")
    os.makedirs(temp_mkv_dir, exist_ok=True)
    makemkv_bin = find_makemkv_cli(makemkv_bin)
    handbrake_bin = find_handbrake_cli(handbrake_bin)

    try:
        disc_spec = resolve_makemkv_disc(makemkv_bin, drive)
        info_cmd = [makemkv_bin, "--robot", "info", disc_spec]
        print(f"[LOG] {tr('Ausführung:', 'Running:')} {' '.join(info_cmd)}")
        sys.stdout.flush()
        info_output, ret = run_cmd_and_capture(info_cmd)
        if ret != 0:
            print(f"[STATUS] {tr('MakeMKV konnte die Disc-Titel nicht lesen (Exit-Code', 'MakeMKV could not read disc titles (exit code')} {ret}).")
            return ret

        disc_titles = parse_makemkv_titles(info_output)
        if not disc_titles:
            print(f"[STATUS] {tr('Fehler: MakeMKV lieferte keine lesbaren Titellaufzeiten.', 'Error: MakeMKV returned no readable title durations.')}")
            return 1
        disc_name, title_names = parse_makemkv_names(info_output)
        volume_label = get_volume_label(drive)
        media_name = resolve_media_name(
            drive,
            [disc_name, *title_names],
            "Blu-ray",
            volume_label,
        )
        season_number = get_season_number([volume_label, disc_name, *title_names])
        episode_titles = find_episode_titles(disc_titles)
        disc_key = get_disc_key(volume_label, disc_name, title_names, disc_titles)
        if episode_titles and is_disc_complete(output_dir, media_name, season_number, disc_key):
            print(f"[STATUS] {tr('Diese Serien-Disc wurde bereits vollständig gerippt; überspringe sie.', 'This series disc has already been fully ripped; skipping it.')}")
            return 0

        if episode_titles:
            final_outputs = get_series_output_paths(output_dir, media_name, season_number, len(episode_titles))
            if refuse_overwriting(final_outputs):
                return 1
            title_selection = "all"
        else:
            final_output = get_movie_output_path(output_dir, media_name)
            if refuse_overwriting([final_output]):
                return 1
            main_title_id = max(disc_titles, key=lambda item: item[1])[0]
            title_selection = str(main_title_id)

        print(f"[STATUS] {tr('Starte MakeMKV Ripping...', 'Starting MakeMKV ripping...')}")
        sys.stdout.flush()
        makemkv_cmd = [
            makemkv_bin,
            "--robot",
            f"--minlength={MIN_TITLE_DURATION_SECONDS}",
            "mkv",
            disc_spec,
            title_selection,
            temp_mkv_dir
        ]
        print(f"[LOG] {tr('Ausführung:', 'Running:')} {' '.join(makemkv_cmd)}")
        sys.stdout.flush()
        ret = run_cmd_with_progress(makemkv_cmd, r"PRGV:.*?,.*?,(\d+)")

        mkv_files = [
            os.path.join(temp_mkv_dir, filename)
            for filename in os.listdir(temp_mkv_dir)
            if filename.lower().endswith(".mkv")
        ]

        if (ret != 0 or not mkv_files) and not episode_titles and os.path.isdir(os.path.join(drive, "BDMV")):
            print(f"[STATUS] {tr('Direktes MKV-Ripping fehlgeschlagen; versuche entschlüsseltes Backup-Fallback...', 'Direct MKV rip failed; trying decrypted backup fallback...')}")
            sys.stdout.flush()
            backup_dir = os.path.join(temp_mkv_dir, "backup")
            backup_cmd = [
                makemkv_bin,
                "--robot",
                "backup",
                "--decrypt",
                disc_spec,
                backup_dir,
            ]
            print(f"[LOG] {tr('Ausführung:', 'Running:')} {' '.join(backup_cmd)}")
            sys.stdout.flush()
            run_cmd_with_progress(backup_cmd, r"PRGV:.*?,.*?,(\d+)")
            stream_dir = os.path.join(backup_dir, "BDMV", "STREAM")
            if os.path.isdir(stream_dir):
                m2ts_files = [
                    os.path.join(stream_dir, filename)
                    for filename in os.listdir(stream_dir)
                    if filename.lower().endswith(".m2ts")
                ]
                if m2ts_files:
                    mkv_files = [max(m2ts_files, key=os.path.getsize)]
                    ret = 0

        if ret != 0:
            print(f"[STATUS] {tr('MakeMKV konnte die Disc nicht rippen (Exit-Code', 'MakeMKV could not rip the disc (exit code')} {ret}).")
            return ret

        if not mkv_files:
            print(f"[STATUS] {tr('Fehler: MakeMKV war erfolgreich, hat aber keine MKV-Datei erzeugt.', 'Error: MakeMKV succeeded but did not create an MKV file.')}")
            return 1

        if episode_titles:
            print(f"[STATUS] {tr('Serie erkannt:', 'Series detected:')} {len(episode_titles)} {tr('Folgen werden konvertiert...', 'episodes will be converted...')}")
            print(f"[STATUS] {tr('Serienname:', 'Series:')} {media_name} | {tr('Staffel', 'Season')}: {season_number:02d}")
            episodes = []
            for final_output, title_id in zip(final_outputs, episode_titles):
                title_file = next(
                    (
                        path for path in mkv_files
                        if re.search(rf"_t0*{title_id}\.mkv$", os.path.basename(path), re.IGNORECASE)
                    ),
                    None,
                )
                if title_file is None:
                    print(f"[STATUS] {tr('Fehler: MKV-Datei für Disc-Titel', 'Error: MKV file for disc title')} {title_id} {tr('fehlt.', 'is missing.')}")
                    return 1
                episodes.append((title_file, final_output, None))
            ret = encode_episodes_parallel(handbrake_bin, episodes, max_parallel_encodings)
            if ret == 0 and disc_key:
                season_dir = os.path.dirname(final_outputs[0])
                record_processed_disc(season_dir, disc_key, final_outputs)
                reorder_processed_disc_episodes(season_dir, media_name, season_number)
            elif ret != 0:
                for output_path in final_outputs:
                    if os.path.isfile(output_path):
                        os.remove(output_path)
        else:
            largest_mkv = max(mkv_files, key=os.path.getsize)
            print(f"[LOG] {tr('Hauptfilm identifiziert:', 'Main feature identified:')} {largest_mkv}")
            print(f"[STATUS] {tr('Starte HandBrake Encoding...', 'Starting HandBrake encoding...')}")
            sys.stdout.flush()
            print(f"[STATUS] {tr('Filmname:', 'Movie:')} {media_name}")
            ret = encode_episode(handbrake_bin, largest_mkv, final_output)

        return ret
    finally:
        try:
            shutil.rmtree(temp_mkv_dir)
        except OSError as error:
            print(f"[LOG] {tr('Aufräumwarnung:', 'Cleanup warning:')} {error}")

def process_dvd(drive, output_dir, handbrake_bin,
                max_parallel_encodings=MAX_PARALLEL_ENCODINGS):
    print(f"[STATUS] {tr('DVD erkannt. Prüfe Disc-Titel...', 'DVD detected. Checking disc titles...')}")
    sys.stdout.flush()
    handbrake_bin = find_handbrake_cli(handbrake_bin)
    dvd_source = get_dvd_source(drive)

    scan_cmd = [
        handbrake_bin,
        "-i", dvd_source,
        "--scan",
        "--title", "0",
    ]
    print(f"[LOG] {tr('Ausführung:', 'Running:')} {' '.join(scan_cmd)}")
    sys.stdout.flush()
    scan_output, ret = run_cmd_and_capture(scan_cmd)
    disc_titles = parse_handbrake_titles(scan_output)

    if (ret != 0 and not disc_titles) or "Encrypted DVD support unavailable" in scan_output:
        print(f"[STATUS] {tr('HandBrakeCLI kann diese DVD nicht lesen. Für lesbare DVDs ist AnyDVD nicht erforderlich. Falls die Disc eine separate Zugriffslösung benötigt, musst du diese selbst und rechtmäßig bereitstellen (z. B. AnyDVD; nicht enthalten).', 'HandBrakeCLI cannot read this DVD. AnyDVD is not required for DVDs HandBrake can read. If the disc requires separate access software, you must provide it yourself and use it lawfully (for example, AnyDVD; not included).')}")
        sys.stdout.flush()
        return ret if ret != 0 else 1

    if not disc_titles:
        print(f"[STATUS] {tr('Fehler: HandBrake lieferte keine lesbaren DVD-Titellaufzeiten.', 'Error: HandBrake returned no readable DVD title durations.')}")
        return 1

    title_names = parse_handbrake_title_names(scan_output)
    volume_label = get_volume_label(drive)
    media_name = resolve_media_name(drive, title_names, "DVD", volume_label)
    season_number = get_season_number([volume_label, *title_names])
    episode_titles = find_episode_titles(disc_titles)
    if episode_titles:
        disc_key = get_disc_key(volume_label, None, title_names, disc_titles)
        if is_disc_complete(output_dir, media_name, season_number, disc_key):
            print(f"[STATUS] {tr('Diese Serien-Disc wurde bereits vollständig gerippt; überspringe sie.', 'This series disc has already been fully ripped; skipping it.')}")
            return 0
        print(f"[STATUS] {tr('Serie erkannt:', 'Series detected:')} {len(episode_titles)} {tr('Folgen werden konvertiert...', 'episodes will be converted...')}")
        print(f"[STATUS] {tr('Serienname:', 'Series:')} {media_name} | {tr('Staffel', 'Season')}: {season_number:02d}")
        final_outputs = get_series_output_paths(output_dir, media_name, season_number, len(episode_titles))
        if refuse_overwriting(final_outputs):
            return 1
        episodes = []
        for final_output, title_id in zip(final_outputs, episode_titles):
            episodes.append((dvd_source, final_output, title_id))
        ret = encode_episodes_parallel(handbrake_bin, episodes, max_parallel_encodings)
        if ret == 0 and disc_key:
            season_dir = os.path.dirname(final_outputs[0])
            record_processed_disc(season_dir, disc_key, final_outputs)
            reorder_processed_disc_episodes(season_dir, media_name, season_number)
        elif ret != 0:
            for output_path in final_outputs:
                if os.path.isfile(output_path):
                    os.remove(output_path)
        return ret

    print(f"[STATUS] {tr('Keine Serie erkannt. Konvertiere das Hauptmerkmal...', 'No series detected. Converting the main feature...')}")
    sys.stdout.flush()
    print(f"[STATUS] {tr('Filmname:', 'Movie:')} {media_name}")
    final_output = get_movie_output_path(output_dir, media_name)
    if refuse_overwriting([final_output]):
        return 1
    handbrake_cmd = [
        handbrake_bin,
        "--preset-import-gui",
        "-i", dvd_source,
        "-o", final_output,
        "--format", "av_mkv",
        "--main-feature",
        "--preset", HANDBRAKE_PRESET
    ]
    print(f"[LOG] {tr('Ausführung:', 'Running:')} {' '.join(handbrake_cmd)}")
    sys.stdout.flush()
    return run_cmd_with_progress(handbrake_cmd, r"Encoding:.*?, ([\d\.]+) %")

def main():
    args = parse_args()

    if not os.path.exists(args.output):
        os.makedirs(args.output, exist_ok=True)

    disc_type = detect_disc_type(args.drive)
    print(f"[LOG] {tr('Erkannter Typ:', 'Detected type:')} {disc_type}")

    if disc_type == "BLURAY":
        res = process_bluray(
            args.drive,
            args.output,
            args.makemkv,
            args.handbrake,
            args.jobs,
        )
    elif disc_type == "DVD":
        res = process_dvd(
            args.drive,
            args.output,
            args.handbrake,
            args.jobs,
        )
    else:
        print(f"[STATUS] {tr('Fehler: Kein gültiges DVD/Blu-ray Format erkannt.', 'Error: No valid DVD/Blu-ray format detected.')}")
        sys.exit(1)

    if res == 0:
        print(f"[STATUS] {tr('Konvertierung erfolgreich beendet.', 'Conversion completed successfully.')}")
        print("[PROGRESS] 100")
    else:
        print(f"[STATUS] {tr('Fehler beim Konvertierungsprozess.', 'Error during conversion.')}")
        sys.exit(res)

if __name__ == "__main__":
    main()