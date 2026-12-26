// Run from repository root. No network service or keyboard injection.
const {chromium} = require('playwright');
const {spawn} = require('child_process');
const fs = require('fs');
const path = require('path');
const target = process.argv[2] || 'runs/terminal';
if (fs.existsSync(target)) throw Error('Use a new target directory');
const pkg = process.env.XTERM_ROOT || path.resolve('node_modules/@xterm/xterm');
(async () => {
  const browser = await chromium.launch({channel:'msedge', headless:true,ignoreDefaultArgs:['--no-startup-window']});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:700},deviceScaleFactor:1.5});
    await page.setContent('<style>body{margin:0;background:#112131}main{padding:16px;display:inline-block}.xterm-viewport{overflow:hidden!important}</style><main></main>');
    await page.addStyleTag({path:path.join(pkg,'css/xterm.css')});
    await page.addScriptTag({path:path.join(pkg,'lib/xterm.js')});
    await page.evaluate(() => {
      window.term = new Terminal({cols:86, rows:16, fontFamily:'Consolas', fontSize:21,
        lineHeight:1.12,theme:{background:'#112131',foreground:'#ecf1f6',brightCyan:'#72ddf8',brightGreen:'#6ce3ad'}});
      term.open(document.querySelector('main'));
    });
    const child = spawn(process.env.LAB_PY || 'python',['-u','capture/pty_run.py',target],{stdio:['ignore','pipe','inherit']});
    const exit = new Promise(resolve => child.once('close',resolve));
    let raw = '', seen = new Set();
    child.stdout.setEncoding('utf8');
    for await (let data of child.stdout) {
      raw += data;
      await page.evaluate(s => new Promise(ok => term.write(s,ok)), data);
      let rows = await page.evaluate(() => Array.from({length:16},(_,i)=>term.buffer.active.getLine(i)?.translateToString(true) || ''));
      for (let m of ['nodes','plans','batch','clients','mixed']) {
        if (seen.has(m) || !rows.some(line=>line.includes('[OK] '+m))) continue;
        seen.add(m);
        const rect = await page.locator('main').boundingBox();
        rect.height = 32 + (rect.height-32)*(rows.findIndex(l=>l.includes('[OK] '+m))+1.25)/16;
        await page.screenshot({path:path.join(target,m+'.png'),clip:rect});
        console.log(rows.join('\n').trim());
      }
    }
    const status = await exit;
    fs.writeFileSync(path.join(target,'console.ansi'),raw);
    if (status || seen.size !== 5) throw Error(raw.slice(-1500));
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
