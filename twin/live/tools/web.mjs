import { mkdirSync, readFileSync as read, writeFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { build } from 'esbuild';
const get = (path) => JSON.parse(read(path, 'utf8'));
const packed = (file) => gzipSync(read('dist/' + file), { level: 5 }).toString('base64');
const uri = (file) => read(file).toString('base64');
const frames = [3, 16, 29, 52].map((i, j) => {
  const cam = get('qa/vision/' + (i === 16 ? 'shelf' : 'cameras') + '.json')[i];
  return {
    i,
    name: ['桶区', '货架', '窗边', '近景'][j],
    src: 'data:image/jpeg;base64,' + uri('frames/' + String(i).padStart(2, '0') + '.jpg'),
    R: cam.R,
    t: cam.t,
    f: cam.K[0][0],
  };
});
const videoCount = Number(read('dist/video-points.ply', 'utf8').match(/element vertex (\d+)/)[1]);
if (videoCount !== get('dist/site.json').videoCount) throw Error('Video point counts disagree');
const assets = {
  videoCount,
  low: get('dist/low.json'),
  site: get('dist/site.json'),
  stance: get('dist/stance.json'),
  model: packed('lab.glb'),
  cloud: packed('laser.ply'),
  vision: packed('video-points.ply'),
  map: 'data:image/png;base64,' + uri('dist/grid.png'),
  grid: get('dist/grid.json'),
  csv: uri('dist/positions.csv'),
  frames,
};
const js = (
  await build({
    entryPoints: ['src/app.js'],
    bundle: true,
    format: 'esm',
    external: ['/api.mjs'],
    minify: true,
    legalComments: 'inline',
    write: false,
    target: ['es2022'],
  })
).outputFiles[0].text;
const dir = 'dist/web/';
mkdirSync(dir, { recursive: true });
writeFileSync(dir + 'twin-data.json', JSON.stringify(assets));
writeFileSync(dir + 'twin.mjs', js);
writeFileSync(dir + 'index.html', read('src/index.html'));
writeFileSync(
  dir + 'twin.css',
  [read('src/layout.css', 'utf8'), read('src/display.css', 'utf8')].join('\n'),
);
