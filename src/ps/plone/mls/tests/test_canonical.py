# -*- coding: utf-8 -*-
"""Test the canonical URL of development collection pages."""

from plone.app.testing import setRoles
from plone.app.testing import TEST_USER_ID
from plone.mls.listing.browser.interfaces import IListingDetails
from ps.plone.mls.browser.developments.details import DevelopmentCanonicalURL
from ps.plone.mls.interfaces import IDevelopmentDetails
from ps.plone.mls.interfaces import IDevelopmentListings
from ps.plone.mls.testing import INTEGRATION_TESTING
from zope.annotation.interfaces import IAnnotations
from zope.interface import alsoProvides

import unittest


class DummyView(object):
    """Stands in for the published view."""


class TestDevelopmentCanonicalURL(unittest.TestCase):

    layer = INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer['portal']
        self.request = self.layer['request']
        setRoles(self.portal, TEST_USER_ID, ['Manager'])
        self.portal.invokeFactory('Folder', 'real-estate')
        self.folder = self.portal['real-estate']
        self.folder.invokeFactory('Document', 'developments')
        self.page = self.folder['developments']

    def canonical(self, url, iface=None):
        """The canonical URL rendered for a visit to ``url``, published as a
        view providing ``iface``."""
        # plone_context_state memoizes per request; every visit is a new one.
        IAnnotations(self.request).clear()
        self.request['ACTUAL_URL'] = url
        view = DummyView()
        if iface is not None:
            alsoProvides(view, iface)
        viewlet = DevelopmentCanonicalURL(self.page, self.request, view, None)
        return viewlet.render().split('href="')[1].split('"')[0]

    def test_collection_page(self):
        url = self.page.absolute_url()
        self.assertEqual(self.canonical(url), url)

    def test_default_page_is_represented_by_its_folder(self):
        self.folder.setDefaultPage('developments')
        for url in (self.folder.absolute_url(), self.page.absolute_url()):
            self.assertEqual(self.canonical(url), self.folder.absolute_url())

    def test_traversed_items_are_their_own_canonical(self):
        self.folder.setDefaultPage('developments')
        base = self.page.absolute_url() + '/quito-properties__akana-tumbaco'
        for url, iface in (
            (base, IDevelopmentDetails),
            (base + '/listings', IDevelopmentListings),
            (base + '/rs2600573', IListingDetails),
        ):
            self.assertEqual(self.canonical(url, iface), url)

    def test_other_view_names_are_not_canonical(self):
        url = self.page.absolute_url() + '/document_view'
        self.assertEqual(self.canonical(url), self.page.absolute_url())
