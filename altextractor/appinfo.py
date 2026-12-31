"""Nazwa i wersja programu w jednym miejscu. Zmiana APP_NAME zmienia nazwę w oknach, plikach, skrótach i instalatorze
(altextractor.spec, scripts/installer.iss i build.ps1 czytają ją stąd). Nazwa pakietu Pythona zostaje bez zmian."""

APP_NAME = "MioCanto"
VERSION = "2.2.0-beta"
LEGACY_NAME = "AltExtractor"        # folder w Dokumentach i wpis klucza API z wersji 1 – nadal odczytywane
