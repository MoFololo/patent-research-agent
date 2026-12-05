// Records which UI sources the build in dist/ came from, so the launcher can warn
// when dist/ is older than the sources. Mirrors ui_source_hash in scripts/check_local_prototype.py.
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const files = ['index.html', 'package.json', 'pnpm-lock.yaml', 'vite.config.ts', 'tsconfig.json'];
function walk(dir) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) walk(full);
    else if (!name.includes('.test.') && !name.startsWith('test-setup')) files.push(relative(root, full).split(sep).join('/'));
  }
}
walk(join(root, 'src'));
const hash = createHash('sha256');
for (const file of [...new Set(files)].sort()) {
  hash.update(file + '\0');
  hash.update(readFileSync(join(root, file)));
  hash.update('\0');
}
writeFileSync(join(root, 'dist', 'source-hash.txt'), hash.digest('hex') + '\n');
