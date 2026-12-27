"""Testy nigdy nie dotykają prawdziwych danych użytkownika (lista utworów i ustawienia w Dokumentach)."""
import os
import tempfile

os.environ["ALTEXTRACTOR_USERDIR"] = tempfile.mkdtemp(prefix="altx_testy_dane_")
