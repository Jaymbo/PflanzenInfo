/**
 * Tests für js/search.js
 * Aufruf: node tests/search.test.js
 */
'use strict';
const assert = require('assert');
const { normalizeText, searchPlants } = require('../js/search.js');

const PLANTS = [
  { code: 'Corave', scientificName: 'Corylus avellana', germanName: 'Gewöhnlich-Hasel, Haselnuss', family: 'Betulaceae', genus: 'Corylus' },
  { code: 'Corlan', scientificName: 'Coreopsis lanata', germanName: '', family: 'Asteraceae', genus: 'Coreopsis' },
  { code: 'Pruavi', scientificName: 'Prunus avium', germanName: 'Süß-Kirsche', family: 'Rosaceae', genus: 'Prunus' },
  { code: 'Pruavi', scientificName: 'Prunus avium subsp. duracina', germanName: 'Knorpel-Kirsche', family: 'Rosaceae', genus: 'Prunus' },
];

let passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('  ok   ' + name); }
  catch (e) { console.error('  FAIL ' + name + '\n       ' + e.message); process.exitCode = 1; }
}

test('normalizeText entfernt Umlaute und Sonderzeichen', () => {
  assert.strictEqual(normalizeText('Süß-Kirsche, Gewöhnliche'), 'suss kirsche gewohnliche');
  assert.strictEqual(normalizeText(' Core  ave '), 'core ave');
});

test('Code am Stück: corave → Corave zuerst', () => {
  const r = searchPlants(PLANTS, 'corave');
  assert.strictEqual(r[0].code, 'Corave');
});

test('Code mit Leerzeichen: "cor ave" → Corave zuerst', () => {
  const r = searchPlants(PLANTS, 'cor ave');
  assert.strictEqual(r[0].code, 'Corave');
});

test('Code mit Leerzeichen groß/klein: "COR AVE"', () => {
  assert.strictEqual(searchPlants(PLANTS, 'COR AVE')[0].code, 'Corave');
});

test('Code mit Bindestrich: "cor-ave" → Corave', () => {
  assert.strictEqual(searchPlants(PLANTS, 'cor-ave')[0].code, 'Corave');
});

test('Code-Treffer haben Vorrang vor Volltext', () => {
  const r = searchPlants(PLANTS, 'pruavi');
  assert.strictEqual(r[0].code, 'Pruavi');
  assert.ok(r.every(p => p.code === 'Pruavi'));
});

test('Wortweise Volltextsuche: "hasel corylus" findet Corylus avellana', () => {
  const r = searchPlants(PLANTS, 'hasel corylus');
  assert.ok(r.length > 0 && r[0].scientificName === 'Corylus avellana');
});

test('Umlaut-tolerante Volltextsuche: "suss kirsche"', () => {
  const r = searchPlants(PLANTS, 'suss kirsche');
  assert.ok(r.some(p => p.scientificName === 'Prunus avium'));
});

test('Leere/Whitespace-Eingabe → kein Treffer', () => {
  assert.deepStrictEqual(searchPlants(PLANTS, ''), []);
  assert.deepStrictEqual(searchPlants(PLANTS, '   '), []);
  assert.deepStrictEqual(searchPlants(PLANTS, null), []);
});

test('Kein Treffer', () => {
  assert.deepStrictEqual(searchPlants(PLANTS, 'zzzzzzzz'), []);
});

test('Tippfehler im Code: "corvae" findet Corave (Fuzzy-Fallback)', () => {
  const r = searchPlants(PLANTS, 'corvae');
  assert.ok(r.some(p => p.code === 'Corave'));
  assert.strictEqual(r[0].code, 'Corave');
});

test('Tippfehler im Namen: "Coryllus avellana" findet Corylus avellana', () => {
  const r = searchPlants(PLANTS, 'Coryllus avellana');
  assert.ok(r.some(p => p.scientificName === 'Corylus avellana'));
});

test('Fuzzy greift nur ohne exakten Treffer: "hasel" bleibt Haselnuss', () => {
  const r = searchPlants(PLANTS, 'hasel');
  assert.strictEqual(r.length > 0 && r[0].code, 'Corave');
});

test('Fuzzy-Treffer erscheinen nicht bei Unsinn', () => {
  assert.deepStrictEqual(searchPlants(PLANTS, 'qqqqqqqq'), []);
  assert.deepStrictEqual(searchPlants(PLANTS, 'xyz'), []);
});

console.log(`\n${passed} Tests bestanden.`);
