import os
import subprocess
import sys

def resource_path(relative_path: str) -> str:
    base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base_path, relative_path)

def main():
    # 1. Zugangscode prüfen (hier durch deine eigene Logik aus python\ripper.py ersetzen)
    code = input("Bitte Zugangscode eingeben: ").strip()
    if code != "DEIN_CODE":
        print("Falscher Zugangscode!")
        input("Druecke Enter zum Beenden...")
        sys.exit(1)

    # 2. Eingebettete JAR-Datei starten
    jar_pfad = resource_path("ripper-1.0.0.jar")
    if not os.path.exists(jar_pfad):
        print(f"[FEHLER] JAR nicht gefunden unter: {jar_pfad}")
        input("Druecke Enter zum Beenden...")
        sys.exit(1)

    result = subprocess.run(["java.exe", "-jar", jar_pfad])
    if result.returncode != 0:
        print(f"[FEHLER] Java wurde mit Code {result.returncode} beendet.")
        input("Druecke Enter zum Beenden...")

if __name__ == "__main__":
    main()