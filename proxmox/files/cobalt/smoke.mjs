import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { setTimeout as wait } from 'node:timers/promises';

const web = JSON.parse(readFileSync('../web/version.json'));
assert.equal(web.remote, 'zImPatrick/cobalt');
assert.equal(web.version, '11.8');
const url = 'http://127.0.0.1:9000/';
const api = spawn(process.execPath, ['src/cobalt.js'], {
    stdio: 'inherit',
    env: { ...process.env, API_URL: url, API_AUTH_REQUIRED: '1', TURNSTILE_SITEKEY: 'dummy',
        TURNSTILE_SECRET: 'dummy', JWT_SECRET: 'x'.repeat(64), NODE_ENV: 'production' }
});
try {
    let response;
    for (let i = 0; i < 40 && api.exitCode === null; i++) {
        response = await fetch(url).catch(() => null);
        if (response) break;
        await wait(250);
    }
    assert.ok(response?.ok);
    const { cobalt, git } = await response.json();
    assert.equal(cobalt.version, web.version);
    assert.equal(git.commit, web.commit);
    assert.equal(git.remote, web.remote);
    const post = await fetch(url, { method: 'POST', body: '{}',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' } });
    assert.equal((await post.json()).error.code, 'error.api.auth.jwt.missing');
} finally {
    api.kill();
}
