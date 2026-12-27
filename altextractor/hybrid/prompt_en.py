"""Angielskie wersje promptu do odczytu, schematu odpowiedzi i promptu poprawkowego (patrz prompt_builder)."""

DEFAULT_PROMPT = """You are an expert in reading choral sheet music. The pictures show the piece "<TITLE>" (pages: <N>; measure numbers added in red).
Task: read ONLY the <VOICE> part (<DESC>) in every measure, plus the lyrics under this part.
Rules:
- Key, time signature, tempo markings, repeats, endings, segno, Fine, D.S./D.C. – put them in the "form" and "measures" fields.
- Read straight from the pictures. Do not run code, do not look the piece up on the internet and do not fill in notes from memory.
- Every measure is one string of notes in LilyPond notation (Dutch note names: fis = F sharp, bes = B flat, b = B natural) with an absolute octave (c' = C4, a' = A4), separated by spaces, e.g. "r4 g'4 fis'8. g'16"; "R1" = whole-measure rest. The field "syl" holds the syllables in order, one for every note, none for rests ("Glo- ri- _ a"; "_" = the previous syllable continues).
- Include the key signature in the note names (in G major write fis, not f).
- The values in every measure must add up to the time signature (except a pickup measure – mark it).
- If other voices sing in a measure where <VOICE> rests, give their highest line in "cues", simplified (pitches and rhythm only), so that the singer can hear where to come in.
- Do not guess silently: mark an uncertain measure with "confidence": "low" (or "medium") and a short "note". Do not mark the certain ones.
- Return ONLY one JSON block that follows the schema, without comments, one measure per line. If the answer does not fit, stop at the end of a whole measure."""

VOICE_DESC = {
    "S": "upper notes / stems up on the treble-clef staff shared with the alto; "
         "if the soprano has its own staff – the staff marked S / Soprano",
    "A": "lower notes / stems down on the treble-clef staff, below the soprano; "
         "if the alto has its own staff – the staff marked A / Alto",
    "T": "upper notes / stems up on the bass-clef staff shared with the bass; "
         "if the tenor has its own staff – the staff marked T / Tenor (treble clef with an 8 below = an octave lower)",
    "B": "lower notes / stems down on the bass-clef staff, below the tenor; "
         "if the bass has its own staff – the staff marked B / Bass",
}

SCHEMA = """Answer schema (JSON):
{
  "title": "<TITLE>",
  "voice": "<CODE>",
  "pages": <N>,
  "clef": "treble",
  "form": {"repeats": [[1, 8]], "segno": 9, "fine": 18, "ds_al_fine_at": 27, "notes": "no Fine marking – assumed m. 18"},
  "measures": [
    {"n": 1, "key": "g major", "time": "4/4", "tempo": {"text": "Andante", "bpm": null},
     "events": "R1", "cues": "g'4 a'4 b'2"},
    {"n": 2, "events": "r4 g'4 fis'4 g'8. g'16", "syl": "Chri- stus na- tus", "dynamics": "f"},
    {"n": 3, "events": "fis'4 g'2~ g'4!", "syl": "est, _ _", "confidence": "low", "note": "the lower note of the chord is hard to see"}
  ],
  "lyrics_extra_verses": [["2.", "Lu-", "bo", "…"]]
}
Notes on the schema:
- Give "key" and "time" in the first measure and at every change; "clef": treble / treble_8 / bass – the clef of the part.
- A repeat with endings: {"start": 1, "end": 12, "endings": [[9, 10], [11, 12]]} in "repeats" (ranges of the 1st and 2nd ending); check every barline for the two repeat dots.
- Slur (different pitches): "(" on the first and ")" on the last note ("e'4(", "g'4)").
- "n" – consecutive measure number from 1 (pickup: "n": 0 and "partial": true). The red numbers on the pictures were added automatically as a help – the real barline in the music decides; number the measures yourself on pictures without numbers, continuing the count.
- Tie: "~" at the end of the note ("g'2~"); fermata: "!" at the end of the note ("g'4!"); chord (divisi): "<f' a'>4".
- Only a measure with a triplet is written longer, as a list: "events": ["g'4", {"lily": "a'8", "tuplet": "3/2"}, {"lily": "b'8", "tuplet": "3/2"}, {"lily": "c''8", "tuplet": "3/2"}, "r2"].
- Further verses: "lyrics_extra_verses" – a list of verses, each with its label and the syllables of consecutive notes (in the same order as the syllables of verse 1).
- Skip anything written in pen or pencil (fingerings, the conductor's remarks)."""

TIPS_CHAT = ("Tips: one chat per piece · the instructions and all pictures in one message (in the order of the file names) · "
             "no extra questions · paste the whole answer here, the program will find the notes in it.")

ONLY_JSON = ("Return the result only as one JSON block that follows the schema from the first message, "
             "without comments.")
