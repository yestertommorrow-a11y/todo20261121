/* Simulated data-entry test suite. Shared by tests/run-tests.js (Node) and
 * the "Run self-test" button in the HTML page, so both check the same logic.
 * Reference pillars are cross-checked against Python lunar_python.
 */
(function (root, factory) {
  if (typeof module !== 'undefined' && module.exports) module.exports = factory();
  else root.BaZiTests = factory();
})(this, function () {
  'use strict';
  const base = {
    name: 'Test Person', gender: 'Male', calendar: 'Gregorian / Western', date: '1990-05-20', time: '14:30', seconds: '00',
    unknownTime: false, leapMonth: false, place: 'Singapore', country: 'Singapore', timezone: 'UTC+08:00',
    latitude: '1.3521', longitude: '103.8198', trueSolar: false, notes: '', dayunRule: 'Male-pattern',
  };
  const NOW = new Date(2026, 5, 1); // fixed "today" so results don't drift
  const gz = (r) => r.pillars.map((p) => p.ganZhi).join(' ');

  function expectThrow(fn, re) {
    try { fn(); } catch (e) { if (re && !re.test(e.message)) throw new Error('wrong error: ' + e.message); return 'threw: ' + e.message; }
    throw new Error('expected an error, none thrown');
  }
  function eq(actual, expected, what) {
    if (JSON.stringify(actual) !== JSON.stringify(expected)) throw new Error(`${what}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  }

  function cases(C, E) {
    const calc = (over) => C.calculate({ ...base, ...over }, E, NOW);
    return [
      ['Gregorian 1990-05-20 14:30 → 庚午 辛巳 乙酉 癸未', () => {
        const r = calc({}); eq(gz(r), '庚午 辛巳 乙酉 癸未', 'pillars'); eq(r.dayMaster, '乙', 'day master');
        eq(r.lunarDate, '一九九〇年四月廿六', 'lunar date'); return gz(r);
      }],
      ['Gregorian 2000-01-01 00:00 → 己卯 丙子 戊午 壬子', () => { const r = calc({ date: '2000-01-01', time: '00:00' }); eq(gz(r), '己卯 丙子 戊午 壬子', 'pillars'); return gz(r); }],
      ['立春 boundary 2024-02-04 10:00 is still 癸卯 year / 乙丑 month', () => { const r = calc({ date: '2024-02-04', time: '10:00' }); eq([r.pillars[0].ganZhi, r.pillars[1].ganZhi], ['癸卯', '乙丑'], 'year/month'); return gz(r); }],
      ['立春 boundary 2024-02-04 18:00 is 甲辰 year / 丙寅 month', () => { const r = calc({ date: '2024-02-04', time: '18:00' }); eq([r.pillars[0].ganZhi, r.pillars[1].ganZhi], ['甲辰', '丙寅'], 'year/month'); return gz(r); }],
      ['Xia leap month: 2023 闰二月 初一 → 2023-03-22', () => { const r = calc({ calendar: 'Chinese Xia Calendar / 夏历', date: '2023-02-01', leapMonth: true, time: '12:00' }); eq(r.solarDate, '2023-03-22', 'gregorian'); return r.solarDate + ' ' + r.lunarDate; }],
      ['Xia normal month: 2023 二月 初一 → 2023-02-20', () => { const r = calc({ calendar: 'Chinese Xia Calendar / 夏历', date: '2023-02-01', time: '12:00' }); eq(r.solarDate, '2023-02-20', 'gregorian'); return r.solarDate; }],
      ['Xia + True Solar Time no longer crashes (old NameError bug)', () => { const r = calc({ calendar: 'Chinese Xia Calendar / 夏历', date: '1990-04-26', trueSolar: true }); eq(r.solarDate, '1990-05-20', 'gregorian'); return r.displayTime; }],
      ['Rejects leap month that does not exist (2023 闰四月)', () => expectThrow(() => calc({ calendar: 'Chinese Xia Calendar / 夏历', date: '2023-04-01', leapMonth: true }), /leap month/)],
      ['Rejects impossible Gregorian date 2023-02-30', () => expectThrow(() => calc({ date: '2023-02-30' }), /not a real/)],
      ['Rejects bad date format 20/05/1990', () => expectThrow(() => calc({ date: '20/05/1990' }), /YYYY-MM-DD/)],
      ['Rejects bad time 25:00', () => expectThrow(() => calc({ time: '25:00' }), /HH:MM/)],
      ['Rejects seconds 75', () => expectThrow(() => calc({ seconds: '75' }), /0 and 59/)],
      ['Rejects empty name', () => expectThrow(() => calc({ name: '  ' }), /name/)],
      ['Unknown time: hour pillar marked placeholder and excluded from elements', () => {
        const r = calc({ unknownTime: true }); eq(r.pillars[3].placeholder, true, 'placeholder');
        const exp = C.elementPercentages(r.stems.slice(0, 3), r.branches.slice(0, 3));
        eq(r.elements['木'].toFixed(4), exp['木'].toFixed(4), 'wood %'); return 'hour ' + r.pillars[3].ganZhi + ' (placeholder)';
      }],
      ['Element percentages add up to 100%', () => { const r = calc({}); const s = Object.values(r.elements).reduce((a, b) => a + b, 0); eq(Math.round(s * 1e6) / 1e6, 100, 'sum'); return Object.entries(r.elements).map(([k, v]) => k + v.toFixed(1)).join(' '); }],
      ['Current Da Yun for 1990 male in 2026 is 乙酉 (old bug picked the first period)', () => { const r = calc({}); eq(r.currentDayun, '乙酉', 'current dayun'); return r.dayun.map((d) => d.startYear + d.ganZhi).join(' '); }],
      ['Gender "Other" + Female-pattern gives the Female Da Yun', () => {
        const f = calc({ gender: 'Female' }), o = calc({ gender: 'Other', dayunRule: 'Female-pattern' }), m = calc({ gender: 'Other', dayunRule: 'Male-pattern' });
        eq(o.dayun.map((d) => d.ganZhi), f.dayun.map((d) => d.ganZhi), 'female pattern');
        eq(m.dayun.map((d) => d.ganZhi), calc({}).dayun.map((d) => d.ganZhi), 'male pattern');
        return 'F: ' + f.dayun.slice(0, 3).map((d) => d.ganZhi).join(' ');
      }],
      ['True Solar Time Singapore 14:30 → −64.7 min → 13:25:17', () => { const r = calc({ trueSolar: true }); eq(r.displayTime, '13:25:17', 'time'); return r.solarNote; }],
      ['True Solar Time uses the time-zone meridian (New York UTC−05:00)', () => { const r = calc({ trueSolar: true, timezone: 'UTC-05:00', longitude: '-74.006' }); eq(r.trueSolar.correction.toFixed(1), '4.0', 'correction'); return r.solarNote; }],
      ['2026 annual pillar is 丙午; 午 combines with natal 未', () => {
        const r = calc({}); eq(r.currentYearPillar, '丙午', 'pillar');
        if (!r.currentYearAnalysis.interactions.some((x) => /combines with natal branch 未/.test(x))) throw new Error('午未 combination not found');
        return r.currentYearAnalysis.interactions.join('; ');
      }],
      ['Annual year selector: 2027 → 丁未', () => { const r = calc({}); eq(C.annual(r, E, 2027).pillar, '丁未', '2027'); return '丁未'; }],
      ['Branch relations: 子午 clash and 申子辰 Three Harmony detected', () => { const rel = C.branchRelations(['申', '子', '辰', '午']); if (!rel.includes('三合: 申 子 辰') || !rel.some((x) => x.startsWith('六冲: 子午'))) throw new Error(rel.join(',')); return rel.join(' | '); }],
      ['Twelve Growth: 长生 positions 甲亥 乙午 丙寅 丁酉 戊寅 己酉 庚巳 辛子 壬申 癸卯', () => {
        const want = { 甲: '亥', 乙: '午', 丙: '寅', 丁: '酉', 戊: '寅', 己: '酉', 庚: '巳', 辛: '子', 壬: '申', 癸: '卯' };
        for (const s of C.STEMS) eq(C.GROWTH_BY_STEM[s][want[s]], '长生', s + ' 长生');
        // yang stems step forward through the branches, yin stems backward
        const order = ['长生', '沐浴', '冠带', '临官', '帝旺', '衰', '病', '死', '墓', '绝', '胎', '养'];
        C.STEMS.forEach((s, si) => {
          const start = C.BRANCHES.indexOf(want[s]), dir = si % 2 === 0 ? 1 : -1;
          order.forEach((st, k) => eq(C.GROWTH_BY_STEM[s][C.BRANCHES[(start + dir * k + 120) % 12]], st, `${s} ${st}`));
        });
        return 'all 120 cells match';
      }],
      ['Ten Gods table matches the element/polarity rule for all 100 pairs', () => {
        const yy = (s) => C.STEMS.indexOf(s) % 2;
        C.STEMS.forEach((dm) => C.STEMS.forEach((t) => {
          const a = C.STEM_ELEMENT[dm], b = C.STEM_ELEMENT[t], same = yy(dm) === yy(t);
          const [prod, ctrl, ctrlBy] = C.ELEMENT_CYCLE[a];
          let g;
          if (a === b) g = same ? '比肩' : '劫财';
          else if (b === prod) g = same ? '食神' : '伤官';
          else if (b === ctrl) g = same ? '偏财' : '正财';
          else if (b === ctrlBy) g = same ? '七杀' : '正官';
          else g = same ? '偏印' : '正印';
          eq(C.tenGod(dm, t), g, dm + t);
        }));
        return '100/100';
      }],
      ['Na Yin: 甲子 海中金, 丙寅 炉中火, 癸亥 大海水', () => { eq([C.NA_YIN['甲子'], C.NA_YIN['丙寅'], C.NA_YIN['癸亥']], ['海中金', '炉中火', '大海水'], 'nayin'); return 'ok'; }],
      ['CSV: save → update same ID → round-trip with commas, quotes, Chinese', () => {
        const recs = [];
        const r1 = C.recordFromResult(calc({ notes: 'Likes "tea", lives in 新加坡,\nline 2' }), 'R1', NOW);
        eq(C.upsert(recs, r1), 'saved', 'first save');
        const r2 = C.recordFromResult(calc({ name: 'Renamed' }), 'R1', NOW);
        eq(C.upsert(recs, r2), 'updated', 'second save');
        C.upsert(recs, C.recordFromResult(calc({ name: '王小明', date: '1985-10-03', calendar: 'Chinese Xia Calendar / 夏历', leapMonth: false }), 'R2', NOW));
        const back = C.parseCSV(C.toCSV(recs));
        eq(back.length, 2, 'rows'); eq(back[0].Name, 'Renamed', 'updated name'); eq(back[1].Name, '王小明', 'chinese');
        const withNote = C.parseCSV(C.toCSV([r1]))[0]; eq(withNote.Notes, r1.Notes, 'notes round-trip');
        return `${back.length} rows, header ${C.CSV_FIELDS.length} columns`;
      }],
      ['Two blank-ID records saved in the same second get different IDs', () => {
        const recs = [];
        C.upsert(recs, C.recordFromResult(calc({}), '', NOW, recs.map((x) => x.Record_ID)));
        const how = C.upsert(recs, C.recordFromResult(calc({ name: 'B' }), '', NOW, recs.map((x) => x.Record_ID)));
        eq(how, 'saved', 'second save'); eq(recs.length, 2, 'rows'); return recs.map((x) => x.Record_ID).join(', ');
      }],
      ['CSV load → recalculate gives identical pillars (incl. leap month)', () => {
        const inp = { calendar: 'Chinese Xia Calendar / 夏历', date: '2023-02-01', leapMonth: true, gender: 'Other', dayunRule: 'Female-pattern' };
        const a = calc(inp);
        const rec = C.parseCSV(C.toCSV([C.recordFromResult(a, 'X', NOW)]))[0];
        const b = C.calculate(C.inputFromRecord(rec), E, NOW);
        eq(gz(b), gz(a), 'pillars'); eq(b.dayun.map((d) => d.ganZhi), a.dayun.map((d) => d.ganZhi), 'dayun'); return gz(b);
      }],
      ['Reads a CSV written by the old Python version (no Leap_Month column)', () => {
        const old = '﻿Record_ID,Name,Gender,Input_Calendar,Input_Date,Birth_Time,Seconds,Birth_Time_Unknown\r\n20250101,Old Row,Female,Gregorian / Western,1975-08-15,06:10,00,False\r\n';
        const rec = C.parseCSV(old)[0]; const r = C.calculate(C.inputFromRecord(rec), E, NOW);
        eq(r.input.leapMonth, false, 'leap default'); return gz(r);
      }],
      ['Text report contains pillars, Da Yun and disclaimer', () => {
        const t = C.report(calc({})); for (const s of ['庚午', '大运', 'DISCLAIMER', '乙酉']) if (!t.includes(s)) throw new Error('missing ' + s);
        return t.split('\n').length + ' lines';
      }],
    ];
  }

  function run(C, E) {
    return cases(C, E).map(([name, fn]) => {
      try { return { name, ok: true, detail: String(fn() ?? '') }; } catch (e) { return { name, ok: false, detail: e.message }; }
    });
  }

  return { base, NOW, run };
});
