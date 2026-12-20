/**
 * The shell chrome controls.
 *
 * Three things the chrome can do that the server cannot: collapse a side
 * panel, narrow the tree navigator to the entries that match, and narrow the
 * project inventory to the rows that match — by name, or by tag.
 *
 * All of it is decoration. The navigator, the inventory and the properties
 * panel are fully usable with none of it, and the controls are inert when
 * the chrome they act on is not on the page.
 */

const STORAGE_PREFIX = 'devlog.shell.';

/* The name the navigator's filter is kept under. It is a choice the reader
   made, so it is kept the way the panel states are kept: in the browser,
   and only until the reader makes a different one. */
const FILTER_PREFERENCE = 'tree-filter';

const TOGGLES = [
    { button: 'shell-toggle-left', body: 'shell-hide-left', panel: '.shell-tree' },
    { button: 'shell-toggle-right', body: 'shell-hide-right', panel: '.shell-properties' },
];

/**
 * Read a stored preference. A missing or broken value reads as "not set",
 * which leaves the default — the panel open — in place.
 */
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

    /* A focus area is a filter, not a page: choosing one narrows the
       inventory to the rows that carry it, and choosing it again clears the
       filter. The focus areas are drawn on the toolbar. */
    const filters = Array.from(document.querySelectorAll('[data-portfolio-filter]'));

    /* The projects are the work; the rest of the site is not about the
       work. So the navigator carries the whole list on the pages that are
       about the projects, and on any other page it carries them only when
       the reader has asked for them by holding a focus area. The page says
       which of the two it is, and the scope is read from that. */
    const scope = nav.querySelector('[data-shell-projects]');
    const projectList = nav.querySelector('[data-shell-project-list]');
    const onProjectsPage = Boolean(scope) && scope.dataset.shellProjects === 'all';

    /* Putting the filter away brings the whole list back rather than an
       empty panel. It is a gesture rather than a state: it lasts as long
       as the page is open, so a page that loads with no focus area chosen
       shows none of the projects at all. */
    let revealed = false;

    /* What was typed narrows the navigator. What was chosen as a focus area
       does not: the tree keeps its shape so another area can be picked, and
       only the inventory narrows. */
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
            /* The spine of the site is never narrowed away — Home, Posts and
               Projects are the way back out of a filtered tree. */
            if (item.closest('[data-shell-tree-keep]')) return;

            const haystack = (item.dataset.shellSearch || item.textContent || '').toLowerCase();
            const matches = !query || haystack.includes(query);
            item.hidden = !matches;
            if (matches) visible += 1;
        });

        // A group with nothing left in it is not shown either — the label
        // and the entries under it go together. The group that holds the
        // filter stays: the filter is how the list is narrowed, so it has
        // to stay reachable to be undone.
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

    /* The projects are shown where the page is about them, and on any
       other page only when a focus area is held — a choice that survives
       the page brings the projects it named with it. */
    const showProjects = () => {
        if (!projectList) return;
        const held = Boolean(input.value.trim());
        projectList.hidden = !(onProjectsPage || held || revealed);
    };

    /* One pass over the tree: what is narrowed, and what is shown at all. */
    const refresh = () => {
        narrowTree();
        showProjects();
    };

    /* Putting the filter away brings the whole list back. It only counts
       when there was a filter to put away: an empty box that was never
       filled is not a withdrawal. */
    const putAway = (before, after) => {
        if (before.trim() && !after.trim()) revealed = true;
    };

    /* A filter button is lit when the box holds its value, and it says so:
       a filter that survived the page is still a filter that is held down,
       and a reader using a screen reader is told so too. */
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

/**
 * The navigator drawer.
 *
 * On a wide viewport the navigator is a column of the frame and is always
 * there. On a narrow one there is no room for a column, so it comes out over
 * the page and the button at the head of the bar brings it back.
 */
function setupNavigatorDrawer() {
    const toggle = document.getElementById('shell-nav-toggle');
    const scrim = document.getElementById('shell-drawer-scrim');
    const tree = document.querySelector('.shell-tree');
    if (!toggle || !tree) return;

    /* The drawer comes out below the topbar, so the button that opened it
       stays on screen and can close it again. The bar is 46px unless it has
       wrapped, so its real height is measured. */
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

/**
 * The toolbar's chip strip.
 *
 * The strip scrolls when it runs out of room, and a chip cut off at the
 * right edge reads as broken unless the edge says there is more. The mask
 * belongs to actual overflow rather than to a viewport width: at 768 and
 * 900 pixels the strip can overflow, and at a wider window it does not.
 */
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

/**
 * The project inventory: a table of rows, filtered by the same query the
 * navigator uses, sorted by the buttons above it, and navigable from anywhere
 * in a row.
 */
function setupInventory() {
    const rows = Array.from(document.querySelectorAll('[data-portfolio-row]'));
    if (!rows.length) return;

    const input = document.getElementById('shell-tree-filter');
    const empty = document.getElementById('portfolio-bom-empty');
    const body = document.querySelector('.portfolio-bom tbody');

    const apply = () => {
        const query = input ? input.value.trim().toLowerCase() : '';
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

    /* A row is a link, so clicking anywhere in it opens the project — but a
       click on the link itself is left to the browser. */
    rows.forEach((row) => {
        row.addEventListener('click', (event) => {
            if (event.target.closest('a')) return;
            const href = row.dataset.portfolioHref;
            if (href) window.location.href = href;
        });
    });

    /* The rows are put in order by the buttons above the table. The order is
       read off the row itself rather than off the model, so a filter and a
       sort can be applied in any order without fighting each other. */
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
    if (!document.body.classList.contains('public-shell')) {
        removePreference(FILTER_PREFERENCE);
        return;
    }
    setupToggles();
    setupNavigatorDrawer();
    setupToolbarOverflow();
    setupTreeFilter();
    setupInventory();
}
