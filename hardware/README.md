# Dartring v3.2 – 3D-utskrift och montering

En ring som monteras framför dartskåpet och bär tre kameror och en LED-list. Ringen har en inbyggd ljuskanal, en kabelränna på baksidan och en krage som ger 30 mm avstånd till skåpet.

![Dartring v3.2 monterad](bilder/dartring_v32.png)

## Innehåll

| Mapp | Innehåll |
|---|---|
| `3d/` | Utskriftsfiler (3MF) i rätt utskriftsläge |
| `cad/` | Källkoden för modellerna, för att ändra mått och generera nya filer |
| `bilder/` | Bilder till den här instruktionen |

## Delar att skriva ut

| Fil | Antal | Material | Kommentar |
|---|---|---|---|
| `ring_kamerasegment.3mf` | 3 | PLA eller PETG, svart | Har kabelgenomföring och förborrade hål för kamerabasen |
| `ring_slatt_segment.3mf` | 3 | PLA eller PETG, svart | |
| `fognyckel.3mf` | 6 | PLA eller PETG | Limmas in i fogarna mellan segmenten |
| `kamerabas.3mf` | 3 | PETG | Vridbar ±10° i sidled, låsbar lutning |
| `kamerahus.3mf` | 3 | PETG | Kamerakortet sitter här |
| `kamerahus_lock.3mf` | 3 | PETG | Lock baktill på kamerahuset |
| `tackpropp.3mf` | 8 | Samma som ringen | Valfria, täcker skruvhålen i ringens framsida |

Ringen ska vara svart (eller mörk) eftersom ljuskanalen är inbyggd. Ljus filament glöder när LED-listen lyser igenom.

### Utskriftsinställningar (Bambu Lab A1)

- **Ringsegmenten** ligger redan snett i filen (största sida 217 mm) så att de får plats på bädden. De skrivs ut med framsidan mot bädden och behöver inget stöd.
- **Kamerabas och kamerahus:** 5 väggar (wall loops) och minst 40 % infill. PETG rekommenderas eftersom det tål stötar bättre än PLA.
- **Inget stödmaterial** behövs för någon del.
- **Importera filerna en i taget**, eller svara nej på frågan om att slå ihop dem till ett objekt. Annars kan delar smälta ihop och hål fyllas igen.
- Den slätaste framsidan på ringen får man med en slät PEI-platta. Med PETG behövs limstift som skiljeskikt på slät platta.

Räkna med ungefär 1,2 kg filament totalt.

## Inköpslista

### Skruvar och muttrar

| Skruv | Antal | Används till |
|---|---|---|
| Träskruv 3,0 × 30 mm + bricka | 8 | Ringen i skåpkanten (genom spåren i fästpelarna) |
| M3 × 10 mm | 18 | 12 till kamerornas lutning (4 per kamera), 6 till kamerabaserna (2 per kamera) |
| M3-mutter | 12 | I fickorna i kamerahuset (4 per kamera) |
| M3-bricka | 6 | Under skruvarna i kamerabasens slitsar |
| M2 × 6 mm | 24 | 12 till kamerakorten, 12 till locken (4 + 4 per kamera) |

### Övrigt

- 3 × InnoMaker U20CAM-720P USB-kamera (120° bildvinkel)
- COB LED-list 8 mm, ca 1,56 m, med nätadapter (till exempel Clas Ohlson art.nr 36-8960)
- Tvåkomponentslim (epoxi) för fognycklarna
- Borr 2 mm och 2,5 mm
- Smal skruvmejsel med minst 40 mm lång hals (skruvarna i ringen sitter långt ned i pelarna)

## Montering

### 1. Ringen

1. Lägg segmenten med framsidan nedåt på ett plant bord, i turordning kamerasegment och slätt segment.
2. Provmontera torrt: tryck ned fognycklarna i fickorna på baksidan. De ska gå ned med lätt tryck. Slipa nyckeln lätt om den är för trång.
3. Limma: stryk epoxi i båda halvorna av varje ficka, på nyckelns sidor och på segmentens ändytor. Tryck ned nycklarna och torka bort lim som tränger ut, särskilt vid ljuskanalen och kabelrännan.
4. Kontrollera att ringen ligger plant, att skarvarna på framsidan är jäms och att ytterdiametern är 580 mm åt alla håll.
5. Låt härda ett dygn.

### 2. Kamerorna

1. Ställ in skärpan på kameran först, med kameran riktad mot något 25–40 cm bort. Linsen är svår att komma åt när kameran sitter i huset.
2. Tryck in fyra M3-muttrar i fickorna på insidan av kamerahusets väggar. Sitter de löst, fäst dem med en droppe lim.
3. Skruva fast kamerakortet på distanserna med fyra M2 × 6, med linsen genom hålet i framsidan och kontakten nedåt.
4. Skruva fast locket med fyra M2 × 6.

### 3. Kamerabaserna på ringen

1. Trä kamerakabeln, med den lilla kontakten först, genom kabelhålet i kamerabasen och vidare genom hålet i kamerasegmentet.
2. Skruva fast kamerabasen i de förborrade hålen i ringen med två M3 × 10 och brickor. Dra bara åt lätt, den ska kunna vridas vid inriktningen.
3. Sätt kamerahuset mellan öronen och skruva i axelskruvarna (mitten) och låsskruvarna (i de bågformade slitsarna), löst åtdragna.
4. Koppla in kabeln i kameran.

### 4. LED-listen

1. Klipp listen till ca 1,56 m vid närmaste klippmarkering.
2. Tejpa den på den sneda ytan i ljuskanalen längs ringens innerkant. Börja och sluta vid den övre kameran.
3. Dra sladden runt ribban till kabelrännan på baksidan.

### 5. Ringen på skåpet

1. Håll ringen mot skåpet och centrera den på tavlan: avståndet från ringens innerkant till tavlans ytterkant ska vara lika stort runt om.
2. Märk ut skruvarnas läge genom spåren i fästpelarna, ta ned ringen och förborra 2 mm i skåpkanten.
3. Skruva fast ringen med träskruvar 3,0 × 30 och brickor. Skruvarna når ned genom de djupa hålen i ringens framsida.
4. Tryck i täckpropparna om du vill ha en helt slät framsida.

### 6. Kablarna

Tryck in kamerakablarna och LED-sladden i kabelrännan på ringens baksida, mellan ribban och kragen. Alla kablar går ut genom öppningen i kragen vid den övre kameran och vidare till USB-hubben och Raspberry Pi.

### 7. Inriktning

Visa kamerabilden med ett hårkors i mitten medan du justerar.

1. **Sidled:** lossa kamerabasens två skruvar lite, vrid tills bullseye hamnar mitt i bilden och dra åt.
2. **Lutning:** ställ in vinkeln, dra först åt axelskruvarna och sedan låsskruvarna.
3. Kalibrera kamerorna i programmet när alla tre är inriktade.

Kameran kan luta från −40° (nedåt mot tavlan) till +10°.

## Ändra modellerna

Modellerna är skrivna i Python som avståndsfunktioner (`cad/parts.py`). Alla mått står som parametrar överst i filen, till exempel `DIST` (ringens avstånd till skåpet) och `PAN` (hur mycket kameran kan vridas i sidled).

Generera nya utskriftsfiler med:

```bash
cd hardware/cad
pip install numpy scipy scikit-image
python3 build_all.py
```

Filerna hamnar i `3d/`. Det tar några minuter, mest för ringsegmenten.
