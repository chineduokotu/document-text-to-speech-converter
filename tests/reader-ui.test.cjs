/* Run with node --test tests/reader-ui.test.cjs; no browser dependencies. */
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

function setup() {
    const elements = new Map();
    function element(id) {
        if (!elements.has(id)) {
            const classes = new Set(['hidden']);
            const item = {
                value: '', textContent: '', style: {}, dataset: {}, children: [], disabled: false,
                classList: {
                    add: name => classes.add(name), remove: name => classes.delete(name),
                    contains: name => classes.has(name),
                    toggle(name, force) { if (force ?? !classes.has(name)) classes.add(name); else classes.delete(name); },
                },
                appendChild(child) { this.children.push(child); },
                replaceChildren() { this.children = []; },
                pause() {}, load() {}, play() { return Promise.resolve(); },
                removeAttribute(name) { delete this[name]; }, addEventListener() {},
            };
            elements.set(id, item);
        }
        return elements.get(id);
    }
    let timerId = 0;
    const timers = new Map();
    const context = vm.createContext({
        document: { getElementById: element, createElement: () => element(`created-${elements.size}`),
            addEventListener() {}, querySelectorAll: () => [] },
        window: {}, localStorage: { getItem() { return null; }, setItem() {} },
        console, Date, FormData: class { append() {} },
        setTimeout(fn) { timers.set(++timerId, fn); return timerId; },
        clearTimeout(id) { timers.delete(id); },
        fetch: async () => { throw new Error('Unexpected network call'); },
    });
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../web_app/static/js/main.js'), 'utf8'), context);
    element('reading-scope').value = 'page';
    element('speed-slider').value = '1';
    element('voice-select').selectedOptions = [{ value: 'en', textContent: 'Google', dataset: { provider: 'gtts' } }];
    const doc = {
        doc_id: 'sample', filename: 'sample.pdf', is_pdf: true, total_pages: 3, total_words: 6,
        pages: [1, 2, 3].map(number => ({ page_number: number, text: `Page ${number} text`, word_count: 3, diagram_count: 0 })),
        sections: [{ title: 'Chapter One', start_page: 1, end_page: 2, word_count: 6 },
            { title: 'Chapter Two', start_page: 3, end_page: 3, word_count: 3 }],
    };
    context.fixture = doc;
    return { context, element, run: code => vm.runInContext(code, context), timers };
}

test('page, chapter, and document scope contain the intended text', () => {
    const { run, element } = setup();
    run('setDocument(fixture)');
    assert.equal(element('text-input').value, 'Page 1 text');
    element('reading-scope').value = 'section';
    run('displaySelection()');
    assert.match(element('text-input').value, /Page 2 text/);
    assert.doesNotMatch(element('text-input').value, /Page 3 text/);
    element('reading-scope').value = 'document';
    run('displaySelection()');
    assert.match(element('text-input').value, /Page 3 text/);
});

test('non-PDF upload replaces previous PDF state', () => {
    const { run, element } = setup();
    run('setDocument(fixture); setDocument({doc_id:"text", filename:"notes.txt", is_pdf:false, total_words:2, text:"New notes"})');
    assert.equal(element('text-input').value, 'New notes');
    assert.equal(run('currentDoc.is_pdf'), false);
    assert(element('reading-scope-container').classList.contains('hidden'));
});

test('reset invalidates pending audio and clears document controls', () => {
    const { run, element } = setup();
    run('setDocument(fixture); currentTaskId="old"; resetReader()');
    assert.equal(run('currentDoc'), null);
    assert.equal(run('currentTaskId'), null);
    assert.equal(element('text-input').value, '');
    assert(element('pdf-section-container').classList.contains('hidden'));
});

test('old speech response cannot resurrect audio after reset', async () => {
    const { context, run, element } = setup();
    let respond;
    context.fetch = () => new Promise(resolve => { respond = resolve; });
    element('text-input').value = 'Read this';
    const pending = run('generateAudio()');
    run('resetReader()');
    respond({ ok: true, json: async () => ({ task_id: 'stale' }) });
    await pending;
    assert.equal(run('currentTaskId'), null);
    assert(element('audio-player-container').classList.contains('hidden'));
});

test('completed playback displays actual fallback provider and voice', async () => {
    const { context, run, element } = setup();
    element('text-input').value = 'Read this';
    context.fetch = async url => ({ ok: true, json: async () => url === '/api/speak'
        ? { task_id: 'job' } : { status: 'completed', provider: 'edge', voice: 'Guy' } });
    await run('generateAudio()');
    assert.equal(element('audio-player').src, '/api/stream/job');
    assert.match(element('active-voice-badge').textContent, /Guy/);
    assert.match(element('now-playing-title').textContent, /edge/);
    assert.equal(element('speak-btn').disabled, false);
});

test('missing job gives a visible error and stops polling', async () => {
    const { context, run, element, timers } = setup();
    element('text-input').value = 'Read this';
    context.fetch = async url => ({ ok: url === '/api/speak', status: 404,
        json: async () => url === '/api/speak' ? { task_id: 'missing' } : { error: 'Audio job not found' } });
    await run('generateAudio()');
    assert.equal(element('status-text').textContent, 'Audio job not found');
    assert.equal(element('speak-btn').disabled, false);
    assert.equal(timers.size, 0);
});

test('summary request includes the complete selected chapter', async () => {
    const { context, run, element } = setup();
    run('setDocument(fixture)');
    element('reading-scope').value = 'section';
    run('displaySelection(); initStudyCompanion()');
    let request;
    context.fetch = async (url, options) => {
        request = JSON.parse(options.body);
        return { ok: true, json: async () => ({ result: { raw_summary: 'Chapter summary' } }) };
    };
    await element('generate-summary-btn').onclick();
    assert.match(request.text, /Page 1 text/);
    assert.match(request.text, /Page 2 text/);
    assert.equal(request.title, 'Chapter One');
    assert.equal(element('summary-result-box').textContent, 'Chapter summary');
});

test('late diagram response preserves text edited while descriptions run', async () => {
    const { context, run, element } = setup();
    run('setDocument(fixture); initStudyCompanion()');
    let respond;
    context.fetch = () => new Promise(resolve => { respond = resolve; });
    const pending = element('describe-diagrams-btn').onclick();
    element('text-input').value = 'My edited text';
    run('invalidateStudy()');
    respond({ ok: true, json: async () => context.fixture });
    await pending;
    assert.equal(element('text-input').value, 'My edited text');
});
