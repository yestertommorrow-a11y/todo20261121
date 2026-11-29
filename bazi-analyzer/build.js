// Builds the single-file, offline HTML app: node build.js → BaZi_Analyzer.html
const fs = require('fs');
const path = require('path');
const src = (f) => fs.readFileSync(path.join(__dirname, 'src', f), 'utf8');
const html = src('app.html')
  .replace('/*__LUNAR__*/', () => '/* lunar-javascript v1.7.8 — MIT License, Copyright (c) 2018 6tail */\n' + src('lunar.js'))
  .replace('/*__CORE__*/', () => src('bazi-core.js'))
  .replace('/*__TESTS__*/', () => src('test-cases.js'));
fs.writeFileSync(path.join(__dirname, 'BaZi_Analyzer.html'), html);
console.log('BaZi_Analyzer.html', (html.length / 1024).toFixed(0), 'KB');
