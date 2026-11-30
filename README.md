# Przejazd Palędzie — czy zamknięty?

Statyczna aplikacja PWA (bez backendu) pokazująca, czy przejazd kolejowy w Palędziu
(gm. Dopiewo, ul. Dworcowa, linia 3, km 318,706, nr 003 318 706) jest teraz zamknięty,
kiedy się zamknie i harmonogram najbliższych zamknięć.

## Jak to działa

- `tools/build_schedule.py` pobiera rozkład GTFS „polish_trains” (dane PKP PLK,
  https://mkuran.pl/gtfs/) i wylicza moment przejazdu każdego pociągu przez przejazd —
  także pociągów, które w Palędziu się nie zatrzymują (interpolacja po geometrii trasy).
  Wynik trafia do `data/schedule.json` (ok. 50 KB, ~30 dni do przodu).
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
