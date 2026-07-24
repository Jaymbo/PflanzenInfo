/**
 * Datenquellen-Definitionen
 * Jede Quelle hat: id, name, url, citation, license
 * Wird bei jedem Datenpunkt referenziert.
 */
const SOURCES = {
  floraAustriaca: {
    name: "Flora-Austriaca.at",
    url: "https://www.flora-austriaca.at/",
    citation: "Keusch, C.: Flora-Austriaca.at – Artendatenbank. oekotop.at",
    license: "Frei zugänglich",
    description: "Pflanzenartendatenbank mit >9000 Arten Europas. Daten zu Verbreitung, Gefährdung, Zeigerwerte, Soziologie, Schutzstatus, Bienenfutterqualität uvm."
  },
  niklfeld1999: {
    name: "Rote Liste Niklfeld (1999)",
    url: "https://www.flora-austriaca.at/",
    citation: "Niklfeld, H. (1999): Rote Liste gefährdeter Farn- und Blütenpflanzen Österreichs.",
    license: "Siehe Flora-Austriaca.at",
    description: "Gefährdungseinstufung nach der Roten Liste von Niklfeld (1999)."
  },
  landolt2010: {
    name: "Landolt et al. (2010)",
    url: "https://www.infoflora.ch/",
    citation: "Landolt, E. et al. (2010): Flora indicativa. Ökologische Zeigerwerte und biologische Kennzeichen zur Flora der Schweiz und der Alpen.",
    license: "© Info Flora / Haupt Verlag",
    description: "Ökologische Zeigerwerte nach Landolt: F (Feuchte), R (Reaktion), N (Nährstoffe), L (Licht), T (Temperatur), K (Kontinentalität), S (Salztoleranz)."
  },
  landolt1977: {
    name: "Landolt (1977)",
    url: "https://www.flora-austriaca.at/",
    citation: "Landolt, E. (1977): Ökologische Zeigerwerte zur Schweizer Flora.",
    license: "Siehe Flora-Austriaca.at",
    description: "Ökologische Zeigerwerte nach Landolt (1977), wie in Flora-Austriaca.at dargestellt (textlich)."
  },
  ellenberg1992: {
    name: "Ellenberg (1992)",
    url: "https://www.flora-austriaca.at/",
    citation: "Ellenberg, H. et al. (1992): Zeigerwerte von Pflanzen in Mitteleuropa. Scripta Geobotanica 18.",
    license: "Siehe Flora-Austriaca.at",
    description: "Zeigerwerte nach Ellenberg (Text-Beschreibungen): F (Feuchte), R (Reaktion), L (Licht), N (Stickstoff), T (Temperatur)."
  },
  karrer2024: {
    name: "Karrer (2024) – Ökologische Zeigerwerte Österreichs",
    url: "https://statedv.boku.ac.at/zeigerwerte/",
    citation: "Karrer, G. (2024): Ökologische Zeigerwerte der Gefäßpflanzen Österreichs. Stapfia 117: 1-146. doi:10.2478/stapfia-2024-0001",
    license: "Frei zugänglich (BOKU Wien)",
    description: "Numerische Ellenberg-Zeigerwerte (für Österreich angepasst): L (Licht), T (Temperatur), K (Kontinentalität), F (Feuchte), R (Reaktion), N (Stickstoff), S (Salz)."
  },
  mucina1993: {
    name: "Mucina/Grabherr (1993) – Pflanzengesellschaften Österreichs",
    url: "https://www.flora-austriaca.at/",
    citation: "Mucina, L., Grabherr, G. & Ellmauer, T. (Hrsg.) 1993: Die Pflanzengesellschaften Österreichs. Teile I-III. Gustav Fischer Verlag, Stuttgart.",
    license: "Siehe Flora-Austriaca.at",
    description: "Vegetationssoziologische Einordnung (Kennart, Trennart, Begleitart) nach Mucina, Grabherr & Ellmauer (1993), Bände 1-3."
  },
  ffhRichtlinie: {
    name: "FFH-Richtlinie 92/43/EWG",
    url: "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:31992L0043",
    citation: "Richtlinie 92/43/EWG des Rates vom 21. Mai 1992 zur Erhaltung der natürlichen Lebensräume sowie der wildlebenden Tiere und Pflanzen.",
    license: "EU-Offiziell",
    description: "Fauna-Flora-Habitat-Richtlinie. Anhänge II (Art von gemeinschaftlichem Interesse), IV (Streng zu schützende Art), V (Art von gemeinschaftlichem Interesse, Entnahme regulierungsbedürftig)."
  },
  bernerKonvention: {
    name: "Berner Konvention",
    url: "https://www.coe.int/en/web/conventions/full-list?module=treaty-detail&treatynum=104",
    citation: "Übereinkommen über die Erhaltung der europäischen wildlebenden Pflanzen und Tiere und ihrer natürlichen Lebensräume (Bern, 19.9.1979). Anhang I: Streng geschützte Pflanzenarten.",
    license: "Europarat",
    description: "Berner Konvention (Appendix I): Streng geschützte Pflanzenarten Europas. Status 'Ja' = unter Berner Konvention geschützt."
  },
  cites: {
    name: "CITES / Washingtoner Artenschutzübereinkommen",
    url: "https://cites.org/eng/app/appendices.php",
    citation: "Washingtoner Artenschutzübereinkommen (CITES) über den internationalen Handel mit gefährdeten Arten freilebender Tiere und Pflanzen. Anhang II: Streng geregelter Handel.",
    license: "CITES Secretariat",
    description: "CITES Anhänge: II = Arten, die durch Handel gefährdet sein könnten (alle Orchidaceae und Cactaceae)."
  },
  gbif: {
    name: "GBIF (Global Biodiversity Information Facility)",
    url: "https://www.gbif.org/",
    citation: "GBIF Secretariat: GBIF Backbone Taxonomy. https://www.gbif.org/dataset/d7dddbf4-2cf0-4f39-9b2a-bb099caae36c",
    license: "CC BY 4.0",
    description: "Taxonomische Klassifikation, Verbreitung, Trivialnamen."
  },
  infoFlora: {
    name: "Info Flora (Schweiz)",
    url: "https://www.infoflora.ch/",
    citation: "Info Flora – Das nationale Daten- und Informationszentrum der Schweizer Flora. © Flora Helvetica 2018.",
    license: "© Info Flora",
    description: "Schweizer Pflanzeninformationsplattform mit Landolt-Zeigerwerten (2010), IUCN-Status, Lebensform, Lebensraum."
  },
  iflora: {
    name: "i-flora.com",
    url: "https://www.i-flora.com/",
    citation: "i-flora.com – Pflanzensteckbriefe. Flora.de Projekt.",
    license: "Frei zugänglich",
    description: "Online-Pflanzensteckbriefe mit Synonymen, Lebensraum, Verbreitung (Europa), Status (einheimisch/neophytisch)."
  },
  schrattEhrendorfer2022: {
    name: "Schratt-Ehrendorfer et al. (2022) – Rote Liste Österreich",
    url: "https://ucrisportal.univie.ac.at/en/publications/rote-liste-der-farn-und-bl%C3%BCtenpflanzen-%C3%B6sterreichs/",
    citation: "Schratt-Ehrendorfer, L., Niklfeld, H., Schröck, C., Stöhr, O. et al. (2022): Rote Liste der Farn- und Blütenpflanzen Österreichs. Stapfia 114. OÖ Landes-Kultur GmbH, Linz.",
    license: "Siehe Stapfia / Zobodat",
    description: "Aktuelle Rote Liste Österreichs (3. Auflage) mit IUCN-Kategorien (RE, CR, EN, VU, NT, LC, DD, NE). Werte extrahiert aus der Burgenland-Rote-Liste-PDF (Referenzspalte RLÖ3). Deckt nur in Burgenland vorkommende Arten ab."
  },
  manuell: {
    name: "Manuell erfasst",
    url: "",
    citation: "Manuell durch Anwender/in erfasst oder ergänzt.",
    license: "–",
    description: "Vom Anwender manuell hinzugefügte oder korrigierte Daten."
  }
};

/**
 * Alle österreichischen Bundesländer
 */
const BUNDESLAENDER = [
  "Burgenland",
  "Kärnten",
  "Niederösterreich",
  "Oberösterreich",
  "Salzburg",
  "Steiermark",
  "Tirol",
  "Vorarlberg",
  "Wien"
];
