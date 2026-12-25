
    const PRICE_SOURCES = [
      {
        name: 'CoinGecko',
        url: 'https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd',
        parse: (data) => Number(data && data.bitcoin && data.bitcoin.usd),
      },
      {
        name: 'Coinbase',
        url: 'https://api.coinbase.com/v2/prices/BTC-USD/spot',
        parse: (data) => Number(data && data.data && data.data.amount),
      },
      {
        name: 'Kraken',
        url: 'https://api.kraken.com/0/public/Ticker?pair=XBTUSD',
        parse: (data) => Number(data && data.result && (data.result.XXBTZUSD || data.result.XBTUSD) && (data.result.XXBTZUSD || data.result.XBTUSD).c[0]),
      },
      {
        name: 'Binance Vision',
        url: 'https://data-api.binance.vision/api/v3/ticker/price?symbol=BTCUSDT',
        parse: (data) => Number(data && data.price),
      },
    ];
    let priceState = { value: null, at: 0, source: '—' };
    let perfData = null;
    let activePreset = 'best';
    let wfMarket = 'NAS100';
    const COUNTDOWN_MS = 4 * 60 * 60 * 1000; // 4 hours
    const COUNTDOWN_KEY = 'ajv_countdown_ends_at';
    let countdownEndsAt = null;

    function setProjectUpdateDate(isoOrMs) {
      const el = document.getElementById('projectUpdateDate');
      if (!el) return;
      const iso = typeof isoOrMs === 'number' ? new Date(isoOrMs).toISOString() : isoOrMs;
      const dual = dualFromIso(iso);
      el.innerHTML = dualHtml(dual.g, dual.j);
    }

    function readStoredCountdown() {
      try {
        const raw = localStorage.getItem(COUNTDOWN_KEY);
        const n = raw ? Number(raw) : NaN;
        if (Number.isFinite(n) && n > Date.now()) return n;
      } catch (e) {}
      return null;
    }

    function resetCountdown(fromMs) {
      const base = fromMs == null ? Date.now() : fromMs;
      countdownEndsAt = base + COUNTDOWN_MS;
      try { localStorage.setItem(COUNTDOWN_KEY, String(countdownEndsAt)); } catch (e) {}
      tickCountdown();
    }

    function ensureCountdown(fromMs) {
      if (countdownEndsAt && countdownEndsAt > Date.now()) return;
      const stored = readStoredCountdown();
      if (stored) {
        countdownEndsAt = stored;
        return;
      }
      resetCountdown(fromMs == null ? Date.now() : fromMs);
    }

    function fmtPrice(v) {
      return Number(v).toLocaleString('en-US', { maximumFractionDigits: 2 }) + ' USDT';
    }

    function fmtIndexPrice(v) {
      return Number(v).toLocaleString('en-US', { maximumFractionDigits: 2 });
    }

    function fmtNum(v, digits) {
      if (v == null || !Number.isFinite(Number(v))) return '∞';
      return Number(v).toLocaleString('en-US', {
        maximumFractionDigits: digits == null ? 2 : digits,
        minimumFractionDigits: 0,
      });
    }

    function fmtPct(v) {
      return (Number(v) * 100).toFixed(1) + '%';
    }

    function jalaliLabel(d) {
      try {
        return new Intl.DateTimeFormat('fa-IR-u-ca-persian', {
          year: 'numeric', month: '2-digit', day: '2-digit',
          hour: '2-digit', minute: '2-digit'
        }).format(d);
      } catch (e) {
        return d.toLocaleString('fa-IR');
      }
    }

    function gregorianLabel(d) {
      return new Intl.DateTimeFormat('en-CA', {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hour12: false
      }).format(d);
    }

    function dualFromIso(iso) {
      if (!iso) return { g: '—', j: '—' };
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return { g: String(iso), j: '—' };
      return { g: gregorianLabel(d), j: jalaliLabel(d) };
    }

    function dualHtml(g, j) {
      return '<div class="dual-date"><span class="j">' + (j || '—') + '</span><span class="g">' + (g || '—') + '</span></div>';
    }

    function resultPill(text, kind) {
      return '<span class="pill ' + (kind || 'neutral') + '">' + text + '</span>';
    }

    function sidePill(side, label) {
      const buy = side === 'long' || label === 'خرید' || side === 'bullish';
      return '<span class="pill ' + (buy ? 'buy' : 'sell') + '">' + (label || (buy ? 'خرید' : 'فروش')) + '</span>';
    }

    function setStatusChip(kind, text) {
      const chip = document.getElementById('statusChip');
      if (!chip) return;
      chip.className = 'status-pill ' + (kind || 'wait');
      chip.innerHTML = '<i></i> ' + text;
    }

    function tpFa(reason) {
      const raw = String(reason || '');
      if (!raw || raw === '—') return '—';
      if (raw.indexOf('liquidity') >= 0) return 'نقدینگی';
      if (raw.indexOf('fixed_rr') >= 0) return 'نسبت ثابت';
      return raw;
    }

    function faUi(text) {
      let out = String(text == null ? '' : text);
      const pairs = [
        ['Liquidity Sweep', 'شکار نقدینگی'],
        ['Key Zone / PD', 'ناحیه کلیدی'],
        ['CRT Range', 'رنج CRT'],
        ['Displacement', 'حرکت پرقدرت'],
        ['Divergence', 'واگرایی'],
        ['Reclaim', 'بازگشت به رنج'],
        ['MSS/BOS', 'تغییر ساختار'],
        ['FVG / OB', 'گپ / اردر بلاک'],
        ['جهت HTF', 'جهت تایم بالاتر'],
        ['HTF', 'تایم بالاتر'],
        ['Sweep', 'شکار نقدینگی'],
        ['London/NY', 'لندن / نیویورک'],
        ['R:R', 'نسبت سود به ضرر'],
        ['Demo', 'دمو'],
        ['Testnet', 'تست‌نت'],
        ['ENABLE_TESTNET_ORDERS', 'سفارش تست‌نت'],
        ['javid', 'قوانین کامل']
      ];
      pairs.forEach(function (pair) {
        out = out.split(pair[0]).join(pair[1]);
      });
      return out;
    }

    function setPrice(value, atMs, source) {
      if (priceState.at && atMs < priceState.at) return;
      priceState = { value, at: atMs, source };
      const markEl = document.getElementById('markPrice');
      const sourceEl = document.getElementById('priceSource');
      const updatedEl = document.getElementById('updatedAt');
      if (markEl) markEl.textContent = fmtPrice(value);
      if (sourceEl) sourceEl.textContent = source;
      const dual = dualFromIso(new Date(atMs).toISOString());
      if (updatedEl) updatedEl.innerHTML = dualHtml(dual.g, dual.j);
      renderNobitexDiff();
    }

    let nobitexState = { value: null, at: 0 };

    function renderNobitexDiff() {
      const priceEl = document.getElementById('nobitexPrice');
      const diffEl = document.getElementById('nobitexDiff');
      if (!priceEl || !diffEl) return;
      if (!Number.isFinite(nobitexState.value) || nobitexState.value <= 0) {
        priceEl.textContent = '—';
        diffEl.textContent = '—';
        return;
      }
      priceEl.textContent = fmtPrice(nobitexState.value);
      const engine = Number(priceState.value);
      if (!Number.isFinite(engine) || engine <= 0) {
        diffEl.textContent = '—';
        return;
      }
      const diff = nobitexState.value - engine;
      const pct = (diff / engine) * 100;
      const sign = diff > 0 ? '+' : '';
      diffEl.textContent = sign + fmtNum(diff, 2) + ' · ' + sign + pct.toFixed(3) + '%';
    }

    function setNobitexPrice(value) {
      const n = Number(value);
      if (!Number.isFinite(n) || n <= 0) return;
      nobitexState = { value: n, at: Date.now() };
      renderNobitexDiff();
    }

    async function fetchNobitexPrice() {
      try {
        const res = await fetch('https://apiv2.nobitex.ir/v3/orderbook/BTCUSDT', { cache: 'no-store' });
        if (!res.ok) throw new Error('nobitex HTTP ' + res.status);
        const data = await res.json();
        const value = Number(data && data.lastTradePrice);
        if (!Number.isFinite(value) || value <= 0) throw new Error('nobitex bad price');
        setNobitexPrice(value);
        return true;
      } catch (e) {
        return false;
      }
    }

    async function fetchEngineLivePrice() {
      try {
        const res = await fetch('https://data-api.binance.vision/api/v3/ticker/price?symbol=BTCUSDT', { cache: 'no-store' });
        if (!res.ok) throw new Error('binance HTTP ' + res.status);
        const data = await res.json();
        const value = Number(data && data.price);
        if (!Number.isFinite(value) || value <= 0) throw new Error('binance bad price');
        setPrice(value, Date.now(), 'Binance · زنده');
        return true;
      } catch (e) {
        return false;
      }
    }

    const NOBITEX_ALTS = ['ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'LINKUSDT'];

    function fmtAltPrice(v) {
      const n = Number(v);
      const digits = n >= 100 ? 2 : 4;
      return n.toLocaleString('en-US', { maximumFractionDigits: digits }) + ' USDT';
    }

    function setNobitexAlt(symbol, nobitex, engine) {
      const el = document.getElementById('nx' + symbol);
      if (!el) return;
      const nx = Number(nobitex);
      if (!Number.isFinite(nx) || nx <= 0) {
        el.textContent = '—';
        return;
      }
      let txt = fmtAltPrice(nx);
      const eng = Number(engine);
      if (Number.isFinite(eng) && eng > 0) {
        const pct = ((nx - eng) / eng) * 100;
        const sign = pct > 0 ? '+' : '';
        txt += ' · ' + sign + pct.toFixed(3) + '%';
      }
      el.textContent = txt;
    }

    async function fetchNobitexAlts() {
      await Promise.all(NOBITEX_ALTS.map(async function (symbol) {
        try {
          const nxRes = await fetch('https://apiv2.nobitex.ir/v3/orderbook/' + symbol, { cache: 'no-store' });
          if (!nxRes.ok) throw new Error('nobitex HTTP ' + nxRes.status);
          const nxData = await nxRes.json();
          const nx = Number(nxData && nxData.lastTradePrice);
          let engine = null;
          try {
            const bnRes = await fetch('https://data-api.binance.vision/api/v3/ticker/price?symbol=' + symbol, { cache: 'no-store' });
            if (bnRes.ok) {
              const bnData = await bnRes.json();
              engine = Number(bnData && bnData.price);
            }
          } catch (e) {}
          setNobitexAlt(symbol, nx, engine);
        } catch (e) {
          setNobitexAlt(symbol, null, null);
        }
      }));
    }

    async function fetchComparePrices() {
      await fetchEngineLivePrice();
      await fetchNobitexPrice();
      await fetchNobitexAlts();
      renderNobitexDiff();
    }

    function fmtCountdown(ms) {
      if (ms < 0) ms = 0;
      const total = Math.floor(ms / 1000);
      const h = String(Math.floor(total / 3600)).padStart(2, '0');
      const m = String(Math.floor((total % 3600) / 60)).padStart(2, '0');
      const s = String(total % 60).padStart(2, '0');
      return h + ':' + m + ':' + s;
    }

    function tickCountdown() {
      const el = document.getElementById('nextCountdown');
      if (!el) return;
      if (!countdownEndsAt) ensureCountdown(Date.now());
      const remain = countdownEndsAt - Date.now();
      if (remain <= 0) {
        el.textContent = '00:00:00';
        el.title = 'زمان آپدیت بعدی رسیده — می‌توانید دوباره رفرش کنید';
        return;
      }
      el.textContent = fmtCountdown(remain);
      const dual = dualFromIso(new Date(countdownEndsAt).toISOString());
      el.title = 'پایان شمارنده ۴ ساعته: ' + dual.g + ' · ' + dual.j;
    }

    function qualityFa(key, fallback) {
      const map = {
        no_trade: 'بدون معامله',
        weak: 'ضعیف',
        review: 'متوسط / بررسی',
        good: 'خوب',
        a_plus: 'عالی A+'
      };
      return fallback || map[key] || '—';
    }

    function renderScoreBoard(data) {
      const bandsEl = document.getElementById('scoreBands');
      const body = document.getElementById('recentSignalsBody');
      const presetEl = document.getElementById('presetChip');
      if (!bandsEl || !body) return;
      const board = data.score_board || {};
      const bands = board.bands || [];
      bandsEl.innerHTML = bands.map(function (b) {
        return '<div class="score-band"><b>' + b.range + '</b> · ' + b.label_fa + '</div>';
      }).join('') +
        '<div class="score-band"><b>حداقل</b> · ' + (board.min_score != null ? board.min_score : '—') +
        (board.reject_weak ? ' · ضعیف رد می‌شود' : '') + '</div>';

      const presetLabel = (data.preset === 'javid' || !data.preset)
        ? 'قوانین کامل'
        : presetLabelFa(data.preset);
      if (presetEl) {
        presetEl.textContent = presetLabel +
          ' · سیگنال‌های اخیر شاخص و پایه: ' + ((data.recent_signals || []).length);
      }

      const recent = data.recent_signals || [];
      if (!recent.length) {
        body.innerHTML = '<tr><td colspan="7">هنوز سیگنال اخیر ثبت نشده</td></tr>';
        return;
      }
      body.innerHTML = recent.map(function (s) {
        const sideFa = s.side === 'long' ? 'خرید' : 'فروش';
        const q = s.score_quality || '';
        const qFa = qualityFa(q, s.score_quality_fa);
        const scoreTxt = s.score != null ? (s.score + '/24') : '—';
        const g = s.bar_time_gregorian || dualFromIso(s.bar_time).g;
        const j = s.bar_time_jalali || dualFromIso(s.bar_time).j;
        return '<tr>' +
          '<td>' + dualHtml(g, j) + '</td>' +
          '<td class="mono">' + (s.symbol || 'BTCUSDT') + '</td>' +
          '<td>' + sidePill(s.side, sideFa) + '</td>' +
          '<td class="mono">' + (s.entry != null ? s.entry : '—') + '</td>' +
          '<td class="mono">' + scoreTxt + '</td>' +
          '<td><span class="q-pill ' + q + '">' + qFa + '</span></td>' +
          '<td>' + tpFa(s.tp_reason) + '</td>' +
          '</tr>';
      }).join('');
    }

    function renderJavidCoverage(items) {
      const el = document.getElementById('rulesCoverage');
      if (!el) return;
      el.innerHTML = (items || []).map(function (it) {
        const badge = it.status === 'done'
          ? '<span class="status-done">اعمال شد</span>'
          : '<span class="status-phase2">فاز بعد</span>';
        return '<div class="rules-card"><div class="top"><strong>' + it.title_fa +
          '</strong>' + badge + '</div><div class="code">' + it.code + '</div></div>';
      }).join('');
    }

    function presetLabelFa(preset) {
      if (preset === 'javid') return 'قوانین کامل';
      if (preset === 'sfp') return 'الگوی SFP';
      return 'پایه';
    }

    function marketsForPreset(preset) {
      const rows = preset === 'javid'
        ? (perfData.markets_javid || [])
        : (preset === 'sfp' ? (perfData.markets_sfp || []) : (perfData.markets_best || []));
      const order = { NAS100: 0, US500: 1, US30: 2, BTC: 3, ETH: 4, SOL: 5 };
      return rows.slice().sort(function (a, b) {
        const ai = order[a.name] == null ? 99 : order[a.name];
        const bi = order[b.name] == null ? 99 : order[b.name];
        return ai - bi;
      });
    }

    function renderMarkets(preset) {
      if (!perfData) return;
      activePreset = preset;
      document.querySelectorAll('.perf-tab').forEach(function (btn) {
        btn.classList.toggle('active', btn.getAttribute('data-preset') === preset);
      });
      const rows = marketsForPreset(preset);
      const kpis = document.getElementById('perfKpis');
      const cards = document.getElementById('perfCards');
      const table = document.getElementById('perfTableBody');
      const meta = document.getElementById('perfMeta');
      if (!kpis || !cards || !table || !meta) return;

      const gen = (perfData.generated_at && perfData.generated_at.label)
        ? perfData.generated_at.label
        : '';
      const presetLabel = presetLabelFa(preset);
      meta.textContent = (perfData.generated_note_fa || '') +
        (gen ? (' · تولید: ' + gen) : '') +
        ' · نمایش: ' + presetLabel;

      renderWalkForward(preset);
      renderEquity(preset);

      const warnBox = document.getElementById('marketWarnings');
      if (warnBox) {
        const warns = rows.filter(function (r) { return r.warning_fa; });
        warnBox.innerHTML = warns.map(function (r) {
          return '<div class="warn-banner"><strong>' + r.name_fa + ':</strong> ' +
            r.warning_fa + '</div>';
        }).join('');
      }

      if (!rows.length) {
        kpis.innerHTML = '';
        cards.innerHTML = '<p class="muted">برای این حالت هنوز داده نیست.</p>';
        table.innerHTML = '<tr><td colspan="8">داده‌ای نیست</td></tr>';
        return;
      }

      kpis.innerHTML = rows.map(function (r) {
        const cls = r.pnl >= 0 ? 'up' : 'down';
        return '<div class="kpi ' + (r.pnl >= 0 ? 'up-card' : 'down-card') + '"><span>' + r.name_fa + ' · ' + r.name +
          '</span><b class="' + cls + '">' + (r.pnl >= 0 ? '+' : '') +
          fmtNum(r.pnl, 0) + '</b></div>';
      }).join('');

      cards.innerHTML = rows.map(function (r) {
        const featured = (r.name === 'NAS100' || r.name === 'US500' || r.name === 'US30') ? ' featured' : '';
        const caution = r.caution ? ' caution' : '';
        const cls = r.pnl >= 0 ? 'up' : 'down';
        const indexFocus = r.name === 'NAS100' || r.name === 'US500' || r.name === 'US30';
        const note = indexFocus ? 'تمرکز پایش' : (r.name === 'BTC' ? 'پایه شواهد' : (r.caution ? 'هشدار مقایسه‌ای' : 'بررسی مقایسه‌ای'));
        return '<article class="result-card' + featured + caution + (r.pnl >= 0 ? ' up-card' : ' down-card') + '">' +
          '<div class="result-top"><strong>' + r.name_fa + '</strong><span>' + note +
          ' · ' + presetLabelFa(preset) + '</span></div>' +
          '<div class="result-pnl ' + cls + '">' + (r.pnl >= 0 ? '+' : '') +
          fmtNum(r.pnl, 0) + ' USDT</div>' +
          '<div class="result-grid">' +
          '<div><span>درصد برد</span><b>' + fmtPct(r.win_rate) + '</b></div>' +
          '<div><span>تعداد معامله</span><b>' + r.trades + '</b></div>' +
          '<div><span>قدرت سود</span><b>' + (r.profit_factor == null ? '∞' : fmtNum(r.profit_factor, 2)) + '</b></div>' +
          '<div><span>بیشترین افت</span><b>' + fmtPct(r.max_drawdown) + '</b></div>' +
          '</div>' +
          (r.warning_fa ? ('<div class="warn-banner">' + r.warning_fa + '</div>') : '') +
          '<div class="preset-chip" style="margin-top:12px">' +
          dualHtml(r.start.gregorian + ' → ' + r.end.gregorian, r.start.jalali + ' → ' + r.end.jalali) +
          '</div></article>';
      }).join('');

      table.innerHTML = rows.map(function (r) {
        const cls = r.pnl >= 0 ? 'up' : 'down';
        const focus = r.name === 'NAS100' || r.name === 'US500' || r.name === 'US30';
        return '<tr' + (focus ? ' class="featured"' : '') + '>' +
          '<td><strong>' + r.name_fa + '</strong> <span class="muted">(' + r.name + ')</span></td>' +
          '<td>' + dualHtml(r.start.gregorian + ' → ' + r.end.gregorian, r.start.jalali + ' → ' + r.end.jalali) + '</td>' +
          '<td class="mono ' + cls + '">' + (r.pnl >= 0 ? '+' : '') + fmtNum(r.pnl, 2) + '</td>' +
          '<td class="mono">' + fmtPct(r.win_rate) + '</td>' +
          '<td class="mono">' + r.trades + '</td>' +
          '<td class="mono">' + (r.profit_factor == null ? '∞' : fmtNum(r.profit_factor, 2)) + '</td>' +
          '<td class="mono">' + fmtPct(r.max_drawdown) + '</td>' +
          '<td class="mono">' + fmtNum(r.final_equity, 0) + '</td>' +
          '</tr>';
      }).join('');
    }

    function renderWalkForward(preset) {
      const body = document.getElementById('wfTableBody');
      const lead = document.getElementById('wfLead');
      if (!body || !lead) return;
      if (!perfData) {
        body.innerHTML = '<tr><td colspan="6">داده‌ای نیست</td></tr>';
        return;
      }
      const pack = (perfData.walk_forward && perfData.walk_forward[preset]) || null;
      const order = ['NAS100', 'US500', 'US30', 'BTC'];
      const names = { NAS100: 'نزدک', US500: 'اس‌اند‌پی', US30: 'داوجونز', BTC: 'بیت‌کوین' };
      const rows = [];
      const bits = [];
      if (pack) {
        order.forEach(function (name) {
          const wf = pack[name];
          if (!wf) return;
          bits.push(names[name] + ' ' + wf.positive_folds + '/' + wf.total_folds);
          if (wfMarket !== 'all' && wfMarket !== name) return;
          (wf.folds || []).forEach(function (f) {
            rows.push({ name: name, fold: f });
          });
        });
      } else {
        const wf = preset === 'javid'
          ? (perfData.walk_forward_btc_javid || perfData.walk_forward_btc_best)
          : (preset === 'sfp'
            ? (perfData.walk_forward_btc_sfp || perfData.walk_forward_btc_best)
            : perfData.walk_forward_btc_best);
        if (wf) {
          bits.push('بیت‌کوین ' + wf.positive_folds + '/' + wf.total_folds);
          (wf.folds || []).forEach(function (f) { rows.push({ name: 'BTC', fold: f }); });
        }
      }
      document.querySelectorAll('#wfFilters button').forEach(function (btn) {
        btn.classList.toggle('active', btn.getAttribute('data-market') === wfMarket);
      });
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="6">داده‌ای نیست</td></tr>';
        return;
      }
      const label = presetLabelFa(preset);
      lead.textContent = 'تکه‌های حدود ۹۰ روزه · تکه مثبت: ' + bits.join(' · ') +
        ' · ' + label + '. برای دیدن یک بازار، دکمهٔ همان نماد را بزنید.';
      body.innerHTML = rows.map(function (item) {
        const f = item.fold;
        const cls = f.pnl >= 0 ? 'up' : 'down';
        return '<tr>' +
          '<td>' + (names[item.name] || item.name) + '</td>' +
          '<td>' + dualHtml(f.start.gregorian + ' → ' + f.end.gregorian, f.start.jalali + ' → ' + f.end.jalali) + '</td>' +
          '<td class="mono">' + f.trades + '</td>' +
          '<td class="mono">' + fmtPct(f.win_rate) + '</td>' +
          '<td class="mono ' + cls + '">' + (f.pnl >= 0 ? '+' : '') + fmtNum(f.pnl, 2) + '</td>' +
          '<td class="mono">' + (f.profit_factor == null ? '∞' : fmtNum(f.profit_factor, 2)) + '</td>' +
          '</tr>';
      }).join('');
    }

    async function loadPerformance() {
      try {
        const res = await fetch('./performance.json?ts=' + Date.now(), { cache: 'no-store' });
        if (!res.ok) throw new Error('missing');
        perfData = await res.json();
        const ass = document.getElementById('perfAssumptions');
        if (ass) {
          ass.innerHTML = (perfData.assumptions_fa || []).map(function (a) {
            return '<span>' + faUi(a) + '</span>';
          }).join('');
        }
        renderJavidCoverage(perfData.rulebook_coverage || []);
        renderReadiness(perfData.readiness || null);
        renderJournal(perfData.paper_journal || null);
        renderMarkets(activePreset);
      } catch (e) {
        const meta = document.getElementById('perfMeta');
        if (meta) meta.textContent = 'گزارش عملکرد هنوز در دسترس نیست.';
      }
    }

    function renderReadiness(ready) {
      const lead = document.getElementById('readinessLead');
      const list = document.getElementById('readinessGates');
      const chip = document.getElementById('readinessChip');
      const pctEl = document.getElementById('readinessPct');
      const fill = document.getElementById('readinessFill');
      if (!ready) {
        if (lead) lead.textContent = 'گیت آمادگی هنوز ساخته نشده.';
        if (chip) chip.textContent = 'آمادگی فاز ۲: نامشخص';
        return;
      }
      if (lead) lead.textContent = faUi(ready.verdict_fa || '');
      const pct = ready.progress_pct != null
        ? ready.progress_pct
        : Math.round((ready.progress_overall || 0) * 100);
      if (pctEl) pctEl.textContent = pct + '٪';
      if (fill) fill.style.width = pct + '%';
      if (chip) {
        chip.textContent = ready.phase2_ready
          ? 'آمادگی فاز ۲: تأیید شد · ' + pct + '٪'
          : 'آمادگی فاز ۲: ' + pct + '٪ — هنوز نه';
      }
      if (!list) return;
      list.innerHTML = (ready.gates || []).map(function (g) {
        const isRatio = g.id === 'paper_win_rate' || g.id === 'wf_javid';
        const cur = isRatio ? fmtPct(g.current) : g.current;
        const target = isRatio ? fmtPct(g.target) : g.target;
        const p = Math.round((g.progress != null ? g.progress : (g.ok ? 1 : 0)) * 100);
        return '<div class="gate-row"><div class="gate-top"><span>' + g.title_fa +
          '</span><b class="' + (g.ok ? 'ok' : 'wait') + '">' + cur + ' / ' + target +
          '</b></div><div class="gate-mini"><i style="width:' + p + '%"></i></div></div>';
      }).join('');
    }

    function renderNoTrade(nt) {
      const lead = document.getElementById('noTradeLead');
      const list = document.getElementById('noTradeReasons');
      const pills = document.getElementById('noTradeChecks');
      if (!nt) {
        if (lead) lead.textContent = 'دادهٔ تشخیص بدون‌معامله نیست.';
        return;
      }
      if (nt.status === 'signal') {
        if (lead) lead.textContent = 'الان سیگنال فعال است.';
        if (list) list.innerHTML = '';
        if (pills) pills.innerHTML = '';
        return;
      }
      if (lead) {
        lead.textContent = (nt.status_fa || 'بدون معامله') +
          (nt.bar_time && nt.bar_time.label ? ' · کندل: ' + nt.bar_time.label : '');
      }
      if (list) {
        list.innerHTML = (nt.reasons_fa || []).map(function (r) {
          return '<li>' + faUi(r) + '</li>';
        }).join('');
      }
      if (pills) {
        pills.innerHTML = (nt.checks || []).map(function (c) {
          return '<span class="check-pill ' + (c.ok ? 'ok' : 'bad') + '">' +
            (c.ok ? '✓ ' : '✗ ') + faUi(c.label_fa) + '</span>';
        }).join('');
      }
    }

    let journalCache = null;
    let journalFilter = { source: 'all', symbol: 'all', quality: 'all', winsOnly: false };

    function renderScoreBreakdown(sb) {
      const lead = document.getElementById('scoreBreakdownLead');
      const box = document.getElementById('scoreFactors');
      if (!box) return;
      if (!sb || !(sb.parts || []).length) {
        if (lead) lead.textContent = 'برای نمایش تجزیه، هنوز سیگنال امتیازدار نیست.';
        box.innerHTML = '';
        return;
      }
      if (lead) {
        lead.textContent = (sb.source === 'active' ? 'سیگنال فعال' : 'آخرین سیگنال اخیر') +
          (sb.score != null ? (' · ' + sb.score + '/24') : '') +
          (sb.bar_time_label ? (' · ' + sb.bar_time_label) : '');
      }
      box.innerHTML = sb.parts.map(function (p) {
        const pct = Math.round((p.pct || 0) * 100);
        const tone = p.score >= 2 ? 'full' : (p.score >= 1 ? 'mid' : 'low');
        return '<div class="score-factor"><div class="top"><span>' + faUi(p.label_fa) +
          '</span><b class="mono">' + p.score + '/' + p.max + '</b></div>' +
          '<div class="bar ' + tone + '"><i style="width:' + pct + '%"></i></div></div>';
      }).join('');
    }

    function renderCalendar(cal) {
      const title = document.getElementById('calTitle');
      const lead = document.getElementById('calLead');
      const grid = document.getElementById('jalaliCal');
      if (!grid) return;
      if (!cal) {
        if (lead) lead.textContent = 'تقویم هنوز آماده نیست.';
        grid.innerHTML = '';
        return;
      }
      if (title) title.textContent = 'تقویم شمسی · ' + (cal.title_fa || '');
      if (lead) {
        const t = cal.totals || {};
        lead.textContent = 'این ماه: ' + (t.n || 0) + ' سیگنال · برد ' +
          (t.wins || 0) + ' · باخت ' + (t.losses || 0);
      }
      grid.innerHTML = (cal.days || []).map(function (d) {
        let cls = 'day';
        if (d.n > 0) cls += ' has';
        if (d.wins > 0 && d.losses === 0) cls += ' win';
        if (d.losses > 0 && d.wins === 0) cls += ' loss';
        return '<div class="' + cls + '"><span class="n">' + d.day +
          '</span><b>' + (d.n ? (d.n + ' سیگنال') : '—') + '</b></div>';
      }).join('');
    }

    function filteredJournalRows(rows) {
      return (rows || []).filter(function (r) {
        if (journalFilter.source !== 'all' && r.source !== journalFilter.source) return false;
        if (journalFilter.symbol !== 'all' && r.symbol !== journalFilter.symbol) return false;
        if (journalFilter.quality !== 'all' && r.score_quality !== journalFilter.quality) return false;
        if (journalFilter.winsOnly && r.win !== true) return false;
        return true;
      });
    }

    function renderJournal(journal) {
      journalCache = journal || null;
      const kpis = document.getElementById('journalKpis');
      const split = document.getElementById('journalSplitStats');
      const body = document.getElementById('journalBody');
      const symSel = document.getElementById('fltSymbol');
      if (!journal) {
        if (body) body.innerHTML = '<tr><td colspan="8">ژورنال خالی است</td></tr>';
        return;
      }
      const s = journal.summary || {};
      const live = s.live || {};
      const seed = s.seed || {};
      if (split) {
        split.innerHTML =
          '<div class="box"><h4>زنده</h4><div class="muted">ردیف ' + (live.n_rows || 0) +
          ' · بسته ' + (live.n_closed || 0) + ' · برد ' + fmtPct(live.win_rate || 0) +
          '</div></div>' +
          '<div class="box"><h4>بک‌فیل</h4><div class="muted">ردیف ' + (seed.n_rows || 0) +
          ' · بسته ' + (seed.n_closed || 0) + ' · برد ' + fmtPct(seed.win_rate || 0) +
          '</div></div>';
      }
      if (kpis) {
        kpis.innerHTML =
          '<div class="kpi"><span>کل ردیف</span><b>' + (s.n_rows || 0) + '</b></div>' +
          '<div class="kpi"><span>بسته‌شده</span><b>' + (s.n_closed || 0) + '</b></div>' +
          '<div class="kpi"><span>برد کل</span><b>' + fmtPct(s.win_rate || 0) + '</b></div>' +
          '<div class="kpi"><span>میانگین بازده</span><b class="mono">' +
          fmtNum(s.avg_pnl_r || 0, 2) + '</b></div>';
      }
      if (symSel) {
        const current = journalFilter.symbol || 'all';
        const syms = {};
        (journal.rows || []).forEach(function (r) {
          if (r.symbol) syms[r.symbol] = true;
        });
        symSel.innerHTML = '<option value="all">همه نمادها</option>';
        Object.keys(syms).sort().forEach(function (sym) {
          const opt = document.createElement('option');
          opt.value = sym; opt.textContent = sym;
          symSel.appendChild(opt);
        });
        symSel.value = syms[current] || current === 'all' ? current : 'all';
      }
      const rows = filteredJournalRows(journal.rows || []);
      if (!body) return;
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="8">با این فیلتر موردی نیست</td></tr>';
      } else {
        body.innerHTML = rows.map(function (r) {
          const g = (r.signal_time && r.signal_time.gregorian) || '—';
          const j = (r.signal_time && r.signal_time.jalali) || '';
          const cls = r.win === true ? 'up' : (r.win === false ? 'down' : '');
          const rTxt = r.pnl_r == null ? '—' : ((r.pnl_r >= 0 ? '+' : '') + fmtNum(r.pnl_r, 2));
          return '<tr>' +
            '<td>' + dualHtml(g, j) + '</td>' +
            '<td class="mono">' + (r.symbol || '—') + '</td>' +
            '<td>' + sidePill(r.side, r.side_fa || r.side || '—') + '</td>' +
            '<td class="mono">' + (r.entry != null ? r.entry : '—') + '</td>' +
            '<td class="mono">' + (r.score != null ? (r.score + '/24') : '—') + '</td>' +
            '<td>' + resultPill(r.result_fa || '—', r.win === true ? 'win' : (r.win === false ? 'loss' : 'neutral')) + '</td>' +
            '<td class="mono ' + cls + '">' + rTxt + '</td>' +
            '<td>' + (r.source_fa || r.source || '—') + '</td>' +
            '</tr>';
        }).join('');
      }
      renderCalendar(journal.calendar || null);
    }

    function wireJournalFilters() {
      const src = document.getElementById('fltSource');
      const sym = document.getElementById('fltSymbol');
      const q = document.getElementById('fltQuality');
      const wins = document.getElementById('fltWins');
      function apply() {
        if (journalCache) renderJournal(journalCache);
      }
      if (src) src.addEventListener('change', function () {
        journalFilter.source = src.value; apply();
      });
      if (sym) sym.addEventListener('change', function () {
        journalFilter.symbol = sym.value; apply();
      });
      if (q) q.addEventListener('change', function () {
        journalFilter.quality = q.value; apply();
      });
      if (wins) wins.addEventListener('click', function () {
        journalFilter.winsOnly = !journalFilter.winsOnly;
        wins.dataset.on = journalFilter.winsOnly ? '1' : '0';
        wins.classList.toggle('active', journalFilter.winsOnly);
        wins.textContent = journalFilter.winsOnly ? 'فقط بردها ✓' : 'فقط بردها';
        apply();
      });
    }

    function renderEquity(preset) {
      const svg = document.getElementById('equityChart');
      const lead = document.getElementById('equityLead');
      if (!svg || !perfData) return;
      const pack = (perfData.equity_curves || {})[preset] || {};
      const series = pack.BTC || [];
      if (lead) {
        lead.textContent = series.length
          ? ('منحنی سرمایه بیت‌کوین · ' + presetLabelFa(preset))
          : 'برای این حالت هنوز منحنی سرمایه نیست.';
      }
      if (!series.length) {
        svg.innerHTML = '';
        return;
      }
      const w = 800, h = 220, pad = 18;
      const eqs = series.map(function (p) { return p.equity; });
      const dds = series.map(function (p) { return p.drawdown; });
      const minE = Math.min.apply(null, eqs);
      const maxE = Math.max.apply(null, eqs);
      const maxD = Math.max.apply(null, dds.concat([0.01]));
      function x(i) { return pad + (i / (series.length - 1 || 1)) * (w - pad * 2); }
      function yE(v) {
        const span = (maxE - minE) || 1;
        return h - pad - ((v - minE) / span) * (h - pad * 2);
      }
      function yD(v) {
        return pad + (v / maxD) * (h - pad * 2) * 0.45;
      }
      const eqPath = series.map(function (p, i) {
        return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + yE(p.equity).toFixed(1);
      }).join(' ');
      const ddPath = series.map(function (p, i) {
        return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + yD(p.drawdown).toFixed(1);
      }).join(' ');
      svg.innerHTML =
        '<path d="' + eqPath + '" fill="none" stroke="#3fd0c9" stroke-width="2.2" />' +
        '<path d="' + ddPath + '" fill="none" stroke="#ff6b6b" stroke-width="1.4" opacity="0.85" />';
    }

    function renderTestnet(tn) {
      const lead = document.getElementById('testnetLead');
      const warn = document.getElementById('testnetWarn');
      const kpis = document.getElementById('testnetKpis');
      if (!lead || !kpis) return;
      if (!tn) {
        lead.textContent = 'وضعیت تست‌نت هنوز نیست.';
        kpis.innerHTML = '';
        return;
      }
      lead.textContent = faUi(tn.note_fa || 'تست‌نت فیوچرز');
      if (warn) {
        warn.textContent = tn.orders_enabled
          ? 'سفارش تست‌نت مسلح است — هنوز شبکه اصلی نیست.'
          : 'سفارش تست‌نت خاموش است.';
      }
      const bal = tn.usdt_balance != null ? fmtNum(tn.usdt_balance, 2) : '—';
      kpis.innerHTML =
        '<div class="kpi"><span>شبکه</span><b>تست‌نت</b></div>' +
        '<div class="kpi"><span>کلید</span><b>' + (tn.credentials_present ? 'هست' : 'نیست') + '</b></div>' +
        '<div class="kpi"><span>سفارش</span><b>' + (tn.orders_enabled ? 'مسلح' : 'خاموش') + '</b></div>' +
        '<div class="kpi"><span>موجودی USDT</span><b class="mono">' + bal + '</b></div>';
    }

    function renderIndexDemoAccount(demo) {
      const lead = document.getElementById('indexDemoLead');
      const kpis = document.getElementById('indexDemoKpis');
      const body = document.getElementById('indexDemoTradesBody');
      if (!lead || !kpis || !body) return;
      if (!demo) {
        lead.textContent = 'حساب Demo مجازی شاخص‌ها هنوز ساخته نشده.';
        body.innerHTML = '<tr><td colspan="7">داده‌ای نیست</td></tr>';
        return;
      }
      lead.textContent = faUi(demo.note_fa || 'حساب دمو مجازی روی نزدک، اس‌اند‌پی و داوجونز.');
      const pnlCls = (demo.total_pnl || 0) >= 0 ? 'up' : 'down';
      kpis.innerHTML =
        '<div class="kpi"><span>سرمایه مجازی</span><b class="mono">' + fmtNum(demo.equity, 0) + '</b></div>' +
        '<div class="kpi ' + (demo.total_pnl >= 0 ? 'up-card' : 'down-card') + '"><span>سود/زیان</span><b class="mono ' + pnlCls + '">' +
          ((demo.total_pnl >= 0 ? '+' : '') + fmtNum(demo.total_pnl, 0)) + '</b></div>' +
        '<div class="kpi"><span>برد بسته‌شده</span><b>' + fmtPct(demo.win_rate || 0) +
          ' · ' + (demo.n_closed || 0) + '</b></div>' +
        '<div class="kpi"><span>قدرت سود</span><b class="mono">' +
          (demo.profit_factor == null ? '∞' : fmtNum(demo.profit_factor, 2)) + '</b></div>';
      const rows = demo.recent_trades || [];
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="7">هنوز معاملهٔ دمو شاخص نیست</td></tr>';
        return;
      }
      body.innerHTML = rows.map(function (t) {
        const sideFa = t.side === 'long' ? 'خرید' : 'فروش';
        const g = (t.signal_time && t.signal_time.gregorian) || '—';
        const j = (t.signal_time && t.signal_time.jalali) || '';
        const pnl = t.pnl_usdt;
        const pnlTxt = pnl == null ? '—' : ((pnl >= 0 ? '+' : '') + fmtNum(pnl, 2));
        const pnlC = pnl == null ? '' : (pnl >= 0 ? 'up' : 'down');
        const res = t.status === 'open' ? 'باز' : (t.win ? 'برد' : (t.win === false ? 'باخت' : t.status));
        return '<tr>' +
          '<td>' + dualHtml(g, j) + '</td>' +
          '<td>' + (t.symbol || '—') + '</td>' +
          '<td>' + sidePill(t.side, sideFa) + '</td>' +
          '<td class="mono">' + (t.entry_fill != null ? fmtNum(t.entry_fill, 2) : '—') + '</td>' +
          '<td class="mono">' + (t.exit_fill != null ? fmtNum(t.exit_fill, 2) : '—') + '</td>' +
          '<td class="mono ' + pnlC + '">' + pnlTxt + '</td>' +
          '<td>' + resultPill(res, t.win ? 'win' : (t.win === false ? 'loss' : 'neutral')) + '</td>' +
          '</tr>';
      }).join('');
    }

    function renderDemoAccount(demo, readiness) {
      const lead = document.getElementById('demoLead');
      const warn = document.getElementById('demoWarn');
      const kpis = document.getElementById('demoKpis');
      const body = document.getElementById('demoTradesBody');
      if (!lead || !kpis || !body) return;
      if (!demo) {
        lead.textContent = 'حساب Demo مجازی هنوز ساخته نشده.';
        body.innerHTML = '<tr><td colspan="7">داده‌ای نیست</td></tr>';
        return;
      }
      lead.textContent = faUi(demo.note_fa || 'حساب دمو مجازی روی سیگنال‌های قوانین کامل.');
      if (warn) {
        const ready = readiness && readiness.phase2_ready;
        warn.textContent = ready
          ? faUi(demo.phase2_ready_note_fa || 'گیت آمادگی سبز است؛ هنوز تست‌نت وصل نشده.')
          : faUi(demo.warning_fa || 'آمادگی فاز ۲ هنوز تأیید نشده — سفارش صرافی خاموش است.');
      }
      const pnlCls = (demo.total_pnl || 0) >= 0 ? 'up' : 'down';
      kpis.innerHTML =
        '<div class="kpi"><span>سرمایه مجازی</span><b class="mono">' + fmtNum(demo.equity, 0) + '</b></div>' +
        '<div class="kpi ' + (demo.total_pnl >= 0 ? 'up-card' : 'down-card') + '"><span>سود/زیان</span><b class="mono ' + pnlCls + '">' +
          ((demo.total_pnl >= 0 ? '+' : '') + fmtNum(demo.total_pnl, 0)) + '</b></div>' +
        '<div class="kpi"><span>برد بسته‌شده</span><b>' + fmtPct(demo.win_rate || 0) +
          ' · ' + (demo.n_closed || 0) + '</b></div>' +
        '<div class="kpi"><span>قدرت سود</span><b class="mono">' +
          (demo.profit_factor == null ? '∞' : fmtNum(demo.profit_factor, 2)) + '</b></div>';

      const rows = demo.recent_trades || [];
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="7">هنوز معاملهٔ Demo نیست</td></tr>';
        return;
      }
      body.innerHTML = rows.map(function (t) {
        const sideFa = t.side === 'long' ? 'خرید' : 'فروش';
        const g = (t.signal_time && t.signal_time.gregorian) || '—';
        const j = (t.signal_time && t.signal_time.jalali) || '';
        const pnl = t.pnl_usdt;
        const pnlTxt = pnl == null ? '—' : ((pnl >= 0 ? '+' : '') + fmtNum(pnl, 2));
        const pnlC = pnl == null ? '' : (pnl >= 0 ? 'up' : 'down');
        const res = t.status === 'open' ? 'باز' : (t.win ? 'برد' : (t.win === false ? 'باخت' : t.status));
        return '<tr>' +
          '<td>' + dualHtml(g, j) + '</td>' +
          '<td>' + (t.symbol || '—') + '</td>' +
          '<td>' + sidePill(t.side, sideFa) + '</td>' +
          '<td class="mono">' + (t.entry_fill != null ? fmtNum(t.entry_fill, 2) : '—') + '</td>' +
          '<td class="mono">' + (t.exit_fill != null ? fmtNum(t.exit_fill, 2) : '—') + '</td>' +
          '<td class="mono ' + pnlC + '">' + pnlTxt + '</td>' +
          '<td>' + resultPill(res, t.win ? 'win' : (t.win === false ? 'loss' : 'neutral')) + '</td>' +
          '</tr>';
      }).join('');
    }

    async function loadLive() {
      const chip = document.getElementById('statusChip');
      const state = document.getElementById('signalState');
      const detail = document.getElementById('signalDetail');
      const scoreEl = document.getElementById('signalScore');
      try {
        const res = await fetch('./live.json?ts=' + Date.now(), { cache: 'no-store' });
        if (!res.ok) throw new Error('missing');
        const data = await res.json();
        setStatusChip('online', 'آنلاین · وصل به بازار');
        const serverAt = new Date(data.updated_at_utc).getTime();
        setPrice(Number(data.mark_price), serverAt, 'سرور · خودکار');
        if (data.nobitex && data.nobitex.ok && data.nobitex.last_price != null) {
          setNobitexPrice(data.nobitex.last_price);
        }
        (data.nobitex_markets || []).forEach(function (row) {
          if (!row || !row.ok || row.symbol === 'BTCUSDT') return;
          setNobitexAlt(row.symbol, row.nobitex, row.engine);
        });
        fetchComparePrices();
        setProjectUpdateDate(data.updated_at_utc || serverAt);
        ensureCountdown(serverAt);
        const lastCloseEl = document.getElementById('lastClose');
        if (lastCloseEl) lastCloseEl.textContent = fmtPrice(data.last_close);
        (data.index_watch || []).forEach(function (row) {
          const el = document.getElementById('idx' + row.symbol);
          const st = document.getElementById('st' + row.symbol);
          const card = document.getElementById('card' + row.symbol);
          if (!el) return;
          if (row.error) {
            el.textContent = '—';
            if (st) st.textContent = 'داده شاخص الان نیامد';
            if (card) {
              card.classList.remove('hot', 'idle');
              card.classList.add('miss');
            }
            return;
          }
          el.textContent = fmtIndexPrice(row.mark_price);
          if (card) {
            card.classList.remove('miss');
            card.classList.toggle('hot', !!row.active_signal);
            card.classList.toggle('idle', !row.active_signal);
          }
          if (!st) return;
          if (row.active_signal) {
            const sideFa = row.active_signal.side === 'long' ? 'سیگنال خرید' : 'سیگنال فروش';
            const score = row.active_signal.score != null ? (' · امتیاز ' + row.active_signal.score) : '';
            st.textContent = sideFa + score;
          } else {
            const reason = (row.no_trade_reasons_fa && row.no_trade_reasons_fa[0]) || row.no_trade_status_fa || 'بدون معامله';
            st.textContent = faUi(reason);
          }
        });
        const modeEl = document.getElementById('systemMode');
        if (modeEl) {
          modeEl.textContent = data.orders_enabled
            ? 'معامله واقعی'
            : (data.demo_account ? 'دمو مجازی' : 'فقط نمایش');
        }
        const ordersEl = document.getElementById('ordersBadge');
        if (ordersEl) ordersEl.textContent = data.orders_enabled ? 'سفارش روشن' : 'سفارش خاموش';
        renderScoreBoard(data);
        renderScoreBreakdown(data.score_breakdown || null);
        if (data.readiness) renderReadiness(data.readiness);
        if (data.paper_journal) renderJournal(data.paper_journal);
        let indexDemo = data.index_demo_account || null;
        if (!indexDemo) {
          try {
            const demoRes = await fetch('./index_demo_account.json?ts=' + Date.now(), { cache: 'no-store' });
            if (demoRes.ok) indexDemo = await demoRes.json();
          } catch (err) {}
        }
        renderIndexDemoAccount(indexDemo);
        renderDemoAccount(data.demo_account || null, data.readiness || null);
        renderTestnet(data.testnet || null);
        const homeFacts = document.getElementById('homeFacts');
        if (homeFacts) {
          homeFacts.innerHTML =
            '<div class="fact warn"><span>وضعیت سفارش</span><b>' + (data.orders_enabled ? 'روشن' : 'خاموش') + '</b></div>' +
            '<div class="fact info"><span>حالت سامانه</span><b>' + (data.orders_enabled ? 'معامله واقعی' : 'دمو مجازی') + '</b></div>' +
            '<div class="fact focus"><span>تمرکز پایش</span><b>نزدک · اس‌اند‌پی · داو</b></div>';
        }
        renderNoTrade(data.no_trade || null);
        if (state && detail && scoreEl && data.active_signal) {
          const s = data.active_signal;
          const sideFa = s.side === 'long' ? 'خرید' : 'فروش';
          state.className = 'state hot';
          state.textContent = 'سیگنال فعال: ' + sideFa;
          detail.textContent = 'ورود ' + s.entry + '  ·  حد ضرر ' + s.stop_loss + '  ·  حد سود ' + s.take_profit;
          const qFa = qualityFa(s.score_quality, s.score_quality_fa);
          scoreEl.innerHTML = s.score != null
            ? ('امتیاز: <span class="mono">' + s.score + '/24</span> · ' + qFa)
            : 'امتیاز: —';
        } else if (state && detail && scoreEl) {
          state.className = 'state wait';
          state.textContent = 'الان سیگنال فعالی نیست';
          const reasons = (data.no_trade && data.no_trade.reasons_fa) || [];
          detail.textContent = reasons.length
            ? ('بدون معامله: ' + faUi(reasons[0]))
            : 'سیستم آنلاین است و منتظر شرایط بعدی می‌ماند';
          scoreEl.textContent = 'امتیاز: — (بدون سیگنال فعال)';
        }
      } catch (e) {
        setStatusChip('wait', 'در انتظار آپدیت');
        if (state) {
          state.className = 'state wait';
          state.textContent = 'هنوز داده زنده نیامده';
        }
        if (detail) detail.textContent = 'بعد از اولین آپدیت خودکار، اینجا قیمت و وضعیت نشان داده می‌شود.';
        if (scoreEl) scoreEl.textContent = 'امتیاز: —';
      }
    }

    async function refreshPriceNow() {
      const btn = document.getElementById('refreshBtn');
      if (!btn) return;
      btn.disabled = true;
      btn.textContent = 'در حال دریافت...';
      try {
        let price = null;
        let sourceName = null;
        let lastErr = null;
        for (const src of PRICE_SOURCES) {
          try {
            const res = await fetch(src.url, { cache: 'no-store' });
            if (!res.ok) throw new Error(src.name + ' HTTP ' + res.status);
            const data = await res.json();
            const value = src.parse(data);
            if (!Number.isFinite(value) || value <= 0) throw new Error(src.name + ' bad price');
            price = value;
            sourceName = src.name;
            break;
          } catch (err) {
            lastErr = err;
          }
        }
        if (price == null) throw lastErr || new Error('price fetch failed');
        const nowMs = Date.now();
        setPrice(price, nowMs, sourceName + ' · دستی');
        fetchComparePrices();
        setProjectUpdateDate(nowMs);
        resetCountdown(nowMs);
        setStatusChip('online', 'آنلاین · قیمت دستی تازه‌شد');
      } catch (err) {
        const sourceEl = document.getElementById('priceSource');
        if (sourceEl) sourceEl.textContent = 'خطا در رفرش';
        alert('نتوانستیم قیمت لحظه‌ای را بگیریم. چند منبع عمومی را هم امتحان کردیم.');
      } finally {
        btn.disabled = false;
        btn.textContent = 'به‌روزرسانی قیمت الان';
      }
    }

    const refreshBtn = document.getElementById('refreshBtn');
    if (refreshBtn) refreshBtn.addEventListener('click', refreshPriceNow);
    document.querySelectorAll('.perf-tab').forEach(function (btn) {
      btn.addEventListener('click', function () {
        renderMarkets(btn.getAttribute('data-preset'));
      });
    });
    document.querySelectorAll('#wfFilters button').forEach(function (btn) {
      btn.addEventListener('click', function () {
        wfMarket = btn.getAttribute('data-market') || 'NAS100';
        renderWalkForward(activePreset);
      });
    });
    wireJournalFilters();
    countdownEndsAt = readStoredCountdown();
    loadLive();
    fetchComparePrices();
    loadPerformance();
    tickCountdown();
    setInterval(loadLive, 60 * 1000);
    setInterval(tickCountdown, 1000);

  
    async function loadSmtReport() {
      const lead = document.getElementById('smtLead');
      if (!lead) return;
      try {
        const res = await fetch('./smt_report.json?ts=' + Date.now(), { cache: 'no-store' });
        if (!res.ok) throw new Error('missing');
        const data = await res.json();
        const overall = data.overall || {};
        lead.textContent = faUi(data.definition_fa || '');
        const kpis = document.getElementById('smtKpis');
        if (kpis) {
          kpis.innerHTML =
            '<div class="kpi"><span>تعداد SMT</span><b class="mono">' + (overall.n || 0) + '</b></div>' +
            '<div class="kpi"><span>برخورد جهت ۶ کندل</span><b>' + (overall.hit_rate_6 == null ? '—' : fmtPct(overall.hit_rate_6)) + '</b></div>' +
            '<div class="kpi"><span>برخورد جهت ۱۲ کندل</span><b>' + (overall.hit_rate_12 == null ? '—' : fmtPct(overall.hit_rate_12)) + '</b></div>' +
            '<div class="kpi"><span>شروع نمونه</span><b>' + ((data.sample_start && data.sample_start.jalali) || '—') + '</b></div>';
        }
        const verdict = document.getElementById('smtVerdict');
        if (verdict) verdict.textContent = faUi((data.verdict_fa || '') + ' — ' + (data.note_fa || ''));
        const pairs = document.getElementById('smtPairs');
        if (pairs) {
          pairs.innerHTML = (data.pairs || []).map(function (p) {
            const s = p.summary || {};
            return '<article class="result-card"><div class="result-top"><strong>' + p.pair + '</strong><span>' +
              (s.n || 0) + ' رویداد</span></div><div class="result-pnl">۶ کندل: ' +
              (s.hit_rate_6 == null ? '—' : fmtPct(s.hit_rate_6)) + '</div><p class="muted">۱۲ کندل: ' +
              (s.hit_rate_12 == null ? '—' : fmtPct(s.hit_rate_12)) + '</p></article>';
          }).join('');
        }
        const body = document.getElementById('smtRecentBody');
        if (body) {
          const rows = [];
          (data.pairs || []).forEach(function (p) {
            (p.recent || []).forEach(function (r) { rows.push(r); });
          });
          rows.sort(function (a, b) { return String(b.time).localeCompare(String(a.time)); });
          body.innerHTML = rows.slice(0, 12).map(function (r) {
            const side = sidePill(r.side, r.side === 'bullish' ? 'صعودی' : 'نزولی');
            const hit = r.hit_6 == null ? '—' : (r.hit_6 ? 'هم‌جهت' : 'خلاف جهت');
            const hitKind = r.hit_6 == null ? 'neutral' : (r.hit_6 ? 'win' : 'loss');
            const parts = String(r.time_label || '').split(' · ');
            const when = parts.length === 2 ? dualHtml(parts[0], parts[1]) : (r.time_label || r.time || '—');
            return '<tr><td>' + when + '</td><td>' + r.pair + '</td><td>' +
              side + '</td><td>' + r.leader + '</td><td>' + r.laggard + '</td><td>' + resultPill(hit, hitKind) + '</td></tr>';
          }).join('') || '<tr><td colspan="6">رویدادی نیست</td></tr>';
        }
      } catch (e) {
        lead.textContent = 'گزارش SMT هنوز در دسترس نیست.';
      }
    }

    function markActiveNav() {
      const file = (location.pathname.split('/').pop() || 'index.html');
      document.querySelectorAll('.site-nav a').forEach(function (a) {
        const href = a.getAttribute('href') || '';
        if (href.endsWith(file) || (file === '' && href.endsWith('index.html'))) a.classList.add('active');
      });
    }

    markActiveNav();
    loadSmtReport();
