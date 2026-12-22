/**
 * Kategorien-Definition
 * Jede Kategorie = eine Spalte in der Ergebnistabelle.
 * group: Gruppierung für die Anzeige
 * folder: "core" (Kernkategorien), "more" (Weitere Infos), "archive" (Archiv/veraltet)
 * key: eindeutiger Schlüssel, muss mit den Pflanzen-Daten übereinstimmen
 * label: Anzeigename in der Tabelle
 * source: Quelle aus SOURCES
 */
const CATEGORIES = [
  // === KERN: TAXONOMIE ===
  { key: "scientificName", label: "Wissenschaftlicher Name", group: "Taxonomie", folder: "core", source: "floraAustriaca", defaultOn: true },
  { key: "family",         label: "Familie",                group: "Taxonomie", folder: "core", source: "floraAustriaca", defaultOn: true },
  { key: "genus",          label: "Gattung",                group: "Taxonomie", folder: "core", source: "floraAustriaca", defaultOn: true },
  { key: "germanName",     label: "Deutscher Name",         group: "Taxonomie", folder: "core", source: "floraAustriaca", defaultOn: true },
  { key: "synonyms",       label: "Synonyme",               group: "Taxonomie", folder: "core", source: "floraAustriaca", defaultOn: false },

  // === KERN: SCHUTZ & GEFÄHRDUNG ===
  { key: "roteListeAT2022", label: "Rote Liste Österreich (2022)", group: "Schutz & Gefährdung", folder: "core", source: "schrattEhrendorfer2022", defaultOn: true },

  // === LISTE ===
  { key: "biotoptyp",      label: "Biotoptyp",              group: "Liste", folder: "core", source: "manuell", defaultOn: false },

  // === WEITERE INFOS: ZEIGERWERTE LANDOLT (numerisch) ===
  { key: "landolt_num_F", label: "Landolt F (Feuchte)",   group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_L", label: "Landolt L (Licht)",     group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_R", label: "Landolt R (Reaktion)",  group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_T", label: "Landolt T (Temperatur)",group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_N", label: "Landolt N (Nährstoffe)",group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_K", label: "Landolt K (Kontinentalität)", group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },
  { key: "landolt_num_S", label: "Landolt S (Salz)",      group: "Zeigerwerte Landolt", folder: "more", source: "landolt2010", defaultOn: false },

  // === WEITERE INFOS: ZEIGERWERTE ELLENBERG (numerisch) ===
  { key: "ell_L",  label: "Ellenberg L (Licht)",          group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },
  { key: "ell_T",  label: "Ellenberg T (Temperatur)",     group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },
  { key: "ell_K",  label: "Ellenberg K (Kontinentalität)",group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },
  { key: "ell_F",  label: "Ellenberg F (Feuchte)",        group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },
  { key: "ell_R",  label: "Ellenberg R (Reaktion)",       group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },
  { key: "ell_N",  label: "Ellenberg N (Stickstoff)",     group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },
  { key: "ell_S",  label: "Ellenberg S (Salz)",           group: "Zeigerwerte Ellenberg", folder: "more", source: "karrer2024", defaultOn: false },

  // === WEITERE INFOS: VEGETATION / ÖKOLOGIE ===
  { key: "kennart",       label: "Kennart (Vegetationsgesellschaft)", group: "Vegetation", folder: "more", source: "mucina1993", defaultOn: false },
  { key: "trennart",      label: "Trennart",      group: "Vegetation", folder: "more", source: "mucina1993", defaultOn: false },
  { key: "begleitart",    label: "Begleitart",    group: "Vegetation", folder: "more", source: "mucina1993", defaultOn: false },
  { key: "lebensform",    label: "Lebensform",    group: "Ökologie", folder: "more", source: "infoFlora", defaultOn: false },
  { key: "lebensraum",    label: "Lebensraum (InfoFlora)", group: "Ökologie", folder: "more", source: "infoFlora", defaultOn: false },
  { key: "ausbreitung",   label: "Ausbreitungsart", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "weidevertr",    label: "Weideverträglichkeit", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "trittvertr",    label: "Trittverträglichkeit", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "futterwert",    label: "Futterwert",    group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "mahdvertr",     label: "Mahdverträglichkeit", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "auslaeufer",    label: "Ausläufer/Rhizome", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "wurzeltiefe",   label: "Wurzeltiefe",   group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "samenbank",     label: "Samenbank-Typ", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "bienenfutter",  label: "Bienenfutterpflanze", group: "Ökologie", folder: "more", source: "floraAustriaca", defaultOn: false },
  { key: "bluetezeit",    label: "Blütezeit",     group: "Ökologie", folder: "more", source: "infoFlora", defaultOn: false },
  { key: "code",          label: "Code (6-Buchst.)", group: "Taxonomie", folder: "more", source: "floraAustriaca", defaultOn: false },

  // === ARCHIV / VERALTET (ausgeblendet, bei Bedarf einblendbar) ===
  { key: "author",        label: "Autor",         group: "Archiv", folder: "archive", source: "floraAustriaca", defaultOn: false },
  { key: "schutzStatusBL",label: "Schutzstatus nach Bundesland (Flora-Austriaca)", group: "Archiv", folder: "archive", source: "floraAustriaca", defaultOn: false },
  { key: "ffhPrioritaet", label: "FFH-Prioritäre Art", group: "Archiv", folder: "archive", source: "ffhRichtlinie", defaultOn: false },
  { key: "ffhAnhang",     label: "FFH-Status (Anhänge, alt)", group: "Archiv", folder: "archive", source: "ffhRichtlinie", defaultOn: false },
  { key: "ffhAnhangLegal",label: "FFH-Richtlinie (Anhang, alt)", group: "Archiv", folder: "archive", source: "ffhRichtlinie", defaultOn: false },
  { key: "roteListeAT",   label: "Rote Liste Österreich (Niklfeld 1999)", group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeKt",   label: "Rote Liste Kärnten (alt)",   group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeSt",   label: "Rote Liste Steiermark (alt)", group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeTi",   label: "Rote Liste Tirol (alt)",     group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeNoe",  label: "Rote Liste Niederösterreich (alt)", group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeOoe",  label: "Rote Liste Oberösterreich (alt)", group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeSbg",  label: "Rote Liste Salzburg (alt)",  group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeBgld", label: "Rote Liste Burgenland (alt)", group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeVbg",  label: "Rote Liste Vorarlberg (alt)", group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeW",    label: "Rote Liste Wien (alt)",      group: "Archiv", folder: "archive", source: "niklfeld1999", defaultOn: false },
  { key: "roteListeCH",   label: "Rote Liste CH (IUCN)",  group: "Archiv", folder: "archive", source: "infoFlora", defaultOn: false },
  { key: "schutzstatusCH",label: "Schutzstatus CH",      group: "Archiv", folder: "archive", source: "infoFlora", defaultOn: false },
  { key: "status",        label: "Status (einheimisch/neophytisch)", group: "Archiv", folder: "archive", source: "iflora", defaultOn: false },
  { key: "verbreitungAT", label: "Verbreitung in Österreich", group: "Archiv", folder: "archive", source: "floraAustriaca", defaultOn: false },
  { key: "verbreitungGlobal", label: "Globale Verbreitung", group: "Archiv", folder: "archive", source: "infoFlora", defaultOn: false },
  { key: "verbreitungEuropa", label: "Verbreitung Europa", group: "Archiv", folder: "archive", source: "iflora", defaultOn: false },
  { key: "link",          label: "Link zu Flora-Austriaca", group: "Archiv", folder: "archive", source: "floraAustriaca", defaultOn: false },
  { key: "quellen",       label: "Datenquellen",   group: "Archiv", folder: "archive", source: "manuell", defaultOn: false },

  // === ARCHIV: Zeigerwerte als Text (Flora-Austriaca) ===
  { key: "landolt_F",     label: "Landolt F (Feuchte, Text)",   group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "landolt_R",     label: "Landolt R (Reaktion, Text)",  group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "landolt_N",     label: "Landolt N (Nährstoffe, Text)",group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "landolt_L",     label: "Landolt L (Licht, Text)",     group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "landolt_T",     label: "Landolt T (Temperatur, Text)",group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "landolt_K",     label: "Landolt K (Kontinentalität, Text)", group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "landolt_S",     label: "Landolt S (Salz, Text)",      group: "Archiv", folder: "archive", source: "landolt1977", defaultOn: false },
  { key: "ellenberg_F",   label: "Ellenberg F (Feuchte, Text)", group: "Archiv", folder: "archive", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_R",   label: "Ellenberg R (Reaktion, Text)",group: "Archiv", folder: "archive", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_L",   label: "Ellenberg L (Licht, Text)",   group: "Archiv", folder: "archive", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_N",   label: "Ellenberg N (Stickstoff, Text)", group: "Archiv", folder: "archive", source: "ellenberg1992", defaultOn: false },
  { key: "ellenberg_T",   label: "Ellenberg T (Temperatur, Text)", group: "Archiv", folder: "archive", source: "ellenberg1992", defaultOn: false },
];
