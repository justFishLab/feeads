import { createServer } from 'node:http';
import { promises as fs } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const previewDir = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(previewDir, '..');

function parseArgs(argv) {
  const args = {
    model: path.join(rootDir, 'output', 'legs.optimized.glb'),
    out: path.join(rootDir, 'output'),
    views: ['front', 'hero', 'side'],
    width: 720,
    height: 1280,
    timeoutMs: 120000,
    stocking: 'red',
    rub: true
  };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = () => {
      i += 1;
      if (i >= argv.length) throw new Error(`Argumen ${arg} butuh nilai`);
      return argv[i];
    };
    if (arg === '--model') args.model = path.resolve(next());
    else if (arg === '--out') args.out = path.resolve(next());
    else if (arg === '--views') args.views = next().split(',').map((v) => v.trim()).filter(Boolean);
    else if (arg === '--width') args.width = Number(next());
    else if (arg === '--height') args.height = Number(next());
    else if (arg === '--timeout-ms') args.timeoutMs = Number(next());
    else if (arg === '--stocking') args.stocking = next();
    else if (arg === '--no-rub') args.rub = false;
    else if (arg === '-h' || arg === '--help') args.help = true;
    else throw new Error(`Argumen tidak dikenal: ${arg}`);
  }
  return args;
}

const mimeTypes = new Map([
  ['.html', 'text/html; charset=utf-8'],
  ['.js', 'text/javascript; charset=utf-8'],
  ['.mjs', 'text/javascript; charset=utf-8'],
  ['.json', 'application/json; charset=utf-8'],
  ['.wasm', 'application/wasm'],
  ['.glb', 'model/gltf-binary'],
  ['.gltf', 'model/gltf+json'],
  ['.png', 'image/png'],
  ['.jpg', 'image/jpeg'],
  ['.css', 'text/css; charset=utf-8']
]);

async function statSafe(filePath) {
  try {
    return await fs.stat(filePath);
  } catch {
    return null;
  }
}

async function sendFile(res, filePath) {
  const stat = await statSafe(filePath);
  if (!stat || !stat.isFile()) {
    res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
    res.end('Not found');
    return;
  }
  const ext = path.extname(filePath).toLowerCase();
  res.writeHead(200, {
    'content-type': mimeTypes.get(ext) || 'application/octet-stream',
    'content-length': stat.size,
    'cache-control': 'no-store'
  });
  res.end(await fs.readFile(filePath));
}

function resolveInsideRoot(urlPath) {
  const decoded = decodeURIComponent(urlPath);
  const resolved = path.resolve(rootDir, `.${decoded}`);
  if (resolved !== rootDir && !resolved.startsWith(`${rootDir}${path.sep}`)) return null;
  return resolved;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.help) {
    console.log('Usage: node preview/render.mjs [--model output/legs.optimized.glb] [--out output] [--views front,hero,side] [--width 720] [--height 1280] [--stocking red|black] [--no-rub]');
    return;
  }

  const modelStat = await statSafe(args.model);
  if (!modelStat?.isFile()) throw new Error(`Model tidak ditemukan: ${args.model}`);
  await fs.mkdir(args.out, { recursive: true });

  const server = createServer(async (req, res) => {
    try {
      const url = new URL(req.url || '/', 'http://127.0.0.1');
      if (url.pathname === '/' || url.pathname === '/preview' || url.pathname === '/preview/') {
        await sendFile(res, path.join(previewDir, 'index.html'));
        return;
      }
      if (url.pathname === '/__model__') {
        await sendFile(res, args.model);
        return;
      }
      if (url.pathname === '/favicon.ico') {
        res.writeHead(204);
        res.end();
        return;
      }
      if (url.pathname.startsWith('/preview/') || url.pathname.startsWith('/node_modules/')) {
        const filePath = resolveInsideRoot(url.pathname);
        if (!filePath) {
          res.writeHead(403, { 'content-type': 'text/plain; charset=utf-8' });
          res.end('Forbidden');
          return;
        }
        await sendFile(res, filePath);
        return;
      }
      res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
      res.end('Not found');
    } catch (error) {
      res.writeHead(500, { 'content-type': 'text/plain; charset=utf-8' });
      res.end(String(error));
    }
  });

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const address = server.address();
  if (!address || typeof address === 'string') throw new Error('Server preview gagal mendapatkan port');
  const baseUrl = `http://127.0.0.1:${address.port}`;

  let browser;
  const results = [];
  try {
    browser = await chromium.launch({
      headless: true,
      args: [
        '--no-sandbox',
        '--disable-dev-shm-usage',
        '--use-gl=angle',
        '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader'
      ]
    });

    const context = await browser.newContext({
      viewport: { width: args.width, height: args.height },
      deviceScaleFactor: 1,
      colorScheme: 'light'
    });

    for (const view of args.views) {
      const page = await context.newPage();
      const logs = [];
      page.on('console', (message) => {
        if (['error', 'warning'].includes(message.type())) logs.push(`console.${message.type()}: ${message.text()}`);
      });
      page.on('pageerror', (error) => logs.push(`pageerror: ${error.message}`));

      const url = `${baseUrl}/preview/?model=/__model__&view=${encodeURIComponent(view)}&stocking=${encodeURIComponent(args.stocking)}`;
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: args.timeoutMs });
      await page.waitForFunction(() => window.__previewReady === true || window.__previewError, null, {
        timeout: args.timeoutMs,
        polling: 'raf'
      });

      const previewError = await page.evaluate(() => window.__previewError);
      if (previewError) throw new Error(`Preview ${view} gagal di browser: ${previewError}`);
      const info = await page.evaluate(() => window.__previewInfo);
      let rubCount = await page.evaluate(() => window.__rubCount || 0).catch(() => 0);
      if (args.rub && (view === 'front' || view === 'hero')) {
        const fx = view === 'hero' ? 0.60 : 0.575;
        await page.mouse.move(args.width * fx, args.height * 0.60);
        await page.mouse.down();
        await page.mouse.move(args.width * (fx - 0.035), args.height * 0.70, { steps: 14 });
        await page.mouse.move(args.width * (fx - 0.015), args.height * 0.76, { steps: 10 });
        await page.mouse.up();
        await page.waitForTimeout(350);
        rubCount = await page.evaluate(() => window.__rubCount || 0).catch(() => rubCount);
        console.log(`[preview] rub ${view}: ${rubCount} event(s)`);
      }
      const screenshotPath = path.join(args.out, `preview_${view}.png`);
      await page.screenshot({ path: screenshotPath, fullPage: false });
      const stat = await statSafe(screenshotPath);
      if (!stat?.isFile() || stat.size === 0) throw new Error(`Screenshot ${view} tidak tercipta`);
      results.push({ view, path: path.basename(screenshotPath), bytes: stat.size, rubCount, info, logs });
      console.log(`[preview] ${view} -> ${screenshotPath} (${stat.size} byte) renderer=${info?.renderer || 'unknown'}`);
      await page.close();
    }

    const previewInfo = {
      generated_at_utc: new Date().toISOString(),
      backend: 'Three.js headless via Playwright/Chromium SwiftShader',
      chromium_version: browser.version(),
      model: path.basename(args.model),
      width: args.width,
      height: args.height,
      views: results
    };
    await fs.writeFile(path.join(args.out, 'preview_info.json'), `${JSON.stringify(previewInfo, null, 2)}\n`, 'utf8');
    console.log(`[preview] info -> ${path.join(args.out, 'preview_info.json')}`);
  } finally {
    if (browser) await browser.close();
    await new Promise((resolve) => server.close(resolve));
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
