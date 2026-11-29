/* BaZi 八字 calculation core — a JavaScript port of BaZi_Analyzer_GUI.py.
 * Pure logic, no DOM. Runs in the browser (window.BaZiCore) and in Node
 * (module.exports) so the same code can be tested with simulated entries.
 * Calendar engine: lunar-javascript (same author/API as Python lunar_python).
 */
(function (root, factory) {
  if (typeof module !== 'undefined' && module.exports) module.exports = factory();
  else root.BaZiCore = factory();
})(this, function () {
  'use strict';

  const STEMS = [...'甲乙丙丁戊己庚辛壬癸'];
  const BRANCHES = [...'子丑寅卯辰巳午未申酉戌亥'];
  const ELEMENTS = [...'木火土金水'];

  const STEM_ELEMENT = { 甲: '木', 乙: '木', 丙: '火', 丁: '火', 戊: '土', 己: '土', 庚: '金', 辛: '金', 壬: '水', 癸: '水' };
  const STEM_YINYANG = { 甲: '阳', 乙: '阴', 丙: '阳', 丁: '阴', 戊: '阳', 己: '阴', 庚: '阳', 辛: '阴', 壬: '阳', 癸: '阴' };
  const BRANCH_ELEMENT = { 子: '水', 丑: '土', 寅: '木', 卯: '木', 辰: '土', 巳: '火', 午: '火', 未: '土', 申: '金', 酉: '金', 戌: '土', 亥: '水' };
  const BRANCH_YINYANG = { 子: '阳', 丑: '阴', 寅: '阳', 卯: '阴', 辰: '阳', 巳: '阴', 午: '阳', 未: '阴', 申: '阳', 酉: '阴', 戌: '阳', 亥: '阴' };
  const HIDDEN_STEMS = {
    子: ['癸'], 丑: ['己', '癸', '辛'], 寅: ['甲', '丙', '戊'], 卯: ['乙'],
    辰: ['戊', '乙', '癸'], 巳: ['丙', '戊', '庚'], 午: ['丁', '己'], 未: ['己', '丁', '乙'],
    申: ['庚', '壬', '戊'], 酉: ['辛'], 戌: ['戊', '辛', '丁'], 亥: ['壬', '甲'],
  };
  // produces, controls, controlled-by
  const ELEMENT_CYCLE = { 木: ['火', '土', '金'], 火: ['土', '金', '水'], 土: ['金', '水', '木'], 金: ['水', '木', '火'], 水: ['木', '火', '土'] };

  // Ten Gods — same values as the Python TEN_GODS table, written as rows
  // (row = Day Master, column order = 甲乙丙丁戊己庚辛壬癸).
  const TEN_GOD_ROWS = {
    甲: '比肩 劫财 食神 伤官 偏财 正财 七杀 正官 偏印 正印',
    乙: '劫财 比肩 伤官 食神 正财 偏财 正官 七杀 正印 偏印',
    丙: '偏印 正印 比肩 劫财 食神 伤官 偏财 正财 七杀 正官',
    丁: '正印 偏印 劫财 比肩 伤官 食神 正财 偏财 正官 七杀',
    戊: '七杀 正官 偏印 正印 比肩 劫财 食神 伤官 偏财 正财',
    己: '正官 七杀 正印 偏印 劫财 比肩 伤官 食神 正财 偏财',
    庚: '偏财 正财 七杀 正官 偏印 正印 比肩 劫财 食神 伤官',
    辛: '正财 偏财 正官 七杀 正印 偏印 劫财 比肩 伤官 食神',
    壬: '食神 伤官 偏财 正财 七杀 正官 偏印 正印 比肩 劫财',
    癸: '伤官 食神 正财 偏财 正官 七杀 正印 偏印 劫财 比肩',
  };
  const TEN_GODS = {};
  for (const dm of STEMS) TEN_GOD_ROWS[dm].split(' ').forEach((g, i) => { TEN_GODS[dm + STEMS[i]] = g; });
  const tenGod = (dm, s) => TEN_GODS[dm + s] || '';

  // Twelve Growth Stages, branch order 子..亥.
  // FIX vs. Python v2: the 庚/辛/壬/癸 rows there were wrong (e.g. 庚 showed
  // 冠带 at 巳 instead of 长生). Correct 长生 positions: 甲亥 乙午 丙戊寅
  // 丁己酉 庚巳 辛子 壬申 癸卯 — yang stems run forward, yin stems backward.
  const GROWTH_ROWS = {
    甲: '沐浴 冠带 临官 帝旺 衰 病 死 墓 绝 胎 养 长生',
    乙: '病 衰 帝旺 临官 冠带 沐浴 长生 养 胎 绝 墓 死',
    丙: '胎 养 长生 沐浴 冠带 临官 帝旺 衰 病 死 墓 绝',
    丁: '绝 墓 死 病 衰 帝旺 临官 冠带 沐浴 长生 养 胎',
    戊: '胎 养 长生 沐浴 冠带 临官 帝旺 衰 病 死 墓 绝',
    己: '绝 墓 死 病 衰 帝旺 临官 冠带 沐浴 长生 养 胎',
    庚: '死 墓 绝 胎 养 长生 沐浴 冠带 临官 帝旺 衰 病',
    辛: '长生 养 胎 绝 墓 死 病 衰 帝旺 临官 冠带 沐浴',
    壬: '帝旺 衰 病 死 墓 绝 胎 养 长生 沐浴 冠带 临官',
    癸: '临官 冠带 沐浴 长生 养 胎 绝 墓 死 病 衰 帝旺',
  };
  const GROWTH_BY_STEM = {};
  for (const s of STEMS) {
    GROWTH_BY_STEM[s] = {};
    GROWTH_ROWS[s].split(' ').forEach((g, i) => { GROWTH_BY_STEM[s][BRANCHES[i]] = g; });
  }

  const BRANCH_RELATIONS = {
    六合: [['子', '丑'], ['寅', '亥'], ['卯', '戌'], ['辰', '酉'], ['巳', '申'], ['午', '未']],
    六冲: [['子', '午'], ['丑', '未'], ['寅', '申'], ['卯', '酉'], ['辰', '戌'], ['巳', '亥']],
    六害: [['子', '未'], ['丑', '午'], ['寅', '巳'], ['卯', '辰'], ['申', '亥'], ['酉', '戌']],
    六破: [['子', '酉'], ['丑', '辰'], ['寅', '亥'], ['卯', '午'], ['巳', '申'], ['未', '戌']],
    三合: [['申', '子', '辰'], ['亥', '卯', '未'], ['寅', '午', '戌'], ['巳', '酉', '丑']],
    三会: [['寅', '卯', '辰'], ['巳', '午', '未'], ['申', '酉', '戌'], ['亥', '子', '丑']],
  };

  const NA_YIN_NAMES = ('海中金 炉中火 大林木 路旁土 剑锋金 山头火 涧下水 城头土 白蜡金 杨柳木 ' +
    '泉中水 屋上土 霹雳火 松柏木 长流水 砂中金 山下火 平地木 壁上土 金箔金 ' +
    '覆灯火 天河水 大驿土 钗钏金 桑柘木 大溪水 沙中土 天上火 石榴木 大海水').split(' ');
  const NA_YIN = {};
  for (let i = 0; i < 60; i++) NA_YIN[STEMS[i % 10] + BRANCHES[i % 12]] = NA_YIN_NAMES[Math.floor(i / 2)];

  const NA_YIN_INFO = {
    海中金: ['Gold in the Sea', 'valuable, but hidden deep — strength that needs patience to surface.'],
    炉中火: ['Furnace Fire', 'fire that has been shaped for a purpose — controlled, productive intensity.'],
    大林木: ['Great Forest Wood', 'a whole forest, not one tree — growth on a large, steady scale.'],
    路旁土: ['Roadside Earth', 'ground everyone walks on — humble, practical, gets used constantly.'],
    剑锋金: ['Sword-Edge Gold', 'metal sharpened into a blade — decisive, cutting straight to the point.'],
    山头火: ['Mountain-Top Fire', 'a beacon seen from far away — visible, bold, hard to ignore.'],
    涧下水: ['Mountain Stream Water', 'a fast, narrow stream — energetic but finds a fixed, determined course.'],
    城头土: ['City-Wall Earth', 'a wall built to protect a city — sturdy, defensive, built to last.'],
    白蜡金: ['White Wax Gold', 'soft, pliable metal — adaptable strength rather than raw hardness.'],
    杨柳木: ['Willow Wood', 'a tree that bends in the wind without snapping — graceful flexibility.'],
    泉中水: ['Spring Water', 'water bubbling up fresh from the ground — a quiet, renewing source.'],
    屋上土: ['Rooftop Earth', 'the tiles that shelter a home — protective, keeps others dry and safe.'],
    霹雳火: ['Thunderbolt Fire', 'a lightning strike — sudden, dramatic, over in an instant.'],
    松柏木: ['Pine Wood', 'an evergreen that survives winter — resilience that outlasts hard times.'],
    长流水: ['Flowing River Water', 'a long river that never stops moving — steady persistence over distance.'],
    砂中金: ['Gold in Sand', 'treasure mixed into sand — real value that takes effort to sift out.'],
    山下火: ['Mountain-Foot Fire', 'a campfire at the base of a mountain — warm, grounded, easy to gather around.'],
    平地木: ['Wood on Flat Land', 'a tree with room to spread out — steady, unforced growth.'],
    壁上土: ['Wall-Top Earth', 'plaster on a wall — refined, finishing touches rather than raw ground.'],
    金箔金: ['Gold Foil', 'gold hammered paper-thin — beautiful and valuable, but delicate.'],
    覆灯火: ['Lamp Fire', 'a small flame under a lampshade — a quiet, focused light for close work.'],
    天河水: ['River-in-the-Sky Water', 'rain falling from a wide sky — reach and generosity, not confined to one channel.'],
    大驿土: ['Highway Earth', 'a well-travelled road — connects people and places, always in use.'],
    钗钏金: ['Jewelry Gold', 'gold shaped into an ornament — valued for beauty and meaning, not brute force.'],
    桑柘木: ['Mulberry Wood', 'a tree that feeds silkworms — quietly productive, supports other things growing.'],
    大溪水: ['Great Stream Water', 'a wide, fast-moving stream — strong momentum, hard to redirect once flowing.'],
    沙中土: ['Earth in Sand', 'loose ground — flexible and easily reshaped, less about fixed structure.'],
    天上火: ['Sky Fire', 'the sun itself — a source of light and warmth for everyone, not just one place.'],
    石榴木: ['Pomegranate Wood', 'a tree bearing many seeds in one fruit — abundance held closely together.'],
    大海水: ['Great Sea Water', 'the ocean — vast, deep, and capable of holding almost anything.'],
  };

  const ELEMENT_INFO = {
    木: ['Wood', 'Like a growing plant or tree: growth, planning, and ideas taking root. Bends in the wind rather than snapping — flexible, but always reaching upward.'],
    火: ['Fire', 'Like a flame or a spotlight: passion, visibility, and quick action. Warms and lights up a room, but needs fuel or it burns out fast.'],
    土: ['Earth', 'Like solid ground: stability, patience, and trustworthiness. The reliable foundation that everything else is built on.'],
    金: ['Metal', 'Like a blade or a well-made tool: precision, discipline, and follow-through. Cuts through clutter and gets straight to the point.'],
    水: ['Water', 'Like a river: adaptable and resourceful. Finds a way around any obstacle instead of fighting it head-on.'],
  };

  const TEN_GOD_INFO = {
    比肩: ['Companion', 'Like a sibling the same age as you — an equal with the same skills, sometimes a teammate, sometimes quiet competition.'],
    劫财: ['Rival', 'Like a competitive friend who wants the same things you do — supportive, but can also pull resources away from you.'],
    食神: ['Natural Talent', 'A hobby or skill that comes easily and feels good to do — like cooking a favourite dish without any stress.'],
    伤官: ['The Maverick', 'A bold, creative streak that likes to break the rules to make something original — brilliant, but can clash with authority.'],
    正财: ['Steady Paycheck', 'Income you can count on, like a regular salary — earned through consistent, dependable effort.'],
    偏财: ['Windfall', 'Money or opportunity that arrives in bursts — a bonus, a lucky deal, a side venture that suddenly pays off.'],
    正官: ['The Rulebook', 'A fair boss, a mentor, or the law — structure and accountability that keep you on a steady, respected path.'],
    七杀: ['The Drill Sergeant', 'Pressure and challenge, like a strict coach — pushes you hard, which can build real strength or wear you down.'],
    正印: ['The Mentor', 'A nurturing teacher or parent figure — support, protection, and guidance that help you grow at your own pace.'],
    偏印: ['The Unconventional Mentor', 'Support that comes in a less traditional shape — a self-taught expert, a step-parent, an unusual source of wisdom that still helps you grow.'],
  };

  const GROWTH_STAGE_INFO = {
    长生: ['Birth', "A baby's first cry — new energy just beginning, full of potential but still fragile."],
    沐浴: ['First Bath', "A toddler's growing pains — vulnerable, and mistakes here can sting."],
    冠带: ['Coming of Age', 'A teenager taking on their first real responsibilities and sense of identity.'],
    临官: ['Starting Out', 'A young adult starting their first real job — capable, eager, on the rise.'],
    帝旺: ['Peak of Power', 'Someone at the height of their career — confident and in full command.'],
    衰: ['Past the Peak', 'Just after the height of success — still strong, but momentum is fading.'],
    病: ['Under the Weather', 'Feeling unwell — energy is low and everything takes more effort.'],
    死: ['End of a Chapter', 'This particular burst of energy has run its course and is winding down.'],
    墓: ['In Storage', 'Resources tucked away and saved up — quiet, not being actively used right now.'],
    绝: ['Empty', 'The lowest point, completely spent — but also the calm right before something new begins.'],
    胎: ['Conception', 'A seed just planted — unseen potential quietly starting to form.'],
    养: ['Nurtured', 'A baby being cared for before birth — growing quietly, being prepared to arrive.'],
  };

  const RELATION_INFO = {
    六合: ['Six Combinations', 'Like two best friends who click instantly and team up — a bond that tends to smooth things over.'],
    六冲: ['Six Clashes', 'Like a head-on collision — sudden change, friction, or a wake-up call between the two areas of life involved.'],
    六害: ['Six Harms', "Like a 'frenemy' — seems friendly on the surface, but can quietly undermine you when the opportunity comes up."],
    六破: ['Six Breaks', 'Like a hairline crack — looks fine day-to-day, but is a weak point under real pressure.'],
    三合: ['Three Harmony', "Like three people from different backgrounds forming a strong alliance — together they're far stronger than any one alone."],
    三会: ['Three Meetings', "Like an entire neighbourhood banding together — three close 'neighbour' branches combine into one powerful, unified force."],
  };

  const PILLAR_LABELS = ['Year / 年柱', 'Month / 月柱', 'Day / 日柱', 'Hour / 时柱'];

  // ------------------------------------------------------------------
  // Pure helpers
  // ------------------------------------------------------------------
  const pad = (n, w = 2) => String(n).padStart(w, '0');

  function branchRelations(branches) {
    // `branches` may contain null for an unknown hour; those slots are skipped.
    const found = [];
    for (const [name, patterns] of Object.entries(BRANCH_RELATIONS)) {
      for (const p of patterns) {
        if (p.length === 2) {
          const [a, b] = p;
          branches.forEach((x, i) => {
            if (x !== a) return;
            branches.forEach((y, j) => {
              if (i !== j && y === b) {
                const item = `${name}: ${a}${b} (${i + 1}柱-${j + 1}柱)`;
                if (!found.includes(item)) found.push(item);
              }
            });
          });
        } else if (p.every((x) => branches.includes(x))) {
          const item = `${name}: ${p.join(' ')}`;
          if (!found.includes(item)) found.push(item);
        }
      }
    }
    return found;
  }

  function pairRelation(x, y) {
    const out = [];
    for (const name of ['六冲', '六合', '六害', '六破']) {
      if (BRANCH_RELATIONS[name].some(([a, b]) => (a === x && b === y) || (a === y && b === x))) out.push(name);
    }
    return out;
  }

  function elementPercentages(stems, branches) {
    const counts = { 木: 0, 火: 0, 土: 0, 金: 0, 水: 0 };
    for (const s of stems) if (STEM_ELEMENT[s]) counts[STEM_ELEMENT[s]] += 1;
    for (const b of branches) {
      if (BRANCH_ELEMENT[b]) counts[BRANCH_ELEMENT[b]] += 1;
      for (const hs of HIDDEN_STEMS[b] || []) counts[STEM_ELEMENT[hs]] += 0.35;
    }
    const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
    const pct = {};
    for (const e of ELEMENTS) pct[e] = (counts[e] / total) * 100;
    return pct;
  }

  function parseDate(v) {
    const m = /^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$/.exec(v || '');
    if (!m) throw new UserError('The birth date must be written as YYYY-MM-DD (e.g. 1990-05-20).');
    const y = +m[1], mo = +m[2], d = +m[3];
    if (mo < 1 || mo > 12 || d < 1 || d > 31) throw new UserError('The birth date has an impossible month or day.');
    return { y, m: mo, d };
  }

  function parseTime(v) {
    const m = /^\s*(\d{1,2}):(\d{2})\s*$/.exec(v || '');
    if (!m || +m[1] > 23 || +m[2] > 59) throw new UserError('The birth time must be written as HH:MM in 24-hour time (e.g. 14:30).');
    return { h: +m[1], mi: +m[2] };
  }

  // "UTC+08:00", "UTC-5", "+5:30", "GMT+8" → hours (8, -5, 5.5, 8)
  function parseTimezone(v) {
    const m = /^\s*(?:UTC|GMT)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?\s*$/i.exec(v || '');
    if (!m) {
      if (/^\s*(UTC|GMT)\s*$/i.test(v || '')) return 0;
      return null;
    }
    const sign = m[1] === '-' ? -1 : 1;
    return sign * (+m[2] + (m[3] ? +m[3] / 60 : 0));
  }

  class UserError extends Error {
    constructor(msg) { super(msg); this.name = 'UserError'; }
  }

  const HOUR_BRANCH = (h) => BRANCHES[Math.floor(((h + 1) % 24) / 2)];

  function yearPillar(Solar, year) {
    // June 1st always falls after 立春, so it returns that year's stem-branch.
    const ec = Solar.fromYmd(year, 6, 1).getLunar().getEightChar();
    return ec.getYear();
  }

  // ------------------------------------------------------------------
  // Main calculation — mirrors BaZiApp.calculate() + the _populate_* methods
  // ------------------------------------------------------------------
  function calculate(input, engine, now = new Date()) {
    const { Solar, Lunar } = engine;
    const warnings = [];
    if (!String(input.name || '').trim()) throw new UserError("Please enter a name before calculating — it's used to label the chart.");

    let h = 12, mi = 0, sec = 0;
    if (!input.unknownTime) {
      ({ h, mi } = parseTime(input.time));
      const s = String(input.seconds ?? '0').trim() || '0';
      if (!/^\d{1,2}$/.test(s) || +s > 59) throw new UserError('Please enter a value between 0 and 59 for seconds.');
      sec = +s;
    }

    const isXia = !String(input.calendar || '').startsWith('Gregorian');
    let solar, lunar;
    const dt = parseDate(input.date);
    if (!isXia) {
      // lunar-javascript accepts e.g. 2023-02-30 without complaint; reject it.
      const chk = new Date(Date.UTC(dt.y, dt.m - 1, dt.d));
      if (chk.getUTCFullYear() !== dt.y || chk.getUTCMonth() !== dt.m - 1 || chk.getUTCDate() !== dt.d) {
        throw new UserError(`${input.date} is not a real Gregorian date.`);
      }
      solar = Solar.fromYmdHms(dt.y, dt.m, dt.d, h, mi, sec);
      lunar = solar.getLunar();
    } else {
      const lm = input.leapMonth ? -Math.abs(dt.m) : dt.m;
      try {
        lunar = Lunar.fromYmdHms(dt.y, lm, dt.d, h, mi, sec);
      } catch (e) {
        throw new UserError(input.leapMonth
          ? `${dt.y} has no leap month ${dt.m} (闰${dt.m}月), or day ${dt.d} does not exist in it. Untick "leap month" or check the date.`
          : `Xia Calendar date ${input.date} does not exist (that lunar month may have only 29 days).`);
      }
      if (lunar.getDay() !== dt.d || Math.abs(lunar.getMonth()) !== dt.m) {
        throw new UserError(`Xia Calendar date ${input.date} does not exist (that lunar month may have only 29 days).`);
      }
      solar = lunar.getSolar();
    }

    const ec = lunar.getEightChar();
    const stems = [ec.getYearGan(), ec.getMonthGan(), ec.getDayGan(), ec.getTimeGan()];
    const branches = [ec.getYearZhi(), ec.getMonthZhi(), ec.getDayZhi(), ec.getTimeZhi()];
    if (!stems.every(Boolean) || !branches.every(Boolean)) {
      throw new UserError('The calendar engine could not work out one of the Four Pillars for this date/time. Please double-check the date, time and leap-month setting.');
    }
    const dayMaster = stems[2];

    const pillars = PILLAR_LABELS.map((label, i) => {
      const stem = stems[i], branch = branches[i];
      const placeholder = i === 3 && !!input.unknownTime;
      return {
        label, stem, branch, placeholder,
        ganZhi: stem + branch,
        stemYY: STEM_YINYANG[stem], stemElement: STEM_ELEMENT[stem],
        branchElement: BRANCH_ELEMENT[branch],
        hidden: HIDDEN_STEMS[branch],
        hiddenGods: HIDDEN_STEMS[branch].map((hs) => ({ stem: hs, god: tenGod(dayMaster, hs) })),
        tenGod: i === 2 ? '日主 (Day Master)' : tenGod(dayMaster, stem),
        tenGodRaw: tenGod(dayMaster, stem),
        naYin: NA_YIN[stem + branch],
        growth: GROWTH_BY_STEM[dayMaster][branch],
      };
    });

    // FIX: with an unknown birth time the hour pillar is only a 12:00
    // placeholder, so it is excluded from element weights and relationships.
    const useIdx = input.unknownTime ? [0, 1, 2] : [0, 1, 2, 3];
    if (input.unknownTime) warnings.push('Birth time unknown: the Hour Pillar shown is a 12:00 placeholder and is left out of the Five Elements and branch relationships.');
    const elements = elementPercentages(useIdx.map((i) => stems[i]), useIdx.map((i) => branches[i]));
    const relations = branchRelations(branches.map((b, i) => (useIdx.includes(i) ? b : null)));

    const solarDate = `${pad(solar.getYear(), 4)}-${pad(solar.getMonth())}-${pad(solar.getDay())}`;
    const lunarDate = lunar.toString();

    // True Solar Time (display + check). FIX: the Python version always
    // subtracted 120° (UTC+8). The standard meridian now follows the time
    // zone field, e.g. UTC+08:00 → 120°E, UTC-05:00 → 75°W.
    let displayTime = `${pad(h)}:${pad(mi)}:${pad(sec)}`;
    let solarNote = 'Standard local clock time used.';
    let trueSolar = null;
    if (input.trueSolar && !input.unknownTime) {
      const lon = parseFloat(input.longitude);
      const tz = parseTimezone(input.timezone);
      if (!isFinite(lon) || lon < -180 || lon > 180 || tz === null) {
        solarNote = 'True Solar Time requested, but longitude or time zone could not be read (use e.g. 103.8198 and UTC+08:00).';
      } else {
        const correction = (lon - tz * 15) * 4; // minutes
        const base = Date.UTC(solar.getYear(), solar.getMonth() - 1, solar.getDay(), h, mi, sec);
        const t = new Date(base + Math.round(correction * 60) * 1000);
        displayTime = `${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}:${pad(t.getUTCSeconds())}`;
        solarNote = `Approx. longitude correction: ${correction >= 0 ? '+' : ''}${correction.toFixed(1)} minutes (standard meridian ${tz * 15}°).`;
        trueSolar = { correction, hour: t.getUTCHours() };
        if (HOUR_BRANCH(t.getUTCHours()) !== HOUR_BRANCH(h)) {
          warnings.push(`True Solar Time moves the birth hour from ${HOUR_BRANCH(h)}时 to ${HOUR_BRANCH(t.getUTCHours())}时. The pillars above use clock time (as in the original program); some schools would use the ${HOUR_BRANCH(t.getUTCHours())} hour instead.`);
        }
      }
    }
    if (h === 23) warnings.push('Born 23:00–23:59 (late 子 hour): the engine keeps the Day Pillar on the current calendar day (lunar sect 2). Some schools move it to the next day.');

    // Da Yun. FIX: Gender "Other" now honours the chosen Male/Female pattern
    // (the Python version silently treated every non-Male as Female).
    const patternMale = input.gender === 'Male' || (input.gender === 'Other' && input.dayunRule !== 'Female-pattern');
    const yun = ec.getYun(patternMale ? 1 : 0);
    const dayun = yun.getDaYun().filter((d) => d.getIndex() > 0).map((d) => {
      const gz = d.getGanZhi();
      return {
        startAge: d.getStartAge(), endAge: d.getEndAge(),
        startYear: d.getStartYear(), endYear: d.getEndYear(),
        ganZhi: gz, god: tenGod(dayMaster, gz[0]), element: STEM_ELEMENT[gz[0]],
      };
    });
    const dayunStart = { years: yun.getStartYear(), months: yun.getStartMonth(), days: yun.getStartDay(), hours: yun.getStartHour(), forward: yun.isForward() };

    // FIX: current Da Yun is matched on calendar year. The Python version
    // compared age against the *start year* column, so it always picked the
    // first period.
    const thisYear = now.getFullYear();
    const cur = dayun.find((d) => d.startYear <= thisYear && thisYear <= d.endYear);
    const currentDayun = cur ? cur.ganZhi : (dayun.length && thisYear < dayun[0].startYear ? `Before first 大运 (starts ${dayun[0].startYear})` : '-');

    const currentYearPillar = yearPillar(Solar, thisYear);

    const result = {
      input: { ...input },
      solarDate, lunarDate, displayTime, solarNote, trueSolar, warnings,
      pillars, stems, branches, dayMaster,
      dayMasterYY: STEM_YINYANG[dayMaster], dayMasterElement: STEM_ELEMENT[dayMaster],
      elements, relations, dayun, dayunStart, currentDayun,
      currentYear: thisYear, currentYearPillar,
    };
    result.currentYearAnalysis = annual(result, engine, thisYear);
    return result;
  }

  function annual(result, engine, year) {
    year = parseInt(year, 10);
    if (!(year >= 1900 && year <= 2100)) throw new UserError('Choose a year between 1900 and 2100.');
    const pillar = yearPillar(engine.Solar, year);
    const gan = pillar[0], zhi = pillar[1];
    const interactions = [];
    result.branches.forEach((b, i) => {
      if (i === 3 && result.input.unknownTime) return;
      for (const rel of pairRelation(zhi, b)) {
        const verb = { 六冲: 'clashes with', 六合: 'combines with', 六害: 'harms', 六破: 'breaks' }[rel];
        interactions.push(`${year} branch ${zhi} ${verb} natal branch ${b} (${i + 1}柱 ${PILLAR_LABELS[i].split(' ')[0]}) — ${rel}`);
      }
    });
    const dy = result.dayun.find((d) => d.startYear <= year && year <= d.endYear);
    return {
      year, pillar, gan, zhi,
      stemElement: STEM_ELEMENT[gan], branchElement: BRANCH_ELEMENT[zhi],
      stemGod: tenGod(result.dayMaster, gan), interactions,
      dayun: dy ? dy.ganZhi : '-',
    };
  }

  // ------------------------------------------------------------------
  // CSV — same columns as the Python program, plus Leap_Month and
  // DaYun_Rule (new, so a loaded record recalculates identically).
  // ------------------------------------------------------------------
  const CSV_FIELDS = [
    'Record_ID', 'Name', 'Gender',
    'Input_Calendar', 'Input_Date', 'Birth_Time', 'Seconds',
    'Birth_Time_Unknown',
    'Birth_Place', 'Country', 'Timezone', 'Latitude', 'Longitude',
    'True_Solar_Time_Used',
    'Gregorian_Date', 'Xia_Lunar_Date',
    'Year_Pillar', 'Month_Pillar', 'Day_Pillar', 'Hour_Pillar',
    'Day_Master', 'Day_Master_Element', 'Day_Master_YinYang',
    'Wood_Pct', 'Fire_Pct', 'Earth_Pct', 'Metal_Pct', 'Water_Pct',
    'Current_DaYun', '2026_Year_Pillar',
    'Branch_Relationships', 'Notes', 'Calculation_Note',
    'Created_Date', 'Leap_Month', 'DaYun_Rule',
  ];

  const nowStamp = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  const idStamp = (d = new Date()) => `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;

  // FIX: a blank Record ID used to be the timestamp to the second, so two
  // records saved in the same second shared an ID and the second silently
  // overwrote the first. A suffix (-2, -3, …) now keeps new IDs unique.
  function newRecordId(existingIds = [], now = new Date()) {
    const base = idStamp(now);
    let id = base, n = 1;
    while (existingIds.includes(id)) id = `${base}-${++n}`;
    return id;
  }

  function recordFromResult(r, recordId, now = new Date(), existingIds = []) {
    const i = r.input, p = r.pillars, e = r.elements;
    return {
      Record_ID: (recordId || '').trim() || newRecordId(existingIds, now),
      Name: String(i.name).trim(), Gender: i.gender,
      Input_Calendar: i.calendar, Input_Date: String(i.date).trim(),
      Birth_Time: String(i.time || '').trim(), Seconds: String(i.seconds ?? '').trim(),
      Birth_Time_Unknown: i.unknownTime ? 'True' : 'False',
      Birth_Place: (i.place || '').trim(), Country: (i.country || '').trim(),
      Timezone: (i.timezone || '').trim(), Latitude: String(i.latitude ?? '').trim(), Longitude: String(i.longitude ?? '').trim(),
      True_Solar_Time_Used: i.trueSolar ? 'True' : 'False',
      Gregorian_Date: r.solarDate, Xia_Lunar_Date: r.lunarDate,
      Year_Pillar: p[0].ganZhi, Month_Pillar: p[1].ganZhi, Day_Pillar: p[2].ganZhi,
      Hour_Pillar: p[3].placeholder ? '' : p[3].ganZhi,
      Day_Master: r.dayMaster, Day_Master_Element: r.dayMasterElement, Day_Master_YinYang: r.dayMasterYY,
      Wood_Pct: e['木'].toFixed(2), Fire_Pct: e['火'].toFixed(2), Earth_Pct: e['土'].toFixed(2), Metal_Pct: e['金'].toFixed(2), Water_Pct: e['水'].toFixed(2),
      Current_DaYun: r.currentDayun,
      '2026_Year_Pillar': r.currentYearPillar,
      Branch_Relationships: r.relations.join(' | '),
      Notes: (i.notes || '').trim(),
      Calculation_Note: r.solarNote + ' Month Pillar uses solar terms.',
      Created_Date: nowStamp(now),
      Leap_Month: i.leapMonth ? 'True' : 'False',
      DaYun_Rule: i.dayunRule || 'Male-pattern',
    };
  }

  function inputFromRecord(rec) {
    return {
      recordId: rec.Record_ID || '', name: rec.Name || '', gender: rec.Gender || 'Male',
      calendar: rec.Input_Calendar || 'Gregorian / Western', date: rec.Input_Date || '',
      time: rec.Birth_Time || '12:00', seconds: rec.Seconds || '00',
      unknownTime: rec.Birth_Time_Unknown === 'True', leapMonth: rec.Leap_Month === 'True',
      place: rec.Birth_Place || '', country: rec.Country || '', timezone: rec.Timezone || '',
      latitude: rec.Latitude || '', longitude: rec.Longitude || '',
      trueSolar: rec.True_Solar_Time_Used === 'True', notes: rec.Notes || '',
      dayunRule: rec.DaYun_Rule || 'Male-pattern',
    };
  }

  function upsert(records, rec) {
    const idx = records.findIndex((r) => r.Record_ID === rec.Record_ID);
    if (idx >= 0) { records[idx] = rec; return 'updated'; }
    records.push(rec); return 'saved';
  }

  function csvEscape(v) {
    const s = v == null ? '' : String(v);
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  function toCSV(records) {
    // UTF-8 BOM so Excel on Windows shows the Chinese characters (matches
    // Python's utf-8-sig).
    const lines = [CSV_FIELDS.map(csvEscape).join(',')];
    for (const r of records) lines.push(CSV_FIELDS.map((f) => csvEscape(r[f])).join(','));
    return '﻿' + lines.join('\r\n') + '\r\n';
  }

  function parseCSV(text) {
    text = String(text).replace(/^﻿/, '');
    const rows = [];
    let row = [], field = '', q = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (q) {
        if (c === '"') { if (text[i + 1] === '"') { field += '"'; i++; } else q = false; }
        else field += c;
      } else if (c === '"') q = true;
      else if (c === ',') { row.push(field); field = ''; }
      else if (c === '\n' || c === '\r') {
        if (c === '\r' && text[i + 1] === '\n') i++;
        row.push(field); field = '';
        if (row.length > 1 || row[0] !== '') rows.push(row);
        row = [];
      } else field += c;
    }
    if (field !== '' || row.length) { row.push(field); rows.push(row); }
    if (!rows.length) return [];
    const head = rows[0];
    return rows.slice(1).map((r) => Object.fromEntries(head.map((h, i) => [h, r[i] ?? ''])));
  }

  // ------------------------------------------------------------------
  // Text report (same layout as Python export_report, plus a glossary)
  // ------------------------------------------------------------------
  function report(r) {
    const i = r.input;
    const pt = r.pillars.map((p) => `${p.label}: ${p.ganZhi}${p.placeholder ? '  (placeholder — birth time unknown)' : ''}   十神 ${p.tenGod} · 纳音 ${p.naYin} · 长生 ${p.growth}`).join('\n');
    const et = ELEMENTS.map((e) => `${e} ${ELEMENT_INFO[e][0]}: ${r.elements[e].toFixed(1)}%`).join('\n');
    const dy = r.dayun.map((d) => `  Age ${d.startAge}-${d.endAge}  ${d.startYear}-${d.endYear}  ${d.ganZhi}  ${d.god}  ${d.element}`).join('\n');
    const ca = r.currentYearAnalysis;
    const gods = [...new Set(r.pillars.map((p) => p.tenGodRaw).concat(r.pillars.flatMap((p) => p.hiddenGods.map((x) => x.god))))].filter((g) => TEN_GOD_INFO[g]);
    return [
      'BaZi 八字 Analysis Report', '========================', '',
      `Name: ${i.name}`, `Gender: ${i.gender}${i.gender === 'Other' ? ` (Da Yun rule: ${i.dayunRule})` : ''}`,
      `Input Calendar: ${i.calendar}${i.leapMonth ? ' (leap month 闰月)' : ''}`, `Input Date: ${i.date}`,
      `Birth Time: ${i.unknownTime ? 'Unknown' : `${i.time}:${pad(i.seconds || 0)}`}`,
      `Birth Place: ${i.place}, ${i.country}`, `Timezone: ${i.timezone}`,
      `Latitude: ${i.latitude}`, `Longitude: ${i.longitude}`, `True Solar Time Used: ${i.trueSolar ? 'True' : 'False'}`, '',
      `Gregorian Date: ${r.solarDate}`, `Xia / Lunar Calendar: ${r.lunarDate}`, `Displayed Birth Time: ${r.displayTime}`, '',
      'Four Pillars', '------------', pt, '',
      `Day Master: ${r.dayMaster} ${r.dayMasterYY}${r.dayMasterElement} — ${ELEMENT_INFO[r.dayMasterElement][1]}`, '',
      'Five Elements', '-------------', et, '',
      'Natal Branch Relationships', '---------------------------', r.relations.length ? r.relations.join('\n') : 'None detected.', '',
      `Da Yun 大运 (starts after ${r.dayunStart.years}y ${r.dayunStart.months}m ${r.dayunStart.days}d, ${r.dayunStart.forward ? 'forward' : 'backward'})`, '-----------', dy, '',
      `${r.currentYear}`, '----',
      `${r.currentYear} Pillar: ${r.currentYearPillar}  (stem Ten God: ${ca.stemGod})`,
      `Current Da Yun: ${r.currentDayun}`,
      ca.interactions.length ? ca.interactions.map((x) => '• ' + x).join('\n') : '• No basic clash/combination/harm/break with the natal branches.', '',
      'Calculation Notes', '-----------------', r.solarNote, 'BaZi Month Pillar uses solar terms / 节气.',
      ...r.warnings.map((w) => '! ' + w), '',
      'Glossary (plain language)', '-------------------------',
      ...gods.map((g) => `• ${g} — ${TEN_GOD_INFO[g][0]}: ${TEN_GOD_INFO[g][1]}`),
      ...[...new Set(r.relations.map((x) => x.split(':')[0]))].map((n) => `• ${n} — ${RELATION_INFO[n][0]}: ${RELATION_INFO[n][1]}`), '',
      'DISCLAIMER',
      'This is a traditional/cultural BaZi calculation. It is not scientifically validated prediction, medical advice, or financial advice.', '',
    ].join('\n');
  }

  return {
    STEMS, BRANCHES, ELEMENTS, STEM_ELEMENT, STEM_YINYANG, BRANCH_ELEMENT, BRANCH_YINYANG, HIDDEN_STEMS,
    ELEMENT_CYCLE, TEN_GODS, GROWTH_BY_STEM, BRANCH_RELATIONS, NA_YIN, NA_YIN_INFO, ELEMENT_INFO,
    TEN_GOD_INFO, GROWTH_STAGE_INFO, RELATION_INFO, CSV_FIELDS,
    tenGod, branchRelations, pairRelation, elementPercentages, parseDate, parseTime, parseTimezone,
    calculate, annual, newRecordId, recordFromResult, inputFromRecord, upsert, toCSV, parseCSV, report, UserError,
  };
});
