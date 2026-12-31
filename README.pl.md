# MioCanto

[English](README.md) · **Polski**

**Twoja partia, Twoje tempo.** Program na Windows dla ludzi, którzy śpiewają w chórze. Ze zdjęcia lub pliku PDF z nutami chóralnymi wyjmuje jeden głos
(sopran, alt, tenor albo bas) i robi z niego materiały do ćwiczenia: nagranie w tempie, wolne nagranie i nuty tylko tej
partii do druku.

**Wersja beta:** program działa, a my wciąż go sprawdzamy i poprawiamy. Strona z demo: https://gamestheory.org/miocanto/pl/

![Okno programu: po lewej odczytana strona, po prawej wyjęta partia altu](docs/img/window_pl.jpg)

## Co potrafi

- Czyta zdjęcia z telefonu (JPG, HEIC, PNG), PDF, MusicXML, MIDI i pliki MuseScore, także z wielu stron.
- Rozpoznaje głosy po kluczach i kierunku laseczek. Właściwą linię możesz też wskazać ręcznie.
- Czyta łuki, powtórki i volty, a nagranie gra je we właściwej kolejności.
- Oznacza takty, które wyglądają na źle odczytane, i pokazuje je obok zdjęcia.
- Pozwala poprawić nuty, łuki, słowa, klucz i tonację przyciskami pod nutami. Każdą zmianę można cofnąć.
- Zapisuje pracę na bieżąco. Po zaniku prądu albo nagłym wyłączeniu wracasz do tego samego utworu i taktu.
- Ma siedem brzmień: pianino, fortepian, organy, flet, skrzypce i dwa brzmienia chóru.
- Robi film na telefon: nuty Twojego głosu i nagranie w jednym pliku, z podświetloną śpiewaną nutą. Wyślij go sobie
  w Telegramie albo WhatsAppie i odtwórz prosto z rozmowy.
- Działa po polsku i po angielsku (przełącznik w oknie), także bez internetu: wszystko jest w instalatorze.

## Czego nie potrafi

- **Odczyt nigdy nie jest pewny.** W czterech prawdziwych utworach chóralnych program odczytał dobrze wszystkie 102 takty
  altu, w piątym, bardzo gęstym starym druku, około trzech czwartych. Na tych utworach był dopracowywany, więc na innych może być gorzej.
  Zanim nauczysz się partii, porównaj ją z kartką.
- Ze zdjęcia nie czyta słów. Możesz je wkleić, a program podpisze nimi nuty.
- Słabo czyta rękopisy. Jest do nich osobna opcja „Odczyt przez asystenta AI”.

## Instalacja

1. Pobierz `MioCanto-…-setup.exe` z [najnowszego wydania](../../releases/latest).
2. Uruchom go. Uprawnienia administratora nie są potrzebne. Gdy Windows pokaże niebieskie ostrzeżenie (instalator nie ma jeszcze
   płatnego podpisu cyfrowego), kliknij „Więcej informacji”, a potem „Uruchom mimo to”.
3. Dodaj zdjęcie nut. Wszystko jest w instalatorze, program niczego nie dociąga.

Potrzebne: Windows 10 lub 11 (64-bitowy) i około 1,2 GB miejsca. Karta graficzna nie jest wymagana.
Instrukcja: [docs/user_guide_pl.md](docs/user_guide_pl.md).

## Prywatność

Zdjęcia są czytane na Twoim komputerze i nigdzie nie są wysyłane. Wyjątkiem jest „Odczyt przez asystenta AI”, który za każdym
razem uruchamiasz samodzielnie. Klucz API trafia do Menedżera poświadczeń Windows, nie do pliku.

## Licencja

Autor: Kacper (KWH), 2026. Licencja: [PolyForm Noncommercial 1.0.0](LICENSE.txt), [objaśnienie po polsku](LICENSE_pl.txt).

**Prywatnie, w chórze amatorskim, w szkole i w każdym innym celu niezarobkowym: za darmo.** Wolno też zmieniać program
i przekazywać go dalej, razem z licencją i wierszem `Required Notice`. **Firmy i praca zarobkowa: po uzgodnieniu**,
[napisz do nas](https://gamestheory.org/miocanto/pl/#contact). Składniki innych autorów mają własne licencje.

## Budowanie z kodu

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

Skrypt pobiera narzędzia (Python, LilyPond, FluidSynth, ffmpeg, silniki odczytu) do folderu projektu i buduje program.
Samo przebudowanie: `-OnlyExe`. Bez silników odczytu: `-SkipOMR`. Bez karty NVIDIA: `-CPU`.

```powershell
.venv\Scripts\python.exe scripts\run_tests.py
```

Testy, które wymagają nut objętych prawami autorskimi, są pomijane, bo tych nut nie ma w repozytorium.

| Folder | Zawartość |
|---|---|
| `altextractor/core` | model utworu, import, wyjmowanie głosu, sprawdzanie, edycja, kolejność wykonania |
| `altextractor/omr` | przygotowanie zdjęć i odczyt nut (silniki działają jako osobne programy) |
| `altextractor/render` | PDF, MIDI i nagrania |
| `altextractor/hybrid` | opcjonalny „Odczyt przez asystenta AI” |
| `altextractor/app` | okna programu |
| `site` | strona internetowa z demo |

Komentarze w kodzie są po polsku.
