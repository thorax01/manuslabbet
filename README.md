# manuslabbet

Verktyg för att utforska ett romanmanus med AI som körs **helt på den egna datorn**
(grafikkortet, via [Ollama](https://ollama.com)). Manuset skickas aldrig någonstans.

- **Fråga manuset** – ställ frågor om boken på svenska. Programmet letar upp de mest
  relevanta styckena (semantisk sökning) och låter en lokal språkmodell svara utifrån
  dem, med hänvisningar som går att klicka på för att läsa stället i sitt sammanhang.
  Välj *noggrant* (modellen tänker igenom svaret först) eller *snabbt* svar.
- **Personer och relationer** – ett nätverk över bokens personer. Storleken visar hur
  ofta de nämns, linjerna hur de hänger ihop. Klicka på en person för sammanfattning,
  omnämnanden per kapitel, relationer och händelser.
- **Vem finns var** – en tabell med personer × kapitel som visar var varje person finns
  i berättelsen (bra för att hitta trådar som tappats).
- **Händelser** – de viktigaste händelserna kapitel för kapitel, filtrerbart per person.

Personer och händelser plockas ut av språkmodellen och kan innehålla fel – kontrollera
mot texten. Antalet omnämnanden per kapitel räknas däremot exakt i texten.

## Kräver

- Python 3.10+ med `python-docx` och `numpy` (`pip install python-docx numpy`)
- Ollama med en chattmodell och en embeddingmodell:
  ```
  ollama pull gemma4:12b
  ollama pull bge-m3
  ```
  Ett grafikkort med 12 GB minne räcker för båda samtidigt.

## Kom igång

1. Kopiera `config.exempel.json` till `config.json` och ange dina Word-filer.
   Ett nytt kapitel börjar vid varje rubrik med formatet *Rubrik 1*.
2. Kör stegen i tur och ordning:
   ```
   python las_in.py      # Word -> text (sekunder)
   python indexera.py    # sökindex på grafikkortet (ca 1,5 min för 100 000 ord)
   python kartlagg.py    # personer, relationer, händelser (ca 20 min för 100 000 ord)
   python server.py      # öppnar http://localhost:8765
   ```
   Har manuset ändrats: kör om alla tre stegen. `kartlagg.py` minns det den redan har
   läst och tar bara om de delar som ändrats.

### Ikon på skrivbordet

Skapa en genväg med mål `pythonw.exe "<projektmapp>\server.py"`, startplats i projektmappen
och ikonen `manuslabbet.ico`. Då startar Manuslabbet utan fönster (och Ollama om det inte
redan körs), sidan öppnas i webbläsaren, och knappen **Avsluta** uppe till höger stänger.
Klickar man på ikonen när programmet redan körs öppnas bara sidan. Utskrifter hamnar i
`data/server.log`. Ikonen ritas med `python scripts/ikoner.py`.

Det går också att fråga direkt i terminalen: `python sok.py "Vem är berättarens bästa vän?"`

## Filer

- `manus.py` – inställningar, sökvägar och anrop till Ollama
- `las_in.py`, `indexera.py`, `kartlagg.py` – stegen ovan
- `sok.py` – sökning och frågor (instruktionen till språkmodellen står överst)
- `server.py` + `web/index.html` – webbsidan (bara standardbiblioteket, inga externa skript)
- `data/` – allt som räknas fram ur manuset. Checkas **inte** in, liksom `config.json`.

Slår kartan ihop två olika personer (t.ex. "Per" och "Pernilla", eftersom det ena ser ut
som en förkortning av det andra), lägg paret i `olika_personer` i `config.json` och kör
`python kartlagg.py` igen – det går fort, eftersom bara sammanslagningen görs om.

Byt modell i `config.json` (`chattmodell`). Större modeller svarar bättre men långsammare.
