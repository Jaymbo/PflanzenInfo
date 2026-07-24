/**
 * Kategorien-Definition
 * Jede Kategorie = eine Spalte in der Ergebnistabelle.
 * group: Gruppierung für die Anzeige
 * key: eindeutiger Schlüssel, muss mit den Pflanzen-Daten übereinstimmen
 * label: Anzeigename in der Tabelle
 * source: Quelle aus SOURCES
 */
const CATEGORIES = [
  // === TAXONOMIE ===
  { key: "code",          label: "Code (6-Buchst.)",  group: "Taxonomie", source: "floraAustriaca", defaultOn: true },
  { key: "scientificName",label: "Wissenschaftlicher Name", group: "Taxonomie", source: "floraAustriaca", defaultOn: true },
  { key: "author",        label: "Autor",             group: "Taxonomie", source: "floraAustriaca", defaultOn: false },
  { key: "family",        label: "Familie",           group: "Taxonomie", source: "floraAustriaca", defaultOn: true },
  { key: "genus",         label: "Gattung",            group: "Taxonomie", source: "floraAustriaca", defaultOn: false },
  { key: "germanName",    label: "Deutscher Name",    group: "Taxonomie", source: "floraAustriaca", defaultOn: true },
  { key: "synonyms",      label: "Synonyme",          group: "Taxonomie", source: "floraAustriaca", defaultOn: false },

  // === SCHUTZSTATUS ===
  { key: "schutzStatusBL",label: "Schutzstatus nach Bundesland (Flora-Austriaca)", group: "Schutz & Gefährdung", source: "floraAustriaca", defaultOn: true },
  { key: "ffhAnhangLegal",label: "FFH-Richtlinie (Anhang)", group: "Schutz & Gefährdung", source: "ffhRichtlinie", defaultOn: true },
  { key: "ffhPrioritaet", label: "FFH-Prioritäre Art", group: "Schutz & Gefährdung", source: "ffhRichtlinie", defaultOn: false },
  { key: "bernerKonvention", label: "Berner Konvention", group: "Schutz & Gefährdung", source: "bernerKonvention", defaultOn: true },
  { key: "citesAnhang",  label: "CITES (Washingtoner Abkommen)", group: "Schutz & Gefährdung", source: "cites", defaultOn: true },
  { key: "roteListeAT2022", label: "Rote Liste AT (Schratt-Ehrendorfer 2022, IUCN)", group: "Schutz & Gefährdung", source: "schrattEhrendorfer2022", defaultOn: true },
  { key: "roteListeAT",   label: "Rote Liste Österreich (Niklfeld 1999)", group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: true },
  { key: "roteListeKt",   label: "Rote Liste Kärnten",   group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeSt",   label: "Rote Liste Steiermark", group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeTi",   label: "Rote Liste Tirol",     group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeNoe",  label: "Rote Liste Niederösterreich", group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeOoe",  label: "Rote Liste Oberösterreich", group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeSbg",  label: "Rote Liste Salzburg",  group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeBgld", label: "Rote Liste Burgenland", group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeVbg",  label: "Rote Liste Vorarlberg", group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeW",    label: "Rote Liste Wien",      group: "Schutz & Gefährdung", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeCH",   label: "Rote Liste CH (IUCN)",  group: "Schutz & Gefährdung", source: "infoFlora", defaultOn: false },
  { key: "schutzstatusCH",label: "Schutzstatus CH",      group: "Schutz & Gefährdung", source: "infoFlora", defaultOn: false },
  { key: "ffhAnhang",     label: "FFH-Status (Anhänge)", group: "Schutz & Gefährdung", source: "ffhRichtlinie", defaultOn: true },

  // === ÖKOLOGISCHE ZEIGERWERTE - LANDOLT (Text aus Flora-Austriaca) ===
  { key: "landolt_F",     label: "Landolt F (Feuchte, Text)",   group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },
  { key: "landolt_R",     label: "Landolt R (Reaktion, Text)",  group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },
  { key: "landolt_N",     label: "Landolt N (Nährstoffe, Text)",group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },
  { key: "landolt_L",     label: "Landolt L (Licht, Text)",     group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },
  { key: "landolt_T",     label: "Landolt T (Temperatur, Text)",group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },
  { key: "landolt_K",     label: "Landolt K (Kontinentalität, Text)", group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },
  { key: "landolt_S",     label: "Landolt S (Salz, Text)",      group: "Zeigerwerte Landolt (Text)", source: "landolt1977", defaultOn: false },

  // === ÖKOLOGISCHE ZEIGERWERTE - LANDOLT (numerisch, InfoFlora) ===
  { key: "landolt_num_F", label: "Landolt F (Feuchte, numerisch)",   group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_L", label: "Landolt L (Licht, numerisch)",     group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_R", label: "Landolt R (Reaktion, numerisch)",  group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_T", label: "Landolt T (Temperatur, numerisch)",group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_N", label: "Landolt N (Nährstoffe, numerisch)",group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_K", label: "Landolt K (Kontinentalität, numerisch)", group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_S", label: "Landolt S (Salz, numerisch)",      group: "Zeigerwerte Landolt (InfoFlora)", source: "landolt2010", defaultOn: false },

  // === ÖKOLOGISCHE ZEIGERWERTE - ELLENBERG (numerisch, Karrer 2024) ===
  { key: "ell_L",  label: "Ellenberg L (Licht, numerisch)",       group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: true },
  { key: "ell_T",  label: "Ellenberg T (Temperatur, numerisch)",  group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: true },
  { key: "ell_K",  label: "Ellenberg K (Kontinentalität, numerisch)", group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: true },
  { key: "ell_F",  label: "Ellenberg F (Feuchte, numerisch)",     group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: true },
  { key: "ell_R",  label: "Ellenberg R (Reaktion, numerisch)",    group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: true },
  { key: "ell_N",  label: "Ellenberg N (Stickstoff, numerisch)",  group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: true },
  { key: "ell_S",  label: "Ellenberg S (Salz, numerisch)",        group: "Zeigerwerte Ellenberg (Karrer 2024)", source: "karrer2024", defaultOn: false },

  // === ÖKOLOGISCHE ZEIGERWERTE - ELLENBERG (Text aus Flora-Austriaca) ===
  { key: "ellenberg_F",   label: "Ellenberg F (Feuchte, Text)",    group: "Zeigerwerte Ellenberg (Text)", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_R",   label: "Ellenberg R (Reaktion, Text)",   group: "Zeigerwerte Ellenberg (Text)", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_L",   label: "Ellenberg L (Licht, Text)",      group: "Zeigerwerte Ellenberg (Text)", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_N",   label: "Ellenberg N (Stickstoff, Text)", group: "Zeigerwerte Ellenberg (Text)", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_T",   label: "Ellenberg T (Temperatur, Text)", group: "Zeigerwerte Ellenberg (Text)", source: "ellenberg1992", defaultOn: false },

  // === VEGETATION / SOZIOLOGIE ===
  { key: "kennart",       label: "Kennart (Vegetationsgesellschaft)", group: "Vegetation", source: "mucina1993", defaultOn: true },
  { key: "trennart",      label: "Trennart",   group: "Vegetation", source: "mucina1993", defaultOn: false },
  { key: "begleitart",    label: "Begleitart", group: "Vegetation", source: "mucina1993", defaultOn: false },
  { key: "lebensform",    label: "Lebensform", group: "Vegetation", source: "infoFlora", defaultOn: false },
  { key: "lebensraum",    label: "Lebensraum", group: "Vegetation", source: "infoFlora", defaultOn: false },
  { key: "ausbreitung",   label: "Ausbreitungsart", group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "weidevertr",    label: "Weideverträglichkeit", group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "trittvertr",    label: "Trittverträglichkeit", group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "futterwert",    label: "Futterwert",     group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "mahdvertr",     label: "Mahdverträglichkeit", group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "auslaeufer",    label: "Ausläufer/Rhizome", group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "wurzeltiefe",   label: "Wurzeltiefe",    group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "samenbank",     label: "Samenbank-Typ",  group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "bienenfutter",  label: "Bienenfutterpflanze", group: "Ökologie", source: "floraAustriaca", defaultOn: false },
  { key: "bluetezeit",    label: "Blütezeit", group: "Ökologie", source: "infoFlora", defaultOn: false },
  { key: "status",        label: "Status (einheimisch/neophytisch)", group: "Ökologie", source: "iflora", defaultOn: false },

  // === VERBREITUNG ===
  { key: "verbreitungAT", label: "Verbreitung in Österreich", group: "Verbreitung", source: "floraAustriaca", defaultOn: false },
  { key: "verbreitungGlobal", label: "Globale Verbreitung", group: "Verbreitung", source: "infoFlora", defaultOn: false },
  { key: "verbreitungEuropa", label: "Verbreitung Europa", group: "Verbreitung", source: "iflora", defaultOn: false },

  // === METADATEN ===
  { key: "quellen",       label: "Datenquellen",   group: "Metadaten", source: "manuell", defaultOn: false },
  { key: "link",          label: "Link zu Flora-Austriaca", group: "Metadaten", source: "floraAustriaca", defaultOn: false },
];
