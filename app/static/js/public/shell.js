/** The shell controls are optional enhancements; core navigation remains usable without them. */

const STORAGE_PREFIX = 'devlog.shell.';

/* Persist the reader's filter choice like panel state. */
const FILTER_PREFERENCE = 'tree-filter';

const TOGGLES = [
    { button: 'shell-toggle-left', body: 'shell-hide-left', panel: '.shell-tree' },
    { button: 'shell-toggle-right', body: 'shell-hide-right', panel: '.shell-properties' },
];

/** Missing or unreadable values leave the panel open by default. */
function readPreference(name) {
    try {
        return window.localStorage.getItem(STORAGE_PREFIX + name);
    } catch (err) {
        return null;
    }
}

function writePreference(name, value) {
    try {
        window.localStorage.setItem(STORAGE_PREFIX + name, value);
    } catch (err) {
        /* A browser that refuses storage still gets a working toggle. */
    }
}

function removePreference(name) {
    try {
        window.localStorage.removeItem(STORAGE_PREFIX + name);
    } catch (err) {
        return;
    }
}

function setupToggles() {
    TOGGLES.forEach((toggle) => {
        const button = document.getElementById(toggle.button);
        const panel = document.querySelector(toggle.panel);
        if (!button || !panel) return;

        const state = readPreference(toggle.body);
        let collapsed = state === '1';

        const apply = () => {
            document.body.classList.toggle(toggle.body, collapsed);
            button.setAttribute('aria-pressed', collapsed ? 'false' : 'true');
        };

        apply();

        button.addEventListener('click', () => {
            collapsed = !collapsed;
            writePreference(toggle.body, collapsed ? '1' : '0');
            apply();
        });
    });
}

function setupTreeFilter() {
    const input = document.getElementById('shell-tree-filter');
    const nav = document.getElementById('shell-tree-nav');
    const empty = document.getElementById('shell-tree-empty');
    const activeFilter = document.getElementById('shell-tree-filter-active');
    const activeFilterValue = document.getElementById('shell-tree-filter-value');
    const clearFilter = document.getElementById('shell-tree-filter-clear');
    if (!input || !nav) return;

    const items = Array.from(nav.querySelectorAll('[data-shell-tree-item]'));
    const groups = Array.from(nav.querySelectorAll('[data-shell-tree-group]'));

    // Focus-area chips are presets; activating one again clears it.
    const filters = Array.from(document.querySelectorAll('[data-portfolio-filter]'));

    // Project entries appear on project pages, or elsewhere only when a focus area is held.
    const scope = nav.querySelector('[data-shell-projects]');
    const projectList = nav.querySelector('[data-shell-project-list]');
    const onProjectsPage = Boolean(scope) && scope.dataset.shellProjects === 'all';

    // Clearing a held focus area reveals all projects on this page; an initially empty field does not.
    let revealed = false;

    // Typed text narrows the tree; focus areas narrow only inventory so other areas stay selectable.
    let typed = '';

    if (!onProjectsPage) removePreference(FILTER_PREFERENCE);
    const stored = onProjectsPage ? readPreference(FILTER_PREFERENCE) : null;
    if (stored) input.value = stored;
    typed = input.value;

    const persist = () => {
        if (onProjectsPage) writePreference(FILTER_PREFERENCE, input.value.trim());
    };

    const narrowTree = () => {
        const query = typed.toLowerCase();
        let visible = 0;

        items.forEach((item) => {
            // Keep Home, Posts and Projects visible as a way out of a filtered tree.
            if (item.closest('[data-shell-tree-keep]')) return;

            const haystack = (item.dataset.shellSearch || item.textContent || '').toLowerCase();
            const matches = !query || haystack.includes(query);
            item.hidden = !matches;
            if (matches) visible += 1;
        });

        // Hide empty groups, but keep the filter's group reachable for clearing.
        groups.forEach((group) => {
            if (group.hasAttribute('data-shell-tree-keep')) return;
            const anyVisible = Array.from(
                group.querySelectorAll('[data-shell-tree-item]')
            ).some((child) => !child.hidden);
            const holdsFilter = Boolean(group.querySelector('.shell-tree-filter'));
            group.hidden = Boolean(query) && !anyVisible && !holdsFilter;
        });

        if (empty) empty.hidden = visible > 0;
    };

    const showProjects = () => {
        if (!projectList) return;
        const held = Boolean(input.value.trim());
        projectList.hidden = !(onProjectsPage || held || revealed);
    };

    const refresh = () => {
        narrowTree();
        showProjects();
    };

    const putAway = (before, after) => {
        if (before.trim() && !after.trim()) revealed = true;
    };

    // Keep aria-pressed in sync with the held filter for assistive technology.
    const syncFilters = () => {
        const rawQuery = input.value.trim();
        const query = rawQuery.toLowerCase();
        if (activeFilter) activeFilter.hidden = !rawQuery;
        if (activeFilterValue) activeFilterValue.textContent = rawQuery;
        filters.forEach((filter) => {
            const value = (
                filter.dataset.shellTag ||
                filter.dataset.portfolioFilter ||
                ''
            ).toLowerCase();
            const held = Boolean(query) && query === value;
            filter.classList.toggle('is-active', held);
            filter.setAttribute('aria-pressed', held ? 'true' : 'false');
        });
    };

    if (clearFilter) {
        clearFilter.addEventListener('click', () => {
            input.value = '';
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.focus();
        });
    }

    filters.forEach((filter) => {
        filter.addEventListener('click', () => {
            const value = filter.dataset.shellTag || filter.dataset.portfolioFilter || '';
            const active = input.value.trim().toLowerCase() === value.trim().toLowerCase();
            const before = typed;
            input.value = active ? '' : value;
            typed = input.value;
            putAway(before, typed);
            persist();
            syncFilters();
            refresh();
            input.dispatchEvent(new Event('inventory-filter'));
        });
    });

    input.addEventListener('input', () => {
        const before = typed;
        typed = input.value;
        putAway(before, typed);
        persist();
        syncFilters();
        refresh();
    });
    input.addEventListener('search', () => {
        const before = typed;
        typed = input.value;
        putAway(before, typed);
        persist();
        syncFilters();
        refresh();
    });

    syncFilters();
    refresh();
}

function setupNavigatorDrawer() {
    const toggle = document.getElementById('shell-nav-toggle');
    const scrim = document.getElementById('shell-drawer-scrim');
    const tree = document.querySelector('.shell-tree');
    if (!toggle || !tree) return;

    // Measure the wrapped topbar so the drawer begins below it and leaves the toggle visible.
    const measure = () => {
        const bar = document.querySelector('.navbar');
        const height = bar ? Math.round(bar.getBoundingClientRect().height) : 46;
        document.documentElement.style.setProperty('--shell-topbar-h', `${height}px`);
    };

    const setOpen = (open) => {
        document.body.classList.toggle('shell-drawer-open', open);
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        toggle.setAttribute('aria-label', open ? 'Close the navigator' : 'Open the navigator');
    };

    measure();
    window.addEventListener('resize', measure);

    toggle.addEventListener('click', () => {
        setOpen(!document.body.classList.contains('shell-drawer-open'));
    });

    if (scrim) {
        scrim.addEventListener('click', () => setOpen(false));
    }

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') setOpen(false);
    });
}

/** Mask only actual chip overflow; fixed viewport breakpoints can misclassify this strip. */
function setupToolbarOverflow() {
    const strip = document.querySelector('.shell-toolbar-chips');
    if (!strip) return;

    const apply = () => {
        strip.classList.toggle('is-overflowing', strip.scrollWidth - strip.clientWidth > 1);
    };

    apply();
    strip.addEventListener('scroll', apply);
    window.addEventListener('resize', apply);
    if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(apply).observe(strip);
    }
}

function setupInventory() {
    const rows = Array.from(document.querySelectorAll('[data-portfolio-row]'));
    if (!rows.length) return;

    const input = document.getElementById('shell-tree-filter');
    const empty = document.getElementById('portfolio-bom-empty');
    const body = document.querySelector('.portfolio-bom tbody');

    // The classic layout has no navigator filter box; its focus areas narrow the table directly.
    const classicFilters = input
        ? []
        : Array.from(document.querySelectorAll('[data-portfolio-filter]'));
    let heldFilter = '';

    const apply = () => {
        const query = (input ? input.value : heldFilter).trim().toLowerCase();
        let visible = 0;

        rows.forEach((row) => {
            const haystack = (row.dataset.portfolioSearch || '').toLowerCase();
            const matches = !query || haystack.includes(query);
            row.hidden = !matches;
            if (matches) visible += 1;
        });

        if (empty) empty.hidden = visible > 0;
    };

    if (input) {
        input.addEventListener('input', apply);
        input.addEventListener('search', apply);
        input.addEventListener('inventory-filter', apply);
    }

    classicFilters.forEach((filter) => {
        filter.setAttribute('aria-pressed', 'false');
        filter.addEventListener('click', () => {
            const value = (filter.dataset.portfolioFilter || '').trim();
            heldFilter = heldFilter === value ? '' : value;
            classicFilters.forEach((other) => {
                const active =
                    Boolean(heldFilter) &&
                    (other.dataset.portfolioFilter || '').trim() === heldFilter;
                other.classList.toggle('is-active', active);
                other.setAttribute('aria-pressed', active ? 'true' : 'false');
            });
            apply();
        });
    });

    rows.forEach((row) => {
        row.addEventListener('click', (event) => {
            if (event.target.closest('a')) return;
            const href = row.dataset.portfolioHref;
            if (href) window.location.href = href;
        });
    });

    // Read sort keys from rows so filtering and sorting stay independent.
    const sorters = {
        recent: (a, b) => Number(b.dataset.portfolioUpdated || 0) - Number(a.dataset.portfolioUpdated || 0),
        stars: (a, b) => Number(b.dataset.portfolioStars || 0) - Number(a.dataset.portfolioStars || 0),
        name: (a, b) => (a.dataset.portfolioName || '').localeCompare(b.dataset.portfolioName || ''),
    };

    const buttons = Array.from(document.querySelectorAll('[data-portfolio-sort]'));

    buttons.forEach((button) => {
        button.addEventListener('click', () => {
            const key = button.dataset.portfolioSort;
            const sorter = sorters[key];
            if (!sorter || !body) return;

            buttons.forEach((other) => {
                other.classList.toggle('is-active', other === button);
            });

            const ordered = rows.slice().sort(sorter);
            ordered.forEach((row) => body.appendChild(row));
        });
    });

    apply();
}

export default function initShell() {
    if (document.body.classList.contains('public-shell')) {
        setupToggles();
        setupNavigatorDrawer();
        setupToolbarOverflow();
        setupTreeFilter();
    } else {
        removePreference(FILTER_PREFERENCE);
    }
    setupInventory();
}
