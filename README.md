# Przejazd — czy zamknięty?

Statyczna aplikacja PWA (bez backendu) pokazująca, czy przejazd kolejowy jest teraz zamknięty,
kiedy się zamknie i harmonogram najbliższych zamknięć. Przejazd wybiera się z listy pod nazwą
miejscowości (wybór zapamiętywany w `localStorage`):

| Miejscowość | Ulica | Nr przejazdu | Linia |
|---|---|---|---|
| Palędzie (domyślny) | ul. Pocztowa | 003 318 706 | 3 |
| Palędzie | ul. Leśna | 003 319 486 | 3 |
| Dopiewiec | ul. Kolejowa | 003 321 420 | 3 |
| Dopiewo | ul. Szkolna | 003 322 183 | 3 |
| Dopiewo | ul. Wyzwolenia | 003 323 388 | 3 |
| Podłoziny | ul. Bukowska | 003 326 144 | 3 |
| Skrzynki | ul. Otuska | 003 329 186 | 3 |
| Poznań | ul. Kopanina | 003 310 393 | 3 |
| Szreniawa | ul. Dworcowa | 357 103 193 | 357 |

Lista przejazdów jest w `CROSSINGS` w `tools/build_schedule.py` (lokalizacje z OpenStreetMap).

## Jak to działa

- `tools/build_schedule.py` pobiera rozkład GTFS „polish_trains” (dane PKP PLK,
  https://mkuran.pl/gtfs/) i wylicza moment przejazdu każdego pociągu przez każdy przejazd —
  także pociągów, które w Palędziu się nie zatrzymują (interpolacja po geometrii trasy).
  Wynik trafia do `data/schedule.json` (ok. 95 KB, ~30 dni do przodu).
- `app.js` w przeglądarce zamienia przejazdy pociągów na okna zamknięcia:
  ok. 2½ min przed przejazdem do 30 s po (stałe `CLOSE_BEFORE` / `OPEN_AFTER`),
  a bliskie sobie okna łączy w jedno.
- `sw.js` — service worker (najpierw sieć, offline z cache), `manifest.webmanifest` — instalacja na telefonie.

**Ograniczenia:** brak pociągów towarowych, opóźnień i kursów nieplanowych — to szacunek z rozkładu.

## Odświeżanie rozkładu

Dane GTFS obejmują ~30 dni. GitHub Actions (`.github/workflows/deploy.yml`) odświeża rozkład automatycznie w poniedziałki i czwartki oraz przy każdym pushu, a potem wdraża stronę na GitHub Pages. Ręcznie:

```bash
python3 tools/build_schedule.py
```

## Uruchomienie lokalne

```bash
python3 -m http.server 8765
```

Hosting: dowolny statyczny (GitHub Pages, Netlify, Cloudflare Pages). PWA wymaga HTTPS.
