import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import ripper


class LanguageTests(unittest.TestCase):
    def test_status_text_defaults_to_german(self):
        self.assertEqual(ripper.tr("Deutsch", "English"), "Deutsch")

    def test_status_text_uses_english_when_selected(self):
        with patch.object(ripper, "LANGUAGE", "en"):
            self.assertEqual(ripper.tr("Deutsch", "English"), "English")

    def test_language_option_selects_english_messages(self):
        with patch.object(ripper, "LANGUAGE", "de"), patch(
            "sys.argv",
            ["ripper.py", "--drive", "E:\\", "--output", "output", "--language", "en"],
        ):
            args = ripper.parse_args()
            self.assertEqual(args.language, "en")
            self.assertEqual(ripper.tr("Deutsch", "English"), "English")


class DiscTitleParsingTests(unittest.TestCase):
    def test_parse_handbrake_titles(self):
        output = """\
+ title 1:
+ duration: 00:22:31
+ title 2:
+ duration: 00:22:44
"""
        self.assertEqual(ripper.parse_handbrake_titles(output), [(1, 1351), (2, 1364)])

    def test_parse_makemkv_titles(self):
        output = """\
TINFO:0,9,0,"00:42:10"
TINFO:1,9,0,"00:43:02"
"""
        self.assertEqual(ripper.parse_makemkv_titles(output), [(0, 2530), (1, 2582)])

    def test_parses_disc_and_episode_names_from_makemkv(self):
        output = """\
CINFO:0,0,0,"My_Show_Season_02"
TINFO:0,2,0,"Episode 1"
TINFO:1,2,0,"Episode 2"
"""
        self.assertEqual(
            ripper.parse_makemkv_names(output),
            ("My_Show_Season_02", ["Episode 1", "Episode 2"]),
        )

    def test_parses_handbrake_title_names(self):
        output = """\
+ title 1:
+ name: Episode One
+ duration: 00:22:31
+ title 2:
+ name: Episode Two
+ duration: 00:22:44
"""
        self.assertEqual(
            ripper.parse_handbrake_title_names(output),
            ["Episode One", "Episode Two"],
        )

    def test_extracts_season_and_cleans_media_name(self):
        label = "My_Show_Staffel_03_Disc_2"
        self.assertEqual(ripper.get_season_number([label]), 3)
        self.assertEqual(ripper.clean_media_name(label), "My")
        self.assertEqual(ripper.get_season_number(["Some Show S02E03"]), 2)

    def test_extracts_series_name_and_season_from_disc_volume_id(self):
        label = "ENTERPRISE_S1D1_EN"
        self.assertEqual(ripper.get_season_number([label]), 1)
        self.assertEqual(ripper.clean_media_name(label), "ENTERPRISE")
        self.assertEqual(ripper.clean_media_name("ENTERPRISE_EN_S1D4"), "ENTERPRISE")
        self.assertEqual(ripper.clean_media_name("ENTERPRISE EU S1D4"), "ENTERPRISE")

    def test_keeps_only_the_first_cleaned_media_name_word(self):
        self.assertEqual(ripper.clean_media_name("STAR TREK S1D1 EN"), "STAR")

    def test_continues_episode_numbers_after_existing_files(self):
        with tempfile.TemporaryDirectory() as output_dir:
            season_dir = os.path.join(output_dir, "ENTERPRISE", "Season 01")
            os.makedirs(season_dir)
            for episode_number in (1, 2, 4):
                path = os.path.join(
                    season_dir,
                    f"ENTERPRISE - S01E{episode_number:02d}.mkv",
                )
                with open(path, "wb"):
                    pass

            output_paths = ripper.get_series_output_paths(
                output_dir,
                "ENTERPRISE",
                1,
                3,
            )

        self.assertEqual(
            [os.path.basename(path) for path in output_paths],
            [
                "ENTERPRISE - S01E05.mkv",
                "ENTERPRISE - S01E06.mkv",
                "ENTERPRISE - S01E07.mkv",
            ],
        )

    def test_reorders_existing_disc_episodes_and_updates_manifest(self):
        with tempfile.TemporaryDirectory() as season_dir:
            files_by_disc = {
                "enterprise_s1d1_en": ["E01", "E02"],
                "enterprise_s1d2_en": ["E03", "E04"],
                "enterprise_en_s1d5": ["E05", "E06"],
                "enterprise_en_s1d3": ["E07", "E08"],
            }
            manifest = {"discs": {}}
            for disc_key, episode_numbers in files_by_disc.items():
                manifest["discs"][disc_key] = []
                for episode_number in episode_numbers:
                    filename = f"ENTERPRISE - S01{episode_number}.mkv"
                    manifest["discs"][disc_key].append(filename)
                    with open(os.path.join(season_dir, filename), "w", encoding="utf-8") as episode:
                        episode.write(disc_key)
            manifest_path = os.path.join(season_dir, ".ripper-disc-progress.json")
            with open(manifest_path, "w", encoding="utf-8") as manifest_file:
                import json
                json.dump(manifest, manifest_file)

            ripper.reorder_processed_disc_episodes(season_dir, "ENTERPRISE", 1)

            with open(manifest_path, encoding="utf-8") as manifest_file:
                updated_manifest = json.load(manifest_file)["discs"]
            self.assertEqual(
                updated_manifest["enterprise_en_s1d3"],
                ["ENTERPRISE - S01E05.mkv", "ENTERPRISE - S01E06.mkv"],
            )
            self.assertEqual(
                updated_manifest["enterprise_en_s1d5"],
                ["ENTERPRISE - S01E07.mkv", "ENTERPRISE - S01E08.mkv"],
            )
            with open(os.path.join(season_dir, "ENTERPRISE - S01E05.mkv"), encoding="utf-8") as episode:
                self.assertEqual(episode.read(), "enterprise_en_s1d3")
            with open(os.path.join(season_dir, "ENTERPRISE - S01E07.mkv"), encoding="utf-8") as episode:
                self.assertEqual(episode.read(), "enterprise_en_s1d5")
            self.assertFalse(any(name.startswith(".ripper-episode-sort-") for name in os.listdir(season_dir)))

    def test_finds_handbrake_cli_in_windows_install_directory(self):
        with tempfile.TemporaryDirectory() as install_dir:
            cli_dir = os.path.join(install_dir, "HandBrakeCLI")
            os.makedirs(cli_dir)
            cli_path = os.path.join(cli_dir, "HandBrakeCLI.exe")
            with open(cli_path, "wb"):
                pass

            with patch.object(ripper.os, "name", "nt"):
                with patch.dict(os.environ, {"ProgramFiles": install_dir}):
                    with patch.object(ripper.shutil, "which", return_value=None):
                        self.assertEqual(ripper.find_handbrake_cli("HandBrakeCLI"), cli_path)

    def test_keeps_explicit_handbrake_cli_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cli_path = os.path.join(temp_dir, "HandBrakeCLI.exe")
            with open(cli_path, "wb"):
                pass

            self.assertEqual(ripper.find_handbrake_cli(cli_path), cli_path)

    def test_episode_encoding_uses_installed_dvd_preset(self):
        with patch.object(ripper, "run_cmd_with_progress", return_value=0) as run:
            result = ripper.encode_episode(
                "HandBrakeCLI",
                "input.mkv",
                "output.mkv",
                title=1,
            )

        self.assertEqual(result, 0)
        command = run.call_args.args[0]
        self.assertIn("--preset-import-gui", command)
        preset_index = command.index("--preset")
        self.assertEqual(command[preset_index + 1], "DVD 4k")

    def test_identifies_similar_episode_titles(self):
        titles = [(0, 2530), (1, 2582), (2, 2500), (3, 180)]
        self.assertEqual(ripper.find_episode_titles(titles), [0, 1, 2])

    def test_identifies_a_group_of_short_episodes(self):
        titles = [(0, 690), (1, 705), (2, 720), (3, 260)]
        self.assertEqual(ripper.find_episode_titles(titles), [0, 1, 2])

    def test_does_not_classify_movie_and_extras_as_series(self):
        titles = [(0, 7200), (1, 900), (2, 1200)]
        self.assertEqual(ripper.find_episode_titles(titles), [])

    def test_dvd_series_encodes_each_episode(self):
        scan_output = """\
+ title 1:
+ duration: 00:22:31
+ title 2:
+ duration: 00:22:44
+ title 3:
+ duration: 00:22:20
"""
        with tempfile.TemporaryDirectory() as output_dir:
            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 0)):
                with patch.object(ripper, "get_volume_label", return_value="My_Show_Season_02"):
                    with patch.object(ripper, "encode_episode", return_value=0) as encode:
                        result = ripper.process_dvd("D:\\", output_dir, "HandBrakeCLI")

        self.assertEqual(result, 0)
        self.assertEqual(encode.call_count, 3)
        self.assertEqual({entry.args[3] for entry in encode.call_args_list}, {1, 2, 3})
        self.assertEqual(
            sorted(os.path.basename(entry.args[2]) for entry in encode.call_args_list),
            sorted([
                "My - S02E01.mkv",
                "My - S02E02.mkv",
                "My - S02E03.mkv",
            ]),
        )
        self.assertTrue(all(
            os.path.join("My", "Season 02") in entry.args[2]
            for entry in encode.call_args_list
        ))

    def test_dvd_series_continues_after_existing_episode_files(self):
        scan_output = """\
+ title 1:
+ duration: 00:22:31
+ title 2:
+ duration: 00:22:44
"""
        with tempfile.TemporaryDirectory() as output_dir:
            season_dir = os.path.join(output_dir, "My", "Season 02")
            os.makedirs(season_dir)
            for episode_number in range(1, 5):
                with open(os.path.join(
                    season_dir,
                    f"My - S02E{episode_number:02d}.mkv",
                ), "wb"):
                    pass

            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 0)):
                with patch.object(ripper, "get_volume_label", return_value="My_Show_Season_02_Disc_2"):
                    with patch.object(ripper, "encode_episode", return_value=0) as encode:
                        result = ripper.process_dvd("D:\\", output_dir, "HandBrakeCLI")

        self.assertEqual(result, 0)
        self.assertEqual(
            sorted(os.path.basename(entry.args[2]) for entry in encode.call_args_list),
            ["My - S02E05.mkv", "My - S02E06.mkv"],
        )

    def test_dvd_does_not_rip_the_same_disc_again(self):
        scan_output = """\
+ title 1:
+ duration: 00:22:31
+ title 2:
+ duration: 00:22:44
"""

        def encode_episode(_handbrake, _source, output_path, _title):
            with open(output_path, "wb") as output_file:
                output_file.write(b"encoded video")
            return 0

        with tempfile.TemporaryDirectory() as output_dir:
            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 0)):
                with patch.object(ripper, "get_volume_label", return_value="ENTERPRISE_S1D1_EN"):
                    with patch.object(ripper, "encode_episode", side_effect=encode_episode) as encode:
                        first_result = ripper.process_dvd("D:\\", output_dir, "HandBrakeCLI")
                        second_result = ripper.process_dvd("D:\\", output_dir, "HandBrakeCLI")

            season_dir = os.path.join(output_dir, "ENTERPRISE", "Season 01")
            episode_files = [
                name for name in os.listdir(season_dir)
                if name.lower().endswith(".mkv")
            ]

        self.assertEqual(first_result, 0)
        self.assertEqual(second_result, 0)
        self.assertEqual(encode.call_count, 2)
        self.assertEqual(
            sorted(episode_files),
            ["ENTERPRISE - S01E01.mkv", "ENTERPRISE - S01E02.mkv"],
        )

    def test_dvd_continues_with_new_disc_and_skips_previous_disc(self):
        scan_output = """\
+ title 1:
+ duration: 00:22:31
+ title 2:
+ duration: 00:22:44
"""

        def encode_episode(_handbrake, _source, output_path, _title):
            with open(output_path, "wb") as output_file:
                output_file.write(b"encoded video")
            return 0

        with tempfile.TemporaryDirectory() as output_dir:
            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 0)):
                with patch.object(
                    ripper,
                    "get_volume_label",
                    side_effect=["ENTERPRISE_S1D1_EN", "ENTERPRISE_S1D2_EN", "ENTERPRISE_S1D1_EN"],
                ):
                    with patch.object(ripper, "encode_episode", side_effect=encode_episode) as encode:
                        results = [
                            ripper.process_dvd("D:\\", output_dir, "HandBrakeCLI")
                            for _ in range(3)
                        ]

            season_dir = os.path.join(output_dir, "ENTERPRISE", "Season 01")
            episode_files = sorted(
                name for name in os.listdir(season_dir)
                if name.lower().endswith(".mkv")
            )

        self.assertEqual(results, [0, 0, 0])
        self.assertEqual(encode.call_count, 4)
        self.assertEqual(
            episode_files,
            [
                "ENTERPRISE - S01E01.mkv",
                "ENTERPRISE - S01E02.mkv",
                "ENTERPRISE - S01E03.mkv",
                "ENTERPRISE - S01E04.mkv",
            ],
        )

    def test_dvd_uses_video_ts_directory_as_handbrake_source(self):
        scan_output = """\
+ title 1:
+ duration: 00:42:31
+ title 2:
+ duration: 00:42:44
"""
        with tempfile.TemporaryDirectory() as disc_root, tempfile.TemporaryDirectory() as output_dir:
            video_ts_dir = os.path.join(disc_root, "VIDEO_TS")
            os.makedirs(video_ts_dir)
            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 0)) as scan:
                with patch.object(ripper, "get_volume_label", return_value=""):
                    with patch.object(ripper, "encode_episode", return_value=0) as encode:
                        result = ripper.process_dvd(disc_root, output_dir, "HandBrakeCLI")

        self.assertEqual(result, 0)
        self.assertEqual(scan.call_args.args[0][2], video_ts_dir)
        self.assertEqual(
            {entry.args[1] for entry in encode.call_args_list},
            {video_ts_dir},
        )

    def test_bluray_series_rips_and_encodes_each_episode(self):
        info_output = """\
TINFO:0,9,0,"00:42:10"
TINFO:1,9,0,"00:43:02"
TINFO:2,9,0,"00:41:50"
"""

        def rip_titles(command, _progress_regex):
            if "mkv" in command:
                for title_id in range(3):
                    title_path = os.path.join(command[-1], f"title_t{title_id:02d}.mkv")
                    with open(title_path, "wb") as title_file:
                        title_file.write(b"mkv")
            return 0

        with tempfile.TemporaryDirectory() as output_dir:
            with patch.object(ripper, "find_makemkv_cli", return_value="makemkvcon"):
                with patch.object(ripper, "run_cmd_and_capture", return_value=(info_output, 0)):
                    with patch.object(ripper, "get_volume_label", return_value="My Show Season 1"):
                        with patch.object(ripper, "run_cmd_with_progress", side_effect=rip_titles):
                            with patch.object(ripper, "encode_episode", return_value=0) as encode:
                                result = ripper.process_bluray(
                                    "D:\\",
                                    output_dir,
                                    "makemkvcon",
                                    "HandBrakeCLI",
                                )

        self.assertEqual(result, 0)
        self.assertEqual(encode.call_count, 3)
        self.assertEqual(
            sorted(os.path.basename(entry.args[2]) for entry in encode.call_args_list),
            sorted([
                "My - S01E01.mkv",
                "My - S01E02.mkv",
                "My - S01E03.mkv",
            ]),
        )
        self.assertTrue(all(
            os.path.join("My", "Season 01") in entry.args[2]
            for entry in encode.call_args_list
        ))
        self.assertEqual(
            sorted(os.path.basename(entry.args[1]) for entry in encode.call_args_list),
            ["title_t00.mkv", "title_t01.mkv", "title_t02.mkv"],
        )

    def test_dvd_movie_keeps_main_feature_conversion(self):
        scan_output = """\
+ title 1:
+ duration: 02:00:00
+ title 2:
+ duration: 00:08:00
"""
        with tempfile.TemporaryDirectory() as output_dir:
            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 0)):
                with patch.object(ripper, "get_volume_label", return_value="My Movie"):
                    with patch.object(ripper, "run_cmd_with_progress", return_value=0) as encode:
                        result = ripper.process_dvd("D:\\", output_dir, "HandBrakeCLI")

        self.assertEqual(result, 0)
        command = encode.call_args.args[0]
        self.assertIn("--main-feature", command)
        self.assertIn("--preset-import-gui", command)
        self.assertIn(os.path.join(output_dir, "My", "My.mkv"), command)
        preset_index = command.index("--preset")
        self.assertEqual(command[preset_index + 1], "DVD 4k")

    def test_dvd_scan_error_does_not_fall_back_to_makemkv(self):
        scan_output = "libdvdread: Encrypted DVD support unavailable.\nNo title found."
        output = StringIO()

        with tempfile.TemporaryDirectory() as output_dir:
            drive = os.path.join(output_dir, "drive")
            with patch.object(ripper, "run_cmd_and_capture", return_value=(scan_output, 2)):
                with patch.object(ripper, "process_bluray") as process_bluray:
                    with patch.object(ripper, "LANGUAGE", "de"):
                        with redirect_stdout(output):
                            result = ripper.process_dvd(drive, output_dir, "HandBrakeCLI")

        self.assertEqual(result, 2)
        self.assertIn("AnyDVD; nicht enthalten", output.getvalue())
        process_bluray.assert_not_called()

    def test_episode_encodings_run_in_parallel(self):
        simultaneous_encodings = threading.Barrier(2)

        def encode(_handbrake_bin, input_path, _output_path, _title=None):
            if input_path in {"episode-1", "episode-2"}:
                simultaneous_encodings.wait(timeout=5)
            return 0

        with patch.object(ripper, "encode_episode", side_effect=encode):
            result = ripper.encode_episodes_parallel(
                "HandBrakeCLI",
                [
                    ("episode-1", "output-1.mkv", None),
                    ("episode-2", "output-2.mkv", None),
                    ("episode-3", "output-3.mkv", None),
                ],
            )

        self.assertEqual(result, 0)


if __name__ == "__main__":
    unittest.main()
