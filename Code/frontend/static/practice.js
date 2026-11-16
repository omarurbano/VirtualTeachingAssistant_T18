// MCQ practice mode for VTA
// One question at a time, a tutor chat that guides without giving the answer,
// keep trying after a wrong pick, and session progress.
// Progress and chat are kept in this browser tab only.

const state = {
    courseId: null,
    courseName: '',
    difficulty: 'easy',
    token: null,
    selected: null,
    answered: false,
    hintLevel: 0,
    hintCount: 0,
    tried: [],
    history: [],
    turnsLeft: 0,
    tutorBusy: false,
    recentSeeds: [],
    progress: { answered: 0, correct: 0, solved: 0, streak: 0 }
};

const MAX_WRONG = 3;
const TUTOR_GREETING = 'Hi! I am your tutor. Ask me anything about this question and I will help you think it through.';

const els = {
    setupCard: document.getElementById('setupCard'),
    courseSelect: document.getElementById('courseSelect'),
    difficultyBtns: document.querySelectorAll('.difficulty-btn'),
    startBtn: document.getElementById('startBtn'),
    progressBar: document.getElementById('progressBar'),
    progAnswered: document.getElementById('progAnswered'),
    progCorrect: document.getElementById('progCorrect'),
    progSolved: document.getElementById('progSolved'),
    progStreak: document.getElementById('progStreak'),
    progMeta: document.getElementById('progMeta'),
    questionCard: document.getElementById('questionCard'),
    questionLoading: document.getElementById('questionLoading'),
    questionError: document.getElementById('questionError'),
    errorTitle: document.getElementById('errorTitle'),
    errorText: document.getElementById('errorText'),
    retryBtn: document.getElementById('retryBtn'),
    errorChangeBtn: document.getElementById('errorChangeBtn'),
    questionBody: document.getElementById('questionBody'),
    questionText: document.getElementById('questionText'),
    questionFigure: document.getElementById('questionFigure'),
    questionImage: document.getElementById('questionImage'),
    optionsList: document.getElementById('optionsList'),
    tryNote: document.getElementById('tryNote'),
    feedback: document.getElementById('feedback'),
    feedbackTitle: document.getElementById('feedbackTitle'),
    feedbackText: document.getElementById('feedbackText'),
    feedbackSource: document.getElementById('feedbackSource'),
    revealBtn: document.getElementById('revealBtn'),
    submitBtn: document.getElementById('submitBtn'),
    nextBtn: document.getElementById('nextBtn'),
    changeBtn: document.getElementById('changeBtn'),
    tutorMessages: document.getElementById('tutorMessages'),
    tutorTurns: document.getElementById('tutorTurns'),
    chipHint: document.getElementById('chipHint'),
    chipConfused: document.getElementById('chipConfused'),
    tutorForm: document.getElementById('tutorForm'),
    tutorInput: document.getElementById('tutorInput'),
    tutorSend: document.getElementById('tutorSend'),
    toastStack: document.getElementById('toastStack')
};

const ERROR_TITLES = {
    no_materials: 'No materials yet',
    model_unavailable: 'Practice is resting',
    bad_output: 'Let us try that again',
    not_enrolled: 'Class not available'
};

// ── Session ────────────────────────────────────────────────
async function checkSession() {
    try {
        const response = await fetch('/auth/me');
        const data = response.ok ? await response.json() : null;
        if (!data || !data.authenticated) {
            window.location.href = '/login';
            return false;
        }
        sessionStorage.setItem("user_id", data.user.user_id || data.user.id);
        return true;
    } catch (error) {
        console.error('Session check failed:', error);
        window.location.href = '/login';
        return false;
    }
}

// ── Boot ───────────────────────────────────────────────────
(async function init() {
    if (!await checkSession()) return;
    wireEvents();
    await loadCourses();
})();

function wireEvents() {
    els.courseSelect.addEventListener('change', () => {
        els.startBtn.disabled = !els.courseSelect.value;
    });

    els.difficultyBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            els.difficultyBtns.forEach(b => {
                b.classList.toggle('active', b === btn);
                b.setAttribute('aria-checked', b === btn ? 'true' : 'false');
            });
            state.difficulty = btn.dataset.difficulty;
        });
    });

    els.startBtn.addEventListener('click', startPractice);
    els.submitBtn.addEventListener('click', checkAnswer);
    els.revealBtn.addEventListener('click', () => revealAnswer(false));
    els.chipHint.addEventListener('click', showHint);
    els.chipConfused.addEventListener('click', () => sendMessage("I don't understand the question."));
    els.tutorForm.addEventListener('submit', event => {
        event.preventDefault();
        sendMessage(els.tutorInput.value);
    });
    els.nextBtn.addEventListener('click', loadQuestion);
    els.retryBtn.addEventListener('click', loadQuestion);
    els.changeBtn.addEventListener('click', showSetup);
    els.errorChangeBtn.addEventListener('click', showSetup);
}

// ── Courses ────────────────────────────────────────────────
async function loadCourses() {
    const userId = sessionStorage.getItem("user_id");
    try {
        const response = await fetch(`/studentcourses/${encodeURIComponent(userId)}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        const courses = Array.isArray(data) ? data : [];

        if (courses.length === 0) {
            els.courseSelect.innerHTML = '<option value="">Join a class first</option>';
            return;
        }

        els.courseSelect.innerHTML = '<option value="">Select a class</option>';
        courses.forEach(course => {
            const meta = Array.isArray(course.courses) ? (course.courses[0] || {}) : (course.courses || {});
            const option = document.createElement('option');
            option.value = String(course.course_id);
            option.textContent = meta.code ? `${meta.name} (${meta.code})` : (meta.name || 'Class');
            els.courseSelect.appendChild(option);
        });

        // Preselect a class passed as ?course=<id>
        const preset = new URLSearchParams(window.location.search).get('course');
        if (preset && courses.some(c => String(c.course_id) === preset)) {
            els.courseSelect.value = preset;
        } else if (courses.length === 1) {
            els.courseSelect.value = String(courses[0].course_id);
        }
        els.startBtn.disabled = !els.courseSelect.value;
    } catch (error) {
        console.error('Error loading classes:', error);
        els.courseSelect.innerHTML = '<option value="">Could not load classes</option>';
        showToast('Error loading classes', 'error');
    }
}

// ── Flow ───────────────────────────────────────────────────
function startPractice() {
    if (!els.courseSelect.value) return;
    state.courseId = els.courseSelect.value;
    state.courseName = els.courseSelect.options[els.courseSelect.selectedIndex].textContent;
    state.progress = { answered: 0, correct: 0, solved: 0, streak: 0 };
    state.recentSeeds = [];

    els.setupCard.hidden = true;
    els.progressBar.hidden = false;
    els.questionCard.hidden = false;
    renderProgress();
    loadQuestion();
}

function showSetup() {
    els.questionCard.hidden = true;
    els.progressBar.hidden = true;
    els.setupCard.hidden = false;
}

async function loadQuestion() {
    showPanel('loading');
    state.token = null;
    state.selected = null;
    state.answered = false;
    state.hintLevel = 0;
    state.tried = [];
    state.history = [];

    try {
        const response = await fetch('/api/practice/question', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                course_id: state.courseId,
                difficulty: state.difficulty,
                exclude: state.recentSeeds
            })
        });
        const data = await response.json().catch(() => ({}));

        if (response.status === 401) {
            window.location.href = '/login';
            return;
        }
        if (!response.ok || !data.success) {
            showError(data.code, data.error || 'Could not get a question. Please try again.');
            return;
        }

        state.token = data.token;
        state.hintCount = data.hint_count || 0;
        state.turnsLeft = data.tutor_turns || 0;
        state.recentSeeds = [data.seed_id, ...state.recentSeeds].slice(0, 20);
        renderQuestion(data);
    } catch (error) {
        console.error('Question request failed:', error);
        showError(null, 'Could not reach the server. Please check your connection and try again.');
    }
}

function renderQuestion(data) {
    els.questionText.textContent = data.question;
    renderFigure(data.visual);
    els.optionsList.innerHTML = '';
    els.feedback.hidden = true;
    els.feedback.className = 'practice-feedback';
    els.tryNote.hidden = true;

    data.options.forEach((text, index) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'option-btn';
        btn.setAttribute('role', 'radio');
        btn.setAttribute('aria-checked', 'false');
        btn.dataset.index = String(index);

        const letter = document.createElement('span');
        letter.className = 'option-letter';
        letter.textContent = 'ABCD'[index];
        const label = document.createElement('span');
        label.className = 'option-text';
        label.textContent = text;
        btn.append(letter, label);

        btn.addEventListener('click', () => selectOption(index));
        els.optionsList.appendChild(btn);
    });

    els.submitBtn.hidden = false;
    els.submitBtn.disabled = true;
    els.revealBtn.hidden = false;
    els.revealBtn.disabled = false;
    els.nextBtn.hidden = true;
    els.changeBtn.hidden = true;

    els.tutorMessages.innerHTML = '';
    addChatMessage('tutor', TUTOR_GREETING);
    els.chipHint.textContent = 'Give me a hint';
    setChatEnabled(true);
    renderTurns();
    showPanel('question');
}

// The server draws picture questions as SVG; show it only as an image.
function renderFigure(visual) {
    const image = visual && typeof visual.image === 'string' ? visual.image : '';
    if (image.startsWith('data:image/svg+xml;base64,')) {
        els.questionImage.src = image;
        els.questionImage.alt = visual.alt || 'Picture for the question';
        els.questionFigure.hidden = false;
    } else {
        els.questionImage.removeAttribute('src');
        els.questionImage.alt = '';
        els.questionFigure.hidden = true;
    }
}

function selectOption(index) {
    if (state.answered || state.tried.includes(index)) return;
    state.selected = index;
    els.optionsList.querySelectorAll('.option-btn').forEach(btn => {
        const isSelected = Number(btn.dataset.index) === index;
        btn.classList.toggle('selected', isSelected);
        btn.setAttribute('aria-checked', isSelected ? 'true' : 'false');
    });
    els.submitBtn.disabled = false;
}

async function checkAnswer() {
    if (state.selected === null || state.answered || !state.token) return;
    const choice = state.selected;
    els.submitBtn.disabled = true;

    try {
        const response = await fetch('/api/practice/check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: state.token, choice })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) {
            showToast(data.error || 'Could not check your answer', 'error');
            els.submitBtn.disabled = false;
            return;
        }

        if (data.correct) {
            const firstTry = state.tried.length === 0;
            finishQuestion(firstTry, true);
            renderFeedback(data, firstTry ? 'Great job! That is correct.' : 'You got it! Well done for not giving up.', true);
            return;
        }

        markTried(choice);
        if (state.tried.length >= MAX_WRONG) {
            await revealAnswer(true);
            return;
        }
        els.tryNote.textContent = 'Not quite. Try another answer!';
        els.tryNote.hidden = false;
        tutorTurn({ wrong_pick: choice });
    } catch (error) {
        console.error('Check request failed:', error);
        showToast('Could not check your answer', 'error');
        els.submitBtn.disabled = false;
    }
}

function markTried(index) {
    state.tried.push(index);
    state.selected = null;
    const btn = els.optionsList.querySelector(`.option-btn[data-index="${index}"]`);
    if (btn) {
        btn.classList.remove('selected');
        btn.classList.add('tried');
        btn.disabled = true;
        btn.setAttribute('aria-checked', 'false');
        btn.setAttribute('aria-disabled', 'true');
    }
    els.submitBtn.disabled = true;
}

async function revealAnswer(auto) {
    if (state.answered || !state.token) return;
    els.revealBtn.disabled = true;

    try {
        const response = await fetch('/api/practice/reveal', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: state.token })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) {
            showToast(data.error || 'Could not show the answer', 'error');
            els.revealBtn.disabled = false;
            return;
        }
        finishQuestion(false, false);
        renderFeedback(data, auto ? 'Good effort! Here is the right answer.' : 'Here is the right answer.', false);
    } catch (error) {
        console.error('Reveal request failed:', error);
        showToast('Could not show the answer', 'error');
        els.revealBtn.disabled = false;
    }
}

function finishQuestion(firstTry, solved) {
    state.answered = true;
    state.progress.answered += 1;
    if (firstTry) state.progress.correct += 1;
    if (solved) state.progress.solved += 1;
    state.progress.streak = firstTry ? state.progress.streak + 1 : 0;
    renderProgress();
    setChatEnabled(false);
    renderTurns();
}

function renderFeedback(data, title, correct) {
    els.optionsList.querySelectorAll('.option-btn').forEach(btn => {
        const index = Number(btn.dataset.index);
        btn.disabled = true;
        btn.classList.remove('selected');
        if (index === data.correct_index) btn.classList.add('correct');
    });

    els.tryNote.hidden = true;
    els.feedback.className = `practice-feedback ${correct ? 'is-correct' : 'is-revealed'}`;
    els.feedbackTitle.textContent = title;
    els.feedbackText.textContent = data.explanation || '';

    const source = data.source || {};
    const parts = [];
    if (source.file_name) parts.push(source.file_name);
    if (source.page_number) parts.push(`page ${source.page_number}`);
    els.feedbackSource.textContent = parts.length ? `From: ${parts.join(', ')}` : '';
    els.feedback.hidden = false;

    els.submitBtn.hidden = true;
    els.revealBtn.hidden = true;
    els.nextBtn.hidden = false;
    els.changeBtn.hidden = false;
    els.nextBtn.focus();
}

// ── Tutor chat ─────────────────────────────────────────────
async function showHint() {
    if (!state.token || state.answered || state.tutorBusy || state.hintLevel >= state.hintCount) return;
    els.chipHint.disabled = true;

    try {
        const response = await fetch('/api/practice/hint', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: state.token, level: state.hintLevel })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) {
            showToast(data.error || 'Could not get a hint', 'error');
            els.chipHint.disabled = false;
            return;
        }

        addChatMessage('hint', data.hint, `Hint ${data.level + 1}`);
        state.history.push({ role: 'tutor', text: data.hint });
        state.hintLevel = data.level + 1;
        els.chipHint.textContent = data.has_more ? 'Another hint' : 'No more hints';
        els.chipHint.disabled = !data.has_more || state.answered;
    } catch (error) {
        console.error('Hint request failed:', error);
        showToast('Could not get a hint', 'error');
        els.chipHint.disabled = false;
    }
}

function sendMessage(text) {
    const message = String(text || '').trim();
    if (!message || state.answered || state.tutorBusy) return;
    if (state.turnsLeft <= 0) {
        showToast('You have used all your tutor messages for this question.', 'error');
        return;
    }
    els.tutorInput.value = '';
    addChatMessage('student', message);
    tutorTurn({ message });
}

async function tutorTurn(extra) {
    if (!state.token || state.answered || state.tutorBusy) return;
    state.tutorBusy = true;
    setChatEnabled(true);
    const thinking = addChatMessage('thinking', 'Tutor is thinking');

    try {
        const response = await fetch('/api/practice/tutor', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                token: state.token,
                history: state.history.slice(-6),
                tried: state.tried,
                ...extra
            })
        });
        const data = await response.json().catch(() => ({}));
        thinking.remove();

        if (response.status === 401) {
            window.location.href = '/login';
            return;
        }
        if (!response.ok || !data.success) {
            if (data.code === 'nudge_limit') return;
            if (data.code === 'turn_limit') state.turnsLeft = 0;
            addChatMessage('system', data.error || 'The tutor could not answer just now. Please try again.');
            return;
        }

        state.token = data.token;
        if (extra.message) {
            state.history.push({ role: 'student', text: extra.message });
            state.turnsLeft = data.turns_left;
        }
        state.history.push({ role: 'tutor', text: data.reply });
        addChatMessage(data.kind === 'hint' ? 'hint' : 'tutor', data.reply, data.kind === 'hint' ? 'Hint' : '');
    } catch (error) {
        console.error('Tutor request failed:', error);
        thinking.remove();
        addChatMessage('system', 'Could not reach the tutor. Please check your connection and try again.');
    } finally {
        state.tutorBusy = false;
        setChatEnabled(!state.answered);
        renderTurns();
    }
}

function addChatMessage(kind, text, label = '') {
    const item = document.createElement('div');
    item.className = `tutor-msg from-${kind}`;
    if (label) {
        const tag = document.createElement('span');
        tag.className = 'tutor-msg-label';
        tag.textContent = label;
        item.appendChild(tag);
    }
    const body = document.createElement('span');
    body.textContent = text;
    item.appendChild(body);
    els.tutorMessages.appendChild(item);
    els.tutorMessages.scrollTop = els.tutorMessages.scrollHeight;
    return item;
}

function setChatEnabled(enabled) {
    const open = enabled && !state.tutorBusy && state.turnsLeft > 0;
    els.tutorInput.disabled = !open;
    els.tutorSend.disabled = !open;
    els.chipConfused.disabled = !open;
    els.chipHint.disabled = !enabled || state.tutorBusy || state.hintLevel >= state.hintCount;
}

function renderTurns() {
    els.tutorTurns.textContent = state.answered ? '' : `${state.turnsLeft} message${state.turnsLeft === 1 ? '' : 's'} left`;
}

// ── Rendering helpers ──────────────────────────────────────
function showPanel(name) {
    els.questionLoading.hidden = name !== 'loading';
    els.questionError.hidden = name !== 'error';
    els.questionBody.hidden = name !== 'question';
}

function showError(code, message) {
    els.errorTitle.textContent = ERROR_TITLES[code] || 'Something went wrong';
    els.errorText.textContent = message;
    els.retryBtn.hidden = code === 'no_materials' || code === 'not_enrolled';
    showPanel('error');
}

function renderProgress() {
    const p = state.progress;
    els.progAnswered.textContent = p.answered;
    els.progCorrect.textContent = p.correct;
    els.progSolved.textContent = p.solved;
    els.progStreak.textContent = p.streak;
    const level = state.difficulty.charAt(0).toUpperCase() + state.difficulty.slice(1);
    els.progMeta.textContent = `${state.courseName} · ${level}`;
}

// ── Toast ──────────────────────────────────────────────────
function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `app-toast ${type}`;
    toast.setAttribute('role', 'status');
    const text = document.createElement('span');
    text.textContent = message;
    toast.appendChild(text);
    els.toastStack.appendChild(toast);
    setTimeout(() => toast.remove(), 3200);
}
