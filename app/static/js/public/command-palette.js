/**
 * The shell command palette.
 *
 * Ctrl K (Cmd K on a Mac) opens a palette that reaches anything the tree
 * navigator lists. The index is rendered with the page, so the palette and
 * the tree never disagree about what exists.
 *
 * The palette is decoration: it is hidden by default, it never traps a
 * visitor who does not use it, and it is inert when the index is missing.
 */

const INDEX_ID = 'shell-palette-index';
const PALETTE_ID = 'shell-palette';
const INPUT_ID = 'shell-palette-input';
const LIST_ID = 'shell-palette-list';

const MAX_RESULTS = 40;

let index = [];
let results = [];
let cursor = 0;
let lastFocused = null;

function readIndex() {
    const node = document.getElementById(INDEX_ID);
    if (!node) return [];
    try {
        const parsed = JSON.parse(node.textContent || '[]');
        return Array.isArray(parsed) ? parsed : [];
    } catch (err) {
        console.warn('Command palette: could not read the index', err);
        return [];
    }
}

function score(item, query) {
    const label = (item.label || '').toLowerCase();
    const meta = (item.meta || '').toLowerCase();
    const kind = (item.kind || '').toLowerCase();
    if (!query) return 1;
    if (label === query) return 100;
    if (label.startsWith(query)) return 80;
    if (label.includes(query)) return 60;
    if (kind.includes(query)) return 40;
    if (meta.includes(query)) return 30;
    if (label.split(/\s+/).some((word) => word.startsWith(query))) return 25;
    return 0;
}

function filter(query) {
    const trimmed = query.trim();
    const normalized = trimmed.toLowerCase();
    const matches = index
        .map((item) => ({ item, rank: score(item, normalized) }))
        .filter((entry) => entry.rank > 0)
        .sort((a, b) => b.rank - a.rank)
        .slice(0, trimmed ? MAX_RESULTS - 1 : MAX_RESULTS)
        .map((entry) => entry.item);

    if (!trimmed) return matches;
    return [
        ...matches,
        {
            label: `Search the site for “${trimmed}”`,
            url: `/search?q=${encodeURIComponent(trimmed)}`,
            kind: 'search',
            meta: 'Search all posts and pages',
        },
    ];
}

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (character) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    })[character]);
}

function renderResults() {
    const list = document.getElementById(LIST_ID);
    if (!list) return;

    if (!results.length) {
        list.innerHTML = '<li class="shell-palette-empty">Nothing matches that.</li>';
        return;
    }

    list.innerHTML = results
        .map(
            (item, position) => `
        <li class="shell-palette-item${position === cursor ? ' is-selected' : ''}"
            role="option" aria-selected="${position === cursor}" data-index="${position}">
            <span class="shell-palette-kind">${escapeHtml(item.kind || 'page')}</span>
            <span class="shell-palette-label">${escapeHtml(item.label || '')}</span>
            ${item.meta ? `<span class="shell-palette-meta">${escapeHtml(item.meta)}</span>` : ''}
        </li>`
        )
        .join('');
}

function move(delta) {
    if (!results.length) return;
    cursor = (cursor + delta + results.length) % results.length;
    renderResults();
    const selected = document.querySelector('.shell-palette-item.is-selected');
    if (selected && typeof selected.scrollIntoView === 'function') {
        selected.scrollIntoView({ block: 'nearest' });
    }
}

function open() {
    const palette = document.getElementById(PALETTE_ID);
    const input = document.getElementById(INPUT_ID);
    if (!palette || !input) return;

    lastFocused = document.activeElement;
    palette.hidden = false;
    input.value = '';
    cursor = 0;
    results = filter('');
    renderResults();
    input.focus();
    document.addEventListener('keydown', onKeydown, true);
}

function close() {
    const palette = document.getElementById(PALETTE_ID);
    if (!palette || palette.hidden) return;
    palette.hidden = true;
    document.removeEventListener('keydown', onKeydown, true);
    if (lastFocused && typeof lastFocused.focus === 'function') {
        lastFocused.focus();
    }
}

function goTo(position) {
    const item = results[position];
    if (!item) return;
    close();
    window.location.href = item.url;
}

function onKeydown(event) {
    const palette = document.getElementById(PALETTE_ID);
    if (!palette || palette.hidden) return;

    if (event.key === 'Escape') {
        event.preventDefault();
        close();
    } else if (event.key === 'ArrowDown') {
        event.preventDefault();
        move(1);
    } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        move(-1);
    } else if (event.key === 'Enter') {
        event.preventDefault();
        goTo(cursor);
    }
}

function onInput(event) {
    cursor = 0;
    results = filter(event.target.value);
    renderResults();
}

export default function initCommandPalette() {
    const palette = document.getElementById(PALETTE_ID);
    if (!palette) return;

    index = readIndex();

    const input = document.getElementById(INPUT_ID);
    const list = document.getElementById(LIST_ID);
    if (input) input.addEventListener('input', onInput);
    if (list) {
        list.addEventListener('click', (event) => {
            const item = event.target.closest('.shell-palette-item');
            if (!item) return;
            event.preventDefault();
            goTo(Number(item.dataset.index));
        });
    }

    const trigger = document.getElementById('shell-palette-trigger');
    if (trigger) {
        trigger.addEventListener('click', () => {
            if (palette.hidden) {
                open();
            } else {
                close();
            }
        });
    }

    palette.addEventListener('click', (event) => {
        if (event.target === palette) close();
    });

    document.addEventListener('keydown', (event) => {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
            event.preventDefault();
            if (palette.hidden) {
                open();
            } else {
                close();
            }
        }
    });
}
