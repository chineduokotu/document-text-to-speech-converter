/* AudioDoc reader: explicit scopes and stale-request protection. */
let currentDoc = null;
let currentPageIndex = 0;
let selectedSectionIndex = 0;
let currentTaskId = null;
let audioVersion = 0;
let uploadVersion = 0;
let studyVersion = 0;
let pollingInterval = null;
const $ = id => document.getElementById(id);

function refreshIcons() { if (window.lucide) window.lucide.createIcons(); }
function setHidden(id, hidden) { $(id).classList.toggle('hidden', hidden); }
function setDocumentLoading(loading) {
    let indicator = $('document-loading');
    // An already-running server can still serve the older cached template.
    if (!indicator && loading) {
        const uploadZone = $('file-input-button');
        if (!uploadZone) return;
        indicator = document.createElement('div');
        indicator.id = 'document-loading';
        indicator.className = 'document-loading';
        indicator.setAttribute('role', 'status');
        indicator.setAttribute('aria-live', 'polite');
        const message = document.createElement('div');
        message.id = 'document-loading-message';
        message.textContent = 'Loading the full document. This may take a while...';
        const progress = document.createElement('progress');
        progress.setAttribute('aria-labelledby', message.id);
        indicator.appendChild(message);
        indicator.appendChild(progress);
        uploadZone.insertAdjacentElement('afterend', indicator);
    }
    if (indicator) indicator.classList.toggle('hidden', !loading);
}
function remember(key, value) { try { localStorage.setItem(key, value); } catch (_) { /* Private browsing */ } }
function recalled(key) { try { return localStorage.getItem(key); } catch (_) { return null; } }
async function api(url, options = {}) {
    const response = await fetch(url, options);
    let data;
    try {
        data = await response.json();
    } catch (_) {
        const message = response.ok
            ? 'The server returned an unexpected response'
            : 'The server could not complete this request';
        throw new Error(`${message} (HTTP ${response.status}). Please try again shortly.`);
    }
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
}
function post(url, data) {
    return api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
}
function invalidateAudio() {
    audioVersion++;
    clearTimeout(pollingInterval);
    currentTaskId = null;
    const player = $('audio-player');
    player.pause();
    player.removeAttribute('src');
    player.load();
    setHidden('audio-player-container', true);
    setHidden('progress-container', true);
    $('speak-btn').disabled = false;
}
function invalidateStudy() {
    studyVersion++;
    setHidden('summary-result-box', true);
    setHidden('tutor-answer-box', true);
    setHidden('summary-loader', true);
    $('generate-summary-btn').disabled = false;
    $('ask-question-btn').disabled = false;
}
function updateTextCounter() { $('text-counter').textContent = `${$('text-input').value.length.toLocaleString()} characters`; }
function activePages() {
    if (!currentDoc || !currentDoc.is_pdf) return [];
    const scope = $('reading-scope').value;
    if (scope === 'document') return currentDoc.pages;
    if (scope === 'section') {
        const section = currentDoc.sections[selectedSectionIndex];
        return section ? currentDoc.pages.filter(p => p.page_number >= section.start_page && p.page_number <= section.end_page) : [];
    }
    return [currentDoc.pages[currentPageIndex]].filter(Boolean);
}
function selectionTitle() {
    if (!currentDoc) return 'Pasted text';
    if (!currentDoc.is_pdf) return currentDoc.filename;
    if ($('reading-scope').value === 'section') return currentDoc.sections[selectedSectionIndex]?.title || currentDoc.filename;
    if ($('reading-scope').value === 'document') return currentDoc.filename;
    return `${currentDoc.filename}, page ${currentPageIndex + 1}`;
}
function displaySelection() {
    invalidateAudio();
    invalidateStudy();
    if (!currentDoc?.is_pdf) return;
    const pages = activePages();
    const scope = $('reading-scope').value;
    $('text-input').value = pages.map(p => scope === 'page' ? p.text : `[Page ${p.page_number}]\n${p.text}`).join('\n\n');
    $('page-indicator').textContent = `Page ${currentPageIndex + 1} / ${currentDoc.total_pages}`;
    $('prev-page-btn').disabled = currentPageIndex === 0;
    $('next-page-btn').disabled = currentPageIndex >= currentDoc.pages.length - 1;
    const diagrams = pages.reduce((count, p) => count + p.diagram_count, 0);
    $('page-diagram-badge').textContent = diagrams ? `${diagrams} figure(s) in selection` : '';
    $('scope-description').textContent = `${selectionTitle()} (${pages.length} page${pages.length === 1 ? '' : 's'}). Audio and study tools use the text below.`;
    $('describe-diagrams-btn').disabled = diagrams === 0;
    $('diagram-status').textContent = '';
    $('section-select').value = String(selectedSectionIndex);
    const section = currentDoc.sections[selectedSectionIndex];
    $('section-meta-badge').textContent = section ? `${section.word_count.toLocaleString()} words | Pages ${section.start_page}-${section.end_page}` : '';
    updateTextCounter();
}
function setDocument(data) {
    currentDoc = data;
    currentPageIndex = 0;
    selectedSectionIndex = 0;
    invalidateAudio();
    invalidateStudy();
    remember('audiodoc-document', data.doc_id);
    $('file-info').textContent = `Loaded: ${data.filename} (${data.total_words.toLocaleString()} words)`;
    for (const id of ['pdf-section-container', 'pdf-navigation-container', 'reading-scope-container']) setHidden(id, !data.is_pdf);
    $('section-select').replaceChildren();
    if (data.is_pdf) {
        for (const [index, section] of data.sections.entries()) {
            const option = document.createElement('option');
            option.value = index;
            option.textContent = `${section.title} (Pages ${section.start_page}-${section.end_page})`;
            $('section-select').appendChild(option);
        }
        $('reading-scope').value = 'page';
        displaySelection();
    } else {
        $('text-input').value = data.text;
        updateTextCounter();
    }
}
async function loadSavedDocuments() {
    try {
        const data = await api('/api/documents');
        const select = $('saved-document-select');
        select.replaceChildren();
        const initial = document.createElement('option');
        initial.value = '';
        initial.textContent = 'Select a saved document...';
        select.appendChild(initial);
        for (const doc of data.documents) {
            const option = document.createElement('option');
            option.value = doc.doc_id;
            option.textContent = doc.filename;
            select.appendChild(option);
        }
    } catch (_) { /* Upload and pasted text remain available. */ }
}
async function handleFileUpload(file) {
    const version = ++uploadVersion;
    invalidateAudio();
    invalidateStudy();
    $('file-info').textContent = `Uploading and analyzing ${file.name}...`;
    setDocumentLoading(true);
    const form = new FormData();
    form.append('file', file);
    try {
        const data = await api('/api/upload', { method: 'POST', body: form });
        if (version !== uploadVersion) return;
        setDocument(data);
        await loadSavedDocuments();
    } catch (error) {
        if (version === uploadVersion) $('file-info').textContent = error.message;
    } finally {
        if (version === uploadVersion) setDocumentLoading(false);
    }
}
async function loadVoices() {
    try {
        const data = await api('/api/voices');
        $('voice-select').replaceChildren();
        for (const voice of data.voices) {
            const option = document.createElement('option');
            option.value = voice.id;
            option.dataset.provider = voice.provider;
            option.textContent = voice.name;
            $('voice-select').appendChild(option);
        }
        $('provider-badge').textContent = `${data.voices.length} voice choices`;
    } catch (_) {
        $('voice-select').innerHTML = '<option value="">Automatic voice</option>';
        $('provider-badge').textContent = 'Automatic fallback';
    }
}
function audioError(message, version) {
    if (version !== audioVersion) return;
    clearTimeout(pollingInterval);
    $('speak-btn').disabled = false;
    setHidden('progress-container', false);
    $('status-text').textContent = message;
}
async function generateAudio() {
    const text = $('text-input').value.trim();
    if (!text) return;
    invalidateAudio();
    const version = audioVersion;
    const option = $('voice-select').selectedOptions[0];
    const label = option?.textContent || 'Automatic voice';
    const loadingMessage = currentDoc?.is_pdf && $('reading-scope').value === 'document'
        ? 'Loading the full document. This may take a while...'
        : 'Generating audio. This may take a while...';
    $('speak-btn').disabled = true;
    setHidden('progress-container', false);
    $('status-text').textContent = loadingMessage;
    $('progress-bar').style.width = '10%';
    try {
        const speechRequest = { text, voice: option?.value || '', provider: option?.dataset.provider || 'auto', speed: Number($('speed-slider').value) };
        if (currentDoc?.is_pdf && $('reading-scope').value === 'document') {
            const documentText = currentDoc.pages.map(p => `[Page ${p.page_number}]\n${p.text}`).join('\n\n').trim();
            if (text === documentText) {
                delete speechRequest.text;
                speechRequest.doc_id = currentDoc.doc_id;
            }
        }
        const data = await post('/api/speak', speechRequest);
        if (version !== audioVersion) return;
        currentTaskId = data.task_id;
        const deadline = Date.now() + 15 * 60 * 1000;
        async function poll() {
            if (version !== audioVersion) return;
            try {
                const status = await api(`/api/status/${data.task_id}`);
                if (version !== audioVersion) return;
                const progress = status.progress || 10;
                $('progress-bar').style.width = `${progress}%`;
                $('status-text').textContent = `${loadingMessage} (${progress}%)`;
                if (status.status === 'completed') {
                    $('speak-btn').disabled = false;
                    setHidden('progress-container', true);
                    setHidden('audio-player-container', false);
                    $('active-voice-badge').textContent = `Voice: ${status.voice || label}`;
                    $('now-playing-title').textContent = `${selectionTitle()} | ${status.provider || 'audio'}`;
                    $('audio-player').src = `/api/stream/${data.task_id}`;
                    $('audio-player').load();
                    $('download-btn').onclick = () => { window.location.href = `/api/download/${data.task_id}`; };
                    $('audio-player').play().catch(() => { /* Browser requires a user gesture; Play stays available. */ });
                } else if (status.status === 'error') {
                    audioError(status.error || 'Speech generation failed', version);
                } else if (Date.now() >= deadline) {
                    audioError('This job is taking longer than expected. Try a smaller selection.', version);
                } else {
                    pollingInterval = setTimeout(poll, 800);
                }
            } catch (error) { audioError(error.message, version); }
        }
        await poll();
    } catch (error) { audioError(error.message, version); }
}
function resetReader() {
    uploadVersion++;
    setDocumentLoading(false);
    invalidateAudio();
    invalidateStudy();
    currentDoc = null;
    currentPageIndex = selectedSectionIndex = 0;
    remember('audiodoc-document', '');
    $('text-input').value = '';
    $('file-input').value = '';
    $('saved-document-select').value = '';
    $('file-info').textContent = 'No document loaded';
    for (const id of ['pdf-section-container', 'pdf-navigation-container', 'reading-scope-container']) setHidden(id, true);
    updateTextCounter();
}
function initStudyCompanion() {
    $('generate-summary-btn').onclick = async () => {
        const text = $('text-input').value.trim();
        if (!text) return;
        const version = studyVersion;
        $('generate-summary-btn').disabled = true;
        setHidden('summary-loader', false);
        setHidden('summary-result-box', true);
        try {
            const data = await post('/api/study/summarize', { text, title: selectionTitle() });
            if (version !== studyVersion) return;
            $('summary-result-box').textContent = data.result.raw_summary;
            setHidden('summary-result-box', false);
        } catch (error) {
            if (version !== studyVersion) return;
            $('summary-result-box').textContent = error.message;
            setHidden('summary-result-box', false);
        } finally {
            if (version === studyVersion) { setHidden('summary-loader', true); $('generate-summary-btn').disabled = false; }
        }
    };
    $('ask-question-btn').onclick = async () => {
        const question = $('study-question-input').value.trim();
        const context = $('text-input').value.trim();
        if (!question || !context) return;
        const version = studyVersion;
        $('ask-question-btn').disabled = true;
        $('tutor-answer-box').textContent = 'Reading the selection...';
        setHidden('tutor-answer-box', false);
        try {
            const data = await post('/api/study/ask', { question, context });
            if (version === studyVersion) $('tutor-answer-box').textContent = data.answer;
        } catch (error) {
            if (version === studyVersion) $('tutor-answer-box').textContent = error.message;
        } finally { if (version === studyVersion) $('ask-question-btn').disabled = false; }
    };
    $('describe-diagrams-btn').onclick = async () => {
        if (!currentDoc?.is_pdf) return;
        const docId = currentDoc.doc_id;
        const version = uploadVersion;
        const selectionVersion = studyVersion;
        const pages = activePages().map(p => p.page_number);
        $('describe-diagrams-btn').disabled = true;
        $('diagram-status').textContent = 'Describing figures with your configured AI provider...';
        try {
            const data = await post('/api/study/diagrams', { doc_id: docId, pages });
            if (currentDoc?.doc_id !== docId || version !== uploadVersion) return;
            currentDoc = data;
            if (selectionVersion === studyVersion) displaySelection();
            $('diagram-status').textContent = data.warnings?.length ? data.warnings.join(' ') : 'Descriptions added to the reading text.';
        } catch (error) {
            if (currentDoc?.doc_id === docId) $('diagram-status').textContent = error.message;
        } finally { if (currentDoc?.doc_id === docId) $('describe-diagrams-btn').disabled = false; }
    };
}
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.nav-tab-btn').forEach(button => button.onclick = () => {
        document.querySelectorAll('.nav-tab-btn').forEach(tab => tab.classList.remove('active'));
        document.querySelectorAll('.tab-content').forEach(tab => tab.classList.remove('active'));
        button.classList.add('active');
        $(button.dataset.tab).classList.add('active');
        refreshIcons();
    });
    $('file-input').onchange = event => { if (event.target.files[0]) handleFileUpload(event.target.files[0]); };
    const zone = $('file-input-button');
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(type => zone.addEventListener(type, event => {
        event.preventDefault();
        zone.classList.toggle('dragover', type === 'dragenter' || type === 'dragover');
        if (type === 'drop' && event.dataTransfer.files[0]) handleFileUpload(event.dataTransfer.files[0]);
    }));
    $('text-input').oninput = () => { invalidateAudio(); invalidateStudy(); updateTextCounter(); };
    $('reading-scope').onchange = displaySelection;
    $('section-select').onchange = () => {
        selectedSectionIndex = Number($('section-select').value);
        currentPageIndex = currentDoc.sections[selectedSectionIndex].start_page - 1;
        $('reading-scope').value = 'section';
        displaySelection();
    };
    function movePage(offset) {
        if (!currentDoc?.is_pdf) return;
        currentPageIndex = Math.max(0, Math.min(currentDoc.pages.length - 1, currentPageIndex + offset));
        selectedSectionIndex = Math.max(0, currentDoc.sections.findIndex(s => currentPageIndex + 1 >= s.start_page && currentPageIndex + 1 <= s.end_page));
        $('reading-scope').value = 'page';
        displaySelection();
    }
    $('prev-page-btn').onclick = () => movePage(-1);
    $('next-page-btn').onclick = () => movePage(1);
    $('speak-btn').onclick = generateAudio;
    $('clear-btn').onclick = resetReader;
    $('play-btn').onclick = () => $('audio-player').play().catch(() => {});
    $('voice-select').onchange = () => { const hadAudio = !!currentTaskId; invalidateAudio(); if (hadAudio) generateAudio(); };
    $('speed-slider').oninput = () => { $('speed-value').textContent = `${Number($('speed-slider').value).toFixed(2)}x`; };
    $('speed-slider').onchange = invalidateAudio;
    $('saved-document-select').onchange = async () => {
        const id = $('saved-document-select').value;
        if (!id) return;
        const version = ++uploadVersion;
        setDocumentLoading(true);
        try { const data = await api(`/api/documents/${id}`); if (version === uploadVersion) setDocument(data); }
        catch (error) { if (version === uploadVersion) $('file-info').textContent = error.message; }
        finally { if (version === uploadVersion) setDocumentLoading(false); }
    };
    initStudyCompanion();
    loadVoices();
    loadSavedDocuments();
    const saved = recalled('audiodoc-document');
    if (saved) {
        const version = uploadVersion;
        setDocumentLoading(true);
        api(`/api/documents/${saved}`).then(data => { if (version === uploadVersion && !$('text-input').value) setDocument(data); }).catch(() => remember('audiodoc-document', ''))
            .finally(() => { if (version === uploadVersion) setDocumentLoading(false); });
    }
    refreshIcons();
});
