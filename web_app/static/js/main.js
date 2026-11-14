// Re-render vector icons whenever dynamic elements show/hide
function refreshIcons() {
    if (window.lucide) {
        window.lucide.createIcons();
    }
}

// State management
let currentDoc = null;
let currentPageIndex = 0;
let currentTaskId = null;
let pollingInterval = null;

document.addEventListener('DOMContentLoaded', () => {
    initTabs();
    loadVoices();
    initFileUpload();
    initAudioControls();
    initStudyCompanion();
    initSettings();
});

// Tab switching
function initTabs() {
    const tabs = document.querySelectorAll('.nav-tab-btn, .nav-tab button');
    tabs.forEach(tab => {
        tab.addEventListener('click', (e) => {
            const btn = e.currentTarget;
            tabs.forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

            btn.classList.add('active');
            const targetId = btn.getAttribute('data-tab');
            const targetContent = document.getElementById(targetId);
            if (targetContent) {
                targetContent.classList.add('active');
            }
            refreshIcons();
        });
    });
}

// Load voices from multi-tier provider
async function loadVoices() {
    const voiceSelect = document.getElementById('voice-select');
    const badge = document.getElementById('provider-badge');
    try {
        const res = await fetch('/api/voices');
        const data = await res.json();
        voiceSelect.innerHTML = '';

        if (data.voices && data.voices.length > 0) {
            data.voices.forEach(v => {
                const opt = document.createElement('option');
                opt.value = v.id;
                opt.textContent = `${v.name}`;
                opt.setAttribute('data-provider', v.provider);
                voiceSelect.appendChild(opt);
            });
            if (badge) badge.textContent = `${data.provider.toUpperCase()} (${data.voices.length} voices)`;
        } else {
            voiceSelect.innerHTML = '<option value="">Default System Voice</option>';
            if (badge) badge.textContent = 'System Default';
        }
    } catch (err) {
        voiceSelect.innerHTML = '<option value="">Default Voice (Offline)</option>';
        if (badge) badge.textContent = 'Offline';
    }
}

// File Upload with PDF Page Parsing & Drag/Drop
function initFileUpload() {
    const fileInput = document.getElementById('file-input');
    const fileButton = document.getElementById('file-input-button');
    const fileInfo = document.getElementById('file-info');
    const textInput = document.getElementById('text-input');

    // Click handler for custom button
    if (fileButton && fileInput) {
        fileButton.addEventListener('click', (e) => {
            // If it's a label, standard browser behavior triggers fileInput,
            // but ensure click works across all browsers:
            if (e.target !== fileInput) {
                fileInput.click();
            }
        });

        // Drag and drop support
        ['dragenter', 'dragover'].forEach(eventName => {
            fileButton.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                fileButton.classList.add('dragover');
            });
        });

        ['dragleave', 'drop'].forEach(eventName => {
            fileButton.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                fileButton.classList.remove('dragover');
            });
        });

        fileButton.addEventListener('drop', (e) => {
            const dt = e.dataTransfer;
            if (dt && dt.files && dt.files.length > 0) {
                fileInput.files = dt.files;
                handleFileUpload(dt.files[0]);
            }
        });
    }

    fileInput.addEventListener('change', (e) => {
        const file = e.target.files[0];
        if (file) {
            handleFileUpload(file);
        }
    });

    textInput.addEventListener('input', updateTextCounter);
}

async function handleFileUpload(file) {
    const fileInfo = document.getElementById('file-info');
    const textInput = document.getElementById('text-input');

    fileInfo.textContent = `Uploading & Analyzing: ${file.name}...`;
    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();

        if (!res.ok) {
            fileInfo.textContent = `Error: ${data.error || 'Upload failed'}`;
            return;
        }

        fileInfo.textContent = `Loaded: ${data.filename} (${(data.total_words || data.length || 0).toLocaleString()} words)`;

        if (data.is_pdf && data.pages) {
            currentDoc = data;
            currentPageIndex = 0;
            setupPdfSections();
            setupPdfNavigation();
            displayCurrentPdfPage();
        } else {
            document.getElementById('pdf-section-container').classList.add('hidden');
            document.getElementById('pdf-navigation-container').classList.add('hidden');
            textInput.value = data.text || '';
            updateTextCounter();
        }
    } catch (err) {
        fileInfo.textContent = `Upload error: ${err.message}`;
    }
}

function updateTextCounter() {
    const textInput = document.getElementById('text-input');
    const textCounter = document.getElementById('text-counter');
    textCounter.textContent = `${textInput.value.length} characters`;
}

// Chapter & Section Navigation
function setupPdfSections() {
    const sectionContainer = document.getElementById('pdf-section-container');
    const sectionSelect = document.getElementById('section-select');
    const metaBadge = document.getElementById('section-meta-badge');

    if (!currentDoc || !currentDoc.sections || currentDoc.sections.length === 0) {
        sectionContainer.classList.add('hidden');
        return;
    }

    sectionSelect.innerHTML = '';
    currentDoc.sections.forEach((sec, idx) => {
        const opt = document.createElement('option');
        opt.value = idx;
        const pageSpan = sec.start_page === sec.end_page ? `Page ${sec.start_page}` : `Pages ${sec.start_page}-${sec.end_page}`;
        opt.textContent = `${sec.title} (${pageSpan})`;
        sectionSelect.appendChild(opt);
    });

    sectionContainer.classList.remove('hidden');

    const updateSectionMeta = (sec) => {
        const typeLabel = sec.section_type === 'chapter' ? 'Book Chapter' : (sec.section_type === 'academic_section' ? 'Academic Section' : 'Listening Part');
        const diagStr = sec.diagram_count > 0 ? ` • ${sec.diagram_count} diagrams` : '';
        metaBadge.textContent = `${typeLabel} • ${sec.word_count.toLocaleString()} words${diagStr}`;
    };

    updateSectionMeta(currentDoc.sections[0]);

    sectionSelect.onchange = () => {
        const selectedSec = currentDoc.sections[parseInt(sectionSelect.value, 10)];
        if (selectedSec) {
            currentPageIndex = selectedSec.start_page - 1;
            displayCurrentPdfPage();
            updateSectionMeta(selectedSec);
        }
    };
}

// PDF Navigation Controls
function setupPdfNavigation() {
    const navContainer = document.getElementById('pdf-navigation-container');
    const prevBtn = document.getElementById('prev-page-btn');
    const nextBtn = document.getElementById('next-page-btn');

    navContainer.classList.remove('hidden');

    prevBtn.onclick = () => {
        if (currentPageIndex > 0) {
            currentPageIndex--;
            displayCurrentPdfPage();
        }
    };

    nextBtn.onclick = () => {
        if (currentDoc && currentPageIndex < currentDoc.pages.length - 1) {
            currentPageIndex++;
            displayCurrentPdfPage();
        }
    };
}

function displayCurrentPdfPage() {
    if (!currentDoc || !currentDoc.pages) return;
    const page = currentDoc.pages[currentPageIndex];
    const textInput = document.getElementById('text-input');
    const indicator = document.getElementById('page-indicator');
    const badge = document.getElementById('page-diagram-badge');

    indicator.textContent = `Page ${page.page_number} / ${currentDoc.total_pages}`;
    textInput.value = page.text;
    updateTextCounter();

    if (page.diagram_count > 0) {
        badge.textContent = `${page.diagram_count} diagram(s) on page`;
    } else {
        badge.textContent = '';
    }
}

// Audio Synthesis & Playback
function initAudioControls() {
    const speakBtn = document.getElementById('speak-btn');
    const progressContainer = document.getElementById('progress-container');
    const progressBar = document.getElementById('progress-bar');
    const statusText = document.getElementById('status-text');
    const audioContainer = document.getElementById('audio-player-container');
    const audioPlayer = document.getElementById('audio-player');
    const playBtn = document.getElementById('play-btn');
    const downloadBtn = document.getElementById('download-btn');
    const clearBtn = document.getElementById('clear-btn');
    const voiceSelect = document.getElementById('voice-select');
    const speedSlider = document.getElementById('speed-slider');

    // Helper to start speech synthesis
    async function triggerSpeechGeneration(autoplay = false) {
        const text = document.getElementById('text-input').value.trim();
        if (!text) {
            return;
        }

        const voice = voiceSelect.value;
        const selectedOpt = voiceSelect.selectedOptions[0];
        const voiceName = selectedOpt ? selectedOpt.textContent : 'Default Voice';
        const provider = selectedOpt ? selectedOpt.getAttribute('data-provider') : null;
        const speed = speedSlider ? parseFloat(speedSlider.value) : 1.0;

        progressContainer.classList.remove('hidden');
        progressBar.style.width = '30%';
        statusText.textContent = `Switching voice to ${voiceName}...`;

        try {
            const res = await fetch('/api/speak', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ text, voice, provider, speed })
            });
            const data = await res.json();

            if (!res.ok) {
                progressContainer.classList.add('hidden');
                alert(`Error: ${data.error}`);
                return;
            }

            currentTaskId = data.task_id;
            pollTaskStatus(currentTaskId, autoplay);
        } catch (err) {
            progressContainer.classList.add('hidden');
            alert(`Error: ${err.message}`);
        }
    }

    speakBtn.addEventListener('click', () => {
        triggerSpeechGeneration(true);
    });

    // Instant Live Voice Switch: Changing dropdown immediately switches voice and resumes playback
    voiceSelect.addEventListener('change', () => {
        const text = document.getElementById('text-input').value.trim();
        if (!text) return;

        // If audio was already generated or is currently playing, switch voice immediately
        const wasPlaying = !audioPlayer.paused || !audioContainer.classList.contains('hidden');
        if (wasPlaying) {
            const currentTime = audioPlayer.currentTime;
            audioPlayer.pause();
            triggerSpeechGeneration(true);
        }
    });

    // Speed slider live change
    if (speedSlider) {
        speedSlider.addEventListener('change', () => {
            const wasPlaying = !audioPlayer.paused;
            if (wasPlaying) {
                audioPlayer.pause();
                triggerSpeechGeneration(true);
            }
        });
    }

    function pollTaskStatus(taskId, autoplay = false) {
        if (pollingInterval) clearInterval(pollingInterval);
        pollingInterval = setInterval(async () => {
            try {
                const res = await fetch(`/api/status/${taskId}`);
                const data = await res.json();

                if (data.status === 'completed') {
                    clearInterval(pollingInterval);
                    progressBar.style.width = '100%';
                    statusText.textContent = 'Voice Applied!';
                    setTimeout(() => progressContainer.classList.add('hidden'), 500);

                    // Update voice label & title
                    const activeVoiceBadge = document.getElementById('active-voice-badge');
                    const nowPlayingTitle = document.getElementById('now-playing-title');
                    const selectedOpt = voiceSelect.selectedOptions[0];
                    const activeVoiceName = selectedOpt ? selectedOpt.textContent : 'Selected Voice';

                    if (activeVoiceBadge) activeVoiceBadge.textContent = `Voice: ${activeVoiceName}`;
                    if (nowPlayingTitle) nowPlayingTitle.textContent = `Speaking: ${activeVoiceName}`;

                    audioContainer.classList.remove('hidden');
                    // Add timestamp to audio URL to force browser audio player reload
                    audioPlayer.src = `/api/stream/${taskId}?t=${Date.now()}`;
                    audioPlayer.load();

                    if (autoplay) {
                        const playPromise = audioPlayer.play();
                        if (playPromise !== undefined) {
                            playPromise.catch(err => console.log('Autoplay handled:', err));
                        }
                    }

                    downloadBtn.onclick = () => window.location.href = `/api/download/${taskId}`;
                    playBtn.onclick = () => {
                        audioPlayer.play();
                        if (nowPlayingTitle) nowPlayingTitle.textContent = `Speaking: ${activeVoiceName}`;
                    };

                    refreshIcons();
                } else if (data.status === 'error') {
                    clearInterval(pollingInterval);
                    progressContainer.classList.add('hidden');
                    alert(`Speech generation error: ${data.error}`);
                }
            } catch (err) {
                clearInterval(pollingInterval);
                progressContainer.classList.add('hidden');
            }
        }, 800);
    }

    clearBtn.addEventListener('click', () => {
        document.getElementById('text-input').value = '';
        updateTextCounter();
        audioContainer.classList.add('hidden');
        currentDoc = null;
        document.getElementById('pdf-navigation-container').classList.add('hidden');
    });
}

// AI Study Companion (Summaries & Conversational Q&A)
function initStudyCompanion() {
    const summaryBtn = document.getElementById('generate-summary-btn');
    const summaryLoader = document.getElementById('summary-loader');
    const summaryBox = document.getElementById('summary-result-box');

    const askBtn = document.getElementById('ask-question-btn');
    const questionInput = document.getElementById('study-question-input');
    const answerBox = document.getElementById('tutor-answer-box');

    summaryBtn.addEventListener('click', async () => {
        const text = document.getElementById('text-input').value.trim();
        if (!text) {
            alert('Upload a document or provide text to summarize.');
            return;
        }

        summaryLoader.classList.remove('hidden');
        summaryBox.classList.add('hidden');

        try {
            const res = await fetch('/api/study/summarize', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ text, title: currentDoc ? currentDoc.filename : 'Document' })
            });
            const data = await res.json();
            summaryLoader.classList.add('hidden');
            summaryBox.classList.remove('hidden');

            if (data.result && data.result.raw_summary) {
                summaryBox.textContent = data.result.raw_summary;
            } else if (data.result && data.result.summary) {
                summaryBox.textContent = data.result.summary;
            } else {
                summaryBox.textContent = JSON.stringify(data.result || data.error);
            }
        } catch (err) {
            summaryLoader.classList.add('hidden');
            summaryBox.classList.remove('hidden');
            summaryBox.textContent = `Error: ${err.message}`;
        }
    });

    askBtn.addEventListener('click', async () => {
        const question = questionInput.value.trim();
        const context = document.getElementById('text-input').value.trim();

        if (!question) return;

        answerBox.classList.remove('hidden');
        answerBox.textContent = 'Tutor is thinking...';

        try {
            const res = await fetch('/api/study/ask', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ question, context })
            });
            const data = await res.json();
            answerBox.textContent = data.answer || data.error || 'No answer returned.';
        } catch (err) {
            answerBox.textContent = `Error: ${err.message}`;
        }
    });
}

function initSettings() {
    const speedSlider = document.getElementById('speed-slider');
    const speedVal = document.getElementById('speed-value');
    if (speedSlider && speedVal) {
        speedSlider.addEventListener('input', () => {
            speedVal.textContent = speedSlider.value;
        });
    }
}

