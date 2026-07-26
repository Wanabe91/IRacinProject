// Сервер эталонных страниц (web/*.html) для визуального сравнения с портом.
// Страницы ссылаются на ассеты абсолютно (/static/...), поэтому web/ виден и
// в корне, и под /static. /api/* уходит на живой FastAPI: без данных Vue-
// страницы эталона рисуют баннер ошибки, и сравнивать нечего.
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname, join, normalize } from 'node:path'
import { fileURLToPath } from 'node:url'

// new URL(...).pathname отдаёт POSIX-путь с ведущим слэшем перед буквой диска
// (/C:/Users/...) — на нём path.join собирает путь с обратными слэшами, и
// startsWith(WEB) ниже всегда врёт (сравнивает "/" с "\"), пропуская 403 для
// всего подряд. fileURLToPath сразу даёт нативный Windows-путь, так что join
// и startsWith сравнивают одну и ту же форму.
const WEB = fileURLToPath(new URL('../../web/', import.meta.url))
const PORT = 8799
const API = 'http://127.0.0.1:8712'

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2', '.webm': 'video/webm', '.png': 'image/png',
}

createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`)

  if (url.pathname.startsWith('/api/')) {
    const upstream = await fetch(API + url.pathname + url.search, {
      method: req.method,
      headers: { ...req.headers, host: '127.0.0.1:8712' },
      body: ['GET', 'HEAD'].includes(req.method) ? undefined : req,
      duplex: 'half',
    }).catch(() => null)
    if (!upstream) { res.writeHead(502).end('backend down'); return }
    res.writeHead(upstream.status, {
      'content-type': upstream.headers.get('content-type') ?? 'application/json',
    })
    res.end(Buffer.from(await upstream.arrayBuffer()))
    return
  }

  // /static/x и /x — одна и та же папка web/
  let rel = url.pathname.replace(/^\/static\//, '/').replace(/^\//, '')
  if (rel === '') rel = 'login.html'
  const file = join(WEB, normalize(rel))
  if (!file.startsWith(WEB)) { res.writeHead(403).end('nope'); return }

  try {
    const body = await readFile(file)
    res.writeHead(200, {
      'content-type': TYPES[extname(file)] ?? 'application/octet-stream',
      'cache-control': 'no-store',
    })
    res.end(body)
  } catch {
    res.writeHead(404).end('not found')
  }
}).listen(PORT, '127.0.0.1', () => {
  console.log(`эталон: http://127.0.0.1:${PORT}/login.html`)
})
