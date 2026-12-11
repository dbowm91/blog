"""Browser-level coverage for the shell's navigator drawer.

The drawer is a fixed box that opens below the top bar. It once came out
over the bar instead, because the tree kept the height of the column rule
it wears on a wide screen, and the head of the drawer covered the button
that had opened it.
"""

from __future__ import annotations

import pytest

from app.extensions import db
from app.models import SiteSettings

pytestmark = pytest.mark.e2e


@pytest.fixture
def shell(app, app_server, page):
    """The e2e site in the shell layout."""
    with app.app_context():
        settings = SiteSettings.get_instance()
        previous_layout = settings.site_layout
        settings.site_layout = "shell"
        db.session.commit()
    try:
        yield page
    finally:
        with app.app_context():
            settings = SiteSettings.get_instance()
            settings.site_layout = previous_layout
            db.session.commit()


def _geometry(page):
    """Where the bar ends, where the drawer begins, and who has the button."""
    return page.evaluate(
        """() => {
            const nav = document.querySelector('.navbar').getBoundingClientRect();
            const tree = document.querySelector('.shell-tree').getBoundingClientRect();
            const toggle = document.getElementById('shell-nav-toggle');
            const box = toggle.getBoundingClientRect();
            const hit = document.elementFromPoint(
                Math.round(box.left + box.width / 2),
                Math.round(box.top + box.height / 2)
            );
            return {
                navBottom: Math.round(nav.bottom),
                drawerTop: Math.round(tree.top),
                toggleReachable: hit ? hit.closest('#shell-nav-toggle') !== null : false
            };
        }"""
    )


def _open_the_drawer(page, app_server):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{app_server}/")
    page.wait_for_selector("#shell-nav-toggle")
    page.click("#shell-nav-toggle")
    page.wait_for_selector("body.shell-drawer-open")


def test_the_drawer_opens_below_the_bar(shell, app_server):
    _open_the_drawer(shell, app_server)

    geometry = _geometry(shell)
    assert geometry["drawerTop"] == geometry["navBottom"], (
        f"the drawer opens at {geometry['drawerTop']} but the bar ends at "
        f"{geometry['navBottom']}, so it comes out over the bar instead of "
        "under it"
    )


def test_the_button_that_opened_the_drawer_can_close_it(shell, app_server):
    _open_the_drawer(shell, app_server)

    geometry = _geometry(shell)
    assert geometry["toggleReachable"], (
        "the drawer covers the button that opened it, so the drawer cannot "
        "be closed by the button"
    )

    shell.click("#shell-nav-toggle")
    shell.wait_for_selector("body.shell-drawer-open", state="detached")
