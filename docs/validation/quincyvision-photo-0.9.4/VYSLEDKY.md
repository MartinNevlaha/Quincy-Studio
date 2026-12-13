# QuincyVision – rozpoznávanie fotografií kresieb

Hranica **80 % správne zobrazených názvov** bola na tejto nezávislej sade **splnená**. Cieľ vyžadoval 79 správne zobrazených názvov z 98.

| Meranie | Pôvodný QuincyVision | Dotrénovaný kandidát |
| --- | ---: | ---: |
| Správny zobrazený názov | 60/98 (61,2 %) | 82/98 (83,7 %) |
| Správny prvý odhad pred prahom istoty | 82/98 | 85/98 |
| Nesprávny zobrazený názov | 3 | 7 |
| Kresby, pri ktorých model názov vynechal | 35 | 9 |
| Vstupy bez očakávaného názvu správne vynechané | 34/38 | 30/38 |
| Priemer správnosti naprieč 35 testovanými kategóriami | 61,5 % | 79,5 % |

Sada mala 136 samostatných JPEG fotografií od 110 autorov. Tréningové a testovacie fotografie sme oddelili podľa identít autorov, identifikátorov zdroja, SHA-256 a vizuálnych odtlačkov. Pred meraním sa fixovali testovacia sada, model a prah istoty. [Porovnanie predikcií](test-kandidat.json) · [Pôvodné predikcie](test-povodny.json) · [Kontrola oddelenia dát](integrity.json)

## Tréning a úložisko

Tréning použil 10 268 jedinečných reálnych snímok. Z nich 494 malo štítok motívu, 81 sa použilo na učenie neistoty a 9 693 reálnych snímok bez štítka slúžilo na učenie odolnosti voči zmenám výrezu a osvetlenia. Ďalších 44 160 simulovaných pohľadov na kresby QuickDraw slúžilo ako doplnok pokrytia 345 kategórií. Vybraný 94 MiB export používa spoločný obrazový enkóder SigLIP 2 Base, dotrénovaný fotografický adaptér a samostatne kalibrovaný odhad neistoty. [Meta Amateur Drawings](https://ai.meta.com/blog/ai-dataset-animation-drawings/) · [Open Images](https://storage.googleapis.com/openimages/web/download_v7.html) · [QuickDraw](https://github.com/googlecreativelab/quickdraw-dataset)

Nové snímky sa pred uložením komprimovali v pamäti na JPEG. Zber mal limit 2 GiB dát a rezervu najmenej 100 GiB na hlavnom disku. Archív 10 000 snímok Meta má približne 111 MB. Zbierka Meta je zameraná najmä na kresby postáv. Pri pomenovaní motívov sme použili samostatné štítky vrátane ručne kontrolovaných fotografií aj automatických návrhov z overených zdrojových metadát.

Export obsahuje skóre pre 345 kategórií a hranicu pre zobrazenie názvu. SHA-256 exportu je `9fed9963b604b7f76364218c330ed4cd320ea78dd94aa77227d878aa28822f78`. SHA-256 zmrazeného testovacieho manifestu je `464f413e95069c0b390887918cd01ab95b3cda885a2a79c2180025f2f2e13d37`.

Vstup **Editor kresby → Rozpoznať fotku…** v Quincy Studiu som overil priamo s týmto ONNX. Pri nezávislej fotografii psa zobrazil názov a pri prázdnom papieri uviedol neistotu. Výsledný ONNX je súčasťou plných inštalátorov a je dostupný aj samostatne.
