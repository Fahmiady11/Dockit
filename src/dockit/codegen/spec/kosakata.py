"""Per-report vocabulary for `--target spec --jenis <kode>`.

A course table, a grade scale and a graduation-predicate legend look
alike to geometry: rows of short cells. What tells them apart is the
words in their header and the shape of their cells, and those words
belong to the kind of report, not to this code. Each kind that has one
ships a data file under `kosakata/` (F4b: `transkrip.json`; the amendment
of 2026-09-27 adds `ijazah`, `krs`, `khs`, `kartu_ujian` -- dockit only, no
`daftar` for them, and `ijazah` names no course-table column at all):

- `kolom_mk`: course-table column role -> header synonyms;
- `pola_isi`: role -> the regular expression its cells match;
- `daftar`: legend source (`skala_nilai`, ...) -> its columns (header
  synonyms and the recipe `isi` they become) and its row keys.

`--jenis` is checked against `CODE` and looked up in the fixed `FILES`
map; it is never joined into a path. Without `--jenis`, or for a kind
with no file, `load()` returns None: the run detector and the legend
mapping stay off, and table scoring falls back to `POLA_BAWAAN` alone.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from ...errors import DockitError

CODE = re.compile(r"[a-z0-9_]{1,30}")
FILES = {"transkrip": "transkrip.json", "ijazah": "ijazah.json", "krs": "krs.json",
         "khs": "khs.json", "kartuujian": "kartu_ujian.json", "kartu_ujian": "kartu_ujian.json"}
ROLES = ("nomor", "kode", "nama", "sks", "huruf", "angka", "bobot", "semester",
         "kelas", "ruang", "dosen", "jadwal", "keterangan")
NUMERIC_ROLES = ("nomor", "sks", "angka", "bobot", "semester")

# Cell shapes used when there is no vocabulary (`--jenis` absent): the
# same shapes transkrip.json declares, so a course table scores the same
# on its cells with or without one.
POLA_BAWAAN = {
    "nomor": r"^[0-9]{1,3}\.?$",
    "kode": r"^(?=.*[0-9])[A-Za-z0-9][A-Za-z0-9./ -]{1,15}$",
    "nama": r"[A-Za-z]{2,}",
    "sks": r"^[0-9]{1,2}(?:[.,]0{1,2})?$",
    "huruf": "^(?:[A-E][+−-]?|AB|BC|CD|DE|T|K)$",
    "angka": r"^[0-9]{1,3}(?:[.,][0-9]{1,2})?$",
    "bobot": r"^[0-9]{1,3}(?:[.,][0-9]{1,2})?$",
    "semester": r"^(?:[0-9]{1,2}|[IVX]{1,4})$",
}


def normalise(text: str | None) -> str:
    """Header text as vocabulary compares it: ASCII, lower case, every run
    of punctuation or space one space (`Kode M.K.` -> `kode m k`)."""
    ascii_text = (unicodedata.normalize("NFKD", text or "")
                  .encode("ascii", "ignore").decode("ascii").lower())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text).split())


@dataclass(frozen=True)
class Kosakata:
    jenis: str
    kolom_mk: dict[str, str]          # normalised synonym -> role (first role wins)
    pola_isi: dict[str, re.Pattern]
    daftar: dict[str, dict]           # sumber -> {"kunci": [...], "kolom": [...]}
    legend_words: frozenset[str] = frozenset()   # every normalised `daftar` synonym

    def role_of(self, lines: list[str]) -> str | None:
        """The course-table role of one header column (its lines top to
        bottom), or None: the whole heading first, then its last line,
        then its first, then each part of a bilingual `ID / EN` line."""
        for candidate in candidates(lines):
            role = self.kolom_mk.get(candidate)
            if role is not None:
                return role
        return None

    def is_legend(self, lines: list[str]) -> bool:
        """Does this header column read like a legend (`daftar`) column?"""
        return any(candidate in self.legend_words for candidate in candidates(lines))


def candidates(lines: list[str]) -> list[str]:
    """Normalised texts a header column is looked up by, most specific first."""
    lines = [line for line in lines if normalise(line)]
    if not lines:
        return []
    # a word broken over lines in a narrow column ("N" over "o") is joined
    # without the break too
    out = [normalise(" ".join(lines)), normalise("".join(lines)), normalise(lines[-1]),
           normalise(lines[0])]
    for line in lines:
        out += [normalise(part) for part in re.split(r"[/()]", line)]
    seen, ordered = set(), []
    for text in out:
        if text and text not in seen:
            seen.add(text)
            ordered.append(text)
    return ordered


def pola(kosakata: Kosakata | None) -> dict[str, re.Pattern]:
    if kosakata is not None:
        return kosakata.pola_isi
    return {role: re.compile(expr) for role, expr in POLA_BAWAAN.items()}


def load(jenis: str | None) -> Kosakata | None:
    """The vocabulary of report kind `jenis`, or None (no `--jenis`, or a
    kind with no file yet). A malformed code is BAD_INPUT."""
    if jenis is None:
        return None
    if not isinstance(jenis, str) or not CODE.fullmatch(jenis):
        raise DockitError("BAD_INPUT", f"--jenis {str(jenis)[:40]!r}: expected [a-z0-9_]{{1,30}}",
                          hint="pass the report type code, e.g. --jenis transkrip")
    name = FILES.get(jenis)
    if name is None:
        return None
    raw = json.loads((Path(__file__).parent / "kosakata" / name).read_text(encoding="utf-8"))
    kolom = {}
    for role in ROLES:
        for synonym in raw["kolom_mk"].get(role, []):
            kolom.setdefault(normalise(synonym), role)
    patterns = {role: re.compile(expr) for role, expr in raw["pola_isi"].items()}
    daftar = raw.get("daftar", {})
    words = frozenset(normalise(synonym) for source in daftar.values()
                      for column in source["kolom"] for synonym in column["sinonim"])
    return Kosakata(jenis=jenis, kolom_mk=kolom, pola_isi=patterns, daftar=daftar,
                    legend_words=words)
