# -*- coding: utf-8 -*-
"""Tests for the MLS translation audit (@@mls-translation-audit)."""

from plone.app.multilingual import api as pam_api
from plone.app.testing import setRoles
from plone.app.testing import TEST_USER_ID
from plone.dexterity.utils import createContentInContainer
from plone.mls.listing.browser import listing_collection
from plone.mls.listing.browser.interfaces import IListingCollection
from plone.mls.listing.browser.interfaces import IRecentListings
from ps.plone.mls.browser.translation_audit import MLSTranslationAudit
from ps.plone.mls.tests.test_multilingual import MULTILINGUAL_TESTING
from zope.annotation.interfaces import IAnnotations
from zope.interface import alsoProvides

import json
import unittest


KEY = listing_collection.CONFIGURATION_KEY
BEACH = {
    'listing_type': ('rs', 'cs'),
    'location_state': ('santa-elena', ),
    'price_min': None,
    'sort_on': 'created',
    'limit': 18,
}


class TestTranslationAudit(unittest.TestCase):

    layer = MULTILINGUAL_TESTING

    def setUp(self):
        self.portal = self.layer['portal']
        self.request = self.layer['request']
        setRoles(self.portal, TEST_USER_ID, ['Manager'])

    def make_collection(self, settings=None, languages=('es', 'ca'), iface=None):
        """An English listing collection page and its translations, all switched on with a
        copy of ``settings``. Returns {lang: page}."""
        doc = createContentInContainer(
            self.portal['en'], 'Document', title=u'Beach properties',
        )
        pages = {'en': doc}
        for lang in languages:
            pages[lang] = pam_api.translate(doc, lang)
        for page in pages.values():
            self.activate(page, settings, iface)
        return pages

    def activate(self, page, settings=None, iface=None):
        alsoProvides(page, iface or IListingCollection)
        IAnnotations(page)[KEY] = dict(BEACH if settings is None else settings)
        page.reindexObject(idxs=['object_provides'])

    def audit(self):
        return MLSTranslationAudit(self.portal, self.request).audit()

    def test_same_settings_everywhere_is_clean(self):
        self.make_collection()
        self.assertEqual(self.audit(), [])

    def test_equal_settings_in_another_form_are_equal(self):
        pages = self.make_collection()
        # Same values: other order, list instead of tuple, '' instead of None.
        IAnnotations(pages['es'])[KEY] = dict(
            BEACH, listing_type=['cs', 'rs'], price_min=u'',
        )
        self.assertEqual(self.audit(), [])

    def test_different_filter_is_an_error(self):
        pages = self.make_collection()
        IAnnotations(pages['ca'])[KEY] = dict(BEACH, location_state=('manabi', ))
        problems = self.audit()
        self.assertEqual(len(problems), 1)
        problem = problems[0]
        self.assertEqual(problem['severity'], 'error')
        self.assertEqual(problem['kind'], 'filter differs')
        self.assertEqual(problem['setting'], 'location_state')
        self.assertEqual(problem['values']['ca'], u'manabi')
        self.assertEqual(problem['values']['en'], u'santa-elena')
        self.assertEqual(
            sorted(p['lang'] for p in problem['pages']), ['ca', 'en', 'es'],
        )

    def test_missing_setting_counts_as_a_difference(self):
        pages = self.make_collection()
        settings = dict(BEACH)
        del settings['location_state']
        IAnnotations(pages['es'])[KEY] = settings
        problems = self.audit()
        self.assertEqual([p['setting'] for p in problems], ['location_state'])
        self.assertEqual(problems[0]['values']['es'], u'(empty)')

    def test_display_setting_is_a_warning(self):
        pages = self.make_collection()
        IAnnotations(pages['es'])[KEY] = dict(BEACH, sort_on='price')
        problems = self.audit()
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]['severity'], 'warning')
        self.assertEqual(problems[0]['kind'], 'display setting differs')

    def test_view_switched_on_in_one_language_only(self):
        pages = self.make_collection(languages=('es', ))
        ca = pam_api.translate(pages['en'], 'ca')
        ca.reindexObject()
        problems = self.audit()
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]['kind'], 'view not switched on everywhere')
        self.assertEqual(
            problems[0]['values'], {'en': u'on', 'es': u'on', 'ca': u'off'},
        )

    def test_different_mls_views_are_reported(self):
        pages = self.make_collection(languages=('es', ))
        ca = pam_api.translate(pages['en'], 'ca')
        self.activate(ca, iface=IRecentListings)
        kinds = sorted((p['view'], p['kind']) for p in self.audit())
        self.assertEqual(kinds, [
            (u'Listing Collection', 'view not switched on everywhere'),
            (u'Recent Listings', 'view not switched on everywhere'),
        ])

    def test_untranslated_page_is_ignored(self):
        doc = createContentInContainer(
            self.portal['en'], 'Document', title=u'Only English',
        )
        self.activate(doc)
        self.assertEqual(self.audit(), [])

    def test_errors_come_first(self):
        pages = self.make_collection()
        IAnnotations(pages['es'])[KEY] = dict(BEACH, sort_on='price', price_min=50000)
        self.assertEqual(
            [p['severity'] for p in self.audit()], ['error', 'warning'],
        )

    def test_page_and_json_render(self):
        pages = self.make_collection()
        IAnnotations(pages['es'])[KEY] = dict(BEACH, price_min=50000)
        view = MLSTranslationAudit(self.portal, self.request)
        html = view()
        self.assertIn('price_min', html)
        self.assertIn('1 errors', ' '.join(html.split()))
        self.request.form['format'] = 'json'
        data = json.loads(MLSTranslationAudit(self.portal, self.request)())
        self.assertEqual(data[0]['setting'], 'price_min')
