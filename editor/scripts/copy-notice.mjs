// The author's credit and terms travel with the built copy.
import { copyFileSync } from 'node:fs';
copyFileSync(new URL('../NOTICE.md', import.meta.url), new URL('../../src/cli_anything_inkstitch/editor_app/NOTICE.md', import.meta.url));
