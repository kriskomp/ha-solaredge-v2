# SolarEdge Monitoring API v2 dla Home Assistant

[English](README.md) | **Polski**

[![Test](https://github.com/kriskomp/ha-solaredge-v2/actions/workflows/test.yml/badge.svg)](https://github.com/kriskomp/ha-solaredge-v2/actions/workflows/test.yml)
[![Wydanie](https://img.shields.io/github/v/release/kriskomp/ha-solaredge-v2)](https://github.com/kriskomp/ha-solaredge-v2/releases)

Integracja Home Assistant, która czyta dane instalacji SolarEdge przez **Monitoring API v2**
(`monitoringapi.solaredge.com/v2`). Stare API V1 (`?api_key=`), z którego korzysta wbudowana
integracja `solaredge`, SolarEdge wyłącza na początku listopada 2026.

Integracja jest zaprojektowana pod **darmowy plan (2000 kredytów miesięcznie)**:

- **1 kredyt na odczyt.** Jedno zapytanie o telemetrię falownika (kroki 15-minutowe, ostatnie 11,5 h; poranek jest zapamiętany)
  daje moc, energię dziś, szczyt dnia oraz napięcie, prąd i częstotliwość.
- **Odczyty tylko w dzień**, od wschodu do zachodu słońca, plus jeden odczyt końcowy po zachodzie.
- **Saldo kredytów z SolarEdge** (`GET /accounts/credits`, darmowe), pobierane po każdym
  odczycie: wykorzystane i pozostałe kredyty, cykl rozliczeniowy i przewidywany dzień
  wyczerpania. Obejmuje też wywołania spoza Home Assistant. Gdy nie da się go pobrać,
  integracja liczy własne wywołania.
- **Restart HA nie kosztuje kredytów.** Stan zapisywany jest w `.storage`, sensory po restarcie
  od razu pokazują ostatnie wartości, a następny odczyt odbywa się o `ostatni odczyt + interwał`.
- **Następca wbudowanej integracji `solaredge`.** Kreator może przejąć jej sensory z tym samym
  `entity_id` i całą historią, więc wykresy, statystyki i panel Energia działają bez przerwy.
- **Energia w miesiącu, roku i całkowita** kosztuje 1 kredyt na dobę. Integracja liczy je jako
  bazę z API plus energię dziś.
- **Zgoda SolarEdge bez przeklejania.** Home Assistant sam odbiera przekierowanie po kliknięciu
  „Approve”.
- **Dwa tryby pracy:**
  - *stały*: jeden interwał przez cały rok, dobrany pod najdłuższy dzień;
  - *adaptacyjny*: pozostałe kredyty rozkładane na pozostałe godziny dnia w cyklu.

Interfejs integracji w Home Assistant (kreator, opcje, nazwy sensorów, powiadomienia) jest po
polsku i po angielsku i przełącza się sam według języka ustawionego w profilu Home Assistant.

## Sensory

| Sensor | Koszt | Uwagi |
|---|---|---|
| Aktualna moc | w odczycie | średnia z 15 minut, ostatni przedział aktualizowany na bieżąco; **0 W**, gdy od ponad 60 min brak danych (noc, wyłączony falownik) |
| Energia dziś | w odczycie | suma 15-minutowych Wh z falownika; nadaje się do panelu Energia |
| Szczyt mocy dziś | w odczycie | atrybut `peak_time` |
| Napięcie / prąd / częstotliwość AC (na falownik) | w odczycie | |
| Energia w tym miesiącu / roku / całkowita | 1 kredyt/dobę | opcja (domyślnie włączona) |
| Otwarte alerty | 1 kredyt/dobę | opcja |
| Zużycie / import / eksport / autokonsumpcja dziś | +1 kredyt na odczyt | opcja, tylko instalacje z licznikiem |
| Magazyn energii | +1 kredyt na odczyt | opcja, eksperymentalne |
| Tryb, temperatura i limit mocy falownika | 1 kredyt za odczyt | opcja: raz na godzinę albo przy każdym odczycie; gdy falownik śpi, zostaje ostatnia prawdziwa wartość |
| Diagnostyka: wykorzystane, pozostałe, prognoza i dzień wyczerpania kredytów, interwał, następny odczyt, dane aktualne na, wygaśnięcie zgody | 0 | |

Im więcej grup sensorów płatnych „na odczyt” włączysz, tym rzadziej integracja może odczytywać
dane. Przed zapisaniem opcji integracja pokazuje wyliczony interwał.

## Instalacja

Wymaga Home Assistant 2026.12 lub nowszego. Wbudowany **Marketplace** zastąpił HACS w 2026.11.

[![Otwórz to repozytorium w Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=kriskomp&repository=ha-solaredge-v2&category=integration)

1. Otwórz link powyżej albo wejdź w *Ustawienia → Marketplace* i dodaj
   `https://github.com/kriskomp/ha-solaredge-v2` jako własne repozytorium, typ *Integration*.
2. Zainstaluj **SolarEdge Monitoring API v2**. Po aktualizacji zrestartuj Home Assistant.

Integracja używa domeny `solaredge_v2`, tak jak inne integracje oparte na API v2, więc
instaluje się tylko jedną z nich. Wbudowana integracja `solaredge` może działać obok.

## Konfiguracja

### 1. Adres zwrotny (Redirect URL): co wpisać

Po kliknięciu **Approve** na stronie SolarEdge przeglądarka przechodzi na *adres zwrotny* z
kodem autoryzacji. Integracja obsługuje dwa warianty:

| Wariant | Adres zwrotny | Jak działa |
|---|---|---|
| **Zalecany** | `https://<adres-twojego-HA>/api/solaredge_v2/callback` | Home Assistant sam odbiera kod i kończy konfigurację, bez przeklejania. |
| Awaryjny | `http://localhost/callback` | Przeglądarka pokazuje błąd połączenia, a cały adres z paska wklejasz ręcznie w kreatorze. |

`<adres-twojego-HA>` to adres, pod którym **Twoja przeglądarka** otwiera Home Assistanta przez
HTTPS. Na przykład:
- własna domena za reverse proxy (np. `ha.twojadomena.pl`);
- adres Nabu Casa (`xxxxxxxx.ui.nabu.casa`);
- DuckDNS (`twojanazwa.duckdns.org`).

Warunki:
- **tylko HTTPS z publicznie zarejestrowaną domeną**: konsola SolarEdge nie przyjmie adresu IP,
  `homeassistant.local` ani `http://` (wyjątkiem jest `localhost`);
- adres musi otwierać się **w przeglądarce, na której klikasz Approve**. Serwery SolarEdge nie
  łączą się z Home Assistantem, przekierowanie wykonuje przeglądarka;
- jeśli używasz reverse proxy, ścieżka `/api/...` musi trafiać do Home Assistanta, co jest
  standardem;
- w Home Assistancie ustaw ten adres jako **adres zewnętrzny** (*Ustawienia → System → Sieć →
  Adres URL Home Assistant → Internet*). Kreator sam go wtedy podpowie.

### 2. Aplikacja w konsoli deweloperskiej SolarEdge

Na <https://developer.solaredge.com> (logowanie kontem mySolarEdge):

1. **Create Application**, usługa **Monitoring API**, typ dostępu **Site Access**.
2. Zakresy **SITE_DATA** i **DEVICE_DATA**.
3. **Allowed Redirect URL(s)**: wpisz adres zwrotny z punktu 1. Możesz dodać oba warianty
   (*Add Redirect URL*) i zapisz zmiany (*Save Changes*). Adres musi być **identyczny** z tym
   w Home Assistancie, łącznie z `https://` i końcówką `/api/solaredge_v2/callback`.
4. Zapisz **Client ID** i **Client Secret**. Secret pokazywany jest tylko raz (*Download as .env*).

Na stronie *Dashboard* sprawdź **Subscription start date**. Dzień tej daty to dzień miesiąca,
w którym resetują się kredyty. Integracja czyta cykl z API; dzień podany w kreatorze (krok 3)
służy tylko wtedy, gdy się to nie uda.

Cykl trwa od tego dnia do tego samego dnia następnego miesiąca, więc jego długość wynika
z kalendarza (od 28 do 31 dni). Jeśli w krótszym miesiącu nie ma takiego dnia (29, 30 lub 31),
cykl zaczyna się ostatniego dnia tego miesiąca. Tryb *stały* liczy interwał dla miesiąca
31-dniowego, więc mieści się w każdym miesiącu; tryb *adaptacyjny* korzysta z faktycznej liczby
dni pozostałych do końca cyklu.

### 3. Dodanie integracji

*Ustawienia → Urządzenia i usługi → Dodaj integrację → SolarEdge Monitoring API v2*:

1. Wpisz Client ID i Client Secret. Pole **Redirect URL** jest wypełnione adresem zewnętrznym
   HA z końcówką `/api/solaredge_v2/callback`. Musi być taki sam jak w aplikacji SolarEdge.
2. **Wariant zalecany:** otworzy się okno SolarEdge. Zaloguj się kontem mySolarEdge i kliknij
   **Approve**. Zobaczysz stronę „Gotowe”, a kreator w Home Assistancie przejdzie dalej sam.
3. **Wariant awaryjny (localhost):** po **Approve** przeglądarka pokaże błąd połączenia. Skopiuj
   **cały adres z paska** (`http://localhost/callback?code=...&site_id=...`) i wklej go w
   kreatorze. Kod jest ważny krótko.
4. Wpisz **dzień odnowienia kredytów**: dzień miesiąca z *Subscription start date* na stronie
   *Dashboard* portalu deweloperskiego (np. 16 dla 16.10.2026). Zwykle jest to dzień założenia
   konta deweloperskiego.

Jeśli w wariancie zalecanym coś pójdzie nie tak (np. adres nie zgadza się z tym w aplikacji
SolarEdge), kreator pokaże przyczynę i pozwoli wkleić adres ręcznie.

Dlaczego integracja ma własny adres zwrotny zamiast wbudowanego mechanizmu OAuth w Home
Assistant? SolarEdge nie odsyła parametru `state`, którego wymaga wbudowany przepływ OAuth (i
my.home-assistant.io). Sprawdzone 16.10.2026. Integracja przekazuje więc kod do kreatora, który
właśnie czeka na zgodę.

### Zmiana adresu zwrotnego albo danych aplikacji

Na karcie integracji: **⋮ → Zmień konfigurację** (*Reconfigure*). Możesz tam zmienić Client ID,
Client Secret i Redirect URL, np. przejść z `localhost` na adres HA albo zmienić domenę. Potem
ponownie zatwierdzasz dostęp. Sensory, historia i licznik kredytów zostają.

Zmień tu adres zwrotny, jeśli usunąłeś z aplikacji SolarEdge adres, którego integracja używała
wcześniej. Przy następnej autoryzacji SolarEdge odrzuciłby stary adres.

### Ponowna autoryzacja

SolarEdge poprosi o nią, gdy refresh token wygaśnie (po 30 dniach bez użycia) albo gdy skończy
się 24-miesięczna zgoda. Home Assistant pokaże wtedy powiadomienie. Kreator najpierw poprosi o
potwierdzenie Redirect URL (z podpowiedzią adresu HA), a potem działa jak przy dodawaniu.

### Przejście z wbudowanej integracji `solaredge`

Jeśli dla tej samej instalacji działa wbudowana integracja SolarEdge (API v1), kreator zaproponuje
**przejęcie jej sensorów**: aktualna moc, energia dziś, w tym miesiącu, w tym roku i całkowita.

Przejęte encje zachowują **to samo `entity_id`, nazwę, obszar, jednostkę i całą historię**
(wykresy, statystyki, panel Energia). Dashboardy i automatyzacje działają dalej bez zmian.

Wbudowana integracja zostaje **wyłączona**, nie usunięta. Usuń ją ręcznie, gdy wszystko działa.
Jeśli *Naprawy* zaproponują usunięcie statystyk starych sensorów, nie zgadzaj się.

Instalacje dodane w wersji 2026.10.18.1 przyjęły dzień dodania integracji. Dostaną jednorazowe
powiadomienie w *Ustawienia → Naprawy* z polem do potwierdzenia dnia.

### 4. Opcje

*Konfiguruj* na integracji: tryb pracy, grupy sensorów, limit miesięczny i dzień
resetu cyklu (tylko gdy nie podaje ich SolarEdge), rezerwa i minimalny interwał. Po zatwierdzeniu formularza integracja pokazuje, jak często
będzie odczytywać dane przy nowych ustawieniach.

## Odświeżanie na żądanie

`homeassistant.update_entity` na sensorach tej integracji **nie wywołuje API**, więc
automatyzacje „odśwież co X minut” znane z wbudowanej integracji nie zużywają kredytów.
Odczyt poza harmonogramem: akcja `solaredge_v2.refresh`.

## Akcje

- `solaredge_v2.set_credits_used`: tylko awaryjnie; ustawia lokalny licznik na liczbę z portalu
  (*Dashboard → Credit cycle*). Następny udany odczyt salda ją nadpisze.
- `solaredge_v2.refresh`: natychmiastowy odczyt (zużywa kredyty).
- `solaredge_v2.export_energy`: pobiera **energię dobową** (Wh) z API dla
  `start_date`..`end_date` do JEDNEGO pliku, `/config/solaredge_v2_export.json`. Plik jest
  czytany najpierw i pobierane są tylko brakujące w nim dni (jedno wywołanie = jeden kredyt na
  `days_per_call` dni, maks. 31: API przyjmuje dla DAY najwyżej 1 miesiąc), a zapis następuje po
  każdym wywołaniu, więc timeout ani błąd nic nie tracą, a powtórzenie akcji nic nie kosztuje dla
  dni już zapisanych. Dziś jest niepełny i nie jest zapisywany; dzień bez wartości w API trafia do
  pliku jako `null`. Odpowiedź zawiera wiersze pliku dla zakresu, więc późniejsze wywołanie
  pokazuje, co już jest. Odmawia, gdy w cyklu zostało za mało kredytów; czeka na limit na minutę.

## Pamięć podręczna i licznik kredytów (`.storage`)

Każda instalacja ma własny, prywatny plik `/config/.storage/solaredge_v2.<entry_id>`, w którym
zapisane są:

- **token**: aktualna para access/refresh token, zapisywana natychmiast po każdej rotacji;
- **licznik kredytów**: początek cyklu, wykorzystane kredyty, informacja, czy limit się wyczerpał,
  i ostatnie saldo z SolarEdge;
- **dzisiejsze wartości 15-minutowe** (moc i energia falowników), usuwane o północy; jedno
  zapytanie obejmuje najwyżej 12 h, więc poranek pochodzi stąd;
- **odczyty**: dane instalacji i falowników, dzisiejsza moc, energia, szczyt i U/I/f, bazy
  miesiąca, roku i lat poprzednich, alerty oraz czas ostatniego odczytu.

Zasady (te same co w [kriskomp/ha_Pstryk](https://github.com/kriskomp/ha_Pstryk)):

- zapytanie jest **liczone przed wysłaniem**, a licznik trafia do pliku w ciągu sekundy, więc
  timeout ani awaria HA w trakcie odczytu nie gubią kredytów;
- licznik **zawyża zużycie raczej niż zaniża**: liczone są także zapytania zakończone błędem;
- uszkodzony plik albo jego część **nie blokuje startu**: każda sekcja wczytuje się osobno,
  a nieczytelna jest pomijana z ostrzeżeniem w logu;
- błąd zapisu trafia do logu i nie przerywa odczytów;
- plik jest usuwany razem z integracją.

## Tokeny i zgoda

- Access token ważny jest 2 h i odnawiany automatycznie.
- **Każde odświeżenie daje nowy refresh token, a stary od razu przestaje działać.** Integracja
  zapisuje nowy token natychmiast. Nie używaj tych samych danych jednocześnie w dwóch miejscach
  (np. w skrypcie testowym i w HA).
- Refresh token wygasa po 30 dniach nieużywania. Integracja odświeża go profilaktycznie,
  także wtedy, gdy kredyty się skończyły.
- Zgoda Site Access trwa maksymalnie 24 miesiące. Na 30 dni przed końcem pojawia się
  powiadomienie w *Naprawach*.

## Co ustalono testami na żywym API (16–18.10.2026)

- `from`/`to` muszą być typu *Instant* (`2026-10-16T05:53:19Z` albo z offsetem). Czas lokalny
  bez strefy daje HTTP 400.
- Dane 15-minutowe: najwyżej 12 h w jednym zapytaniu, inaczej HTTP 400 (dla
  `/inverters/telemetry` egzekwowane od 29.12.2026; wcześniej przechodził cały dzień).
- `resolution=MONTH` przyjmuje okno maksymalnie 3 lat, `YEAR` nie ma limitu.
- Nagłówki limitów: tylko `x-ratelimit-limit-minute` (10 na planie Free) i
  `x-ratelimit-remaining-minute`. Saldo miesięczne ma od API 2.3 osobny adres (`/accounts/credits`).
- `GET /sites` z tokenem OAuth zwraca 403 (działa tylko z kluczem Fleet).
- API v2 nie udostępnia danych optymalizatorów ani bieżącego przepływu mocy
  (power flow to plan płatny).
- Przy wyłączonym falowniku albo w nocy przedziały 15-minutowe mają `"value": null`. API v1
  w takiej sytuacji pokazywało ostatnią znaną moc.

## Historia zmian i wydania

Zobacz [CHANGELOG.md](CHANGELOG.md) i [Releases](https://github.com/kriskomp/ha-solaredge-v2/releases).
Wersje mają format `RRRR.MM.DD.N`. Wydanie (tag `v<wersja>` z opisem z CHANGELOG) publikuje się
samo po zmianie wersji w `manifest.json` na gałęzi `main`, po przejściu testów.

## Pochodzenie

Fork [trooperthorn/ha_int_solaredge](https://github.com/trooperthorn/ha_int_solaredge) (MIT).
Z oryginału pochodzą klient API i modele odpowiedzi. Logowanie, harmonogram, licznik kredytów,
pamięć podręczna i sensory zostały napisane od nowa.
