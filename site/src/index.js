// latest.json va file exe lay tu GitHub Release moi nhat (do .github/workflows/studio-release.yml tao),
// nen moi lan push thay doi app len nhanh studio la cac may tu cap nhat, khong can deploy lai Worker.
const RELEASE = 'https://github.com/luanlengoc1991-art/yt-dlp/releases/latest/download';

export default {
  async fetch(request) {
    const { pathname } = new URL(request.url);
    if (pathname === '/latest.json') {
      const r = await fetch(`${RELEASE}/latest.json`, { cf: { cacheTtl: 60, cacheEverything: true } });
      if (!r.ok) return new Response('Khong lay duoc thong tin phien ban', { status: 502 });
      return new Response(r.body, {
        headers: {
          'Content-Type': 'application/json; charset=utf-8',
          'Cache-Control': 'no-store',
          'Access-Control-Allow-Origin': '*',
        },
      });
    }
    if (pathname === '/yt-dlp-studio.exe') {
      // Tai qua Worker de file luu xuong co ten kem phien ban: yt-dlp-studio-1.4.9.exe
      let version = '';
      try {
        const m = await fetch(`${RELEASE}/latest.json`, { cf: { cacheTtl: 60, cacheEverything: true } });
        if (m.ok) version = String((await m.json()).version || '').replace(/[^0-9.]/g, '');
      } catch (e) { /* van tai duoc, chi khong co so phien ban trong ten */ }
      const r = await fetch(`${RELEASE}/yt-dlp-studio.exe`, { cf: { cacheTtl: 300, cacheEverything: true } });
      if (!r.ok) return Response.redirect(`${RELEASE}/yt-dlp-studio.exe`, 302);
      const name = version ? `yt-dlp-studio-${version}.exe` : 'yt-dlp-studio.exe';
      const headers = {
        'Content-Type': 'application/vnd.microsoft.portable-executable',
        'Content-Disposition': `attachment; filename="${name}"`,
        'Cache-Control': 'no-store',
      };
      const len = r.headers.get('Content-Length');
      if (len) headers['Content-Length'] = len;
      return new Response(r.body, { headers });
    }
    return new Response('Not found', { status: 404 });
  },
};
