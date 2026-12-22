/**
 * PflanzenInfo – Suchlogik
 *
 * Reine Funktionen ohne DOM-Abhängigkeit, damit sie auch in Node getestet
 * werden können (siehe tests/search.test.js).
 */
(function (root) {
  'use strict';

  /** Max. Treffer der Fuzzy-Suche (Tippfehler-Fallback) */
  const FUZZY_MAX_RESULTS = 20;
  /** Zwischenspeicher für den Fuzzy-Index (pro Pflanzen-Array) */
  const fuzzyIndexCache = new WeakMap();

  /**
   * Normalisiert Text für die Suche:
   * - Kleinschreibung, Umlaute/ß auflösen, Akzente entfernen
   * - alle Sonderzeichen/Mehrfach-Leerzeichen zu einem Leerzeichen
   * @param {string} text
   * @returns {string}
   */
  function normalizeText(text) {
    if (text === null || text === undefined) return '';
    return String(text)
      .replace(/ß/g, 'ss')
      .replace(/ẞ/g, 'SS')
      .replace(/×/g, ' ')
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();
  }

  /**
   * Editier-Distanz (Levenshtein + benachbarte Vertauschungen zählen als 1,
   * z.B. "corvae" → "corave") mit Abbruch, sobald maxDist überschritten ist.
   * @param {string} a
   * @param {string} b
   * @param {number} maxDist
   * @returns {number} Distanz oder maxDist + 1
   */
  function boundedLevenshtein(a, b, maxDist) {
    const la = a.length;
    const lb = b.length;
    if (Math.abs(la - lb) > maxDist) return maxDist + 1;
    if (!la) return lb;
    if (!lb) return la;

    let prevPrev = new Array(lb + 1);
    let prev = new Array(lb + 1);
    let curr = new Array(lb + 1);
    for (let j = 0; j <= lb; j++) {
      prevPrev[j] = j;
      prev[j] = j;
    }

    for (let i = 1; i <= la; i++) {
      curr[0] = i;
      let rowMin = curr[0];
      const ca = a[i - 1];
      for (let j = 1; j <= lb; j++) {
        const cb = b[j - 1];
        const cost = ca === cb ? 0 : 1;
        let best = Math.min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost);
        // Vertauschung zweier benachbarter Zeichen: "corvae" → "corave"
        if (i > 1 && j > 1 && ca === b[j - 2] && a[i - 2] === cb) {
          best = Math.min(best, prevPrev[j - 2] + 1);
        }
        curr[j] = best;
        if (best < rowMin) rowMin = best;
      }
      // Zeile i ist fertig; mit Vertauschungen kann die nächste Zeile um
      // höchstens 1 sinken → erst abbrechen, wenn auch (rowMin - 1) > maxDist.
      if (rowMin - 1 > maxDist) return maxDist + 1;
      // Drei Zeilen rotieren (curr wird zur wiederverwendeten Pufferzeile)
      const oldPrevPrev = prevPrev;
      prevPrev = prev;
      prev = curr;
      curr = oldPrevPrev;
    }
    return prev[lb];
  }

  /**
   * Kennzeichen für Buchstaben-Vertauschungen: gleiche Länge und gleiche
   * Buchstaben in anderer Reihenfolge → "corave" vor "corvag" bei gleicher Distanz.
   * @param {string} a
   * @param {string} b
   * @returns {boolean}
   */
  function isAnagram(a, b) {
    if (a.length !== b.length) return false;
    return a.split('').sort().join('') === b.split('').sort().join('');
  }

  /**
   * Erlaubte Tippfehler-Distanz je Wortlänge.
   * @param {number} length
   * @returns {number}
   */
  function maxDistanceFor(length) {
    if (length >= 8) return 2;
    if (length >= 4) return 1;
    return 0;
  }

  /**
   * Baut (einmalig pro Pflanzen-Array) einen Index für die Fuzzy-Suche:
   * - codeEntries: [code, plantenIndexes]
   * - tokenBuckets: firstChar → [token, plantenIndexes]
   * @param {Array<object>} plants
   */
  function getFuzzyIndex(plants) {
    const cached = fuzzyIndexCache.get(plants);
    if (cached) return cached;

    const codes = new Map();
    const tokenPlants = new Map();
    plants.forEach((plant, index) => {
      if (!plant) return;
      const code = normalizeText(plant.code).replace(/ /g, '');
      if (code) {
        if (!codes.has(code)) codes.set(code, []);
        codes.get(code).push(index);
      }
      const text = normalizeText([
        plant.scientificName, plant.germanName, plant.family,
        plant.genus, plant.synonyms
      ].filter(Boolean).join(' '));
      const seen = new Set();
      for (const token of text.split(' ')) {
        if (!token || seen.has(token)) continue;
        seen.add(token);
        if (!tokenPlants.has(token)) tokenPlants.set(token, []);
        tokenPlants.get(token).push(index);
      }
    });

    const tokenBuckets = new Map();
    for (const [token, indexes] of tokenPlants) {
      const first = token[0];
      if (!tokenBuckets.has(first)) tokenBuckets.set(first, []);
      tokenBuckets.get(first).push([token, indexes]);
    }
    const index = {
      codes: Array.from(codes.entries()),
      tokenBuckets,
      tokenPlants,
    };
    fuzzyIndexCache.set(plants, index);
    return index;
  }

  /**
   * Fuzzy-Fallback: findet Pflanzen trotz kleiner Tippfehler.
   * Wird nur genutzt, wenn die exakte Suche nichts gefunden hat.
   * @param {Array<object>} plants
   * @param {string} compact Eingabe ohne Leerzeichen
   * @param {string[]} tokens Eingabe-Wörter
   * @returns {Array<{distance: number, plant: object}>}
   */
  function fuzzyMatches(plants, compact, tokens) {
    const index = getFuzzyIndex(plants);
    const results = new Map();

    // Ergebnis eines Kandidaten übernehmen; bei gleicher Distanz gewinnt die
    // Vertauschung (Anagramm) gegenüber einer Ersetzung.
    const consider = (plantIndex, distance, anagram) => {
      const existing = results.get(plantIndex);
      if (!existing || distance < existing.distance ||
          (distance === existing.distance && anagram && !existing.anagram)) {
        results.set(plantIndex, { distance, anagram, plant: plants[plantIndex] });
      }
    };

    // 1) Code mit Tippfehler (z.B. "corvae" → Corave)
    const codeDist = maxDistanceFor(compact.length);
    if (codeDist > 0 && compact.length >= 4) {
      for (const [code, plantIndexes] of index.codes) {
        const d = boundedLevenshtein(compact, code, codeDist);
        if (d <= codeDist) {
          const anagram = isAnagram(compact, code);
          for (const i of plantIndexes) consider(i, d, anagram);
        }
      }
    }

    // 2) Wörter mit Tippfehler (z.B. "Coryllus avellana")
    const usableTokens = tokens.filter(t => maxDistanceFor(t.length) > 0);
    if (usableTokens.length === tokens.length && tokens.length > 0) {
      // Für jedes Eingabe-Wort: Pflanzen, die ein passendes Wort enthalten
      const perToken = usableTokens.map(token => {
        const maxDist = maxDistanceFor(token.length);
        const bucket = index.tokenBuckets.get(token[0]) || [];
        const found = new Map();
        for (const [candidate, plantIndexes] of bucket) {
          const d = boundedLevenshtein(token, candidate, maxDist);
          if (d <= maxDist) {
            for (const i of plantIndexes) {
              const existing = found.get(i);
              if (!existing || d < existing) found.set(i, d);
            }
          }
        }
        return found;
      });

      // Alle Wörter müssen passen (bei einem Wort: irgendein Treffer)
      if (perToken.every(map => map.size > 0)) {
        const [first, ...rest] = perToken;
        for (const [i, d0] of first) {
          if (!rest.every(map => map.has(i))) continue;
          const total = d0 + rest.reduce((sum, map) => sum + map.get(i), 0);
          const existing = results.get(i);
          if (!existing || total < existing.distance) {
            results.set(i, { distance: total, anagram: existing ? existing.anagram : false, plant: plants[i] });
          }
        }
      }
    }

    return Array.from(results.values())
      .sort((a, b) => {
        if (a.distance !== b.distance) return a.distance - b.distance;
        if (!!a.anagram !== !!b.anagram) return a.anagram ? -1 : 1;
        return String(a.plant.scientificName || '').localeCompare(String(b.plant.scientificName || ''));
      })
      .slice(0, FUZZY_MAX_RESULTS);
  }

  /**
   * Normalisierte Suchfelder je Pflanze (WeakMap-Cache).
   * Die Normalisierung (NFKD, Regex) ist teuer; sie wird pro Pflanze nur
   * einmal berechnet und bei geänderten Rohwerten automatisch erneuert.
   * @param {object} plant
   */
  const searchFieldCache = new WeakMap();
  function getSearchFields(plant) {
    const rawKey = [
      plant.code, plant.scientificName, plant.germanName,
      plant.family, plant.genus, plant.synonyms, plant.author
    ].map(v => (v === null || v === undefined ? '' : String(v))).join('\u0001');
    const cached = searchFieldCache.get(plant);
    if (cached && cached.key === rawKey) return cached;
    const code = normalizeText(plant.code).replace(/ /g, '');
    const sci = normalizeText(plant.scientificName);
    const haystack = normalizeText([
      plant.scientificName, plant.germanName, plant.family,
      plant.genus, plant.synonyms, plant.author
    ].filter(Boolean).join(' '));
    const entry = {
      key: rawKey,
      code,
      sci,
      haystack,
      compactHaystack: haystack.replace(/ /g, ''),
    };
    searchFieldCache.set(plant, entry);
    return entry;
  }

  /**
   * Sucht Pflanzen. Regeln (nach Priorität):
   * 0: 6-Buchstaben-Code exakt (auch mit Leerzeichen geschrieben, z.B. "cor ave")
   * 1: Code beginnt mit der Eingabe
   * 2: Code enthält die Eingabe (ab 3 Zeichen)
   * 3: Volltext enthält die Eingabe als Phrase
   * 4: Volltext enthält alle Wörter (Reihenfolge egal)
   * 5: Volltext enthält die Eingabe ohne Leerzeichen
   * 6: Tippfehler-Fallback (nur wenn 0–5 nichts gefunden haben)
   * @param {Array<object>} plants
   * @param {string} query
   * @returns {Array<object>}
   */
  function searchPlants(plants, query) {
    const q = normalizeText(query);
    if (!q || !Array.isArray(plants)) return [];
    const compact = q.replace(/ /g, '');
    const tokens = q.split(' ').filter(Boolean);

    const scored = [];
    for (const plant of plants) {
      if (!plant) continue;
      const fields = getSearchFields(plant);
      const code = fields.code;
      const haystack = fields.haystack;

      let rank = -1;
      const setRank = (r) => { if (rank === -1 || r < rank) rank = r; };
      if (code && compact.length >= 2) {
        if (code === compact) setRank(0);
        else if (code.startsWith(compact)) setRank(1);
      }
      // Wissenschaftlicher Name: exakte/beginnt-mit-Treffer vor allgemeinen Volltext-Treffern
      const sci = fields.sci;
      if (sci && q.length >= 3) {
        if (sci === q) setRank(0);
        else if (sci.startsWith(q)) setRank(1);
        else if (sci.includes(q)) setRank(2);
      }
      if (rank === -1 && code && compact.length >= 3 && code.includes(compact)) {
        rank = 2;
      }
      if (rank === -1 && haystack.includes(q)) {
        rank = 3;
      }
      if (rank === -1 && tokens.length > 1 && tokens.every(t => haystack.includes(t))) {
        rank = 4;
      }
      if (rank === -1 && compact.length >= 3 && fields.compactHaystack.includes(compact)) {
        rank = 5;
      }
      if (rank >= 0) scored.push({ rank, plant });
    }

    if (scored.length === 0) {
      return fuzzyMatches(plants, compact, tokens).map(m => m.plant);
    }

    scored.sort((a, b) => {
      if (a.rank !== b.rank) return a.rank - b.rank;
      const sa = String(a.plant.scientificName || '');
      const sb = String(b.plant.scientificName || '');
      return sa.localeCompare(sb);
    });
    return scored.map(s => s.plant);
  }

  const api = { normalizeText, searchPlants };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  } else {
    root.PlantSearch = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
