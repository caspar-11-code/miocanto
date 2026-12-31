"""Teksty strony po angielsku i po polsku. {app} = nazwa programu z altextractor/appinfo.py.
Zasada: strona obiecuje tylko to, co program robi; liczby pochodzą z testów i z demo."""

EN = {
    "title": "your part, at your pace",
    "meta": "{app} reads choir sheet music from a photo or PDF, finds your voice and makes practice recordings and a clean score "
            "of your part. Runs on your own Windows computer, free for noncommercial use. Try the step-by-step demo.",
    "skip": "Skip to the demo", "nav_label": "Main", "home": "Games Theory: all games and apps", "others": "See our other games and apps", "nav_demo": "Demo", "nav_features": "What it does",
    "nav_limits": "What it can’t do", "nav_download": "Download", "nav_contact": "Contact",
    "h1": "Your part, at your pace",
    "lead": "You sing in a choir after work and sheet music isn’t always easy? Take a photo of it. {app} picks out your voice and "
            "plays it as many times as you need, as slowly as you like.",
    "cta_demo": "Try it with a carol", "cta_get": "Get it for Windows", "hero_pick": "Pick a voice:",
    "hero_note": "It all happens on your computer. No account, no subscription, and your sheet music is not sent anywhere.",
    "demo_h": "One carol, start to finish",
    "demo_p": "The program read this page and made the recordings and scores on our computer. This website only plays them back, "
              "so you don’t have to install anything.",
    "s1": "Add a photo", "s2": "Reading", "s3": "Your voice", "s4": "Check", "s5": "Listen",
    "p1_h": "Start with a photo",
    "p1_p": "Your phone is enough. Photograph every page of the piece, or add a PDF.",
    "p1_note": "This page is our own arrangement of Silent Night, typeset and made to look like a phone photo. We don’t publish "
               "other people’s sheet music.",
    "p1_go": "Read the music", "p1_alt": "Photo of a page with Silent Night for four voices lying on a wooden table",
    "p2_h": "The program finds every measure",
    "p2_p": "It straightens the page, evens out the light and reads the notes, rests, slurs and repeats.",
    "f_measures": "measures", "f_voices": "voices", "f_time": "reading time",
    "p2_result": "We compared the result with the original: the notes are right in all 12 measures of all four voices.",
    "p2_note": "Measured on our computer, without using the graphics card. An older computer needs more time. Real photos are harder than this page: "
               "see <a href=\"#limits\">what it can’t do</a>.",
    "p2_go": "Choose a voice", "p2_alt": "The straightened page with a numbered frame around each measure",
    "p3_h": "Which line do you sing?",
    "p3_p": "Clefs and stem directions tell the program which notes belong to which voice.",
    "p3_note": "Is there a solo line or an organ part in the way? In the program you can point to the right line yourself, for the "
               "whole piece or for a few measures.",
    "p3_go": "Check the notes",
    "p4_h": "Doubtful measures are marked",
    "p4_p": "This page was read without mistakes, so we broke measure 9 on purpose: the first note is an eighth instead of a "
            "quarter. Set it right. We typed the lyrics in, because the program doesn’t read them from a photo.",
    "p4_ask": "How long is the first note?", "d8": "Eighth", "d4": "Quarter", "d4d": "Dotted quarter",
    "p4_go": "Listen to the result", "p4_photo": "On the page (all voices)", "p4_read": "What the program has",
    "p4_photo_alt": "Measure 9 cut out of the page",
    "p5_p": "First a count-in, then only your part. Click a note to start from it.",
    "play": "Play", "pause": "Pause", "speed": "Tempo", "in_tempo": "Full tempo", "slow": "Slow, 70%", "seek": "Position in the recording",
    "p5_note": "You set the slow tempo yourself in the program.",
    "sounds_h": "Prefer another instrument?", "files_h": "Files you get",
    "phone_h": "Practise on your phone",
    "phone_p": "The program also makes a video: your notes and the recording in one file. The score moves along by itself, and the note you hear "
               "is highlighted.",
    "phone_list": [
        ("Send it to yourself", "On Telegram, WhatsApp or any other messenger. One minute of music takes about 2 MB."),
        ("Play it right in the chat", "On the bus, on a walk, before rehearsal. No extra app needed."),
        ("Two videos", "One at full tempo and one slow, just like the recordings."),
    ],
    "phone_pick": "Whose part?", "phone_get": "Download this video", "phone_alt": "Video with the score of one voice and the note being sung highlighted",
    "feat_h": "Made for people who sing",
    "features": [
        ("Choir singers", [
            ("Only your part", "Soprano, alto, tenor or bass, taken out of the full score."),
            ("Two recordings", "Full tempo and slow, both with a count-in."),
            ("Your own score", "Only your line, in large notes, ready to print. Paste the lyrics once and they appear under the notes."),
            ("Practice in the program", "Loop a measure, change the tempo, start anywhere."),
        ]),
        ("Conductors and choirs", [
            ("Recordings for each voice", "Change the voice and make them again. The page is read only once."),
            ("Several pieces at once", "Put them on a list and come back when they are ready."),
            ("Repeats and endings", "Repeat signs, first and second endings, D.C. and D.S. are played in the right order."),
            ("It remembers your corrections", "Click a wrong note and correct it with the buttons below the music. The program finds measures with the same "
             "mistake, and when you add the piece again, your corrections come back."),
        ]),
        ("Musicians and hobbyists", [
            ("Seven sounds", "Piano, grand piano, organ, flute, violin and two choir sounds."),
            ("Fits your other programs", "Opens and saves files for MuseScore, Sibelius or Finale (MusicXML, MIDI)."),
            ("Two notes at once", "When a voice divides, keep the upper or the lower note."),
            ("Works offline", "Everything is in the installer, so the program needs no internet."),
        ]),
    ],
    "ai_h": "Hard to read? Ask your AI assistant",
    "ai_p": "This is an extra. The program works without it: nothing to connect, no account and no key. But if you already use Claude, ChatGPT, Gemini "
            "or another chat, it can help with handwriting and poor photos.",
    "ai_steps": [
        ("The program prepares the instructions and pictures", "Pages are straightened and cut to a size your chat accepts. All you do is copy them."),
        ("You paste them into your own chat", "A normal conversation, in whichever assistant you use, as long as it accepts pictures."),
        ("You paste the answer back", "The program checks that the rhythm adds up in every measure, then makes the recordings and the score on your computer."),
    ],
    "ai_note": "Assistants make mistakes too, so compare this result with the page as well. The pictures then go to the company that runs your chat.",
    "ai_fig": "The real instructions and picture for our carol:", "ai_alt": "Page of Silent Night with measure numbers added in red",
    "lim_h": "What it can’t do",
    "limits": [
        ("It makes mistakes.", "Reading music from a photo is never certain. The program marks what looks wrong, but some errors slip "
         "through, so compare the notes with the page before you learn them."),
        ("Clear pages read best.", "In four real choir pieces it read all 102 alto measures correctly. In a fifth, an old and very "
         "dense print, about three quarters. We tuned the program on these pieces, so expect a little less on yours."),
        ("It doesn’t read or sing lyrics.", "From a photo it reads only the music. You can paste a verse yourself and it goes under the "
         "notes. The recording is played by an instrument or an “aah” choir sound."),
        ("Four voices for now.", "Mezzo-soprano and baritone are planned."),
        ("Windows only for now.", "The program runs on a computer. The finished videos, recordings and scores open on your phone."),
    ],
    "window_p": "The program: the photo on the left, your voice on the right. Click a measure and you see it in both places.",
    "window_alt": "The program window with a photo of the sheet music on the left and the alto part on the right",
    "priv_h": "Your music stays with you",
    "priv_p": "Photos are read on your own computer and are not sent anywhere. The one exception is the optional help from an AI assistant, "
              "and you start that yourself every time.",
    "get_h": "Get it for Windows",
    "get_p": "This is a beta: the program works, and we are still testing and improving it. If something goes wrong, "
             "<a href=\"#contact\">tell us</a>.",
    "get_button": "Download the installer", "get_repo": "Code and releases on GitHub", "get_ver": "Version",
    "get_new": "New: after a power cut you come back to the same measure. The program also marks doubtful measures more accurately and corrects "
               "some rhythm mistakes itself. It always marks what it changed, so you can check it.",
    "get_how": "How to install it",
    "get_steps": [
        ("Open the downloaded file", "No administrator rights needed. The program speaks English and Polish."),
        ("If Windows shows a blue warning", "The installer has no paid digital signature yet. Click “More info”, then “Run anyway”."),
        ("Add your first photo", "Everything is already in the installer. Nothing else to download, and the program works offline."),
    ],
    "spec": [
        ("System", "Windows 10 or 11, 64-bit"),
        ("Space", "About 1.2 GB after installation"),
        ("Graphics card", "Not needed"),
        ("Price", "Free for noncommercial use: for yourself, in an amateur choir, at school. Companies and paid work need a licence, "
         "<a href=\"#contact\">write to us</a>"),
    ],
    "contact_h": "Write to us",
    "contact_p": "A question about the program, a badly read page, an idea, or a licence for a company? Write, and we will answer by e-mail.",
    "contact_bug": "Reporting a mistake? Click “Report a problem” in the program and attach the file it makes to your message.",
    "c_name": "Your name", "c_optional": "(optional)", "c_topic": "What is it about?",
    "c_topics": ["A question about the program", "A mistake or an idea", "A licence for a company or paid work", "Something else"],
    "c_message": "Message", "c_send": "Prepare the e-mail",
    "c_note": "The form does not save or send anything. The button opens your mail app with the message ready, and you decide whether to send it.",
    "c_done": "Your mail app should now open with the message ready. If nothing happens,", "c_again": "open it again",
    "c_direct": "or copy the message and send it from your mailbox to:", "c_copy": "Copy the address", "c_copy_msg": "Copy the message",
    "c_noscript": "Without JavaScript, write to:",
    "foot_by": "{app} is made by", "foot_licence": "Licence: PolyForm Noncommercial 1.0.0", "foot_code": "Source code on GitHub",
    "foot_music": "Silent Night: melody by F. X. Gruber (1818), words by J. F. Young (1859), our own arrangement.",
    "foot_parts": "{app} uses LilyPond, FluidSynth, FFmpeg and the MuseScore_General sound bank, and reads music with homr. Each of them "
                  "keeps its own licence.",
    "foot_site": "This page uses no cookies and loads nothing from other websites.",
    "js": {
        "voices": {"S": "Soprano", "A": "Alto", "T": "Tenor", "B": "Bass"},
        "listen": {"S": "Your soprano part", "A": "Your alto part", "T": "Your tenor part", "B": "Your bass part"},
        "says": "The program says: {0}.", "fixed": "The rhythm adds up. The mark is gone.",
        "play": "Play", "pause": "Pause", "noaudio": "Your browser could not play this recording. You can download it below.",
        "mail": {"hello": "Hello,", "name": "Name", "from": "Written on gamestheory.org/miocanto", "copied": "Copied",
                 "long": "Please shorten the message a little. A longer one may not open in your mail app."},
        "files": [["tempo", "Recording, full tempo (MP3)"], ["wolno", "Recording, slow (MP3)"], ["film", "Video for your phone (MP4)"],
                  ["pdf", "Score to print (PDF)"],
                  ["mid", "For music programs (MIDI)"], ["musicxml", "For MuseScore (MusicXML)"]],
        "sounds": {"upright": "Piano", "piano": "Grand piano", "organ": "Organ", "flute": "Flute", "violin": "Violin",
                   "choir": "Choir, aah", "oohs": "Choir, ooh"},
    },
}

PL = {
    "title": "Twoja partia, Twoje tempo",
    "meta": "{app} czyta nuty chóralne ze zdjęcia lub PDF, znajduje Twój głos i robi nagrania do ćwiczenia oraz czyste nuty Twojej "
            "partii. Działa na Twoim komputerze z Windows, bezpłatnie do użytku niezarobkowego. Zobacz demo krok po kroku.",
    "skip": "Przejdź do demo", "nav_label": "Główne", "home": "Games Theory: wszystkie gry i aplikacje", "others": "Zobacz inne gry i aplikacje", "nav_demo": "Demo", "nav_features": "Co potrafi",
    "nav_limits": "Czego nie potrafi", "nav_download": "Pobierz", "nav_contact": "Kontakt",
    "h1": "Twoja partia, Twoje tempo",
    "lead": "Śpiewasz w chórze po pracy, a z nutami bywa różnie? Zrób im zdjęcie. {app} wyjmie z nich Twój głos i zagra go tyle razy, "
            "ile potrzebujesz, tak wolno, jak chcesz.",
    "cta_demo": "Wypróbuj na kolędzie", "cta_get": "Pobierz na Windows", "hero_pick": "Wybierz głos:",
    "hero_note": "Wszystko dzieje się na Twoim komputerze. Bez konta, bez abonamentu, a Twoje nuty nigdzie nie są wysyłane.",
    "demo_h": "Jedna kolęda od początku do końca",
    "demo_p": "Program odczytał tę kartkę i przygotował nagrania oraz nuty na naszym komputerze. Strona tylko je odtwarza, więc "
              "niczego nie musisz instalować.",
    "s1": "Dodaj zdjęcie", "s2": "Odczyt", "s3": "Twój głos", "s4": "Sprawdź", "s5": "Posłuchaj",
    "p1_h": "Zacznij od zdjęcia",
    "p1_p": "Wystarczy telefon. Sfotografuj wszystkie strony utworu albo dodaj plik PDF.",
    "p1_note": "Ta strona to nasze własne opracowanie „Cichej nocy”, złożone na komputerze i przerobione tak, żeby wyglądało jak "
               "zdjęcie z telefonu. Cudzych nut nie publikujemy.",
    "p1_go": "Odczytaj nuty", "p1_alt": "Zdjęcie kartki z „Cichą nocą” na cztery głosy, leżącej na drewnianym stole",
    "p2_h": "Program znajduje każdy takt",
    "p2_p": "Prostuje stronę, wyrównuje światło i czyta nuty, pauzy, łuki oraz powtórki.",
    "f_measures": "taktów", "f_voices": "głosy", "f_time": "czas odczytu",
    "p2_result": "Porównaliśmy wynik z oryginałem: nuty zgadzają się we wszystkich 12 taktach każdego z czterech głosów. "
                 "Zabrakło dwóch łuków: w tenorze (takt 9) i w alcie (takt 11).",
    "p2_note": "Tyle trwało to na naszym komputerze, bez użycia karty graficznej. Na starszym potrwa dłużej. Prawdziwe zdjęcia są "
               "trudniejsze niż ta strona: zobacz, <a href=\"#limits\">czego program nie potrafi</a>.",
    "p2_go": "Wybierz głos", "p2_alt": "Wyprostowana strona z numerowaną ramką wokół każdego taktu",
    "p3_h": "Którą linię śpiewasz?",
    "p3_p": "Po kluczach i kierunku laseczek program rozpoznaje, które nuty należą do którego głosu.",
    "p3_note": "W nutach jest jeszcze solo albo partia organów? W programie możesz ręcznie wskazać właściwą linię, dla całego "
               "utworu albo dla kilku taktów.",
    "p3_go": "Sprawdź nuty",
    "p4_h": "Niepewne takty są oznaczone",
    "p4_p": "Tę stronę program odczytał bez błędów w nutach, więc celowo zepsuliśmy takt 9: pierwsza nuta jest ósemką zamiast "
            "ćwierćnuty. Popraw ją. Słowa wpisaliśmy sami, bo ze zdjęcia program ich nie czyta.",
    "p4_ask": "Jak długa jest pierwsza nuta?", "d8": "Ósemka", "d4": "Ćwierćnuta", "d4d": "Ćwierćnuta z kropką",
    "p4_go": "Posłuchaj wyniku", "p4_photo": "Na kartce (wszystkie głosy)", "p4_read": "Co ma program",
    "p4_photo_alt": "Takt 9 wycięty ze strony",
    "p5_p": "Najpierw odliczanie, potem tylko Twój głos. Kliknij nutę, żeby zacząć od niej.",
    "play": "Odtwórz", "pause": "Pauza", "speed": "Tempo", "in_tempo": "W tempie", "slow": "Wolno, 70%", "seek": "Miejsce w nagraniu",
    "p5_note": "W programie możesz ustawić, jak wolne ma być to nagranie.",
    "sounds_h": "Wolisz inny instrument?", "files_h": "Pliki, które dostajesz",
    "phone_h": "Ćwicz z telefonem",
    "phone_p": "Program robi też film: Twoje nuty i nagranie w jednym pliku. Nuty przesuwają się same, a ta, którą właśnie słychać, jest "
               "podświetlona.",
    "phone_list": [
        ("Wyślij go sobie", "W Telegramie, WhatsAppie albo innym komunikatorze. Minuta muzyki to około 2 MB."),
        ("Odtwórz prosto z rozmowy", "W autobusie, na spacerze, przed próbą. Bez dodatkowej aplikacji."),
        ("Dwa filmy", "Jeden w tempie, drugi wolny, tak jak nagrania."),
    ],
    "phone_pick": "Czyja partia?", "phone_get": "Pobierz ten film", "phone_alt": "Film z nutami jednego głosu i podświetloną śpiewaną nutą",
    "feat_h": "Dla ludzi, którzy śpiewają",
    "features": [
        ("Chórzyści", [
            ("Tylko Twój głos", "Sopran, alt, tenor albo bas wyjęty z całej partytury."),
            ("Dwa nagrania", "W tempie i wolne, oba z odliczaniem na początku."),
            ("Własne nuty", "Tylko Twoja linia, duże nuty, gotowe do druku. Wklej raz słowa, a znajdą się pod nutami."),
            ("Ćwiczenie w programie", "Powtarzaj takt w kółko, zmieniaj tempo, zaczynaj w dowolnym miejscu."),
        ]),
        ("Dyrygenci i chóry", [
            ("Nagrania dla każdego głosu", "Zmień głos i przygotuj je jeszcze raz. Strona jest czytana tylko raz."),
            ("Kilka utworów naraz", "Dodaj je do listy i wróć, gdy będą gotowe."),
            ("Powtórki i volty", "Znaki powtórki, pierwsza i druga volta, D.C. i D.S. są grane we właściwej kolejności."),
            ("Pamięta Twoje poprawki", "Kliknij złą nutę i popraw ją przyciskami pod nutami. Program znajdzie takty z takim samym błędem, a gdy dodasz "
             "ten utwór jeszcze raz, poprawki wrócą."),
        ]),
        ("Muzycy i hobbyści", [
            ("Siedem brzmień", "Pianino, fortepian, organy, flet, skrzypce i dwa brzmienia chóru."),
            ("Współpraca z innymi programami", "Otwiera i zapisuje pliki dla MuseScore, Sibeliusa i Finale (MusicXML, MIDI)."),
            ("Dwa dźwięki naraz", "Gdy głos się dzieli, zostaw górny albo dolny dźwięk."),
            ("Działa bez internetu", "Wszystko jest w instalatorze, więc program nie potrzebuje sieci."),
        ]),
    ],
    "ai_h": "Trudne nuty? Zapytaj swojego asystenta AI",
    "ai_p": "To tylko dodatek. Program działa bez niego: niczego nie trzeba łączyć, nie potrzebujesz konta ani klucza. Ale jeśli masz już Claude, "
            "ChatGPT, Gemini albo inny czat, może Ci pomóc przy piśmie ręcznym i słabych zdjęciach.",
    "ai_steps": [
        ("Program przygotowuje polecenie i obrazy", "Strony są wyprostowane i pocięte na kawałki, które przyjmie Twój czat. Wystarczy je skopiować."),
        ("Wklejasz je do swojego czatu", "To zwykła rozmowa, w asystencie, którego używasz. Musi tylko przyjmować obrazy."),
        ("Odpowiedź wklejasz z powrotem", "Program sprawdza, czy rytm zgadza się w każdym takcie, a potem robi nagrania i nuty na Twoim komputerze."),
    ],
    "ai_note": "Asystent też się myli, więc ten wynik również porównaj z kartką. Obrazy trafiają wtedy do firmy, która prowadzi Twój czat.",
    "ai_fig": "Prawdziwe polecenie i obraz dla naszej kolędy:", "ai_alt": "Strona „Cichej nocy” z numerami taktów dopisanymi na czerwono",
    "lim_h": "Czego nie potrafi",
    "limits": [
        ("Zdarzają mu się błędy.", "Odczyt nut ze zdjęcia nigdy nie jest pewny. Program oznacza to, co wygląda źle, ale część błędów "
         "może przeoczyć. Zanim nauczysz się partii, porównaj ją z kartką."),
        ("Najlepiej czyta wyraźne strony.", "W czterech prawdziwych utworach chóralnych odczytał dobrze wszystkie 102 takty altu. "
         "W piątym, starym i bardzo gęstym druku, około trzech czwartych. Na tych utworach go dopracowywaliśmy, więc na Twoich może być "
         "trochę gorzej."),
        ("Nie czyta i nie śpiewa słów.", "Ze zdjęcia odczytuje tylko nuty. Tekst zwrotki możesz wkleić i trafi pod nuty. "
         "Partię gra instrument albo chór na „aaa”."),
        ("Na razie cztery głosy.", "Mezzosopran i baryton są w planach."),
        ("Na razie tylko Windows.", "Program działa na komputerze. Gotowe filmy, nagrania i nuty otworzysz w telefonie."),
    ],
    "window_p": "Okno programu: po lewej zdjęcie, po prawej Twój głos. Kliknij takt, a zobaczysz go w obu miejscach.",
    "window_alt": "Okno programu: po lewej zdjęcie nut, po prawej partia altu",
    "priv_h": "Twoje nuty zostają u Ciebie",
    "priv_p": "Zdjęcia są czytane na Twoim komputerze i nigdzie nie są wysyłane. Jedyny wyjątek to dodatkowa pomoc asystenta AI, "
              "którą za każdym razem uruchamiasz samodzielnie.",
    "get_h": "Pobierz na Windows",
    "get_p": "To wersja beta: program działa, a my wciąż go sprawdzamy i poprawiamy. Jeśli coś pójdzie nie tak, "
             "<a href=\"#contact\">daj nam znać</a>.",
    "get_button": "Pobierz instalator", "get_repo": "Kod i wydania na GitHubie", "get_ver": "Wersja",
    "get_new": "Nowe: po zaniku prądu wracasz do tego samego taktu. Program trafniej zaznacza też niepewne takty, a część pomyłek w rytmie "
               "poprawia sam. To, co zmienił, zawsze oznacza do sprawdzenia.",
    "get_how": "Jak zainstalować",
    "get_steps": [
        ("Otwórz pobrany plik", "Bez uprawnień administratora. Program działa po polsku i po angielsku."),
        ("Gdy Windows pokaże niebieskie ostrzeżenie", "Instalator nie ma jeszcze płatnego podpisu cyfrowego. Kliknij „Więcej informacji”, "
         "a potem „Uruchom mimo to”."),
        ("Dodaj pierwsze zdjęcie", "Wszystko jest już w instalatorze. Niczego nie trzeba dociągać, a program działa bez internetu."),
    ],
    "spec": [
        ("System", "Windows 10 lub 11, 64-bitowy"),
        ("Miejsce", "Około 1,2 GB po zainstalowaniu"),
        ("Karta graficzna", "Niepotrzebna"),
        ("Cena", "Bezpłatnie do użytku niezarobkowego: dla siebie, w chórze amatorskim, w szkole. Firmy i praca zarobkowa potrzebują licencji, "
         "<a href=\"#contact\">napisz do nas</a>"),
    ],
    "contact_h": "Napisz do nas",
    "contact_p": "Pytanie o program, źle odczytana strona, pomysł albo licencja dla firmy? Napisz, odpowiemy mailem.",
    "contact_bug": "Zgłaszasz błąd? Kliknij w programie „Zgłoś problem” i dołącz do wiadomości plik, który wtedy powstanie.",
    "c_name": "Imię", "c_optional": "(opcjonalnie)", "c_topic": "W jakiej sprawie?",
    "c_topics": ["Pytanie o program", "Błąd albo pomysł", "Licencja dla firmy lub do pracy zarobkowej", "Coś innego"],
    "c_message": "Wiadomość", "c_send": "Przygotuj e-mail",
    "c_note": "Formularz niczego nie zapisuje ani nie wysyła. Przycisk otwiera Twój program pocztowy z gotową wiadomością, a o wysłaniu "
              "decydujesz Ty.",
    "c_done": "Teraz powinien otworzyć się Twój program pocztowy z gotową wiadomością. Jeśli nic się nie dzieje,", "c_again": "otwórz ją ponownie",
    "c_direct": "albo skopiuj wiadomość i wyślij ją ze swojej skrzynki na adres:", "c_copy": "Kopiuj adres", "c_copy_msg": "Kopiuj wiadomość",
    "c_noscript": "Bez JavaScriptu napisz na adres:",
    "foot_by": "{app} tworzy", "foot_licence": "Licencja: PolyForm Noncommercial 1.0.0", "foot_code": "Kod źródłowy na GitHubie",
    "foot_music": "„Cicha noc”: melodia F. X. Gruber (1818), słowa Piotr Maszyński, opracowanie własne.",
    "foot_parts": "{app} korzysta z programów LilyPond, FluidSynth i FFmpeg oraz z brzmień MuseScore_General, a nuty czyta homr. Każdy "
                  "z nich ma własną licencję.",
    "foot_site": "Ta strona nie używa plików cookie i niczego nie wczytuje z innych stron.",
    "js": {
        "voices": {"S": "Sopran", "A": "Alt", "T": "Tenor", "B": "Bas"},
        "listen": {"S": "Twoja partia sopranu", "A": "Twoja partia altu", "T": "Twoja partia tenoru", "B": "Twoja partia basu"},
        "says": "Komunikat programu: {0}.", "fixed": "Rytm się zgadza. Oznaczenie zniknęło.",
        "play": "Odtwórz", "pause": "Pauza", "noaudio": "Przeglądarka nie odtworzyła tego nagrania. Możesz je pobrać poniżej.",
        "mail": {"hello": "Dzień dobry,", "name": "Imię", "from": "Napisane na gamestheory.org/miocanto", "copied": "Skopiowano",
                 "long": "Skróć trochę wiadomość. Dłuższa może się nie otworzyć w programie pocztowym."},
        "files": [["tempo", "Nagranie w tempie (MP3)"], ["wolno", "Wolne nagranie (MP3)"], ["film", "Film na telefon (MP4)"],
                  ["pdf", "Nuty do druku (PDF)"],
                  ["mid", "Dla programów muzycznych (MIDI)"], ["musicxml", "Dla MuseScore (MusicXML)"]],
        "sounds": {"upright": "Pianino", "piano": "Fortepian", "organ": "Organy", "flute": "Flet", "violin": "Skrzypce",
                   "choir": "Chór, aaa", "oohs": "Chór, uuu"},
    },
}
