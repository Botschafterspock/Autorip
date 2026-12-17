@echo off
setlocal
cd /d "%~dp0"

:: ===================================================================
:: PFADE & EINSTELLUNGEN
:: ===================================================================
set "JAVA_HOME=C:\Program Files\Java\jdk-21.0.12.1"
set "MAVEN_HOME=C:\Users\Botschafterspock\Downloads\apache-maven-3.9.16-bin\apache-maven-3.9.16"
set "WIX_HOME=C:\wix314"
set "PATH=%JAVA_HOME%\bin;%MAVEN_HOME%\bin;%WIX_HOME%;%PATH%"

:: ===================================================================
:: 1. WIX TOOLSET V3.14 AUTOMATISCH BEREITSTELLEN (FALLS FEHLT)
:: ===================================================================
if not exist "%WIX_HOME%\candle.exe" (
    echo ====================================
    echo Lade WiX Toolset v3.14 herunter...
    echo ====================================
    powershell -NoProfile -Command "New-Item -ItemType Directory -Force -Path '%WIX_HOME%' | Out-Null; $url = ((Invoke-RestMethod 'https://api.github.com/repos/wixtoolset/wix3/releases/latest').assets | Where-Object { $_.name -eq 'wix314-binaries.zip' }).browser_download_url; Invoke-WebRequest -Uri $url -OutFile \"$env:TEMP\wix314.zip\"; Expand-Archive -Path \"$env:TEMP\wix314.zip\" -DestinationPath '%WIX_HOME%' -Force"
    if not exist "%WIX_HOME%\candle.exe" (
        echo [FEHLER] WiX v3.14 konnte nicht automatisch geladen werden!
        pause
        exit /b 1
    )
)

:: ===================================================================
:: 2. MAVEN BUILD (JAR ERZEUGEN)
:: ===================================================================
echo.
echo ====================================
echo 1. Starte Maven Build...
echo ====================================
call mvn clean package
if %errorlevel% neq 0 (
    echo [FEHLER] Maven-Build fehlgeschlagen!
    pause
    exit /b %errorlevel%
)

:: ===================================================================
:: 3. PYTHON-ORDNER IN TARGET KOPIEREN
:: ===================================================================
echo.
echo ====================================
echo 2. Kopiere Python-Ordner...
echo ====================================
if not exist target\python mkdir target\python
xcopy /E /I /Y python target\python >nul
if %errorlevel% neq 0 (
    echo [FEHLER] Python-Ordner konnte nicht kopiert werden!
    pause
    exit /b %errorlevel%
)

:: ===================================================================
:: 4. WINDOWS-INSTALLER MIT JPACKAGE BAUEN
:: ===================================================================
echo.
echo ====================================
echo 3. Erstelle Windows-Installer...
echo ====================================
if exist dist rmdir /s /q dist
call jpackage --type exe ^
  --name "Ripper" ^
  --app-version "1.0.0" ^
  --win-upgrade-uuid "8f4b2e91-3c7a-4d19-9e5b-1a2b3c4d5e6f" ^
  --input target ^
  --main-jar ripper-1.0.0.jar ^
  --main-class com.ripper.Launcher ^
  --icon src\main\resources\com\ripper\Gemini_Generated_Image_33qc6x33qc6x33qc.ico ^
  --dest dist ^
  --win-dir-chooser ^
  --win-shortcut ^
  --win-menu
  
if %errorlevel% neq 0 (
    echo [FEHLER] Installer-Erstellung fehlgeschlagen!
    pause
    exit /b %errorlevel%
)

echo.
echo ====================================
echo Fertig! Installer liegt unter:
echo %~dp0dist\Ripper-1.0.0.exe
echo ====================================
pause