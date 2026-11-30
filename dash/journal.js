(function () {
  // Real account starting balance, as the person stated it.
  const START = 60;
  window.JR = window.JR || {start: START, del: null};

  dash.calc('journalStats', {
    title: 'Trade journal totals',
    description: 'Real balance (starting balance plus closed real P/L), closed P/L for real and demo, win rate over closed trades, and open trades.',
    inputs: ['journal'],
    fn: (trades) => {
      const num = (v) => (v === null || v === '' || v === undefined || isNaN(Number(v))) ? 0 : Number(v);
      const closed = trades.filter((t) => t.status === 'Closed');
      const realPl = d3.sum(closed.filter((t) => t.account === 'Real'), (t) => num(t.pl));
      const demoPl = d3.sum(closed.filter((t) => t.account === 'Demo'), (t) => num(t.pl));
      const wins = closed.filter((t) => num(t.pl) > 0).length;
      return [{start_balance: 60, real_pl: realPl, real_balance: 60 + realPl, demo_pl: demoPl, closed: closed.length, wins,
        win_rate: closed.length ? wins / closed.length : null, open: trades.filter((t) => t.status === 'Open').length}];
    }
  });

  const money = (v) => (v < 0 ? '−$' : '$') + d3.format(',.2f')(Math.abs(v));
  const signed = (v) => (v > 0 ? '+' : v < 0 ? '−' : '') + '$' + d3.format(',.2f')(Math.abs(v));
  const fmtDate = d3.utcFormat('%d %b %Y');
  const parse = d3.utcParse('%Y-%m-%d');

  function stat(name, fn) {
    dash.draw(name, (el) => {
      const k = dash.data('journalStats');
      if (k.status !== 'ok' || !k.data || !k.data[0]) { if (k.status !== 'loading') el.classList.remove('dash-skeleton'); el.textContent = '—'; return; }
      el.classList.remove('dash-skeleton');
      fn(el, k.data[0]);
    });
  }
  stat('j_bal', (el, s) => { el.textContent = money(s.real_balance); el.classList.toggle('jr-neg', s.real_balance < START); el.classList.toggle('jr-pos', s.real_balance > START); });
  stat('j_real', (el, s) => { el.textContent = signed(s.real_pl); el.classList.toggle('jr-neg', s.real_pl < 0); el.classList.toggle('jr-pos', s.real_pl > 0); });
  stat('j_demo', (el, s) => { el.textContent = signed(s.demo_pl); el.classList.toggle('jr-neg', s.demo_pl < 0); el.classList.toggle('jr-pos', s.demo_pl > 0); });
  stat('j_win', (el, s) => { el.textContent = s.win_rate == null ? '—' : d3.format('.0%')(s.win_rate); });
  stat('j_open', (el, s) => { el.textContent = String(s.open); });
  dash.draw('j_win_s', (el) => {
    const k = dash.data('journalStats');
    if (k.status !== 'ok' || !k.data[0]) { el.textContent = '—'; return; }
    const s = k.data[0];
    el.textContent = s.closed ? `${s.wins} of ${s.closed} closed trades won` : 'No closed trades yet';
  });
  dash.draw('j_start', (el) => {
    const k = dash.data('journalStats');
    if (k.status !== 'ok' || !k.data[0]) { el.textContent = '—'; return; }
    el.textContent = `Started at ${money(k.data[0].start_balance)}`;
  });

  dash.onData(() => {
    const j = dash.data('journal');
    document.querySelectorAll('#jr-empty').forEach((p) => { p.hidden = !(j.status === 'ok' && j.data.length === 0); });
  });

  // ---- form ----
  const today = () => new Date().toLocaleDateString('en-CA', {timeZone: 'Asia/Kathmandu'});
  const forms = () => Array.from(document.querySelectorAll('#journal-form'));
  function show(id, on) { document.querySelectorAll('#' + id).forEach((e) => { e.hidden = !on; }); }
  function resetForm(f) {
    f.reset();
    f.elements.namedItem('date').value = today();
    f.elements.namedItem('tid').value = '';
    show('jr-editing', false);
  }
  forms().forEach((f) => { f.elements.namedItem('date').value = today(); });

  async function basePath() {
    const user = await claude.use('user');
    return `data/users/${await user.id()}/journal/trades`;
  }
  const numOrNull = (v) => (v === '' || v == null || isNaN(Number(v))) ? null : Number(v);

  window.JR.edit = (t) => {
    forms().forEach((f) => {
      const set = (n, v) => { const e = f.elements.namedItem(n); if (e) e.value = v == null ? '' : String(v); };
      ['date', 'account', 'strategy', 'symbol', 'side', 'lots', 'entry', 'stop', 'exit', 'pl', 'status', 'closed_on', 'followed', 'notes'].forEach((n) => set(n, t[n]));
      set('tid', t.id);
      show('jr-editing', true); show('jr-saved', false); show('jr-unsaved', false);
      f.scrollIntoView({behavior: 'smooth', block: 'start'});
    });
  };
  window.JR.remove = async (id) => {
    let ok = true;
    try { const db = await claude.use('db'); await db.doc(`${await basePath()}/${id}`).delete(); }
    catch { ok = false; }
    show('jr-unsaved', !ok);
  };

  forms().forEach((f) => {
    f.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const g = (n) => { const e = f.elements.namedItem(n); return e ? e.value : ''; };
      const date = g('date');
      const symbol = g('symbol').trim().toUpperCase();
      show('jr-saved', false);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !symbol) { show('jr-unsaved', true); return; }
      const status = g('status');
      let closed = g('closed_on');
      if (status === 'Closed' && !closed) closed = today();
      const row = {date, account: g('account'), strategy: g('strategy'), symbol, side: g('side'),
        lots: numOrNull(g('lots')), entry: numOrNull(g('entry')), stop: numOrNull(g('stop')), exit: numOrNull(g('exit')),
        pl: numOrNull(g('pl')), status, closed_on: closed || null, followed: g('followed'), notes: g('notes').trim(),
        saved_at: new Date().toISOString()};
      let ok = true;
      try {
        const db = await claude.use('db'); const base = await basePath(); const tid = g('tid');
        if (tid) await db.doc(`${base}/${tid}`).set(row); else await db.collection(base).add(row);
      } catch { ok = false; }
      show('jr-unsaved', !ok);
      if (ok) { resetForm(f); show('jr-saved', true); }
    });
  });
  document.querySelectorAll('#jr-clear').forEach((b) => b.addEventListener('click', () => {
    forms().forEach(resetForm); show('jr-saved', false); show('jr-unsaved', false);
  }));

  // ---- table ----
  const td = (text, cls) => { const e = document.createElement('td'); if (cls) e.className = cls; e.textContent = text; return e; };
  const n = (v, d) => (v == null || v === '') ? '' : d3.format(d)(Number(v));
  dash.draw('jtable', (tb) => {
    const J = dash.data('journal');
    if (J.status !== 'ok') {
      tb.replaceChildren();
      if (J.status === 'error') { const tr = document.createElement('tr'); const c = td('The journal failed to load.', 'mc-err'); c.colSpan = 14; tr.append(c); tb.append(tr); }
      return;
    }
    const rows = J.data.slice().sort((a, b) => d3.descending(a.date, b.date) || d3.descending(a.saved_at || '', b.saved_at || ''));
    tb.replaceChildren(...rows.map((t) => {
      const tr = document.createElement('tr'); tr.setAttribute('data-key', encodeURIComponent(t.id));
      const pl = t.pl == null ? '' : signed(Number(t.pl));
      const d = parse(t.date);
      tr.append(td(d ? fmtDate(d) : String(t.date || '')), td(t.account || ''), td(t.strategy || ''), td(t.symbol || ''), td(t.side || ''),
        td(n(t.lots, '.2f')), td(n(t.entry, ',~f')), td(n(t.stop, ',~f')), td(n(t.exit, ',~f')),
        td(pl, t.pl > 0 ? 'jr-pos' : t.pl < 0 ? 'jr-neg' : ''), td(t.status || '', t.status === 'Open' ? 'mc-act entry' : 'mc-act exit'),
        td(t.followed || ''), td(t.notes || '', 'mc-last'));
      const act = document.createElement('td'); act.style.whiteSpace = 'nowrap';
      const eb = document.createElement('button'); eb.type = 'button'; eb.className = 'jr-row-btn'; eb.textContent = 'Edit';
      eb.addEventListener('click', () => window.JR.edit(t));
      const db = document.createElement('button'); db.type = 'button'; db.className = 'jr-row-btn';
      db.textContent = window.JR.del === t.id ? 'Sure? Delete' : 'Delete';
      db.addEventListener('click', () => {
        if (window.JR.del === t.id) { window.JR.del = null; window.JR.remove(t.id); }
        else { window.JR.del = t.id; db.textContent = 'Sure? Delete'; setTimeout(() => { if (window.JR.del === t.id) { window.JR.del = null; db.textContent = 'Delete'; } }, 4000); }
      });
      act.append(eb, db); tr.append(act);
      return tr;
    }));
  });
})();
