from redlark.core.opensong import parse_lyrics
from redlark.core.plaintext import is_chord_line, looks_like_chordpro, parse_plain_text, title_from_filename
from redlark.exchange import read_upload, song_from_text

SONGSELECT_LYRICS = """Come And Stand Amazed

Verse 1
Come and stand amazed you people
See how God is reconciled

Tag
O Emmanuel my Savior

Dustin Kensrue, Klaas Hart, Zach Bolen
CCLI Song #7115584
© 2013 CRC Publications; Dead Bird Theology
For use solely with the SongSelect® Terms of Use.  All rights reserved. www.ccli.com
CCLI License #22660814
"""

CHORD_SHEET = """Amazing Grace
Key - G | Tempo - 72 | Time - 4/4
Words and Music by John Newton

[Verse 1]
G           G7        C       G
Amazing grace how sweet the sound

Chorus:
  C     G/B   Am7  Dsus4 D
  Oh my chains are gone
  | G . . . | C . . . |
"""


def test_songselect_lyrics_file():
    song = parse_plain_text(SONGSELECT_LYRICS, "Come And Stand Amazed-lyrics.txt")
    assert song.title == "Come And Stand Amazed"
    assert song.author == "Dustin Kensrue, Klaas Hart, Zach Bolen"
    assert song.ccli == "7115584"
    assert song.copyright == "2013 CRC Publications; Dead Bird Theology"
    assert song.lyrics == (
        "[V1]\n.\n Come and stand amazed you people\n.\n See how God is reconciled\n\n[T]\n.\n O Emmanuel my Savior"
    )


def test_chord_sheet_metadata_and_alignment():
    song = parse_plain_text(CHORD_SHEET, "x.txt")
    assert (song.key, song.tempo, song.time_sig, song.author) == ("G", "72", "4/4", "John Newton")
    assert song.lyrics.split("\n") == [
        "[V1]",
        ".G           G7        C       G",
        " Amazing grace how sweet the sound",
        "",
        "[C]",
        ".C     G/B   Am7  Dsus4 D",
        " Oh my chains are gone",
        ".| G . . . | C . . . |",
    ]
    first = parse_lyrics(song.lyrics)[0].lines[0].segments
    assert first[0].chord == "G" and first[0].lyric.strip() == "Amazing"
    assert "".join(s.lyric for s in first).rstrip() == "Amazing grace how sweet the sound"


def test_unlabelled_paragraphs_become_verses():
    song = parse_plain_text("My Song\n\nline one\nline two\n\nline three\n", "")
    assert song.title == "My Song"
    assert song.lyrics == "[V1]\n.\n line one\n.\n line two\n\n[V2]\n.\n line three"


def test_chord_line_detection():
    assert is_chord_line("G  D/F#  Em7  Csus2")
    assert is_chord_line("| A . . . | (x2)")
    assert not is_chord_line("Am I a soldier of the cross")
    assert not is_chord_line("")


def test_file_routing():
    assert title_from_filename("Come And Stand Amazed-lyrics.txt") == "Come And Stand Amazed"
    assert looks_like_chordpro("[G]Amazing [C]grace")
    assert not looks_like_chordpro("[Verse 1]\nAmazing grace")
    assert song_from_text(SONGSELECT_LYRICS, "a.txt")[0] == "text"
    assert song_from_text("{title: X}\n[G]Hi", "a.txt")[0] == "chordpro"
    found = read_upload([("Come And Stand Amazed-lyrics.txt", SONGSELECT_LYRICS.encode())])
    assert [(c.format, c.title) for c in found] == [("text", "Come And Stand Amazed")]
