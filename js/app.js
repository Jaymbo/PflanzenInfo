/**
 * PflanzenInfo – Hauptanwendung
 *
 * Offline-fähige Web-App zur Pflanzenrecherche mit:
 * - Suche nach 6-Buchstaben-Code (3x Gattung + 3x Art) oder Volltext
 * - Auswahlliste ausgewählter Pflanzen
 * - Konfigurierbare Kategorien/Spalten mit Drag & Drop Sortierung
 * - Kategorie-Profile speichern/laden
 * - Ergebnistabelle (kopierbar nach Word)
 * - Verlauf (History) letzter Auswahlen
 * - Import/Export der Pflanzendatenbank
 * - Quellenangabe pro Datenpunkt
 */

'use strict';

// Schneller Pfad: die meisten Zellwerte enthalten keine Sonderzeichen.
const HTML_SPECIAL_RE = /[&<>"']/;
function escapeHtml(value) {
  const s = value === null || value === undefined ? '' : String(value);
  if (!HTML_SPECIAL_RE.test(s)) return s;
  return s.replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));
}

// ===== TOAST =====
function showToast(message, type = 'ok', ms = 3200) {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.transition = 'opacity .25s';
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 280);
  }, ms);
}

// ===== STATE =====
const State = {
  plants: [],           // Alle Pflanzen in der Datenbank
  selection: [],        // Ausgewählte Pflanzen (Codes)
  categories: [],       // Aktive Kategorien-Reihenfolge [{key, label, group, source, on}]
  categoryOrder: [],    // Reihenfolge der Keys
  enabledCategories: new Set(), // Welche sind aktiviert
  hiddenCategories: new Set(),  // Dauerhaft ausgeblendete Kategorien (aus der Liste entfernt)
  history: [],          // Verlauf
  profiles: {},         // Gespeicherte Kategorie-Profile
  sharedState: null,    // Gemeinsamer Server-Zustand (Pflanzen, Kategorien, Werte, Listen)
  lists: [],            // Verfügbare Listen [{id, name, count, updatedAt}]
  activeListId: null,   // Zuletzt geladene Liste
  listBiotopMap: {},    // Biotoptyp je Listeneintrag (edv:… / code:…)
  listEdit: { listId: null, items: [], replaceIndex: null },
  profileLabels: {},    // Spaltenüberschriften des aktiven Profils {key: label}
  tablePage: 1,         // Aktuelle Seite der Ergebnistabelle (große Listen)
  tablePageSize: 100,   // Zeilen pro Seite
  tableShowAll: false,  // Alle Zeilen anzeigen (statt Seiten)
  showAllSelectionChips: false, // Alle Auswahl-Chips anzeigen
  fullDataLoaded: false, // Volle Datenbank (alle Felder) geladen?
};

// Große Listen werden seitenweise gerendert (DOM-/Scroll-Performance)
const TABLE_PAGINATE_THRESHOLD = 300;
const SELECTION_CHIP_LIMIT = 100;

// Basis-Kategorien (vor dem Einmischen benutzerdefinierter Kategorien)
const CATEGORIES_BASE_KEYS = new Set(CATEGORIES.map(c => c.key));

// ===== INIT =====
function init() {
  // 1) Kompakter Suchindex + gemeinsamer Zustand zuerst laden -> UI/Suche sofort nutzbar
  Promise.all([loadPlantsIndex(), fetchSharedState()]).then(([, sharedState]) => {
    State.profiles = loadProfiles();
    applySharedState(sharedState);
    applyStoredImports();
    State.history = loadHistory();

    // Kategorien initialisieren
    initCategories();

    // UI aufbauen
    renderCategoryList();
    renderSelection();
    renderTable();
    renderSearchResults('');
    renderHistory();
    updateProfileDatalist();
    updatePlantCount();

    // Event Listener
    setupEventListeners();

    // 2) Volle Datenbank im Hintergrund nachladen und Ansicht aktualisieren
    loadPlantsFull().then(() => {
      State.fullDataLoaded = true;
      applySharedState(State.sharedState);
      applyStoredImports();
      renderSelection();
      renderTable();
      renderSearchResults(document.getElementById('searchInput')?.value || '');
      updatePlantCount();
      if (State.renderListOpenModal) State.renderListOpenModal();
    }).catch(() => {});
  });
}

function updatePlantCount() {
  // Zeige Pflanzenanzahl in der UI
  const hint = document.getElementById('search-hint');
  if (!hint) return;
  if (!State.fullDataLoaded) {
    hint.innerHTML = `Suche bereit (${State.plants.length} Arten im Index) – vollständige Datenbank wird im Hintergrund geladen …`;
  } else {
    hint.innerHTML = `${State.plants.length} Pflanzen in der Datenbank. Tipp: 3 Buchstaben Gattung + 3 Buchstaben Art, z.B. <code>Pruavi</code> = Prunus avium`;
  }
}

// ===== DATEN LADEN/SPEICHERN =====
// Die komplette Datenbank (~31 MB) passt nicht in localStorage (Limit ~5 MB).
// Deshalb wird nur das Import-Delta gespeichert: die per JSON-Import neu
// hinzugefügten oder geänderten Pflanzen (pflanzenInfo_imports).
const IMPORTS_STORAGE_KEY = 'pflanzenInfo_imports';

function loadPlantsIndex() {
  return fetch('data/plants_index.json')
    .then(r => {
      if (!r.ok) throw new Error('Index nicht gefunden');
      return r.json();
    })
    .then(data => {
      State.plants = data;
      State.fullDataLoaded = false;
      console.log(`Suchindex geladen: ${State.plants.length} Pflanzen`);
    })
    .catch(() => loadPlantsFull());
}

function loadPlantsFull() {
  return new Promise((resolve) => {
    const DB_VERSION = '2024-karrer-v8-shared';
    const storedVersion = localStorage.getItem('pflanzenInfo_dbVersion');

    // Bei Versionswechsel: Kategorie-Konfiguration zurücksetzen,
    // damit neue Spalten (defaultOn: true) automatisch aktiviert werden
    if (storedVersion !== DB_VERSION) {
      localStorage.removeItem('pflanzenInfo_categoryOrder');
      localStorage.removeItem('pflanzenInfo_enabledCategories');
      console.log('DB-Version aktualisiert – Kategorie-Konfiguration zurückgesetzt');
    }
    // Alte, zu große Komplettkopie entfernen (blockiert sonst localStorage)
    try { localStorage.removeItem('pflanzenInfo_plants'); } catch(e) {}

    fetch('data/flora_austriaca_full.json')
      .then(r => {
        if (!r.ok) throw new Error('Datei nicht gefunden');
        return r.json();
      })
      .then(data => {
        State.plants = data;
        State.fullDataLoaded = true;
        console.log(`Geladen aus flora_austriaca_full.json: ${State.plants.length} Pflanzen`);
        try { localStorage.setItem('pflanzenInfo_dbVersion', DB_VERSION); } catch(e) {}
        resolve();
      })
      .catch(() => {
        // Fallback: Beispieldaten aus data.js
        console.log('Fallback auf Beispieldaten');
        State.plants = [...SAMPLE_PLANTS];
        State.fullDataLoaded = true;
        resolve();
      });
  });
}

// Kompatibilität für bestehende Aufrufer (z.B. Zellbearbeitung)
function loadPlantsAsync() {
  return loadPlantsFull();
}

/**
 * Lädt gespeicherte Importe und wendet sie auf die Basis-Datenbank an.
 * @returns {Map<string, object>} Merge-Key → importierte Pflanze
 */
function loadStoredImports() {
  const stored = localStorage.getItem(IMPORTS_STORAGE_KEY);
  if (!stored) return new Map();
  try {
    const data = JSON.parse(stored);
    if (!Array.isArray(data)) return new Map();
    const map = new Map();
    for (const plant of data) {
      if (plant && plant.code && plant.scientificName) {
        map.set(plantMergeKey(plant), plant);
      }
    }
    return map;
  } catch(e) {
    return new Map();
  }
}

/**
 * Speichert das Import-Delta. Gibt false zurück, wenn localStorage voll ist
 * (Änderungen bleiben dann nur für die laufende Sitzung erhalten).
 */
function saveStoredImports(deltaMap) {
  try {
    localStorage.setItem(IMPORTS_STORAGE_KEY, JSON.stringify([...deltaMap.values()]));
    return true;
  } catch(e) {
    console.warn('Import-Delta konnte nicht gespeichert werden (localStorage voll):', e);
    return false;
  }
}

function applyStoredImports() {
  const delta = loadStoredImports();
  if (delta.size === 0) return;
  const existing = new Map(State.plants.map(p => [plantMergeKey(p), p]));
  for (const [key, plant] of delta) {
    existing.set(key, { ...existing.get(key), ...plant });
  }
  State.plants = [...existing.values()];
  console.log(`${delta.size} gespeicherte Import-Änderungen angewendet`);
}

// ===== GEMEINSAMER ZUSTAND (Server) =====
/**
 * Lädt data/shared_state.json (vom MCP-Server verwaltet): zusätzliche Pflanzen,
 * benutzerdefinierte Kategorien/Quellen, Kategorie-Werte und Listen.
 * Fehlt die Datei (z.B. rein lokaler Betrieb), läuft die App wie bisher weiter.
 */
function fetchSharedState() {
  return fetch('data/shared_state.json', { cache: 'no-cache' })
    .then(r => (r.ok ? r.json() : null))
    .catch(() => null);
}

function loadSharedState() {
  return fetchSharedState().then(state => { applySharedState(state); });
}

function applySharedState(state) {
  const st = (state && typeof state === 'object') ? state : {};
  State.sharedState = st;

  // Quellen ergänzen
  if (st.sources && typeof st.sources === 'object') {
    Object.assign(SOURCES, st.sources);
  }

  // Benutzerdefinierte Kategorien ergänzen/aktualisieren
  const customCats = Array.isArray(st.categories) ? st.categories : [];
  customCats.forEach(c => {
    if (!c || !c.key) return;
    const existing = CATEGORIES.find(x => x.key === c.key);
    if (existing) {
      if (c.label) existing.label = c.label;
      if (c.group) existing.group = c.group;
      if (c.source) existing.source = c.source;
      if (typeof c.defaultOn === 'boolean') existing.defaultOn = c.defaultOn;
      if (c.description) existing.description = c.description;
      if (c.missing_label) existing.missing_label = c.missing_label;
      if (c.missing_note) existing.missing_note = c.missing_note;
      if (c.folder) existing.folder = c.folder;
    } else {
      const folder = c.folder || ((c.group || '').startsWith('Schutz') ? 'core' : 'more');
      CATEGORIES.push({
        key: c.key,
        label: c.label || c.key,
        group: c.group || 'Benutzerdefiniert',
        folder,
        source: c.source || 'manuell',
        defaultOn: !!c.defaultOn,
        description: c.description || '',
        missing_label: c.missing_label || '?',
        missing_note: c.missing_note || 'Nicht im Dokument vorhanden',
      });
    }
  });

  // Zusätzliche/geänderte Pflanzen einmischen
  if (Array.isArray(st.plants) && st.plants.length > 0) {
    const existing = new Map(State.plants.map(p => [plantMergeKey(p), p]));
    for (const np of st.plants) {
      if (!np || !np.scientificName) continue;
      const key = plantMergeKey(np);
      existing.set(key, { ...existing.get(key), ...np });
    }
    State.plants = [...existing.values()];
  }

  // Kategorie-Werte auf Pflanzen anwenden
  if (st.values && typeof st.values === 'object') {
    const byKey = new Map(State.plants.map(p => [plantMergeKey(p), p]));
    for (const [catKey, mapping] of Object.entries(st.values)) {
      if (!mapping || typeof mapping !== 'object') continue;
      for (const [pkey, val] of Object.entries(mapping)) {
        const plant = byKey.get(pkey);
        if (plant) plant[catKey] = val;
      }
    }
  }

  // Gemeinsame Spaltenprofile (z.B. Tirol, Vorarlberg) einmischen
  if (st.profiles && typeof st.profiles === 'object') {
    for (const [pid, prof] of Object.entries(st.profiles)) {
      if (!prof || typeof prof !== 'object') continue;
      const pname = prof.name || pid;
      const cols = Array.isArray(prof.columns) ? prof.columns : (Array.isArray(prof.enabled) ? prof.enabled : []);
      State.profiles[pname] = {
        enabled: cols,
        order: Array.isArray(prof.order) && prof.order.length ? prof.order : cols,
        labels: prof.labels || {},
        description: prof.description || '',
        sharedId: prof.id || pid,
        saved: prof.updatedAt || null,
      };
    }
    if (typeof updateProfileDatalist === 'function') updateProfileDatalist();
  }

  // Listen für die Auswahlbox
  const listsObj = (st.lists && typeof st.lists === 'object') ? st.lists : {};
  const lists = Object.values(listsObj)
    .filter(l => l && l.id)
    .map(l => ({
      id: l.id,
      name: l.name || l.id,
      description: l.description || '',
      mode: l.mode || 'manual',
      count: Array.isArray(l.items) ? l.items.length : 0,
      updatedAt: l.updatedAt || null,
    }));
  if (lists.length === 0 && !st.default_list_deleted && !lists.some(l => l.id === 'ki')) {
    lists.unshift({ id: 'ki', name: 'Standardliste', count: 0, updatedAt: null });
  }
  lists.sort((a, b) => (a.id === 'ki' ? -1 : b.id === 'ki' ? 1 : a.name.localeCompare(b.name, 'de')));
  State.lists = lists;
  updateListSelect();
}

function updateListSelect() {
  // Topbar-Button zeigt die aktive Liste als Kontext (falls geladen)
  const btn = document.getElementById('btnOpenList');
  if (!btn) return;
  const active = (State.lists || []).find(l => l.id === State.activeListId);
  const label = btn.querySelector('span') || btn;
  label.textContent = active ? `Liste: ${active.name}` : 'Liste öffnen';
  btn.title = active
    ? `Aktive Liste: ${active.name} – klicken zum Öffnen/Wechseln`
    : 'Liste öffnen, prüfen oder verwalten';
  const saveBtn = document.getElementById('btnSaveList');
  if (saveBtn) {
    if (active) {
      saveBtn.innerHTML = '<svg class="icon"><use href="#i-save"></use></svg>Änderungen speichern';
      saveBtn.title = `Änderungen in Liste „${active.name}“ speichern`;
    } else {
      saveBtn.innerHTML = '<svg class="icon"><use href="#i-save"></use></svg>Als Liste speichern';
      saveBtn.title = 'Aktuelle Auswahl als neue Liste speichern';
    }
  }
}

function loadProfiles() {
  const stored = localStorage.getItem('pflanzenInfo_profiles');
  if (stored) {
    try { return JSON.parse(stored); } catch(e) {}
  }
  return {};
}

function saveProfiles() {
  localStorage.setItem('pflanzenInfo_profiles', JSON.stringify(State.profiles));
}

function loadHistory() {
  const stored = localStorage.getItem('pflanzenInfo_history');
  if (stored) {
    try { return JSON.parse(stored); } catch(e) {}
  }
  return [];
}

function saveHistory() {
  localStorage.setItem('pflanzenInfo_history', JSON.stringify(State.history));
}

// ===== KATEGORIEN =====
function initCategories() {
  // Einmalige Migration: alte Spaltenauswahl (mit veralteten Roten Listen) zurücksetzen
  const CAT_VERSION = '2';
  if (localStorage.getItem('pflanzenInfo_categoriesVersion') !== CAT_VERSION) {
    localStorage.removeItem('pflanzenInfo_categoryOrder');
    localStorage.removeItem('pflanzenInfo_enabledCategories');
    localStorage.removeItem('pflanzenInfo_hiddenCategories');
    localStorage.setItem('pflanzenInfo_categoriesVersion', CAT_VERSION);
  }
  const stored = localStorage.getItem('pflanzenInfo_categoryOrder');
  const storedEnabled = localStorage.getItem('pflanzenInfo_enabledCategories');

  if (stored) {
    try {
      State.categoryOrder = JSON.parse(stored);
    } catch(e) {
      State.categoryOrder = CATEGORIES.map(c => c.key);
    }
  } else {
    State.categoryOrder = CATEGORIES.map(c => c.key);
  }

  if (storedEnabled) {
    try {
      State.enabledCategories = new Set(JSON.parse(storedEnabled));
    } catch(e) {
      State.enabledCategories = new Set(CATEGORIES.filter(c => c.defaultOn).map(c => c.key));
    }
  } else {
    State.enabledCategories = new Set(CATEGORIES.filter(c => c.defaultOn).map(c => c.key));
  }

  // Stelle sicher, dass alle Kategorien im Order-Array sind
  CATEGORIES.forEach(c => {
    if (!State.categoryOrder.includes(c.key)) {
      State.categoryOrder.push(c.key);
    }
  });

  // Ausgeblendete Kategorien laden (nur bekannte Keys übernehmen)
  State.hiddenCategories = new Set();
  const storedHidden = localStorage.getItem('pflanzenInfo_hiddenCategories');
  if (storedHidden) {
    try {
      const keys = JSON.parse(storedHidden);
      if (Array.isArray(keys)) {
        keys.forEach(k => {
          if (getCatDef(k)) State.hiddenCategories.add(k);
        });
      }
    } catch(e) { /* ignorieren – dann ist nichts ausgeblendet */ }
  }
}

function saveCategoryState() {
  localStorage.setItem('pflanzenInfo_categoryOrder', JSON.stringify(State.categoryOrder));
  localStorage.setItem('pflanzenInfo_enabledCategories', JSON.stringify([...State.enabledCategories]));
  localStorage.setItem('pflanzenInfo_hiddenCategories', JSON.stringify([...State.hiddenCategories]));
}

function hideCategory(key) {
  if (!getCatDef(key)) return;
  State.hiddenCategories.add(key);
  State.enabledCategories.delete(key);
  saveCategoryState();
  renderCategoryList();
  renderTable();
}

function showHiddenCategories() {
  State.hiddenCategories.clear();
  saveCategoryState();
  renderCategoryList();
  renderTable();
}

function updateShowHiddenButton() {
  const btn = document.getElementById('btnShowHiddenCategories');
  if (!btn) return;
  btn.style.display = State.hiddenCategories.size > 0 ? '' : 'none';
  btn.textContent = `↩ Einblenden (${State.hiddenCategories.size})`;
}

function getCatDef(key) {
  return CATEGORIES.find(c => c.key === key);
}

function getOrderedCategories() {
  return State.categoryOrder.map(k => getCatDef(k)).filter(c => c);
}

function getEnabledOrderedCategories() {
  return getOrderedCategories().filter(c => State.enabledCategories.has(c.key) && !State.hiddenCategories.has(c.key));
}

// ===== SUCHE =====
// Suchlogik liegt in js/search.js (PlantSearch) – auch mit Leerzeichen im Code
// ("cor ave" → Corave) und wortweiser Volltextsuche.
function searchPlants(query) {
  return PlantSearch.searchPlants(State.plants, query);
}

// ===== AUSWAHL =====
function addToSelection(code) {
  if (!State.selection.includes(code)) {
    State.selection.push(code);
    addHistoryEntry();
    renderSelection();
    renderTable();
    updateSearchResultsHighlight();
  }
}

function removeFromSelection(code) {
  State.selection = State.selection.filter(c => c !== code);
  renderSelection();
  renderTable();
  updateSearchResultsHighlight();
}

function clearSelection() {
  if (State.selection.length === 0) return;
  State.selection = [];
  addHistoryEntry();
  renderSelection();
  renderTable();
  updateSearchResultsHighlight();
}

// Index code → Pflanze (einmalig aufgebaut, bei neuem State.plants-Array erneuert).
// Ersetzt die frühere lineare Suche über alle ~10.000 Pflanzen pro Auswahl-Code.
let _plantIndex = { source: null, map: null };
function getPlantIndex() {
  if (_plantIndex.source !== State.plants || !_plantIndex.map) {
    const map = new Map();
    for (const p of State.plants) {
      if (p && p.code && !map.has(p.code)) map.set(p.code, p);
    }
    _plantIndex = { source: State.plants, map };
  }
  return _plantIndex.map;
}

function getPlantByCode(code) {
  const idx = getPlantIndex();
  let plant = idx.get(code);
  if (!plant) {
    // Fallback, falls sich ein Code seit dem Indexaufbau geändert hat
    plant = State.plants.find(p => p && p.code === code);
    if (plant) idx.set(code, plant);
  }
  return plant;
}

function getSelectedPlants() {
  const idx = getPlantIndex();
  return State.selection.map(code => idx.get(code)).filter(p => p);
}

// ===== VERLAUF =====
function addHistoryEntry() {
  const entry = {
    time: new Date().toISOString(),
    selection: [...State.selection],
    categories: [...State.enabledCategories],
    categoryOrder: [...State.categoryOrder],
  };
  // Vermeide direkte Duplikate
  const last = State.history[0];
  if (last && JSON.stringify(last.selection) === JSON.stringify(entry.selection)) return;
  State.history.unshift(entry);
  if (State.history.length > 30) State.history.pop();
  saveHistory();
  renderHistory();
}

function restoreHistoryEntry(entry) {
  State.selection = [...entry.selection];
  State.enabledCategories = new Set(entry.categories);
  State.categoryOrder = [...entry.categoryOrder];
  saveCategoryState();
  renderSelection();
  renderTable();
  renderCategoryList();
}

// ===== RENDERING =====

// --- Suchergebnisse ---
// Bei sehr kurzen Suchbegriffen passen tausende Treffer; mehr als diese Anzahl
// zu rendern bringt keinen Nutzen, blockiert aber den Browser.
const MAX_RENDERED_RESULTS = 200;

function renderSearchResults(query) {
  const container = document.getElementById('searchResults');
  // Scrollposition erhalten (z.B. wenn ein Treffer in der Mitte angeklickt wird)
  const prevScroll = container.scrollTop;
  if (!query || query.trim().length === 0) {
    container.innerHTML = '';
    return;
  }
  const results = searchPlants(query);
  if (results.length === 0) {
    const safeQuery = escapeHtml(query.trim());
    container.innerHTML = `<div class="empty-hint">Keine Pflanzen gefunden.<br>
      <button type="button" class="btn-add-plant" id="btnAddPlantFromSearch">
        <svg class="icon"><use href="#i-plus"></use></svg>Pflanze „${safeQuery}“ hinzufügen
      </button></div>`;
    const addBtn = document.getElementById('btnAddPlantFromSearch');
    if (addBtn) addBtn.addEventListener('click', () => openPlantModal(query.trim()));
    return;
  }
  const selected = new Set(State.selection);
  const total = results.length;
  const shown = results.slice(0, MAX_RENDERED_RESULTS);
  let html = shown.map(p => {
    const isSel = selected.has(p.code);
    const schutz = formatSchutzStatus(p.schutzStatus);
    return `
      <div class="result-item ${isSel ? 'already-selected' : ''}" data-code="${p.code}">
        <div class="result-name">${p.scientificName} <span class="result-code">${p.code}</span></div>
        <div class="result-meta">${p.germanName || '—'} · ${p.family || '—'}${schutz ? ' · ' + schutz : ''}</div>
      </div>
    `;
  }).join('');
  if (total > shown.length) {
    html += `<div class="empty-hint">… ${total - shown.length} weitere Treffer – Suche eingrenzen.</div>`;
  }
  container.innerHTML = html;
  container.scrollTop = prevScroll;
}

function updateSearchResultsHighlight() {
  const input = document.getElementById('searchInput');
  renderSearchResults(input.value);
}

function formatSchutzStatus(status) {
  if (!status) return '';
  const entries = Object.entries(status).filter(([k, v]) => v);
  if (entries.length === 0) return '';
  return 'Schutz: ' + entries.map(([k, v]) => `${k}=${v}`).join(', ');
}

function catLabel(c) {
  return State.profileLabels[c.key] || c.label;
}

// --- Auswahlliste ---
function renderSelection() {
  const container = document.getElementById('selectionList');
  const countEl = document.getElementById('selectionCount');
  countEl.textContent = `${State.selection.length} Pflanze${State.selection.length !== 1 ? 'n' : ''}`;

  if (State.selection.length === 0) {
    container.innerHTML = '<div class="empty-hint">Noch keine Pflanzen ausgewählt. Lade oben eine Liste oder suche links und klicke auf einen Treffer.</div>';
    return;
  }
  const plants = getSelectedPlants();
  const limit = State.showAllSelectionChips ? plants.length : SELECTION_CHIP_LIMIT;
  const shown = plants.slice(0, limit);
  const hiddenCount = plants.length - shown.length;
  let html = shown.map(p => `
    <div class="selection-item">
      <div>
        <span class="sel-name">${escapeHtml(p.scientificName)}</span>
        <span class="sel-meta">${escapeHtml(p.code || '')}${p.germanName ? ' · ' + escapeHtml(p.germanName.split(',')[0]) : ''}</span>
      </div>
      <button data-code="${escapeHtml(p.code || '')}" title="Entfernen">✕</button>
    </div>
  `).join('');
  if (plants.length > SELECTION_CHIP_LIMIT) {
    html += hiddenCount > 0
      ? `<button type="button" class="selection-more" data-action="show-all-chips">… und ${hiddenCount} weitere anzeigen</button>`
      : `<button type="button" class="selection-more" data-action="show-less-chips">Nur erste ${SELECTION_CHIP_LIMIT} anzeigen</button>`;
  }
  container.innerHTML = html;
  const moreBtn = container.querySelector('button.selection-more');
  if (moreBtn) {
    moreBtn.addEventListener('click', () => {
      State.showAllSelectionChips = moreBtn.dataset.action === 'show-all-chips';
      renderSelection();
    });
  }
}

// --- Kategorien-Liste ---
function renderCategoryList() {
  const container = document.getElementById('categoryList');
  updateShowHiddenButton();
  const filter = (document.getElementById('categorySearch')?.value || '').toLowerCase();
  const cats = getOrderedCategories().filter(c => !State.hiddenCategories.has(c.key));
  const visibleCats = filter ? cats.filter(c =>
    catLabel(c).toLowerCase().includes(filter) || c.label.toLowerCase().includes(filter) || c.group.toLowerCase().includes(filter)
  ) : cats;

  const itemHtml = c => `
    <div class="category-item" draggable="true" data-key="${c.key}">
      <span class="drag-handle">⠿</span>
      <input type="checkbox" id="cat_${c.key}" ${State.enabledCategories.has(c.key) ? 'checked' : ''}>
      <label for="cat_${c.key}" title="${escapeHtml(catLabel(c))}">${escapeHtml(catLabel(c))}</label>
      <span class="cat-group" title="${escapeHtml(SOURCES[c.source]?.name || '')}">${escapeHtml(c.group)}</span>
      <button class="cat-hide" data-hide="${c.key}" title="Kategorie ausblenden (nicht mehr anzeigen)">🗑</button>
    </div>`;

  if (filter) {
    container.innerHTML = visibleCats.length
      ? visibleCats.map(itemHtml).join('')
      : '<div class="empty-hint">Keine Spalte gefunden.</div>';
  } else {
    const folders = [
      { id: 'core', title: 'Kernkategorien', open: true },
      { id: 'more', title: 'Weitere Infos', open: false },
      { id: 'archive', title: 'Archiv / veraltet', open: false },
    ];
    container.innerHTML = folders.map(f => {
      const items = visibleCats.filter(c => (c.folder || 'core') === f.id);
      if (items.length === 0) return '';
      return `<details class="cat-folder" data-folder="${f.id}"${f.open ? ' open' : ''}>
        <summary><span>${f.title}</span><span class="cat-folder-count">${items.length}</span></summary>
        <div class="cat-folder-items">${items.map(itemHtml).join('')}</div>
      </details>`;
    }).join('');
  }

  // Checkbox-Handler
  container.querySelectorAll('input[type="checkbox"]').forEach(cb => {
    cb.addEventListener('change', () => {
      const key = cb.id.replace('cat_', '');
      if (cb.checked) State.enabledCategories.add(key);
      else State.enabledCategories.delete(key);
      saveCategoryState();
      renderTable();
    });
  });

  // Ausblenden-Handler
  container.querySelectorAll('button[data-hide]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      hideCategory(btn.dataset.hide);
    });
  });

  // Drag & Drop
  setupCategoryDragDrop(container);
}

function setupCategoryDragDrop(container) {
  let dragKey = null;

  container.querySelectorAll('.category-item').forEach(item => {
    item.addEventListener('dragstart', (e) => {
      dragKey = item.dataset.key;
      item.classList.add('dragging');
      e.dataTransfer.effectAllowed = 'move';
    });
    item.addEventListener('dragend', () => {
      item.classList.remove('dragging');
      container.querySelectorAll('.category-item').forEach(el => el.classList.remove('drag-over'));
    });
    item.addEventListener('dragover', (e) => {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      container.querySelectorAll('.category-item').forEach(el => el.classList.remove('drag-over'));
      item.classList.add('drag-over');
    });
    item.addEventListener('drop', (e) => {
      e.preventDefault();
      if (dragKey && dragKey !== item.dataset.key) {
        const fromIdx = State.categoryOrder.indexOf(dragKey);
        const toIdx = State.categoryOrder.indexOf(item.dataset.key);
        State.categoryOrder.splice(fromIdx, 1);
        State.categoryOrder.splice(toIdx, 0, dragKey);
        saveCategoryState();
        renderCategoryList();
      }
    });
  });
}

// --- Ergebnistabelle ---
function buildTableMarkup(plants, cats) {
  // Spalten-Metadaten einmal vorbereiten (statt pro Zelle neu)
  const colMeta = cats.map(c => {
    const isCustom = !CATEGORIES_BASE_KEYS.has(c.key);
    const srcObj = SOURCES[c.source] || null;
    return {
      c,
      key: c.key,
      isCustom,
      srcObj,
      srcName: srcObj?.name || '',
      srcUrl: srcObj?.url || '',
      missingLabel: escapeHtml(c.missing_label || (isCustom ? '?' : '—')),
      missingNote: c.missing_note || (isCustom ? 'Nicht im Dokument vorhanden' : 'Keine Angabe in der Quelle'),
      isSci: c.key === 'scientificName',
    };
  });

  const headerCells = colMeta.map(m => `<th title="${escapeHtml(m.srcName)}">${escapeHtml(catLabel(m.c))}</th>`).join('');
  const headerRow = `<tr>${headerCells}</tr>`;

  const bodyRows = plants.map(p => {
    const rowCode = escapeHtml(p.code || '');
    const rowEdv = escapeHtml(p.edvCode || '');
    const cells = colMeta.map(m => {
      const c = m.c;
      const rawVal = getPlantValue(p, c.key);
      const missing = (rawVal === null || rawVal === undefined || rawVal === '');
      const srcId = p._sources?.[c.key] || c.source;
      const srcObj = SOURCES[srcId] || m.srcObj;
      const srcName = srcObj?.name || '';
      const meta = getPlantValueMeta(p, c.key);
      let display;
      let title;
      let href = '';

      if (missing) {
        display = m.missingLabel;
        title = m.missingNote + (srcName ? ' · Quelle: ' + srcName : '');
        href = srcObj?.url || m.srcUrl;
      } else {
        display = escapeHtml(rawVal);
        title = 'Quelle: ' + srcName;
        if (meta) {
          const parts = [];
          const metaSource = meta.source ? (SOURCES[meta.source]?.name || meta.source) : '';
          if (metaSource) parts.push('Quelle: ' + metaSource);
          if (meta.page) parts.push('Seite ' + meta.page);
          if (meta.note) parts.push(meta.note);
          if (parts.length) title = parts.join(' · ');
          href = meta.url || (SOURCES[meta.source]?.url || '') || srcObj?.url || '';
          if (!href && typeof meta.source === 'string' && /^https?:\/\//i.test(meta.source)) href = meta.source;
          if (href && meta.page && !/#/.test(href)) href += '#page=' + encodeURIComponent(meta.page);
        } else {
          href = srcObj?.url || '';
        }
      }
      if (href && /^(https?:\/\/|\/|data\/)/i.test(href)) {
        display = `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${display}</a>`;
      }
      let evidence = '';
      if (meta) {
        evidence = meta.evidence || ((meta.url || meta.source) ? 'source' : 'manual');
        const evLabel = { source: 'Mit Quelle belegt', manual: 'Manueller Eintrag', uncertain: 'Unsicher' }[evidence] || '';
        if (evLabel) title += ' · ' + evLabel;
        if (!meta.url && !meta.source && evidence === 'manual') title += ' · keine Quelle hinterlegt';
      }
      const classes = [m.isSci ? 'scientific' : '', 'editable-cell', evidence ? 'ev-' + evidence : ''].filter(Boolean).join(' ');
      return `<td class="${classes}" data-code="${rowCode}" data-edv="${rowEdv}" data-cat="${m.key}" title="${escapeHtml(title)}">${display}</td>`;
    }).join('');
    return `<tr>${cells}</tr>`;
  }).join('');

  return `<table class="result-table">${headerRow}${bodyRows}</table>`;
}

function renderTablePager(total, usePaging, start, end) {
  const pager = document.getElementById('tablePager');
  if (!pager) return;
  if (total <= TABLE_PAGINATE_THRESHOLD) {
    pager.hidden = true;
    pager.innerHTML = '';
    return;
  }
  pager.hidden = false;
  const size = State.tablePageSize || 100;
  const totalPages = Math.max(1, Math.ceil(total / size));
  const sizes = [100, 250, 500].map(n =>
    `<option value="${n}"${n === size ? ' selected' : ''}>${n} pro Seite</option>`
  ).join('');
  if (usePaging) {
    pager.innerHTML = `
      <span class="pager-info">Zeige ${start + 1}–${end} von ${total} Pflanzen</span>
      <button type="button" data-page-action="prev" ${State.tablePage <= 1 ? 'disabled' : ''}>‹ Zurück</button>
      <span>Seite ${State.tablePage} / ${totalPages}</span>
      <button type="button" data-page-action="next" ${State.tablePage >= totalPages ? 'disabled' : ''}>Weiter ›</button>
      <select id="tablePageSize" title="Zeilen pro Seite">${sizes}</select>
      <span class="pager-spacer"></span>
      <button type="button" class="pager-all" data-page-action="all" title="Alle Zeilen auf einmal anzeigen (bei sehr großen Listen ggf. langsamer)">Alle ${total} anzeigen</button>`;
  } else {
    pager.innerHTML = `
      <span class="pager-info">Alle ${total} Pflanzen werden angezeigt</span>
      <span class="pager-spacer"></span>
      <button type="button" data-page-action="paginate">Seitenweise anzeigen</button>`;
  }
}

function renderTable() {
  const container = document.getElementById('tableContainer');
  const plants = getSelectedPlants();
  const cats = getEnabledOrderedCategories();

  if (plants.length === 0) {
    const pager = document.getElementById('tablePager');
    if (pager) { pager.hidden = true; pager.innerHTML = ''; }
    container.innerHTML = '<div class="empty-hint">Wähle Pflanzen aus, um die Tabelle zu sehen.</div>';
    return;
  }
  if (cats.length === 0) {
    const pager = document.getElementById('tablePager');
    if (pager) { pager.hidden = true; pager.innerHTML = ''; }
    container.innerHTML = '<div class="empty-hint">Wähle mindestens eine Kategorie/Spalte aus.</div>';
    return;
  }

  const total = plants.length;
  const usePaging = total > TABLE_PAGINATE_THRESHOLD && !State.tableShowAll;
  let displayPlants = plants;
  let start = 0;
  let end = total;
  if (total > TABLE_PAGINATE_THRESHOLD) {
    const size = State.tablePageSize || 100;
    const totalPages = Math.max(1, Math.ceil(total / size));
    if (State.tablePage > totalPages) State.tablePage = totalPages;
    if (State.tablePage < 1) State.tablePage = 1;
    if (usePaging) {
      start = (State.tablePage - 1) * size;
      end = Math.min(start + size, total);
      displayPlants = plants.slice(start, end);
    }
  }
  renderTablePager(total, usePaging, start, end);

  container.innerHTML = buildTableMarkup(displayPlants, cats);
  if (!usePaging && total > TABLE_PAGINATE_THRESHOLD) {
    const table = container.querySelector('table.result-table');
    if (table) table.classList.add('all-rows');
  }

  // Quelle-Legende aktualisieren
  renderSourceLegend();
}

function unwrapPlantValue(raw) {
  if (raw && typeof raw === 'object' && Object.prototype.hasOwnProperty.call(raw, 'value')) {
    return raw.value;
  }
  return raw;
}

function getBiotoptyp(plant) {
  if (!plant) return '';
  if (plant.edvCode) {
    const v = State.listBiotopMap['edv:' + String(plant.edvCode)];
    if (v) return v;
  }
  return State.listBiotopMap['code:' + String(plant.code || '').toLowerCase()] || '';
}

function getPlantValue(plant, key) {
  // Spezialfälle
  if (key === 'biotoptyp') {
    return getBiotoptyp(plant) || '—';
  }
  if (key === 'schutzStatusBL') {
    return formatSchutzStatusTable(plant.schutzStatus);
  }
  if (key === 'ffhPrioritaet') {
    return plant.ffhPrioritaet ? 'Ja' : '—';
  }
  if (key === 'quellen') {
    return getPlantSources(plant);
  }
  if (key === 'link') {
    if (plant.edvCode) {
      return `flora-austriaca.at/detail.php?edv_code=${plant.edvCode}`;
    }
    return '—';
  }
  if (key === 'roteListeAT') {
    return unwrapPlantValue(plant.roteListeAT) || '—';
  }
  // Rote Liste Bundesländer
  if (key.startsWith('roteListe') && key !== 'roteListeAT') {
    return unwrapPlantValue(plant[key]) || '—';
  }
  // Direkter Wert (ggf. Objekt {value, source, url, page, note})
  return unwrapPlantValue(plant[key]);
}

function getPlantValueMeta(plant, key) {
  const raw = plant ? plant[key] : null;
  if (raw && typeof raw === 'object' && Object.prototype.hasOwnProperty.call(raw, 'value')) {
    return raw;
  }
  return null;
}

function formatSchutzStatusTable(status) {
  if (!status) return '—';
  const entries = Object.entries(status).filter(([k, v]) => v);
  if (entries.length === 0) return '—';
  const legend = { tg: 'teilw.', vg: 'voll.', gg: 'gänz.' };
  return entries.map(([k, v]) => `${k}: ${legend[v] || v}`).join('; ');
}

function getPlantSources(plant) {
  if (!plant._sources) return '—';
  const srcSet = new Set(Object.values(plant._sources));
  return [...srcSet].map(id => SOURCES[id]?.name || id).join('; ');
}

function renderSourceLegend() {
  // Entferne alte Legende
  const old = document.getElementById('sourceLegend');
  if (old) old.remove();

  const cats = getEnabledOrderedCategories();
  const plants = getSelectedPlants();
  const usedSources = new Set();
  cats.forEach(c => usedSources.add(c.source));
  plants.forEach(p => {
    if (p._sources) {
      cats.forEach(c => {
        const srcId = p._sources[c.key];
        if (srcId) usedSources.add(srcId);
      });
    }
  });

  if (usedSources.size === 0) return;

  const legend = document.createElement('div');
  legend.id = 'sourceLegend';
  legend.className = 'source-legend';
  legend.innerHTML = '<b>Quellen:</b> ' + [...usedSources].map(id => {
    const s = SOURCES[id];
    if (!s) return id;
    return `<span title="${s.citation}">${s.name}</span>`;
  }).join(' | ');
  document.getElementById('tableContainer').appendChild(legend);
}

// --- Verlauf ---
function renderHistory() {
  const container = document.getElementById('historyList');
  if (State.history.length === 0) {
    container.innerHTML = '<div class="empty-hint" style="padding:8px">Noch keine Verlaufseinträge.</div>';
    return;
  }
  container.innerHTML = State.history.slice(0, 15).map((entry, i) => {
    const time = new Date(entry.time);
    const timeStr = time.toLocaleString('de-AT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    const count = entry.selection.length;
    const plants = entry.selection.map(code => {
      const p = getPlantByCode(code);
      return p ? p.scientificName : code;
    }).join(', ');
    return `
      <div class="history-item" data-idx="${i}">
        <div class="hist-time">${timeStr} · ${count} Pflanze${count !== 1 ? 'n' : ''}</div>
        <div class="hist-info">${plants || 'leere Auswahl'}</div>
      </div>
    `;
  }).join('');

  container.querySelectorAll('.history-item').forEach(el => {
    el.addEventListener('click', () => {
      const idx = parseInt(el.dataset.idx);
      restoreHistoryEntry(State.history[idx]);
    });
  });
}

// --- Profile ---
function saveProfile(name) {
  if (!name || !name.trim()) {
    alert('Bitte Profilnamen eingeben.');
    return;
  }
  name = name.trim();
  const enabledOrdered = State.categoryOrder.filter(k => State.enabledCategories.has(k));
  const labels = {};
  enabledOrdered.forEach(k => {
    const def = getCatDef(k);
    if (def) labels[k] = catLabel(def);
  });
  State.profiles[name] = {
    enabled: enabledOrdered,
    order: [...State.categoryOrder],
    labels,
    saved: new Date().toISOString()
  };
  saveProfiles();
  updateProfileDatalist();
  const profSel = document.getElementById('profileSelect');
  if (profSel) profSel.value = name;
  document.getElementById('profileInfo').textContent = `Profil "${name}" gespeichert (${enabledOrdered.length} Spalten).`;
  fetch('/api/profiles', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, columns: enabledOrdered, order: State.categoryOrder, labels }),
  })
    .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
    .then(({ ok, data }) => {
      if (!ok || !data.ok) throw new Error(data.error || 'Speichern fehlgeschlagen');
      return loadSharedState();
    })
    .catch(err => {
      document.getElementById('profileInfo').textContent = `Profil "${name}" nur lokal gespeichert (Server: ${err.message}).`;
    });
}

function loadProfile(name) {
  if (!name || !State.profiles[name]) {
    alert('Profil nicht gefunden: ' + name);
    return;
  }
  const prof = State.profiles[name];
  const cols = Array.isArray(prof.columns) ? prof.columns : (Array.isArray(prof.enabled) ? prof.enabled : []);
  State.profileLabels = { ...(prof.labels || {}) };
  State.enabledCategories = new Set(cols);
  const order = Array.isArray(prof.order) && prof.order.length ? prof.order : cols;
  State.categoryOrder = [...order];
  CATEGORIES.forEach(c => {
    if (!State.categoryOrder.includes(c.key)) State.categoryOrder.push(c.key);
  });
  saveCategoryState();
  renderCategoryList();
  renderTable();
  const profSel = document.getElementById('profileSelect');
  if (profSel) profSel.value = name;
  const desc = prof.description ? prof.description + ' · ' : '';
  document.getElementById('profileInfo').textContent = `${desc}${cols.length} Spalten aktiv.`;
}

function deleteProfile(name) {
  if (!name) {
    const sel = document.getElementById('profileSelect');
    name = sel ? sel.value : '';
  }
  if (!name || !State.profiles[name]) {
    showToast('Bitte zuerst ein Profil auswählen.', 'info');
    return;
  }
  if (!confirm(`Profil "${name}" wirklich löschen?`)) return;
  const sharedId = State.profiles[name].sharedId || name;
  delete State.profiles[name];
  saveProfiles();
  updateProfileDatalist();
  const sel = document.getElementById('profileSelect');
  if (sel) sel.value = '';
  fetch('/api/profiles/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: sharedId }),
  })
    .catch(() => {})
    .finally(() => loadSharedState().catch(() => {}));
  document.getElementById('profileInfo').textContent = `Profil "${name}" gelöscht.`;
}

function updateProfileDatalist() {
  const names = Object.keys(State.profiles).sort((a, b) => a.localeCompare(b, 'de'));
  const dl = document.getElementById('profileList');
  if (dl) dl.innerHTML = names.map(n => `<option value="${escapeHtml(n)}">`).join('');
  const sel = document.getElementById('profileSelect');
  if (sel) {
    const cur = sel.value;
    sel.innerHTML = '<option value="">— Profil wählen —</option>' +
      names.map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('');
    if (cur && names.includes(cur)) sel.value = cur;
  }
}

// ===== TABELLE KOPIEREN =====

/**
 * Kopiert die Tabelle als HTML in die Zwischenablage (für Word).
 * Word interpretiert kopiertes HTML als formatierte Tabelle.
 */
async function copyTableAsHTML() {
  const plants = getSelectedPlants();
  const cats = getEnabledOrderedCategories();
  if (plants.length === 0 || cats.length === 0) {
    alert('Keine Tabelle zum Kopieren vorhanden.');
    return;
  }
  try {
    // Immer ALLE ausgewählten Pflanzen kopieren (auch wenn die Tabelle seitenweise angezeigt wird)
    const fullTable = document.createElement('div');
    fullTable.innerHTML = buildTableMarkup(plants, cats);
    const table = fullTable.querySelector('table');
    const html = '<table border="1" cellspacing="0" cellpadding="4" style="border-collapse:collapse;">' + table.innerHTML + '</table>';

    const blobHtml = new Blob([html], { type: 'text/html' });
    const blobText = new Blob([tableToText()], { type: 'text/plain' });
    await navigator.clipboard.write([
      new ClipboardItem({
        'text/html': blobHtml,
        'text/plain': blobText,
      })
    ]);
    showCopyFeedback('Tabelle kopiert! In Word mit Strg+V einfügen.');
  } catch (err) {
    // Fallback: nur Text
    try {
      await navigator.clipboard.writeText(tableToText());
      showCopyFeedback('Tabelle als Text kopiert (Formatierung evtl. eingeschränkt).');
    } catch (err2) {
      alert('Kopieren fehlgeschlagen: ' + err2.message);
    }
  }
}

/**
 * Kopiert als Tab-getrennte Werte (TSV) - Alternative für Excel/Word
 */
async function copyTableAsTSV() {
  const tsv = tableToTSV();
  if (!tsv) {
    alert('Keine Daten zum Kopieren.');
    return;
  }
  try {
    await navigator.clipboard.writeText(tsv);
    showCopyFeedback('TSV kopiert! In Word/Excel einfügen mit Strg+V.');
  } catch (err) {
    alert('Kopieren fehlgeschlagen: ' + err.message);
  }
}

function tableToText() {
  const plants = getSelectedPlants();
  const cats = getEnabledOrderedCategories();
  if (plants.length === 0 || cats.length === 0) return '';

  const headers = cats.map(c => c.label);
  const rows = plants.map(p => cats.map(c => {
    let v = getPlantValue(p, c.key);
    if (v === null || v === undefined) v = '';
    return String(v).replace(/\n/g, ' ');
  }));

  return [headers, ...rows].map(r => r.join('\t')).join('\n');
}

function tableToTSV() {
  return tableToText();
}

function showCopyFeedback(msg) {
  const btn = document.getElementById('btnCopyTable');
  const original = btn.textContent;
  btn.textContent = '✓ Kopiert!';
  btn.style.background = '#43a047';
  btn.style.color = '#fff';
  setTimeout(() => {
    btn.textContent = original;
    btn.style.background = '';
    btn.style.color = '';
  }, 2000);
  // Auch kurze Toast-Message
  console.log(msg);
}

// ===== CSV EXPORT =====
function exportCSV() {
  const plants = getSelectedPlants();
  const cats = getEnabledOrderedCategories();
  if (plants.length === 0) {
    showToast('Keine Daten zum Exportieren – bitte zuerst Pflanzen auswählen.', 'info');
    return;
  }
  const headers = cats.map(c => `"${c.label}"`);
  const rows = plants.map(p => cats.map(c => {
    let v = getPlantValue(p, c.key);
    if (v === null || v === undefined) v = '';
    return `"${String(v).replace(/"/g, '""')}"`;
  }));
  const csv = [headers, ...rows].map(r => r.join(';')).join('\n');
  const bom = '\uFEFF'; // BOM für Excel UTF-8
  const blob = new Blob([bom + csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `pflanzen_tabelle_${new Date().toISOString().slice(0,10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

// ===== EXCEL EXPORT =====
function exportExcel() {
  const plants = getSelectedPlants();
  const cats = getEnabledOrderedCategories();
  if (plants.length === 0) {
    showToast('Keine Daten zum Exportieren – bitte zuerst Pflanzen auswählen.', 'info');
    return;
  }
  const labels = {};
  cats.forEach(c => { labels[c.key] = catLabel(c); });
  const payload = {
    codes: plants.map(p => p.edvCode || p.code),
    columns: cats.map(c => c.key),
    column_labels: labels,
    filename: `pflanzen_tabelle_${new Date().toISOString().slice(0, 10)}.xlsx`,
  };
  if (State.activeListId) payload.list = State.activeListId;
  fetch('/api/export', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
    .then(async r => {
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new Error(d.error || 'Export fehlgeschlagen');
      }
      return r.blob();
    })
    .then(blob => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = payload.filename;
      a.click();
      URL.revokeObjectURL(url);
    })
    .catch(err => showToast('Excel-Export fehlgeschlagen: ' + err.message, 'err', 5000));
}

// ===== IMPORT / EXPORT DATENBANK =====
function exportDatabase() {
  const blob = new Blob([JSON.stringify(State.plants, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `pflanzendatenbank_${new Date().toISOString().slice(0,10)}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function importDatabase(file) {
  const reader = new FileReader();
  reader.onload = (e) => {
    try {
      const data = JSON.parse(e.target.result);
      if (!Array.isArray(data)) {
        alert('Ungültiges Format: Erwartet wird ein JSON-Array von Pflanzen.');
        return;
      }
      // Validierung: code muss vorhanden sein
      const valid = data.filter(p => p && p.code && p.scientificName);
      if (valid.length === 0) {
        alert('Keine gültigen Pflanzen gefunden. Jede Pflanze braucht mind. "code" und "scientificName".');
        return;
      }
      if (valid.length < data.length) {
        console.warn(`${data.length - valid.length} Einträge übersprungen (ungültig).`);
      }
      // Merge: gleiche Pflanze = gleicher edvCode (eindeutig); code allein ist
      // nicht eindeutig (mehrere Arten/Unterarten teilen sich einen 6-Buchstaben-Code).
      const existing = new Map(State.plants.map(p => [plantMergeKey(p), p]));
      const delta = loadStoredImports();
      for (const np of valid) {
        const key = plantMergeKey(np);
        existing.set(key, { ...existing.get(key), ...np });
        // Nur die importierten Pflanzen als Delta speichern (nicht die 31 MB Gesamt-DB)
        delta.set(key, np);
      }
      State.plants = [...existing.values()];
      const persisted = saveStoredImports(delta);
      updatePlantCount();
      renderSearchResults(document.getElementById('searchInput').value);
      renderSelection();
      renderTable();
      let msg = `${valid.length} Pflanzen importiert. Datenbank hat jetzt ${State.plants.length} Pflanzen.`;
      if (!persisted) {
        msg += '\n\nHinweis: Speicher voll – Änderungen bleiben nur für diese Sitzung erhalten.';
      }
      alert(msg);
    } catch (err) {
      alert('Import fehlgeschlagen: ' + err.message);
    }
  };
  reader.readAsText(file);
}

/**
 * Eindeutiger Schlüssel für den Import-Merge: edvCode, sonst code + Name.
 * (Der 6-Buchstaben-Code ist nicht eindeutig – 10.230 Pflanzen teilen sich 7.641 Codes.)
 */
function plantMergeKey(p) {
  if (p && p.edvCode) return 'edv:' + String(p.edvCode);
  return 'code:' + String(p && p.code) + '|' + String(p && p.scientificName);
}

// ===== LISTE LADEN (gemeinsam / KI) =====
/**
 * Lädt die in der Auswahlbox gewählte Liste aus data/shared_state.json
 * (bzw. für die Standardliste 'ki' fallback auf data/ki_liste.json)
 * und übernimmt die Pflanzen als Auswahl.
 */
function loadListById(listId, silent) {
  listId = listId || State.activeListId || 'ki';
  fetch('data/shared_state.json', { cache: 'no-cache' })
    .then(r => (r.ok ? r.json() : null))
    .then(state => {
      if (state) applySharedState(state);
      const lst = state && state.lists && state.lists[listId];
      if (lst && Array.isArray(lst.items)) {
        return { items: lst.items, updatedAt: lst.updatedAt, name: lst.name || listId };
      }
      if (listId === 'ki') {
        return fetch('data/ki_liste.json', { cache: 'no-cache' })
          .then(r => {
            if (r.status === 404) {
              const err = new Error('noch keine Liste vorhanden');
              err.noFile = true;
              throw err;
            }
            if (!r.ok) throw new Error('ki_liste.json konnte nicht geladen werden');
            return r.json();
          })
          .then(data => ({
            items: Array.isArray(data) ? data : (data && Array.isArray(data.items) ? data.items : []),
            updatedAt: data && data.updatedAt,
            name: 'Standardliste',
          }));
      }
      throw new Error('Liste nicht gefunden: ' + listId);
    })
    .then(data => {
      const rawItems = data.items;
      State.activeListId = listId;
      State.listBiotopMap = {};
      for (const item of rawItems) {
        if (!item || !item.biotoptyp) continue;
        if (item.edvCode) State.listBiotopMap['edv:' + String(item.edvCode)] = item.biotoptyp;
        if (item.code) State.listBiotopMap['code:' + String(item.code).toLowerCase()] = item.biotoptyp;
      }
      const byEdv = new Map();
      const byCode = new Map();
      for (const p of State.plants) {
        if (p.edvCode) byEdv.set(String(p.edvCode), p);
        if (p.code) {
          if (!byCode.has(p.code.toLowerCase())) byCode.set(p.code.toLowerCase(), []);
          byCode.get(p.code.toLowerCase()).push(p);
        }
      }
      const codes = [];
      const seenCodes = new Set();
      const missing = [];
      for (const item of rawItems) {
        let plant = null;
        if (item && item.edvCode && byEdv.has(String(item.edvCode))) {
          plant = byEdv.get(String(item.edvCode));
        } else if (item && item.code && byCode.has(String(item.code).toLowerCase())) {
          plant = byCode.get(String(item.code).toLowerCase())[0];
        }
        if (!plant) {
          missing.push(item && (item.scientificName || item.code) || '?');
          continue;
        }
        if (!seenCodes.has(plant.code)) {
          seenCodes.add(plant.code);
          codes.push(plant.code);
        }
      }
      State.selection = codes;
      State.tablePage = 1;
      State.tableShowAll = false;
      State.showAllSelectionChips = false;
      updateListSelect();
      addHistoryEntry();
      renderSelection();
      renderTable();
      updateSearchResultsHighlight();
      const updated = data.updatedAt ? ' (Stand: ' + formatDateTime(data.updatedAt) + ')' : '';
      let msg = `${codes.length} Pflanzen aus Liste "${data.name}" geladen${updated}.`;
      if (missing.length > 0) {
        msg += `\nNicht gefunden (${missing.length}): ${missing.slice(0, 10).join(', ')}`;
      }
      if (!silent) showToast(msg, missing.length > 0 ? 'info' : 'ok', 4000);
    })
    .catch(err => {
      if (err.noFile) {
        showToast('Es gibt noch keine Pflanzenliste. Bitte zuerst eine Liste anlegen oder Pflanzen auswählen und speichern.', 'info', 5000);
        return;
      }
      showToast('Liste konnte nicht geladen werden: ' + err.message, 'err', 5000);
    });
}

function loadKiList(silent) {
  return loadListById(State.activeListId || 'ki', silent);
}

function formatDateTime(iso) {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  return d.toLocaleString('de-AT', {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit'
  });
}

// ===== EVENT LISTENERS =====
function setupEventListeners() {
  // Suche
  const searchInput = document.getElementById('searchInput');
  let debounceTimer;
  searchInput.addEventListener('input', () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => renderSearchResults(searchInput.value), 200);
  });
  searchInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      // Bei genau einem Ergebnis: direkt hinzufügen
      const results = searchPlants(searchInput.value);
      if (results.length === 1) {
        addToSelection(results[0].code);
        searchInput.value = '';
        renderSearchResults('');
      }
    }
  });

  document.getElementById('btnClearSearch').addEventListener('click', () => {
    searchInput.value = '';
    renderSearchResults('');
    searchInput.focus();
  });

  // Auswahl leeren
  document.getElementById('btnClearSelection').addEventListener('click', clearSelection);

  // Event-Delegation: ein Listener für alle Einträge statt einer pro Zeile
  document.getElementById('selectionList').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-code]');
    if (btn) removeFromSelection(btn.dataset.code);
  });
  document.getElementById('searchResults').addEventListener('click', (e) => {
    const item = e.target.closest('.result-item');
    if (!item) return;
    const code = item.dataset.code;
    if (State.selection.includes(code)) removeFromSelection(code);
    else addToSelection(code);
  });

  // Kategorien: Alle / Keine
  document.getElementById('btnAllCategories').addEventListener('click', () => {
    State.enabledCategories = new Set(CATEGORIES.map(c => c.key));
    saveCategoryState();
    renderCategoryList();
    renderTable();
  });
  document.getElementById('btnNoCategories').addEventListener('click', () => {
    State.enabledCategories = new Set();
    saveCategoryState();
    renderCategoryList();
    renderTable();
  });
  document.getElementById('btnShowHiddenCategories').addEventListener('click', showHiddenCategories);

  // Kategorie-Suche
  document.getElementById('categorySearch').addEventListener('input', () => {
    renderCategoryList();
  });

  // Tabelle kopieren
  document.getElementById('btnCopyTable').addEventListener('click', copyTableAsHTML);
  document.getElementById('btnCopyTsv').addEventListener('click', copyTableAsTSV);

  // CSV Export
  document.getElementById('btnExportCsv').addEventListener('click', exportCSV);

  // Excel Export
  const btnExcel = document.getElementById('btnExportExcel');
  if (btnExcel) btnExcel.addEventListener('click', exportExcel);

  // Tabellen-Paginierung (große Listen)
  const pager = document.getElementById('tablePager');
  if (pager) {
    pager.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-page-action]');
      if (!btn) return;
      const action = btn.dataset.pageAction;
      if (action === 'prev') State.tablePage = Math.max(1, State.tablePage - 1);
      else if (action === 'next') State.tablePage += 1;
      else if (action === 'all') State.tableShowAll = true;
      else if (action === 'paginate') State.tableShowAll = false;
      renderTable();
      const tc = document.getElementById('tableContainer');
      if (tc) tc.scrollTop = 0;
    });
    pager.addEventListener('change', (e) => {
      if (e.target && e.target.id === 'tablePageSize') {
        State.tablePageSize = Number(e.target.value) || 100;
        State.tablePage = 1;
        renderTable();
        const tc = document.getElementById('tableContainer');
        if (tc) tc.scrollTop = 0;
      }
    });
  }

  // Profile
  document.getElementById('btnSaveProfile').addEventListener('click', () => {
    saveProfile(document.getElementById('profileName').value);
  });
  const profileSelect = document.getElementById('profileSelect');
  if (profileSelect) {
    profileSelect.addEventListener('change', () => {
      if (profileSelect.value) loadProfile(profileSelect.value);
    });
  }
  const btnLoadProfile = document.getElementById('btnLoadProfile');
  if (btnLoadProfile) {
    btnLoadProfile.addEventListener('click', () => {
      const val = profileSelect && profileSelect.value ? profileSelect.value : document.getElementById('profileName').value;
      loadProfile(val);
    });
  }
  document.getElementById('btnDeleteProfile').addEventListener('click', () => {
    const val = (profileSelect && profileSelect.value) || document.getElementById('profileName').value;
    deleteProfile(val);
  });

  // Liste öffnen / verwalten
  setupListOpening();

  // Import / Export
  document.getElementById('btnExport').addEventListener('click', exportDatabase);
  document.getElementById('btnImport').addEventListener('click', () => {
    document.getElementById('fileInput').click();
  });
  document.getElementById('fileInput').addEventListener('change', (e) => {
    if (e.target.files[0]) importDatabase(e.target.files[0]);
    e.target.value = ''; // Reset für erneuten Import
  });

  // Problemmeldung
  setupProblemReporting();

  // Liste speichern / löschen
  setupListSaving();

  // Liste prüfen / bearbeiten
  setupListEditing();

  // Neue Pflanze hinzufügen
  setupPlantAdding();

  // Tabellenzellen bearbeiten
  setupCellEditing();

  // Tastaturkürzel
  document.addEventListener('keydown', (e) => {
    // Strg+C im Tabellenbereich: Tabelle kopieren (wenn nichts selektiert)
    if ((e.ctrlKey || e.metaKey) && e.key === 'Shift+C') {
      e.preventDefault();
      copyTableAsHTML();
    }
  });
}

// ===== LISTE SPEICHERN / LÖSCHEN =====
function setupListSaving() {
  const btnSave = document.getElementById('btnSaveList');
  const modal = document.getElementById('saveListModal');
  const nameInput = document.getElementById('saveListName');
  const descInput = document.getElementById('saveListDescription');
  const modeSel = document.getElementById('saveListMode');
  const overwrite = document.getElementById('saveListOverwrite');
  const status = document.getElementById('saveListStatus');
  const countHint = document.getElementById('saveListCountHint');
  const matchHint = document.getElementById('saveListMatchHint');
  const nameList = document.getElementById('saveListNameList');
  const submitBtn = document.getElementById('btnSaveListSubmit');
  const cancelBtn = document.getElementById('btnSaveListCancel');
  const closeBtn = document.getElementById('btnSaveListClose');
  if (!btnSave || !modal || !nameInput || !status || !submitBtn || !cancelBtn) return;

  const findExistingList = (name) => {
    const q = String(name || '').trim().toLowerCase();
    if (!q) return null;
    return (State.lists || []).find(l => l.id !== 'ki' && String(l.name || '').trim().toLowerCase() === q) || null;
  };

  const updateMatch = () => {
    const existing = findExistingList(nameInput.value);
    if (overwrite) overwrite.checked = !!existing;
    if (existing) {
      if (descInput && !descInput.value && existing.description) descInput.value = existing.description;
      if (modeSel && existing.mode) modeSel.value = existing.mode;
      if (matchHint) matchHint.textContent = `Bestehende Liste „${existing.name}“ wird überschrieben (${existing.count} Pflanze${existing.count !== 1 ? 'n' : ''}).`;
      if (submitBtn) submitBtn.textContent = 'Überschreiben';
    } else {
      if (matchHint) matchHint.textContent = nameInput.value.trim() ? 'Neue Liste wird angelegt.' : '';
      if (submitBtn) submitBtn.textContent = 'Speichern';
    }
  };

  const open = () => {
    modal.hidden = false;
    status.textContent = '';
    status.className = 'problem-status';
    nameInput.value = '';
    if (descInput) descInput.value = '';
    if (modeSel) modeSel.value = 'manual';
    if (overwrite) overwrite.checked = false;
    if (nameList) {
      nameList.innerHTML = (State.lists || [])
        .map(l => `<option value="${escapeHtml(l.name)}"></option>`).join('');
    }
    if (matchHint) matchHint.textContent = '';
    if (submitBtn) submitBtn.textContent = 'Speichern';
    if (countHint) {
      countHint.textContent = State.selection.length > 0
        ? `${State.selection.length} ausgewählte Pflanze${State.selection.length !== 1 ? 'n' : ''} werden gespeichert.`
        : 'Aktuell sind keine Pflanzen ausgewählt – du kannst trotzdem eine (leere) Liste anlegen.';
    }
    // Wenn eine Liste geöffnet ist: Änderungen standardmäßig in genau diese Liste speichern
    const active = (State.lists || []).find(l => l.id === State.activeListId);
    if (active) {
      nameInput.value = active.name;
      if (descInput) descInput.value = active.description || '';
      if (modeSel) modeSel.value = active.mode || 'manual';
      updateMatch();
      nameInput.select();
    } else {
      nameInput.focus();
    }
  };
  nameInput.addEventListener('input', updateMatch);
  nameInput.addEventListener('change', updateMatch);
  const close = () => { modal.hidden = true; };

  btnSave.addEventListener('click', open);
  cancelBtn.addEventListener('click', close);
  if (closeBtn) closeBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.hidden) close();
  });

  submitBtn.addEventListener('click', () => {
    const name = nameInput.value.trim();
    if (!name) {
      status.textContent = 'Bitte gib einen Listennamen ein.';
      status.className = 'problem-status err';
      nameInput.focus();
      return;
    }
    const items = getSelectedPlants().map(p => {
      const item = {
        code: p.code, edvCode: p.edvCode, scientificName: p.scientificName, germanName: p.germanName,
      };
      const bio = getBiotoptyp(p);
      if (bio) item.biotoptyp = bio;
      return item;
    });
    const existing = findExistingList(name);
    const payload = {
      name,
      description: descInput ? descInput.value.trim() : '',
      mode: modeSel ? modeSel.value : 'manual',
      overwrite: overwrite ? overwrite.checked : false,
      items,
    };
    if (existing) payload.id = existing.id;
    submitBtn.disabled = true;
    status.textContent = 'Wird gespeichert …';
    status.className = 'problem-status';
    fetch('/api/lists', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
      .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
      .then(({ ok, data }) => {
        if (!ok || !data.ok) throw new Error(data.error || 'Speichern fehlgeschlagen');
        status.textContent = `Liste „${data.name}“ ${data.status === 'updated' ? 'aktualisiert' : 'gespeichert'} (${data.count} Pflanzen).`;
        status.className = 'problem-status ok';
        return loadSharedState().then(() => {
          State.activeListId = data.id;
          updateListSelect();
          if (State.renderListOpenModal) State.renderListOpenModal();
          if (data.mode === 'manual') return loadListById(data.id, true);
        }).then(() => {
          setTimeout(close, 1200);
        });
      })
      .catch(err => {
        status.textContent = 'Fehler: ' + err.message;
        status.className = 'problem-status err';
      })
      .finally(() => { submitBtn.disabled = false; });
  });

}

// ===== LISTE ÖFFNEN / VERWALTEN =====
function setupListOpening() {
  const modal = document.getElementById('listOpenModal');
  if (!modal) return;
  const itemsEl = document.getElementById('listOpenItems');
  const statusEl = document.getElementById('listOpenStatus');
  const openBtn = document.getElementById('btnOpenList');
  const closeBtn = document.getElementById('btnListOpenClose');
  const doneBtn = document.getElementById('btnListOpenDone');
  const saveCurrentBtn = document.getElementById('btnListOpenSaveCurrent');
  if (!itemsEl || !statusEl) return;

  const setStatus = (msg, cls) => {
    statusEl.textContent = msg || '';
    statusEl.className = 'problem-status' + (cls ? ' ' + cls : '');
  };

  const render = () => {
    const lists = State.lists || [];
    if (lists.length === 0) {
      itemsEl.innerHTML = '<div class="empty-hint">Noch keine Listen vorhanden. Wähle Pflanzen aus und speichere sie als Liste.</div>';
      return;
    }
    itemsEl.innerHTML = lists.map(l => {
      const active = l.id === State.activeListId;
      const meta = [];
      if (l.mode === 'all') meta.push('alle Pflanzen (automatisch)');
      else meta.push(`${l.count} Pflanze${l.count !== 1 ? 'n' : ''}`);
      if (l.updatedAt) meta.push('Stand: ' + formatDateTime(l.updatedAt));
      const desc = l.description ? `<div class="lo-desc">${escapeHtml(l.description)}</div>` : '';
      const delBtn = `<button type="button" class="lo-delete" data-action="delete" data-id="${escapeHtml(l.id)}" title="Liste löschen" aria-label="Liste löschen"><svg class="icon"><use href="#i-trash"></use></svg></button>`;
      return `
        <div class="list-open-row${active ? ' active' : ''}" data-id="${escapeHtml(l.id)}">
          <div class="lo-info">
            <div class="lo-name">${escapeHtml(l.name)}${active ? ' <span class="lo-badge">Aktiv</span>' : ''}</div>
            <div class="lo-meta">${escapeHtml(meta.join(' · '))}</div>
            ${desc}
          </div>
          <div class="lo-actions">
            <button type="button" class="lo-open" data-action="open" data-id="${escapeHtml(l.id)}" title="Liste in die Auswahl laden"><svg class="icon"><use href="#i-spark"></use></svg>Öffnen</button>
            <button type="button" data-action="edit" data-id="${escapeHtml(l.id)}" title="Pflanzen prüfen, Biotoptyp zuordnen"><svg class="icon"><use href="#i-edit"></use></svg>Prüfen</button>
            ${delBtn}
          </div>
        </div>`;
    }).join('');
  };
  State.renderListOpenModal = render;

  const close = () => { modal.hidden = true; };
  const open = () => {
    setStatus('');
    render();
    modal.hidden = false;
  };

  if (openBtn) openBtn.addEventListener('click', () => open());
  if (closeBtn) closeBtn.addEventListener('click', close);
  if (doneBtn) doneBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !modal.hidden) close(); });

  if (saveCurrentBtn) {
    saveCurrentBtn.addEventListener('click', () => {
      close();
      const btnSave = document.getElementById('btnSaveList');
      if (btnSave) btnSave.click();
    });
  }

  itemsEl.addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-action]');
    if (!btn) return;
    const id = btn.dataset.id;
    const action = btn.dataset.action;
    const entry = (State.lists || []).find(l => l.id === id);
    const label = entry ? entry.name : id;
    if (action === 'open') {
      close();
      loadListById(id);
    } else if (action === 'edit') {
      close();
      if (State.openListEdit) State.openListEdit(id);
    } else if (action === 'delete') {
      if (!confirm(`Liste „${label}“ wirklich löschen?`)) return;
      setStatus('Wird gelöscht …');
      fetch('/api/lists/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id, confirm: true }),
      })
        .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
        .then(({ ok, data }) => {
          if (!ok || !data.ok) throw new Error(data.error || 'Löschen fehlgeschlagen');
          return loadSharedState().then(() => {
            if (State.activeListId === id) State.activeListId = null;
            updateListSelect();
            render();
            setStatus(`Liste „${label}“ gelöscht.`, 'ok');
            showToast(`Liste „${label}“ wurde gelöscht.`, 'ok');
          });
        })
        .catch(err => setStatus('Fehler: ' + err.message, 'err'));
    }
  });
}

// ===== NEUE PFLANZE HINZUFÜGEN =====
function openPlantModal(prefillName) {
  const modal = document.getElementById('plantModal');
  if (!modal) return;
  const fields = ['plantScientificName','plantGermanName','plantFamily','plantGenus','plantAuthor','plantCode','plantEdvCode','plantSynonyms'];
  fields.forEach(id => { const el = document.getElementById(id); if (el) el.value = ''; });
  const nameEl = document.getElementById('plantScientificName');
  if (nameEl && prefillName) nameEl.value = prefillName;
  const status = document.getElementById('plantStatus');
  if (status) { status.textContent = ''; status.className = 'problem-status'; }
  modal.hidden = false;
  if (nameEl) { nameEl.focus(); nameEl.select(); }
}

function setupPlantAdding() {
  const modal = document.getElementById('plantModal');
  if (!modal) return;
  const btnOpen = document.getElementById('btnAddPlant');
  const closeBtn = document.getElementById('btnPlantClose');
  const cancelBtn = document.getElementById('btnPlantCancel');
  const submitBtn = document.getElementById('btnPlantSubmit');
  const status = document.getElementById('plantStatus');
  const close = () => { modal.hidden = true; };

  if (btnOpen) btnOpen.addEventListener('click', () => openPlantModal(''));
  if (closeBtn) closeBtn.addEventListener('click', close);
  if (cancelBtn) cancelBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.hidden) close();
  });

  if (!submitBtn) return;
  submitBtn.addEventListener('click', () => {
    const get = id => (document.getElementById(id)?.value || '').trim();
    const plant = {
      scientificName: get('plantScientificName'),
      germanName: get('plantGermanName'),
      family: get('plantFamily'),
      genus: get('plantGenus'),
      author: get('plantAuthor'),
      code: get('plantCode'),
      edvCode: get('plantEdvCode'),
      synonyms: get('plantSynonyms'),
    };
    Object.keys(plant).forEach(k => { if (!plant[k]) delete plant[k]; });
    if (!plant.scientificName) {
      status.textContent = 'Bitte gib mindestens den wissenschaftlichen Namen ein.';
      status.className = 'problem-status err';
      return;
    }
    submitBtn.disabled = true;
    status.textContent = 'Wird hinzugefügt …';
    status.className = 'problem-status';
    fetch('/api/plants', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ plants: [plant] }),
    })
      .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
      .then(({ ok, data }) => {
        if (!ok || !data.ok) throw new Error(data.error || 'Hinzufügen fehlgeschlagen');
        const added = (data.added && data.added[0]) || (data.updated && data.updated[0]) || {};
        status.textContent = `Pflanze „${added.scientificName || plant.scientificName}“ wurde hinzugefügt (Code: ${added.code || '—'}).`;
        status.className = 'problem-status ok';
        return loadSharedState().then(() => {
          updatePlantCount();
          const found = State.plants.find(p => String(p.edvCode) === String(added.edvCode));
          if (found) {
            addToSelection(found.code);
            const input = document.getElementById('searchInput');
            if (input) input.value = found.scientificName;
            renderSearchResults(found.scientificName);
          } else {
            renderSearchResults(document.getElementById('searchInput')?.value || '');
          }
          setTimeout(close, 1200);
        });
      })
      .catch(err => {
        status.textContent = 'Fehler: ' + err.message;
        status.className = 'problem-status err';
      })
      .finally(() => { submitBtn.disabled = false; });
  });
}

// ===== LISTE PRÜFEN / BEARBEITEN =====
function setupListEditing() {
  const modal = document.getElementById('listEditModal');
  if (!modal) return;
  const itemsEl = document.getElementById('listEditItems');
  const statusEl = document.getElementById('listEditStatus');
  const hintEl = document.getElementById('listEditHint');
  const searchEl = document.getElementById('listEditSearch');
  const biotopEl = document.getElementById('listEditBiotop');
  const resultsEl = document.getElementById('listEditSearchResults');
  const closeBtn = document.getElementById('btnListEditClose');
  const doneBtn = document.getElementById('btnListEditDone');
  const openBtn = document.getElementById('btnEditList');
  if (!itemsEl || !statusEl || !searchEl || !resultsEl) return;

  const setStatus = (msg, cls) => {
    statusEl.textContent = msg || '';
    statusEl.className = 'problem-status' + (cls ? ' ' + cls : '');
  };
  const close = () => { modal.hidden = true; State.listEdit.replaceIndex = null; resultsEl.innerHTML = ''; };

  const refreshMain = () => {
    const id = State.listEdit.listId;
    return loadSharedState()
      .then(() => {
        if (State.activeListId === id) {
          return loadListById(id, true);
        }
      })
      .catch(() => {});
  };

  const postItem = (payload) => fetch(`/api/lists/${encodeURIComponent(State.listEdit.listId)}/items`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
    .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
    .then(({ ok, data }) => {
      if (!ok || !data.ok) throw new Error(data.error || 'Änderung fehlgeschlagen');
      return data;
    });

  const renderItems = () => {
    const items = State.listEdit.items || [];
    if (items.length === 0) {
      itemsEl.innerHTML = '<div class="empty-hint">Diese Liste ist leer. Suche oben nach Pflanzen, um sie hinzuzufügen.</div>';
      return;
    }
    const groups = new Map();
    items.forEach((it, idx) => {
      const b = it.biotoptyp || 'Ohne Biotoptyp';
      if (!groups.has(b)) groups.set(b, []);
      groups.get(b).push({ it, idx });
    });
    const html = [];
    for (const [b, rows] of groups.entries()) {
      html.push(`<div class="list-edit-group-title">${escapeHtml(b)} (${rows.length})</div>`);
      for (const { it, idx } of rows) {
        const raw = it.rawName && it.rawName !== it.scientificName
          ? `<span class="raw">Notiz: ${escapeHtml(it.rawName)}</span>` : '';
        html.push(`
          <div class="list-edit-row${State.listEdit.replaceIndex === idx ? ' replacing' : ''}" data-index="${idx}">
            <div>
              ${raw}
              <span class="sci">${escapeHtml(it.scientificName || '?')}</span>
              <span class="ger">${escapeHtml(it.germanName || '')}${it.code ? ' · ' + escapeHtml(it.code) : ''}</span>
            </div>
            <input type="text" class="edit-biotop" list="biotoptypList" value="${escapeHtml(it.biotoptyp || '')}" placeholder="Biotoptyp …" title="Biotoptyp">
            <div class="ger">${it.edvCode ? 'EDV ' + escapeHtml(String(it.edvCode)) : ''}</div>
            <div class="actions">
              <button type="button" class="btn-replace" title="Pflanze durch Suchergebnis ersetzen">Ändern</button>
              <button type="button" class="btn-remove" title="Eintrag entfernen">Entfernen</button>
            </div>
          </div>`);
      }
    }
    itemsEl.innerHTML = html.join('');
  };

  const loadList = () => fetch(`/api/lists/${encodeURIComponent(State.listEdit.listId)}`, { cache: 'no-store' })
    .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
    .then(({ ok, data }) => {
      if (!ok || !data.ok) throw new Error(data.error || 'Liste konnte nicht geladen werden');
      State.listEdit.items = data.items || [];
      const title = document.getElementById('listEditTitle');
      if (title) title.textContent = `Liste prüfen & bearbeiten: ${data.name || State.listEdit.listId}`;
      if (hintEl) hintEl.textContent = `${State.listEdit.items.length} Einträge · Änderungen gelten für alle Nutzer.`;
      const dl = document.getElementById('biotoptypList');
      if (dl) {
        const vals = [...new Set(State.listEdit.items.map(i => i.biotoptyp).filter(Boolean))]
          .sort((a, b) => a.localeCompare(b, 'de'));
        dl.innerHTML = vals.map(v => `<option value="${escapeHtml(v)}">`).join('');
      }
      renderItems();
    })
    .catch(err => setStatus('Fehler: ' + err.message, 'err'));

  const open = (listIdArg) => {
    const listId = typeof listIdArg === 'string' && listIdArg ? listIdArg : (State.activeListId || 'ki');
    State.listEdit = { listId, items: [], replaceIndex: null };
    searchEl.value = '';
    biotopEl.value = '';
    resultsEl.innerHTML = '';
    setStatus('');
    modal.hidden = false;
    loadList();
    searchEl.focus();
  };

  State.openListEdit = open;
  if (openBtn) openBtn.addEventListener('click', () => open());
  if (closeBtn) closeBtn.addEventListener('click', close);
  if (doneBtn) doneBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !modal.hidden) close(); });

  // Biotoptyp ändern
  itemsEl.addEventListener('change', (e) => {
    const input = e.target.closest('.edit-biotop');
    if (!input) return;
    const row = input.closest('.list-edit-row');
    const idx = Number(row?.dataset.index);
    const item = State.listEdit.items[idx];
    if (!item) return;
    setStatus('Speichere Biotoptyp …');
    postItem({ code: item.code, edvCode: item.edvCode, biotoptyp: input.value.trim() })
      .then(() => loadList())
      .then(() => refreshMain())
      .then(() => setStatus('Biotoptyp gespeichert.', 'ok'))
      .catch(err => setStatus('Fehler: ' + err.message, 'err'));
  });

  // Eintrag entfernen / ersetzen
  itemsEl.addEventListener('click', (e) => {
    const row = e.target.closest('.list-edit-row');
    if (!row) return;
    const idx = Number(row.dataset.index);
    const item = State.listEdit.items[idx];
    if (!item) return;
    if (e.target.closest('.btn-remove')) {
      setStatus('Entferne Eintrag …');
      postItem({ code: item.code, edvCode: item.edvCode, remove: true })
        .then(() => loadList())
        .then(() => refreshMain())
        .then(() => setStatus('Eintrag entfernt.', 'ok'))
        .catch(err => setStatus('Fehler: ' + err.message, 'err'));
    } else if (e.target.closest('.btn-replace')) {
      State.listEdit.replaceIndex = idx;
      renderItems();
      searchEl.value = '';
      searchEl.placeholder = `Ersetze „${item.scientificName}“ – neuen Namen/Code eingeben …`;
      searchEl.focus();
      resultsEl.innerHTML = '';
      setStatus(`Wähle ein Suchergebnis, um „${item.scientificName}“ zu ersetzen.`, '');
    }
  });

  // Suche: hinzufügen oder ersetzen
  let searchTimer;
  const renderResults = () => {
    const q = searchEl.value.trim();
    if (!q) { resultsEl.innerHTML = ''; return; }
    const results = searchPlants(q).slice(0, 8);
    if (results.length === 0) {
      resultsEl.innerHTML = '<div class="empty-hint">Keine Treffer. Pflanze ggf. über „Neue Pflanze hinzufügen“ anlegen.</div>';
      return;
    }
    resultsEl.innerHTML = results.map(p => `
      <button type="button" class="list-edit-result" data-code="${escapeHtml(p.code || '')}" data-edv="${escapeHtml(p.edvCode || '')}">
        <span><b>${escapeHtml(p.scientificName)}</b> <span class="meta">${escapeHtml(p.germanName || '')}</span></span>
        <span class="meta">${escapeHtml(p.code || '')}${p.edvCode ? ' · ' + escapeHtml(String(p.edvCode)) : ''}</span>
      </button>`).join('');
  };
  searchEl.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(renderResults, 180);
  });
  resultsEl.addEventListener('click', (e) => {
    const btn = e.target.closest('.list-edit-result');
    if (!btn) return;
    const ident = btn.dataset.edv || btn.dataset.code;
    const replaceIdx = State.listEdit.replaceIndex;
    let payload;
    if (replaceIdx !== null && State.listEdit.items[replaceIdx]) {
      const it = State.listEdit.items[replaceIdx];
      payload = { code: it.code, edvCode: it.edvCode, new_code: ident };
    } else {
      payload = { add: true, identifier: ident, biotoptyp: biotopEl.value.trim() };
    }
    setStatus('Speichere …');
    postItem(payload)
      .then(() => {
        State.listEdit.replaceIndex = null;
        searchEl.value = '';
        searchEl.placeholder = 'Name oder Code eingeben …';
        resultsEl.innerHTML = '';
        return loadList();
      })
      .then(() => refreshMain())
      .then(() => setStatus('Gespeichert.', 'ok'))
      .catch(err => setStatus('Fehler: ' + err.message, 'err'));
  });
}

// ===== TABELLENZELLEN BEARBEITEN =====
function setupCellEditing() {
  const modal = document.getElementById('cellEditModal');
  if (!modal) return;
  const title = document.getElementById('cellEditTitle');
  const subtitle = document.getElementById('cellEditSubtitle');
  const currentSourceEl = document.getElementById('cellEditCurrentSource');
  const valueEl = document.getElementById('cellEditValue');
  const evidenceEl = document.getElementById('cellEditEvidence');
  const pageEl = document.getElementById('cellEditPage');
  const urlEl = document.getElementById('cellEditUrl');
  const sourceEl = document.getElementById('cellEditSource');
  const noteEl = document.getElementById('cellEditNote');
  const status = document.getElementById('cellEditStatus');
  const saveBtn = document.getElementById('btnCellEditSave');
  const removeBtn = document.getElementById('btnCellEditRemove');
  const cancelBtn = document.getElementById('btnCellEditCancel');
  const closeBtn = document.getElementById('btnCellEditClose');
  let current = null;

  const close = () => { modal.hidden = true; current = null; };

  const open = (code, edvCode, catKey) => {
    const plant = State.plants.find(p => (edvCode && String(p.edvCode) === String(edvCode)) || p.code === code);
    const cat = getCatDef(catKey);
    if (!plant || !cat) return;
    current = { plant, catKey };
    const meta = getPlantValueMeta(plant, catKey);
    const val = getPlantValue(plant, catKey);
    title.textContent = 'Eintrag bearbeiten: ' + cat.label;
    subtitle.textContent = `${plant.scientificName}${plant.code ? ' (' + plant.code + ')' : ''} · ${cat.group || ''}`;
    valueEl.value = (val === null || val === undefined || val === '—') ? '' : String(val);

    // Aktuelle Herkunft/Quelle ermitteln und im Dialog anzeigen
    const srcId = plant._sources?.[catKey] || cat.source;
    const srcObj = SOURCES[srcId] || SOURCES[cat.source] || null;
    const metaSourceObj = meta && meta.source ? SOURCES[meta.source] : null;
    let currentUrl = (meta && meta.url) || (metaSourceObj && metaSourceObj.url) || (!meta && srcObj ? srcObj.url : '') || '';
    let currentSourceName = (meta && meta.source) ? (metaSourceObj?.name || meta.source) : (srcObj?.name || '');
    let currentCitation = (meta && meta.citation) || (metaSourceObj?.citation) || (!meta && srcObj ? srcObj.citation : '') || '';
    let currentPage = (meta && meta.page) || '';
    let currentNote = (meta && meta.note) || '';
    const evidence = (meta && meta.evidence) || (meta ? ((meta.url || meta.source) ? 'source' : 'manual') : (srcObj ? 'source' : ''));
    const evidenceLabels = { source: 'Mit Quelle belegt', manual: 'Manueller Eintrag', uncertain: 'Unsicher' };

    if (currentSourceEl) {
      const parts = [];
      const allSources = [];
      if (catKey === 'quellen' && plant._sources) {
        for (const id of new Set(Object.values(plant._sources))) {
          if (SOURCES[id]) allSources.push(SOURCES[id]);
        }
      }
      if (allSources.length > 0) {
        parts.push('<span class="cs-label">Aktuelle Quellen</span>');
        parts.push(allSources.map(s => `<b>${escapeHtml(s.name || '')}</b>${s.citation ? ' – ' + escapeHtml(s.citation) : ''}${s.url ? ` <a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.url)}</a>` : ''}`).join('<br>'));
      } else if (currentSourceName || currentUrl || currentCitation || currentPage || currentNote) {
        parts.push('<span class="cs-label">Aktuelle Quelle / Herkunft</span>');
        if (currentSourceName) parts.push(`<b>${escapeHtml(currentSourceName)}</b>`);
        if (currentCitation) parts.push(escapeHtml(currentCitation));
        if (currentPage) parts.push('Seite ' + escapeHtml(String(currentPage)));
        if (currentUrl) {
          const href = (currentPage && !/#/.test(currentUrl)) ? currentUrl + '#page=' + encodeURIComponent(currentPage) : currentUrl;
          parts.push(`<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(currentUrl)}</a>`);
        }
        if (currentNote) parts.push(escapeHtml(currentNote));
        if (evidence && evidenceLabels[evidence]) parts.push(`<span class="cs-muted">Nachweis: ${escapeHtml(evidenceLabels[evidence])}</span>`);
      } else {
        parts.push('<span class="cs-label">Aktuelle Quelle / Herkunft</span>');
        parts.push('<span class="cs-muted">Keine Quelle hinterlegt (Basiswert ohne Quellenangabe).</span>');
      }
      currentSourceEl.innerHTML = parts.join('<br>');
    }

    evidenceEl.value = evidence || 'manual';
    pageEl.value = currentPage ? String(currentPage) : '';
    urlEl.value = currentUrl || '';
    sourceEl.value = currentSourceName || '';
    noteEl.value = currentNote || '';
    if (removeBtn) removeBtn.style.display = meta ? '' : 'none';
    status.textContent = '';
    status.className = 'problem-status';
    modal.hidden = false;
    valueEl.focus();
  };

  const tableContainer = document.getElementById('tableContainer');
  if (tableContainer) {
    tableContainer.addEventListener('click', (e) => {
      if (e.target.closest('a')) return;
      const td = e.target.closest('td.editable-cell');
      if (!td) return;
      open(td.dataset.code || '', td.dataset.edv || '', td.dataset.cat || '');
    });
  }

  cancelBtn.addEventListener('click', close);
  if (closeBtn) closeBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.hidden) close();
  });

  const refreshAfterChange = () => loadSharedState().then(() => {
    updatePlantCount();
    renderSelection();
    renderTable();
    renderSearchResults(document.getElementById('searchInput')?.value || '');
  });

  saveBtn.addEventListener('click', () => {
    if (!current) return;
    const payload = {
      plant: { code: current.plant.code, edvCode: current.plant.edvCode },
      category: current.catKey,
      value: valueEl.value,
      evidence: evidenceEl.value,
      page: pageEl.value.trim(),
      url: urlEl.value.trim(),
      source: sourceEl.value.trim(),
      note: noteEl.value.trim(),
    };
    saveBtn.disabled = true;
    status.textContent = 'Wird gespeichert …';
    status.className = 'problem-status';
    fetch('/api/values', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
      .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
      .then(({ ok, data }) => {
        if (!ok || !data.ok) throw new Error(data.error || 'Speichern fehlgeschlagen');
        status.textContent = 'Gespeichert.';
        status.className = 'problem-status ok';
        return refreshAfterChange().then(() => setTimeout(close, 700));
      })
      .catch(err => {
        status.textContent = 'Fehler: ' + err.message;
        status.className = 'problem-status err';
      })
      .finally(() => { saveBtn.disabled = false; });
  });

  if (removeBtn) {
    removeBtn.addEventListener('click', () => {
      if (!current) return;
      removeBtn.disabled = true;
      status.textContent = 'Wird entfernt …';
      status.className = 'problem-status';
      fetch('/api/values', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          plant: { code: current.plant.code, edvCode: current.plant.edvCode },
          category: current.catKey,
          remove: true,
        }),
      })
        .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
        .then(({ ok, data }) => {
          if (!ok || !data.ok) throw new Error(data.error || 'Entfernen fehlgeschlagen');
          status.textContent = 'Eintrag entfernt.';
          status.className = 'problem-status ok';
          // Basiswerte neu laden, damit der ursprüngliche Wert wieder erscheint
          return loadPlantsAsync().then(() => loadSharedState()).then(() => {
            updatePlantCount();
            renderSelection();
            renderTable();
            renderSearchResults(document.getElementById('searchInput')?.value || '');
            setTimeout(close, 700);
          });
        })
        .catch(err => {
          status.textContent = 'Fehler: ' + err.message;
          status.className = 'problem-status err';
        })
        .finally(() => { removeBtn.disabled = false; });
    });
  }
}

// ===== PROBLEMMELDUNG =====
function setupProblemReporting() {
  const fab = document.getElementById('btnReportProblem');
  const modal = document.getElementById('problemModal');
  const text = document.getElementById('problemText');
  const kindEl = document.getElementById('problemKind');
  const status = document.getElementById('problemStatus');
  const sendBtn = document.getElementById('btnProblemSend');
  const cancelBtn = document.getElementById('btnProblemCancel');
  const closeBtn = document.getElementById('btnProblemClose');
  if (!fab || !modal || !text || !status || !sendBtn || !cancelBtn) return;

  const open = () => {
    modal.hidden = false;
    status.textContent = '';
    status.className = 'problem-status';
    text.focus();
  };
  const close = () => { modal.hidden = true; };

  fab.addEventListener('click', open);
  cancelBtn.addEventListener('click', close);
  if (closeBtn) closeBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.hidden) close();
  });

  sendBtn.addEventListener('click', () => {
    const value = text.value.trim();
    if (!value) {
      status.textContent = 'Bitte beschreibe kurz das Problem.';
      status.className = 'problem-status err';
      return;
    }
    sendBtn.disabled = true;
    status.textContent = 'Wird gesendet …';
    status.className = 'problem-status';
    fetch('/api/problems', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: value, page: location.href, kind: kindEl ? kindEl.value : 'problem' }),
    })
      .then(r => r.json().catch(() => ({})).then(data => ({ ok: r.ok, data })))
      .then(({ ok, data }) => {
        if (!ok) throw new Error(data.error?.message || data.error || 'Senden fehlgeschlagen');
        text.value = '';
        status.textContent = 'Danke! Das Problem wurde gemeldet und wird bearbeitet.';
        status.className = 'problem-status ok';
        setTimeout(close, 1800);
      })
      .catch(err => {
        status.textContent = 'Fehler: ' + err.message +
          ' (Hinweis: Dafür muss die App über den Server laufen, nicht direkt als Datei.)';
        status.className = 'problem-status err';
      })
      .finally(() => { sendBtn.disabled = false; });
  });
}

// ===== START =====
document.addEventListener('DOMContentLoaded', init);
