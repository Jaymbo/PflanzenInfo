#!/usr/bin/env python3
"""Legt die Regional-Kategorien und Berichtsprofile (Tirol, Vorarlberg,
Salzburg, Kärnten, Österreich) idempotent im gemeinsamen Zustand an.

Aufruf: python3 seed_regionen.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pflanzen_mcp as pm  # noqa: E402

ROOT = Path(__file__).resolve().parent

CATEGORIES = [
    dict(label="FFH-Richtlinie", key="ffhArt", group="Schutz & Gefährdung", folder="core", source="ffhRichtlinie", defaultOn=True,
         description="FFH-Art nach Anhang IV der FFH-Richtlinie (gilt in allen Bundesländern).",
         missing_policy="custom", missing_label="–",
         missing_note="Keine FFH-Art (nicht im FFH-Dokument enthalten)"),
    dict(label="Schutz nach Tiroler Naturschutzverordnung (Stand 2026)", key="schutzTirol", group="Schutz & Gefährdung", folder="core", source="nschvoTirol",
         description="Schutz nach Tiroler Naturschutzverordnung 2006 (Anlagen 1–3).",
         missing_policy="custom", missing_label="–",
         missing_note="Nicht geschützt nach Tiroler Naturschutzverordnung (nicht im Dokument enthalten)",
         source_info=dict(
             name="Tiroler Naturschutzverordnung 2006",
             url="https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrT&Gesetzesnummer=10000256",
             citation="Verordnung der Tiroler Landesregierung vom 18. April 2006 über geschützte Pflanzenarten, geschützte Tierarten und geschützte Vogelarten (LGBl. Nr. 39/2006)",
             description="Anlage 1: streng geschützte FFH-Pflanzenarten; Anlage 2: gänzlich geschützte Pflanzenarten; Anlage 3: teilweise geschützte Pflanzenarten.")),
    dict(label="Rote Liste Tirol (Nordtirol)", key="roteListeTirolNord", group="Schutz & Gefährdung", folder="core", source="rlTirol2023",
         description="Rote Liste der Farn- und Blütenpflanzen Tirols – Nordtirol.",
         missing_policy="custom", missing_label="–",
         missing_note="Kein Vorkommen in Nordtirol laut Roter Liste Tirol (nicht im Dokument enthalten)",
         source_info=dict(
             name="Rote Liste der Farn- und Blütenpflanzen Tirols (2023)",
             url="https://www.tirol.gv.at/fileadmin/themen/umwelt/naturschutz/downloads/RLT_20230620.pdf",
             citation="Rote Liste der Farn- und Blütenpflanzen Tirols (Nord- und Osttirol), Universität Innsbruck / Land Tirol, 2023",
             description="Gefährdungseinstufung getrennt für Nord- und Osttirol.")),
    dict(label="Rote Liste Tirol (Osttirol)", key="roteListeTirolOst", group="Schutz & Gefährdung", folder="core", source="rlTirol2023",
         description="Rote Liste der Farn- und Blütenpflanzen Tirols – Osttirol.",
         missing_policy="custom", missing_label="–",
         missing_note="Kein Vorkommen in Osttirol laut Roter Liste Tirol (nicht im Dokument enthalten)"),
    dict(label="Rote Liste der Farn- und Blütenpflanzen Vorarlbergs", key="roteListeVbg2016", group="Schutz & Gefährdung", folder="core", source="rlVorarlberg2016",
         description="Rote Liste der Farn- und Blütenpflanzen Vorarlbergs 2016.",
         missing_policy="unknown", missing_label="?", missing_note="Nicht im Dokument vorhanden",
         source_info=dict(
             name="Rote Liste der Farn- und Blütenpflanzen Vorarlbergs (2016)",
             url="https://naturschutzrat.at/fileadmin/www.naturschutzrat.at/Studien/rotelisten_pflanzen-2016.pdf",
             citation="Rote Liste der Farn- und Blütenpflanzen Vorarlbergs, Ber. Stud. Vorarlb. Nat. 2016",
             description="Rote Liste Vorarlberg 2016.")),
    dict(label="Schutz nach NSchVO Vorarlberg (Stand 2026)", key="schutzVorarlberg", group="Schutz & Gefährdung", folder="core", source="nschvoVorarlberg",
         description="Schutz nach Naturschutzverordnung Vorarlberg § 3 (vollkommen geschützte Pflanzen).",
         missing_policy="custom", missing_label="–",
         missing_note="Nicht gesondert geschützt nach NSchVO Vorarlberg (nicht im Dokument enthalten)",
         source_info=dict(
             name="Naturschutzverordnung Vorarlberg",
             url="https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrVbg&Gesetzesnummer=20000467",
             citation="Verordnung der Vorarlberger Landesregierung über den Schutz der Pflanzen- und Tierarten (Naturschutzverordnung), § 3",
             description="§ 3 vollkommen geschützte Pflanzen.")),
    dict(label="Salzburger Pflanzen- und Tierartenschutzverordnung (Stand 2026)", key="schutzSalzburg", group="Schutz & Gefährdung", folder="core", source="pflSchutzSalzburg",
         description="Schutz nach Salzburger Pflanzen- und Tierarten-Schutzverordnung 2017, Anlage 1.",
         missing_policy="custom", missing_label="–",
         missing_note="Nicht geschützt nach Salzburger Pflanzen- und Tierarten-Schutzverordnung (nicht im Dokument enthalten)",
         source_info=dict(
             name="Pflanzen- und Tierarten-Schutzverordnung 2017 (Salzburg)",
             url="https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrSbg&Gesetzesnummer=20001116",
             citation="Verordnung der Salzburger Landesregierung über den Schutz wild wachsender Pflanzen und freilebender Tiere (Pflanzen- und Tierarten-Schutzverordnung 2017), Anlage 1",
             description="Anlage 1: geschützte Pflanzenarten (Spalten A/B/C).")),
    dict(label="Kärntner Pflanzenartenschutzverordnung (Stand 2026)", key="schutzKaernten", group="Schutz & Gefährdung", folder="core", source="pflSchutzKaernten",
         description="Schutz nach Kärntner Pflanzenartenschutzverordnung (Anlagen I–III).",
         missing_policy="custom", missing_label="–",
         missing_note="Nicht geschützt nach Kärntner Pflanzenartenschutzverordnung (nicht im Dokument enthalten)",
         source_info=dict(
             name="Pflanzenartenschutzverordnung Kärnten",
             url="https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrK&Gesetzesnummer=20000276",
             citation="Verordnung der Kärntner Landesregierung vom 30. Jänner 2007 über den Schutz wildwachsender Pflanzen (Pflanzenartenschutzverordnung), Anlagen I–III",
             description="Anlage I: vollkommen geschützte heimische Pflanzen; Anlage II: vollkommen geschützte nicht heimische Pflanzen; Anlage III: teilweise geschützte Pflanzen.")),
]

PROFILES = [
    dict(name="Tirol", id="tirol",
         description="Berichtstabelle Tirol: Lateinischer Artname, Deutscher Artname, Rote Liste Tirol (Nord/Ost), Schutz nach Tiroler Naturschutzverordnung",
         columns=["scientificName", "germanName", "roteListeTirolNord", "roteListeTirolOst", "schutzTirol"],
         labels={"scientificName": "Lateinischer Artname", "germanName": "Deutscher Artname",
                 "roteListeTirolNord": "Rote Liste Tirol (Nordtirol)",
                 "roteListeTirolOst": "Rote Liste Tirol (Osttirol)", "schutzTirol": "Schutz nach Tiroler Naturschutzverordnung"}),
    dict(name="Vorarlberg", id="vorarlberg",
         description="Berichtstabelle Vorarlberg: Lateinischer Artname, Deutscher Artname, Rote Liste Vorarlberg, Schutz nach NSchVO Vorarlberg, FFH-Richtlinie",
         columns=["scientificName", "germanName", "roteListeVbg2016", "schutzVorarlberg", "ffhArt"],
         labels={"scientificName": "Lateinischer Artname", "germanName": "Deutscher Artname",
                 "roteListeVbg2016": "Rote Liste Vorarlberg", "schutzVorarlberg": "Schutz nach NSchVO Vorarlberg", "ffhArt": "FFH-Richtlinie"}),
    dict(name="Salzburg", id="salzburg",
         description="Berichtstabelle Salzburg: Lateinischer Artname, Deutscher Artname, Rote Liste Österreich (2022), Salzburger Artenschutzverordnung, FFH-Richtlinie",
         columns=["scientificName", "germanName", "roteListeAT2022", "schutzSalzburg", "ffhArt"],
         labels={"scientificName": "Lateinischer Artname", "germanName": "Deutscher Artname",
                 "roteListeAT2022": "Rote Liste Österreich (2022)",
                 "schutzSalzburg": "Schutz nach Salzburger Verordnung", "ffhArt": "FFH-Richtlinie"}),
    dict(name="Kärnten", id="kaernten",
         description="Berichtstabelle Kärnten: Lateinischer Artname, Deutscher Artname, Rote Liste Österreich (2022), Kärntner Artenschutzverordnung, FFH-Richtlinie",
         columns=["scientificName", "germanName", "roteListeAT2022", "schutzKaernten", "ffhArt"],
         labels={"scientificName": "Lateinischer Artname", "germanName": "Deutscher Artname",
                 "roteListeAT2022": "Rote Liste Österreich (2022)",
                 "schutzKaernten": "Schutz nach Kärntner Verordnung", "ffhArt": "FFH-Richtlinie"}),
    dict(name="Österreich", id="oesterreich",
         description="Berichtstabelle Österreich: Lateinischer Artname, Deutscher Artname, Rote Liste Österreich (2022), FFH-Richtlinie",
         columns=["scientificName", "germanName", "roteListeAT2022", "ffhArt"],
         labels={"scientificName": "Lateinischer Artname", "germanName": "Deutscher Artname",
                 "roteListeAT2022": "Rote Liste Österreich (2022)", "ffhArt": "FFH-Richtlinie"}),
]


def main() -> int:
    svc = pm.PflanzenService(
        ROOT / "data" / "flora_austriaca_full.json",
        ROOT / "data" / "ki_liste.json",
        ROOT / "data" / "shared_state.json",
        ROOT / "data" / "problems.json",
    )
    for cat in CATEGORIES:
        res = svc.tool_add_category({**cat, "update_existing": True})
        print("Kategorie:", res["status"], res["category"]["key"])
    for prof in PROFILES:
        res = svc.tool_profile_save(prof)
        print("Profil:", res["profile"]["id"], "-", res["profile"]["name"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
