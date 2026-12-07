// Nutzungsstatistik: Besucher pro Tag, pro Stadt und pro Seite

const STADT_NAMEN = {
  luzern: 'Luzern', basel: 'Basel', bern: 'Bern', zurich: 'Zürich', zuerich: 'Zürich',
  stgallen: 'St. Gallen',
};
const STADT_FARBEN = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#6a4ce2', '#008a17'];
const SEITEN_NAMEN = {
  prognose: 'Prognose (Startseite)', genauigkeit: 'Genauigkeit', chat: 'Chat-Assistent',
  doku: 'Dokumentation', techdoc: 'TechDoc', statistik: 'Statistik',
};

let chartTage = null;
let chartStaedte = null;

function alleTage(seit, bis) {
  const tage = [];
  // In UTC rechnen: sonst verschiebt die Zeitzone das Datum um einen Tag
  const d = new Date(seit + 'T00:00:00Z');
  const ende = new Date(bis + 'T00:00:00Z');
  while (d <= ende) {
    tage.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return tage;
}

function heuteIso() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

const fmtTag = iso => { const [, m, t] = iso.split('-'); return `${+t}.${+m}.`; };
const fmtZahl = n => Math.round(n).toLocaleString('de-CH');

async function laden() {
  const days = document.getElementById('days-select').value;
  const data = await Api.get('/api/usage/summary', { days });

  document.getElementById('leer').classList.toggle('d-none', data.days.length > 0);

  // Bei "alles" erst ab dem ersten Tag mit Daten anzeigen
  const start = days === '3650' && data.days.length ? data.days[0].day : data.since;
  const tage = alleTage(start, heuteIso());

  const proTag = Object.fromEntries(data.days.map(r => [r.day, r]));
  const users = tage.map(t => proTag[t]?.users || 0);

  const heute = proTag[heuteIso()]?.users || 0;
  const summe = users.reduce((a, b) => a + b, 0);
  const aufrufe = data.days.reduce((a, r) => a + r.views, 0);
  document.getElementById('kpi-heute').textContent = fmtZahl(heute);
  document.getElementById('kpi-schnitt').textContent =
    tage.length ? (summe / tage.length).toLocaleString('de-CH', { maximumFractionDigits: 1 }) : '–';
  document.getElementById('kpi-besuche').textContent = fmtZahl(summe);
  document.getElementById('kpi-aufrufe').textContent = fmtZahl(aufrufe);

  const labels = tage.map(fmtTag);
  const achsen = (gestapelt) => ({
    x: { stacked: gestapelt, grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true } },
    y: { stacked: gestapelt, beginAtZero: true, ticks: { precision: 0 } },
  });

  if (chartTage) chartTage.destroy();
  chartTage = new Chart(document.getElementById('chart-tage'), {
    type: 'line',
    data: { labels, datasets: [{
      label: 'Besucher', data: users, borderColor: '#257de0',
      backgroundColor: 'rgba(37,125,224,0.1)', fill: true, borderWidth: 2,
      pointRadius: tage.length > 60 ? 0 : 3, tension: 0.2,
    }] },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { display: false } },
      scales: achsen(false),
    },
  });

  const staedte = [...new Set(data.cities.map(r => r.city))].sort();
  const proStadt = {};
  for (const r of data.cities) proStadt[`${r.day}|${r.city}`] = r.users;
  if (chartStaedte) chartStaedte.destroy();
  chartStaedte = new Chart(document.getElementById('chart-staedte'), {
    type: 'bar',
    data: { labels, datasets: staedte.map((c, i) => ({
      label: STADT_NAMEN[c] || c,
      data: tage.map(t => proStadt[`${t}|${c}`] || 0),
      backgroundColor: STADT_FARBEN[i % STADT_FARBEN.length],
      maxBarThickness: 24,
    })) },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'top', labels: { boxWidth: 12 } } },
      scales: achsen(true),
    },
  });

  document.getElementById('seiten-body').innerHTML = data.pages.length
    ? data.pages.map(p => `<tr><td>${SEITEN_NAMEN[p.page] || p.page}</td>` +
        `<td class="text-end">${fmtZahl(p.users)}</td><td class="text-end">${fmtZahl(p.views)}</td></tr>`).join('')
    : '<tr><td colspan="3" class="text-muted">Keine Daten</td></tr>';
}

document.addEventListener('DOMContentLoaded', () => {
  Merker.binden('days-select', '30', () => laden().catch(zeigeFehler));
  laden().catch(zeigeFehler);
});

function zeigeFehler(err) {
  const el = document.getElementById('leer');
  el.classList.remove('d-none', 'alert-secondary');
  el.classList.add('alert-danger');
  el.textContent = 'Statistik konnte nicht geladen werden: ' + err.message;
}
