package com.ripper;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import javafx.application.Platform;
import javafx.collections.FXCollections;
import javafx.collections.ObservableList;
import javafx.concurrent.Task;
import javafx.event.ActionEvent;
import javafx.fxml.FXML;
import javafx.scene.control.Button;
import javafx.scene.control.ComboBox;
import javafx.scene.control.Label;
import javafx.scene.control.ListView;
import javafx.scene.control.ProgressBar;
import javafx.scene.control.SelectionMode;
import javafx.scene.control.TextArea;
import javafx.scene.control.TextField;
import javafx.stage.DirectoryChooser;
import javafx.stage.FileChooser;

public class MainController {

    private static final int MAX_PARALLEL_JOBS = 2;
    private static final int MAX_LOG_LINES = 1000;
    private static final int MAX_PENDING_LOG_LINES = 1000;
    private static final int LOG_BATCH_SIZE = 200;
    private static final Pattern DISC_NUMBER_PATTERN =
            Pattern.compile("(?i)(?<![A-Z0-9])S\\s*0*(\\d{1,2})\\s*D\\s*0*(\\d{1,3})(?![A-Z0-9])");

    @FXML
    private ListView<String> driveListView;

    @FXML
    private TextField outputField;

    @FXML
    private TextField makemkvField;

    @FXML
    private TextField handbrakeField;

    @FXML
    private TextField presetField;

    @FXML
    private Label statusLabel;

    @FXML
    private Button startButton;

    @FXML
    private ProgressBar progressBar;

    @FXML
    private TextArea logArea;

    @FXML
    private Button refreshButton;

    @FXML
    private ComboBox<String> languageSelector;

    @FXML
    private Label languageLabel;

    @FXML
    private Label titleLabel;

    @FXML
    private Label driveLabel;

    @FXML
    private Label drivePlaceholderLabel;

    @FXML
    private Label outputLabel;

    @FXML
    private Button browseButton;

    @FXML
    private Label logLabel;

    @FXML
    private Label makemkvLabel;

    @FXML
    private Label handbrakeLabel;

    @FXML
    private Label presetLabel;

    @FXML
    private Button makemkvBrowseButton;

    @FXML
    private Button handbrakeBrowseButton;

    private boolean english = true;
    private String statusGerman = "Bereit";
    private String statusEnglish = "Ready";

    private Task<List<String>> driveScanTask;
    private final ArrayBlockingQueue<String> pendingLogLines =
            new ArrayBlockingQueue<>(MAX_PENDING_LOG_LINES);
    private final AtomicBoolean logFlushScheduled = new AtomicBoolean();
    private final AtomicInteger droppedLogLines = new AtomicInteger();

    @FXML
    public void initialize() {
        driveListView.getSelectionModel().setSelectionMode(SelectionMode.MULTIPLE);
        languageSelector.setItems(FXCollections.observableArrayList("Deutsch", "English"));
        languageSelector.getSelectionModel().select("English");
        languageSelector.getSelectionModel().selectedItemProperty().addListener(
                (observable, oldLanguage, newLanguage) -> {
                    english = "English".equals(newLanguage);
                    localizeInterface();
                });
        localizeInterface();
        refreshDrives();
    }

    private String tr(String german, String englishText) {
        return english ? englishText : german;
    }

    private void localizeInterface() {
        languageLabel.setText(tr("Sprache:", "Language:"));
        titleLabel.setText(tr("DVD & Blu-ray Auto Converter", "DVD & Blu-ray Auto Converter"));
        driveLabel.setText(tr("Laufwerke (Mehrfachauswahl mit Strg):",
                "Optical drives (hold Ctrl to select multiple):"));
        drivePlaceholderLabel.setText(tr("Keine DVD/Blu-ray-Laufwerke gefunden",
                "No DVD/Blu-ray drives found"));
        refreshButton.setText(tr("Aktualisieren", "Refresh"));
        outputLabel.setText(tr("Zielordner:", "Output folder:"));
        browseButton.setText(tr("Durchsuchen", "Browse"));
        makemkvLabel.setText(tr("MakeMKV CLI:", "MakeMKV CLI:"));
        handbrakeLabel.setText(tr("HandBrake CLI:", "HandBrake CLI:"));
        presetLabel.setText(tr("HandBrake-Preset:", "HandBrake preset:"));
        makemkvBrowseButton.setText(tr("Datei...", "Browse..."));
        handbrakeBrowseButton.setText(tr("Datei...", "Browse..."));
        startButton.setText(tr("Start Conversion", "Start conversion"));
        logLabel.setText(tr("Protokoll:", "Log:"));
        statusLabel.setText(tr(statusGerman, statusEnglish));
    }

    private void setStatus(String german, String englishText) {
        statusGerman = german;
        statusEnglish = englishText;
        statusLabel.setText(tr(german, englishText));
    }

    @FXML
    public void refreshDrives() {
        if (driveScanTask != null && driveScanTask.isRunning()) {
            return;
        }

        List<String> selectedDrives = new ArrayList<>(driveListView.getSelectionModel().getSelectedItems());
        setStatus("Suche nach optischen Laufwerken...", "Searching for optical drives...");
        refreshButton.setDisable(true);

        Task<List<String>> scanTask = new Task<>() {
            @Override
            protected List<String> call() throws Exception {
                return getOpticalDriveDescriptions();
            }
        };
        driveScanTask = scanTask;

        scanTask.setOnSucceeded(event -> {
            driveScanTask = null;
            refreshButton.setDisable(false);

            ObservableList<String> drives = FXCollections.observableArrayList(scanTask.getValue());
            drives.sort(driveOrder());
            driveListView.setItems(drives);
            driveListView.getSelectionModel().clearSelection();
            for (String selectedDrive : selectedDrives) {
                int index = drives.indexOf(selectedDrive);
                if (index >= 0) {
                    driveListView.getSelectionModel().select(index);
                }
            }
            if (driveListView.getSelectionModel().getSelectedItems().isEmpty() && !drives.isEmpty()) {
                driveListView.getSelectionModel().selectFirst();
            }

            if (drives.isEmpty()) {
                setStatus("Keine DVD/Blu-ray-Laufwerke gefunden", "No DVD/Blu-ray drives found");
            } else {
                setStatus(drives.size() + " optische(s) Laufwerk(e) gefunden",
                        drives.size() + " optical drive(s) found");
            }
        });

        scanTask.setOnFailed(event -> {
            Throwable error = scanTask.getException();
            driveScanTask = null;
            refreshButton.setDisable(false);
            setStatus("Fehler bei der Laufwerkssuche", "Drive search failed");
            logArea.appendText("[" + tr("FEHLER", "ERROR") + "] "
                    + tr("Laufwerkssuche fehlgeschlagen: ", "Drive search failed: ") + error + "\n");
        });

        Thread scanThread = new Thread(scanTask, "optical-drive-scan");
        scanThread.setDaemon(true);
        scanThread.start();
    }

    private List<String> getOpticalDriveDescriptions() throws IOException, InterruptedException {
        String systemRoot = System.getenv("SystemRoot");
        if (systemRoot == null || systemRoot.isBlank()) {
            throw new IOException(tr("Die Windows-Systemvariable SystemRoot ist nicht gesetzt.",
                    "The Windows system variable SystemRoot is not set."));
        }

        File fsutil = new File(systemRoot, "System32\\fsutil.exe");
        File commandPrompt = new File(systemRoot, "System32\\cmd.exe");
        List<String> drives = new ArrayList<>();
        for (File root : File.listRoots()) {
            String drive = root.getAbsolutePath();
            String driveType = runWindowsCommand(
                    List.of(fsutil.getAbsolutePath(), "fsinfo", "drivetype", drive),
                    "Laufwerkstyp-Abfrage für " + drive);
            if (!driveType.toLowerCase(java.util.Locale.ROOT).contains("cd-rom")) {
                continue;
            }

            String label = tr("CD-ROM-Laufwerk", "CD-ROM drive");
            try {
                String volumeInfo = runWindowsCommand(
                        List.of(commandPrompt.getAbsolutePath(), "/d", "/c", "vol", drive),
                        "Datenträgernamen-Abfrage für " + drive);
                for (String line : volumeInfo.split("\\R")) {
                    int marker = line.toLowerCase(java.util.Locale.ROOT).lastIndexOf(" ist ");
                    if (marker < 0) {
                        marker = line.toLowerCase(java.util.Locale.ROOT).lastIndexOf(" is ");
                        if (marker >= 0) {
                            marker += 4;
                        }
                    } else {
                        marker += 5;
                    }
                    if (marker >= 0 && marker < line.length()) {
                        String volumeLabel = line.substring(marker).trim();
                        if (!volumeLabel.isEmpty()
                                && !volumeLabel.equalsIgnoreCase("kein Datenträger")
                                && !volumeLabel.equalsIgnoreCase("no media")) {
                            label = volumeLabel;
                            break;
                        }
                    }
                }
            } catch (IOException error) {
                label = tr("CD-ROM-Laufwerk [Disc-Name nicht lesbar]",
                        "CD-ROM drive [disc name unavailable]");
            }
            drives.add(drive + " - " + label);
        }
        return drives;
    }

    private String runWindowsCommand(List<String> command, String description)
            throws IOException, InterruptedException {
        Process process = new ProcessBuilder(command)
                .redirectErrorStream(true)
                .start();
        if (!process.waitFor(5, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            process.waitFor();
            throw new IOException(description + " hat das Zeitlimit überschritten.");
        }

        StringBuilder output = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(process.getInputStream()))) {
            String line;
            while ((line = reader.readLine()) != null) {
                if (output.length() > 0) {
                    output.append(System.lineSeparator());
                }
                output.append(line);
            }
        }
        if (process.exitValue() != 0) {
            throw new IOException(description + " fehlgeschlagen: " + output.toString().trim());
        }
        return output.toString();
    }

    @FXML
    private void handleBrowseOutput(ActionEvent event) {
        DirectoryChooser directoryChooser = new DirectoryChooser();
        directoryChooser.setTitle(tr("Zielordner auswählen", "Choose output folder"));
        File selectedDirectory = directoryChooser.showDialog(null);
        if (selectedDirectory != null && outputField != null) {
            outputField.setText(selectedDirectory.getAbsolutePath());
        }
    }

    @FXML
    private void handleBrowseMakeMkv(ActionEvent event) {
        chooseExecutable(makemkvField, tr("MakeMKV CLI auswählen", "Choose MakeMKV CLI"));
    }

    @FXML
    private void handleBrowseHandBrake(ActionEvent event) {
        chooseExecutable(handbrakeField, tr("HandBrake CLI auswählen", "Choose HandBrake CLI"));
    }

    private void chooseExecutable(TextField field, String title) {
        FileChooser fileChooser = new FileChooser();
        fileChooser.setTitle(title);
        fileChooser.getExtensionFilters().add(
                new FileChooser.ExtensionFilter("Applications", "*.exe", "*.cmd", "*.bat"));
        File selectedFile = fileChooser.showOpenDialog(null);
        if (selectedFile != null) {
            field.setText(selectedFile.getAbsolutePath());
        }
    }

    @FXML
    private void handleStart(ActionEvent event) {
        List<String> selectedDrives = new ArrayList<>(driveListView.getSelectionModel().getSelectedItems());
        String outputDir = outputField.getText();
        String makemkvPath = makemkvField.getText().trim();
        String handbrakePath = handbrakeField.getText().trim();
        String handbrakePreset = presetField.getText().trim();

        if (selectedDrives.isEmpty() || outputDir == null || outputDir.trim().isEmpty()
                || makemkvPath.isEmpty() || handbrakePath.isEmpty() || handbrakePreset.isEmpty()) {
            logArea.appendText("[" + tr("FEHLER", "ERROR") + "] "
                    + tr("Bitte wähle ein gültiges Laufwerk, einen Zielordner, beide CLI-Pfade und ein Preset aus.",
                            "Select a valid drive, output folder, both CLI paths, and a preset.") + "\n");
            return;
        }

        List<String> drivePaths = selectedDrives.stream()
                .sorted(driveOrder())
                .map(selected -> selected.split(" - ", 2)[0])
                .toList();

        startButton.setDisable(true);
        setStatus("Verarbeite " + drivePaths.size() + " Laufwerk(e)...",
                "Processing " + drivePaths.size() + " drive(s)...");
        boolean runInEnglish = english;
        languageSelector.setDisable(true);
        progressBar.setProgress(drivePaths.size() == 1 ? 0 : ProgressBar.INDETERMINATE_PROGRESS);
        clearLog();

        Task<Void> task = new Task<>() {
            @Override
            protected Void call() throws Exception {
                File script = findPythonScript();
                ExecutorService executor = Executors.newSingleThreadExecutor();
                List<Future<Integer>> processes = new ArrayList<>();
                int failures = 0;
                try {
                    for (String drivePath : drivePaths) {
                        processes.add(executor.submit(
                                () -> runDriveProcess(
                                        script,
                                        drivePath,
                                        outputDir,
                                        true,
                                        MAX_PARALLEL_JOBS,
                                        runInEnglish,
                                        makemkvPath,
                                        handbrakePath,
                                        handbrakePreset)));
                    }

                    for (int index = 0; index < processes.size(); index++) {
                        String drivePath = drivePaths.get(index);
                        try {
                            int exitCode = processes.get(index).get();
                            if (exitCode != 0) {
                                failures++;
                                appendLog("[" + (runInEnglish ? "ERROR" : "FEHLER") + "] "
                                        + (runInEnglish ? "Drive " : "Laufwerk ") + drivePath
                                        + (runInEnglish ? " exited with code " : " wurde mit Exit-Code ")
                                        + exitCode + (runInEnglish ? "." : " beendet."));
                            }
                        } catch (ExecutionException error) {
                            failures++;
                            Throwable cause = error.getCause() == null ? error : error.getCause();
                            appendLog("[" + (runInEnglish ? "ERROR" : "FEHLER") + "] "
                                    + (runInEnglish ? "Drive " : "Laufwerk ") + drivePath + ": "
                                    + cause.getMessage());
                        }
                        int completed = index + 1;
                        Platform.runLater(() -> setStatus(
                                "Laufwerke abgeschlossen: " + completed + "/" + drivePaths.size(),
                                "Drives completed: " + completed + "/" + drivePaths.size()));
                    }
                } finally {
                    executor.shutdownNow();
                }
                if (failures > 0) {
                    throw new IOException(failures + (runInEnglish
                            ? " drive(s) could not be processed successfully."
                            : " Laufwerk(e) konnten nicht erfolgreich verarbeitet werden."));
                }
                return null;
            }
        };

        task.setOnSucceeded(successEvent -> {
            startButton.setDisable(false);
            languageSelector.setDisable(false);
            setStatus("Fertig!", "Done!");
            progressBar.setProgress(1.0);
        });

        task.setOnFailed(failureEvent -> {
            Throwable error = task.getException();
            startButton.setDisable(false);
            languageSelector.setDisable(false);
            setStatus("Fehler aufgetreten", "An error occurred");
            String message = error == null
                    ? tr("Unbekannter Startfehler", "Unknown start error") : error.getMessage();
            appendLog("[" + tr("FEHLER", "ERROR") + "] "
                    + tr("Verarbeitung fehlgeschlagen: ", "Processing failed: ") + message);
        });

        Thread worker = new Thread(task, "disc-ripper");
        worker.setDaemon(true);
        worker.start();
    }

    private Comparator<String> driveOrder() {
        return Comparator.comparingInt(this::seasonNumber)
                .thenComparingInt(this::discNumber)
                .thenComparing(String.CASE_INSENSITIVE_ORDER);
    }

    private int seasonNumber(String driveDescription) {
        Matcher matcher = DISC_NUMBER_PATTERN.matcher(driveDescription);
        return matcher.find() ? Integer.parseInt(matcher.group(1)) : Integer.MAX_VALUE;
    }

    private int discNumber(String driveDescription) {
        Matcher matcher = DISC_NUMBER_PATTERN.matcher(driveDescription);
        return matcher.find() ? Integer.parseInt(matcher.group(2)) : Integer.MAX_VALUE;
    }

    private int runDriveProcess(File script, String drivePath, String outputDir, boolean updateProgress,
                                int maxParallelEncodings, boolean runInEnglish,
                                String makemkvPath, String handbrakePath, String handbrakePreset)
            throws IOException, InterruptedException {
        List<String> arguments = List.of(
                script.getAbsolutePath(),
                "--drive", drivePath,
                "--output", outputDir,
                "--makemkv", makemkvPath,
                "--handbrake", handbrakePath,
                "--preset", handbrakePreset,
                "--jobs", Integer.toString(maxParallelEncodings),
                "--language", runInEnglish ? "en" : "de");
        Process process = startPythonProcess(script, arguments);

        try (BufferedReader reader = new BufferedReader(new InputStreamReader(process.getInputStream()))) {
            String line;
            while ((line = reader.readLine()) != null) {
                final String logLine = line;
                if (updateProgress && logLine.startsWith("[PROGRESS]")) {
                    try {
                        double progress = Double.parseDouble(logLine.replace("[PROGRESS]", "").trim());
                        Platform.runLater(() -> progressBar.setProgress(progress / 100.0));
                    } catch (NumberFormatException error) {
                        appendLog("[" + (runInEnglish ? "WARNING" : "WARNUNG") + "] "
                                + (runInEnglish ? "Invalid progress message from drive "
                                        : "Ungültige Fortschrittsmeldung von Laufwerk ")
                                + drivePath + ".");
                    }
                } else if (updateProgress && logLine.startsWith("[STATUS]")) {
                    String statusText = logLine.replace("[STATUS]", "").trim();
                    Platform.runLater(() -> setStatus(statusText, statusText));
                }
                appendLog("[" + drivePath + "] " + logLine);
            }
        }
        return process.waitFor();
    }

    private Process startPythonProcess(File script, List<String> arguments) throws IOException {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        List<List<String>> interpreters = windows
                ? List.of(List.of("python"), List.of("python3"), List.of("py", "-3"))
                : List.of(List.of("python3"), List.of("python"));
        IOException lastError = null;

        for (List<String> interpreter : interpreters) {
            List<String> command = new ArrayList<>(interpreter);
            command.addAll(arguments);
            ProcessBuilder processBuilder = new ProcessBuilder(command);
            processBuilder.directory(script.getParentFile());
            processBuilder.redirectErrorStream(true);
            try {
                return processBuilder.start();
            } catch (IOException error) {
                if (lastError == null) {
                    lastError = error;
                } else {
                    lastError.addSuppressed(error);
                }
            }
        }

        String attemptedInterpreters = interpreters.stream()
                .map(interpreter -> String.join(" ", interpreter))
                .reduce((first, second) -> first + ", " + second)
                .orElse("");
        throw new IOException(tr(
                "Python 3 konnte nicht gestartet werden. Versuchte Befehle: " + attemptedInterpreters
                        + ". Bitte Python installieren und zum PATH hinzufügen.",
                "Could not start Python 3. Tried commands: " + attemptedInterpreters
                        + ". Install Python and add it to PATH."), lastError);
    }

    private void appendLog(String message) {
        String boundedMessage = message.length() > 4000
                ? message.substring(0, 4000) + (english ? " [truncated]" : " [gekürzt]")
                : message;
        if (!pendingLogLines.offer(boundedMessage)) {
            pendingLogLines.poll();
            pendingLogLines.offer(boundedMessage);
            droppedLogLines.incrementAndGet();
        }
        scheduleLogFlush();
    }

    private void clearLog() {
        pendingLogLines.clear();
        droppedLogLines.set(0);
        logArea.clear();
    }

    private void scheduleLogFlush() {
        if (logFlushScheduled.compareAndSet(false, true)) {
            Platform.runLater(this::flushLog);
        }
    }

    private void flushLog() {
        StringBuilder batch = new StringBuilder();
        int dropped = droppedLogLines.getAndSet(0);
        if (dropped > 0) {
            batch.append("[").append(tr("WARNUNG", "WARNING")).append("] ").append(dropped)
                    .append(english ? " older log lines were omitted.\n"
                            : " ältere Protokollzeilen wurden ausgelassen.\n");
        }

        for (int i = 0; i < LOG_BATCH_SIZE; i++) {
            String line = pendingLogLines.poll();
            if (line == null) {
                break;
            }
            batch.append(line).append('\n');
        }

        if (!batch.isEmpty()) {
            logArea.appendText(batch.toString());
            trimLog();
        }

        if (!pendingLogLines.isEmpty() || droppedLogLines.get() > 0) {
            Platform.runLater(this::flushLog);
        } else {
            logFlushScheduled.set(false);
            if ((!pendingLogLines.isEmpty() || droppedLogLines.get() > 0)
                    && logFlushScheduled.compareAndSet(false, true)) {
                Platform.runLater(this::flushLog);
            }
        }
    }

    private void trimLog() {
        int excessLines = logArea.getParagraphs().size() - MAX_LOG_LINES;
        if (excessLines <= 0) {
            return;
        }

        String text = logArea.getText();
        int endOfRemovedText = 0;
        for (int i = 0; i < excessLines; i++) {
            int newline = text.indexOf('\n', endOfRemovedText);
            if (newline < 0) {
                endOfRemovedText = text.length();
                break;
            }
            endOfRemovedText = newline + 1;
        }
        logArea.deleteText(0, endOfRemovedText);
    }

    private File findPythonScript() throws Exception {
        File workingDirectory = new File(System.getProperty("user.dir"));
        File script = new File(workingDirectory, "python/ripper.py");
        if (!script.isFile()) {
            script = new File(workingDirectory, "ripper/python/ripper.py");
        }

        if (!script.isFile()) {
            File codeLocation = new File(MainController.class.getProtectionDomain().getCodeSource().getLocation().toURI());
            File appDirectory = codeLocation.isFile() ? codeLocation.getParentFile() : codeLocation;
            script = new File(appDirectory, "python/ripper.py");
            if (!script.isFile() && appDirectory.getParentFile() != null
                    && appDirectory.getParentFile().getParentFile() != null) {
                script = new File(appDirectory.getParentFile().getParentFile(), "python/ripper.py");
            }
        }

        if (!script.isFile()) {
            throw new IOException(tr("Python-Skript nicht gefunden. Erwartet wird python/ripper.py neben der Anwendung.",
                    "Python script not found. Expected python/ripper.py next to the application."));
        }
        return script.getAbsoluteFile();
    }
}