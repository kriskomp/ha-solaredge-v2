# Changelog

Versions: `YYYY.MM.DD.N` (as in the original repository). A GitHub release is published
automatically when the version in `manifest.json` changes on `main`; its notes are the matching
section of this file, in English first and Polish below.

Numeracja wersji: `RRRR.MM.DD.N`. Wydanie na GitHubie powstaje automatycznie po zmianie wersji
w `manifest.json` na gałęzi `main`, a jego opis to odpowiednia sekcja tego pliku: najpierw po
angielsku, niżej po polsku.

## 2026.12.31.2

- Requires Home Assistant **2026.12** or newer; the tests now run on 2026.12.4.
- When SolarEdge does not answer (timeout, no connection), the outage is logged once as info
  instead of an error. HTTP errors and certificate problems are still logged as errors.
- New tests prove that tokens and the Client Secret never reach the log, error messages or URLs.
- README: installation through the built-in Marketplace, which replaced HACS.

### Polski

- Wymaga Home Assistant **2026.12** lub nowszego; testy działają teraz na 2026.12.4.
- Brak odpowiedzi SolarEdge (timeout, brak połączenia) trafia do logu raz jako informacja, a nie
  błąd. Błędy HTTP i problemy z certyfikatem nadal są błędami.
- Nowe testy pilnują, że tokeny i Client Secret nie trafiają do logu, komunikatów ani adresów.
- README: instalacja przez wbudowany Marketplace, który zastąpił HACS.

## 2026.12.31.1

- **Fixed: no data after 12:00** (`HTTP 400: resolution=QUARTER_HOUR supports a maximum window
  of 12 hours`). SolarEdge now enforces this limit. Each poll asks for the last 11.5 hours and
  today's earlier 15-minute values are kept in `.storage` until midnight. Still one credit per
  poll; a gap (e.g. Home Assistant was off) costs one extra call.
- A day that was not read to its end no longer leaves a permanent hole in the month, year and
  lifetime energy: the sums are read again from the API.
- After the update the sums are read once (2 credits). Energy missed since 29.12.2026 shows up
  in statistics as a one-time step on the day of the update.

### Polski

- **Poprawka: brak danych po 12:00** (`HTTP 400: resolution=QUARTER_HOUR supports a maximum
  window of 12 hours`). SolarEdge zaczął egzekwować ten limit. Odczyt pobiera ostatnie 11,5 h,
  a wcześniejsze dzisiejsze wartości 15-minutowe są w `.storage` do północy. Nadal 1 kredyt na
  odczyt; luka (np. wyłączony HA) kosztuje jedno dodatkowe zapytanie.
- Dzień nieodczytany do końca nie zostawia już trwałej dziury w energii miesiąca, roku
  i całkowitej: sumy są ponownie pobierane z API.
- Po aktualizacji sumy pobiorą się raz (2 kredyty). Energia pominięta od 29.12.2026 pojawi się
  w statystykach jako jednorazowy skok w dniu aktualizacji.

## 2026.12.22.1

- The credit counter now shows **SolarEdge's own balance** (`GET /accounts/credits`, API 2.3,
  free), read after every poll: used, remaining, limit and billing cycle. The billing day no
  longer has to be entered or confirmed. When the balance cannot be read, the local counter
  takes over (attribute `source`).
- New sensor **API credits run out on** (SolarEdge's projection) and a repair notice when that
  day falls before the reset.
- Options no longer ask for the monthly limit and billing day while SolarEdge reports them.
- Paid overage is never planned for: the limit is the plan's allocation.
- CI: `habluetooth` pinned, a newer release broke the test harness.
- New option, off by default: **inverter status** (mode, temperature, power limit; once an hour
  or with every poll). Its cost lengthens the poll interval.

### Polski

- Licznik kredytów pokazuje teraz **saldo z SolarEdge** (`GET /accounts/credits`, API 2.3,
  darmowe), pobierane po każdym odczycie: wykorzystane, pozostałe, limit i cykl rozliczeniowy.
  Dnia cyklu nie trzeba już wpisywać ani potwierdzać. Gdy salda nie da się pobrać, liczy licznik
  lokalny (atrybut `source`).
- Nowy sensor **Przewidywane wyczerpanie kredytów API** (prognoza SolarEdge) i powiadomienie,
  gdy ten dzień wypada przed resetem.
- Opcje nie pytają o miesięczny limit i dzień cyklu, gdy podaje je SolarEdge.
- Płatne przekroczenie limitu nigdy nie jest planowane: limitem jest pula z planu.
- CI: przypięty `habluetooth`, nowsze wydanie psuło testy.
- Nowa opcja, domyślnie wyłączona: **stan falownika** (tryb, temperatura, limit mocy; raz na
  godzinę albo przy każdym odczycie). Jej koszt wydłuża interwał odczytów.

## 2026.11.17.1

- New action **`solaredge_v2.export_energy`**: fetches the daily energy (Wh) from the API into
  one file, `/config/solaredge_v2_export.json`, for checking or backfilling long-term
  statistics. Reads the file first and requests only the missing days (one credit per block,
  `days_per_call` max 31 = the API limit for `DAY`), saves after every call so nothing is lost
  on a timeout or error, never stores today; refused when the cycle has too few credits; waits
  out the per-minute limit. A day with no API value is stored as `null`.

### Polski

- Nowa akcja **`solaredge_v2.export_energy`**: pobiera energię dobową (Wh) z API do jednego
  pliku, `/config/solaredge_v2_export.json`, do kontroli albo uzupełnienia statystyk
  długoterminowych. Czyta plik i pobiera tylko brakujące dni (jeden kredyt na blok,
  `days_per_call` maks. 31 = limit API dla `DAY`), zapisuje po każdym wywołaniu, więc timeout ani
  błąd nic nie tracą, nigdy nie zapisuje dnia dzisiejszego; odmawia, gdy w cyklu zostało za mało
  kredytów; czeka na limit na minutę. Dzień bez wartości w API trafia do pliku jako `null`.

## 2026.10.20.1

- Fix: opening the **"Confirm the SolarEdge credit cycle day"** repair ended with
  "500 Internal Server Error". Home Assistant passes the issue data to the first step of a repair
  and the integration took it for a submitted form. The form now opens and shows the assumed day.
- Test that opens and submits the repair through the Repairs API, the way the frontend does.

### Polski

- Poprawka: otwarcie naprawy **„Potwierdź dzień cyklu kredytów SolarEdge”** kończyło się błędem
  „500 Internal Server Error”. Home Assistant przekazuje dane zgłoszenia do pierwszego kroku
  naprawy, a integracja uznawała je za wysłany formularz. Formularz otwiera się teraz poprawnie
  i pokazuje przyjęty dzień.
- Test, który otwiera i zatwierdza naprawę przez API Napraw, tak jak robi to interfejs.

## 2026.10.19.1

- The diagnostic sensor "Data time" is now **"Data as of"**: it shows how far the readings reach
  (end of the newest 15-minute interval, or the poll time if that interval was still filling)
  instead of the interval's start. Attributes `interval_start` and `interval_end` show the
  interval itself.
- **The setup asks for the day the credits reset** (the day of the *Subscription start date* on
  the developer portal Dashboard). The API does not report it, and the day the integration was
  added was only a guess. Existing installations get a one-time **Repairs** notification with a
  field to confirm the day; saving the options also confirms it.
- README: how the cycle follows months of 28 to 31 days; tests for leap years and cycle lengths.

### Polski

- Sensor diagnostyczny „Czas danych” to teraz **„Dane aktualne na”**: pokazuje, do kiedy sięgają
  dane (koniec najnowszego 15-minutowego przedziału albo moment odczytu, jeśli przedział się
  jeszcze zapełniał), a nie początek przedziału. Atrybuty `interval_start` i `interval_end`
  pokazują sam przedział.
- **Kreator pyta o dzień odnowienia kredytów** (dzień *Subscription start date* na stronie
  Dashboard portalu deweloperskiego). API go nie podaje, a dzień dodania integracji był tylko
  domysłem. Istniejące instalacje dostaną jednorazowe powiadomienie w **Naprawach** z polem do
  potwierdzenia dnia; zapisanie opcji też je potwierdza.
- README: jak cykl dopasowuje się do miesięcy od 28 do 31 dni; testy lat przestępnych i długości
  cyklu.

## 2026.10.18.1

First release. A SolarEdge Monitoring API v2 (Site Access) integration built from tests against
the live API, as the successor of the built-in `solaredge` integration (API v1 is switched off
in November 2026).

- **One credit per poll** (inverter telemetry in 15-minute steps gives power, today's energy,
  peak and V/I/f); energy this month / year / lifetime for one credit a day.
- **Daylight-only polling**, fixed (sized for the longest day) or adaptive interval.
- **Local credit counter** with billing-cycle reset and portal correction
  (`solaredge_v2.set_credits_used`); requests are counted before they are sent.
- `homeassistant.update_entity` does not call the API; use `solaredge_v2.refresh`.
- **Home Assistant receives the SolarEdge consent itself** at
  `https://<HA-address>/api/solaredge_v2/callback`; `http://localhost/callback` with pasting
  stays as a fallback. **Reconfigure** and re-authentication with the HA address suggested.
- **Takeover of the built-in `solaredge` sensors** with the same `entity_id` and full history.
- **`.storage` cache**: restarts and reloads cost no credits; a damaged cache does not block
  start-up; rotated refresh tokens are saved immediately and kept alive.

### Polski

Pierwsze wydanie. Integracja SolarEdge Monitoring API v2 (Site Access) przygotowana na
podstawie testów na żywym API, jako następca wbudowanej integracji `solaredge` (API v1
wyłączane w listopadzie 2026).

#### Odczyty i kredyty
- **1 kredyt na odczyt.** Jedno zapytanie o telemetrię falownika (kroki 15-minutowe od
  północy) daje moc, energię dziś, szczyt dnia oraz napięcie, prąd i częstotliwość.
- **Energia w miesiącu, roku i całkowita** kosztuje 1 kredyt na dobę.
- **Odczyty tylko w dzień** (od wschodu do zachodu słońca, plus odczyt końcowy). Do wyboru
  tryb stały (interwał dobrany pod najdłuższy dzień roku) albo adaptacyjny.
- **Własny licznik kredytów** z resetem w dniu cyklu rozliczeniowego i korektą z portalu
  (`solaredge_v2.set_credits_used`). Zapytanie jest liczone przed wysłaniem.
- `homeassistant.update_entity` nie wywołuje API. Odczyt na żądanie: `solaredge_v2.refresh`.
- „Aktualna moc” pokazuje 0 W, gdy od ponad 60 minut nie ma danych (noc, wyłączony falownik).

#### Konfiguracja i autoryzacja
- **Home Assistant sam odbiera zgodę SolarEdge** pod adresem
  `https://<adres-HA>/api/solaredge_v2/callback`, bez przeklejania. `http://localhost/callback`
  z wklejaniem adresu zostaje jako wariant awaryjny.
- **Zmień konfigurację** (Client ID, Client Secret, Redirect URL) bez usuwania integracji.
- Ponowna autoryzacja z podpowiedzią adresu HA. Przypomnienie na 30 dni przed końcem
  24-miesięcznej zgody.
- Opcje z podglądem wyliczonego interwału przed zapisem.

#### Przejście z wbudowanej integracji
- Kreator proponuje **przejęcie sensorów** wbudowanej integracji `solaredge` (aktualna moc,
  energia dziś, w miesiącu, w roku i całkowita) z tym samym `entity_id` i całą historią.
  Stara integracja zostaje wyłączona, nie usunięta.

#### Niezawodność
- Pamięć podręczna w `.storage`: restart i przeładowanie nie zużywają kredytów.
- Uszkodzony plik `.storage` nie blokuje startu, a błąd zapisu nie przerywa odczytów.
- Rotowany refresh token zapisywany jest natychmiast. Gdy integracja nie odpytuje API (np. po
  wyczerpaniu kredytów), token jest odświeżany profilaktycznie, żeby nie wygasł.

Fork [trooperthorn/ha_int_solaredge](https://github.com/trooperthorn/ha_int_solaredge) (MIT):
z oryginału pochodzą klient API i modele odpowiedzi.
