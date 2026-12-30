# PROGRESS – stan realizacji projektu

> Plik dla ludzi i agentów AI. Zasady aktualizacji: [`AGENTS.md`](AGENTS.md) §6–7.
> Każda osoba edytuje **tylko swoją sekcję**; do dziennika dopisujemy wiersze **na końcu**.

**Statusy:** `⬜ TODO` · `🟦 IN_PROGRESS` · `✅ DONE` · `⛔ BLOCKED` · `🔁 REWORK`
**Zależności:** `!ID` twarda · `~ID` miękka (można zacząć na zaślepce z P0)
**Postęp:** odhaczone / wszystkie kryteria akceptacji w `docs/tasks/<ID>.md`

## Podsumowanie

| Osoba | Zakres | Etapy ukończone |
|-------|--------|-----------------|
| O1 | Fundament, dokumenty, widoki Baza/Dokument | 1 / 7 |
| O2 | Wyszukiwanie i porównanie rankingów | 7 / 7 ✅ |
| O3 | NER, encje, statystyki | 0 / 6 |
| Wszyscy | Integracja, raport | 0 / 2 |

**Kolejność:** P0 jest jedynym etapem blokującym, a po jego merge do `main` wszystkie trzy osoby
pracują równolegle. Kolejność wewnątrz sekcji jest zalecana. Szczegóły: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#mapa-zależności-między-etapami).

---

## P0 – Fundament (O1) · BLOKUJĄCY

| ID | Etap | Status | Postęp | Zależności | Uwagi |
|----|------|--------|--------|------------|-------|
| [P0](docs/tasks/P0.md) | Fundament: kontrakty, zaślepki, szkielet GUI, korpus, testy kontraktowe, dokumentacja | ✅ DONE | 12/12 | – | 2026-11-04 · po merge do `main` startują wszyscy |

## O1 – Dokumenty (właściciel: O1)

| ID | Etap | Status | Postęp | Zależności | Uwagi |
|----|------|--------|--------|------------|-------|
| [D1](docs/tasks/D1.md) | Parsowanie TXT/PDF i przetwarzanie wstępne | ⬜ TODO | 0/7 | !P0 | |
| [D2](docs/tasks/D2.md) | Repozytorium SQLite + przechowywanie plików | ⬜ TODO | 0/6 | !P0 | |
| [D3](docs/tasks/D3.md) | Pipeline wczytywania (masowy import, postęp, błędy, start) | ⬜ TODO | 0/6 | !D1, !D2 | |
| [D4](docs/tasks/D4.md) | Widok „Baza dokumentów” | ⬜ TODO | 0/7 | !P0, ~D3 | |
| [D5](docs/tasks/D5.md) | Widok „Szczegóły dokumentu” | ⬜ TODO | 0/7 | !P0, ~N3 | |
| [D6](docs/tasks/D6.md) | (opcjonalnie) Import folderu, eksport, filtry metadanych | ⬜ TODO | 0/4 | ~D4 | |

## O2 – Wyszukiwanie (właściciel: O2)

| ID | Etap | Status | Postęp | Zależności | Uwagi |
|----|------|--------|--------|------------|-------|
| [S1](docs/tasks/S1.md) | Analizator tekstu do wyszukiwania (lematyzacja pl/en, stop-słowa) | ✅ DONE | 5/5 | !P0 | 2026-12-30 |
| [S2](docs/tasks/S2.md) | Wyszukiwanie słowami kluczowymi (frazy, AND/OR, BM25) | ✅ DONE | 7/7 | !S1 | 2026-12-30 |
| [S3](docs/tasks/S3.md) | Wyszukiwanie TF-IDF (cosine) | ✅ DONE | 6/6 | !S1 | 2026-12-30 |
| [S4](docs/tasks/S4.md) | Wyszukiwanie semantyczne (embeddingi, chunking, cache) | ✅ DONE | 7/7 | !P0 | 2026-12-30 |
| [S5](docs/tasks/S5.md) | Porównanie rankingów (metryki, różnice pozycji) | ✅ DONE | 6/6 | !P0, ~S2, ~S3, ~S4 | 2026-12-30 |
| [S6](docs/tasks/S6.md) | Widok „Wyszukiwarka” (obok siebie, filtr encji) | ✅ DONE | 8/8 | !S5, ~N2 | 2026-12-30 |
| [S7](docs/tasks/S7.md) | (opcjonalnie) Ewaluacja: zapytania testowe, P@k, nDCG | ✅ DONE | 4/4 | ~S2, ~S3, ~S4 | 2026-12-30 |

## O3 – NER i statystyki (właściciel: O3)

| ID | Etap | Status | Postęp | Zależności | Uwagi |
|----|------|--------|--------|------------|-------|
| [N1](docs/tasks/N1.md) | Ekstraktor NER spaCy (pl + en) + mapowanie typów | ⬜ TODO | 0/7 | !P0 | |
| [N2](docs/tasks/N2.md) | Trwały indeks encji (SQLite) + zapytania | ⬜ TODO | 0/5 | !P0, ~N1 | |
| [N3](docs/tasks/N3.md) | Wyróżnianie encji w tekście (komponent) | ⬜ TODO | 0/5 | !P0 | |
| [N4](docs/tasks/N4.md) | Widok „Encje NER” | ⬜ TODO | 0/6 | !P0, ~N2 | |
| [N5](docs/tasks/N5.md) | Panel najczęstszych encji | ⬜ TODO | 0/4 | !P0, ~N1 | |
| [N6](docs/tasks/N6.md) | Statystyki korpusu (dokumenty, długości, terminy, typy encji) | ⬜ TODO | 0/6 | !P0 | |

## Wspólne – na koniec

| ID | Etap | Status | Postęp | Zależności | Uwagi |
|----|------|--------|--------|------------|-------|
| [X1](docs/tasks/X1.md) | Integracja end-to-end, wydajność, porządki | ⬜ TODO | 0/6 | !D3, !S6, !N4 | prowadzi O1 |
| [X2](docs/tasks/X2.md) | Raport / prezentacja / demo | ⬜ TODO | 0/4 | !X1 | wszyscy |

---

## Prośby do innych osób

| Data | Od | Do | Prośba | Status |
|------|----|----|--------|--------|
| 2026-12-30 | O2 | O3 | N4: przy „Szukaj w tych dokumentach” wywołaj `edt.ui.search_view.open_search_for_entity(key, label)` z wybraną encją. | otwarta |

## Dziennik decyzji i zmian kontraktów

| Data | Kto | Decyzja / zmiana |
|------|-----|------------------|
| 2026-11-04 | O1 | Stack: Python ≥3.11 + Streamlit (multipage `pages/`), SQLite, scikit-learn, sentence-transformers, spaCy. |
| 2026-11-04 | O1 | Języki dokumentów: PL + EN. Model semantyczny: `paraphrase-multilingual-MiniLM-L12-v2`. NER: `pl_core_news_md` / `en_core_web_md`, wybór po `Document.language`. |
| 2026-11-04 | O1 | Kontrakty P0: `edt/models.py`, `edt/interfaces.py`, `edt/services.py` (fabryki per osoba), `edt/ui/nav.py`. Od teraz tylko zmiany wstecznie zgodne. |
| 2026-11-04 | O1 | Git: branche `dev/o1..o3`, merge do `main` po ukończeniu etapu, bez obowiązkowego review. |
| 2026-12-30 | O2 | [S4] Wspólne testy bez znacznika `slow` używają lokalnego enkodera testowego i cache w katalogu tymczasowym. Testy `slow` sprawdzają faktyczny model. |
| 2026-12-30 | O2 | [S6] Punkt wejścia z N4 to `open_search_for_entity(key, label)` w `edt.ui.search_view`. Funkcja przesyła wybór przez `edt_search_incoming_entity` i przełącza stronę. S6 przekazuje do szczegółów dokumentu formy powierzchniowe. |
