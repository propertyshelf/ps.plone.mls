# -*- coding: utf-8 -*-
"""Tests for the language-alternates (hreflang) viewlet override."""

from plone.app.multilingual import api as pam_api
from plone.app.multilingual import testing as pam_testing
from plone.app.multilingual.browser import viewlets as pam_viewlets
from plone.app.multilingual.interfaces import IPloneAppMultilingualInstalled
from plone.app.testing import FunctionalTesting
from plone.app.testing import logout
from plone.app.testing import PloneSandboxLayer
from plone.app.testing import setRoles
from plone.app.testing import TEST_USER_ID
from plone.dexterity.utils import createContentInContainer
from plone.memoize.ram import global_cache
from plone.mls.listing.browser.interfaces import IListingDetails
from ps.plone.mls.browser.multilingual import AlternateLanguagesViewlet
from ps.plone.mls.interfaces import IDevelopmentDetails
from ps.plone.mls.interfaces import IDevelopmentListings
from zope.annotation.interfaces import IAnnotations
from zope.component import getMultiAdapter
from zope.interface import alsoProvides
from zope.viewlet.interfaces import IViewletManager

import hashlib
import inspect
import unittest


VIEWLET = 'plone.app.multilingual.alternate-languages'


class DummyView(object):
    """Stands in for the published view; tests mark it with a detail-view interface.
    """


# The upstream code this override replaces, as of plone.app.multilingual 5.2.4 (unchanged
# in logic through 9.0.2). When this hash changes, upstream changed it: read the new code,
# decide whether the override is still needed (upstream may have fixed the cache), adapt
# browser/multilingual.py, then update the hash.
UPSTREAM_SOURCE_MD5 = '3f2f1ab3850488b7ed6d527327f206a1'


def upstream_source():
    return (
        inspect.getsource(pam_viewlets._cache_until_catalog_change) +
        inspect.getsource(
            pam_viewlets.AlternateLanguagesViewlet.get_alternate_languages,
        )
    )


class MultilingualFixture(PloneSandboxLayer):
    """plone.app.multilingual with en (default), ca and es, plus our override."""

    defaultBases = (pam_testing.PLONE_APP_MULTILINGUAL_PRESET_FIXTURE, )

    def setUpZope(self, app, configurationContext):
        import ps.plone.mls
        self.loadZCML('overrides.zcml', package=ps.plone.mls)


MULTILINGUAL_FIXTURE = MultilingualFixture()
MULTILINGUAL_TESTING = FunctionalTesting(
    bases=(MULTILINGUAL_FIXTURE, ),
    name='ps.plone.mls:Multilingual',
)


class TestAlternateLanguages(unittest.TestCase):

    layer = MULTILINGUAL_TESTING

    def setUp(self):
        self.portal = self.layer['portal']
        self.request = self.layer['request']
        alsoProvides(self.request, IPloneAppMultilingualInstalled)
        setRoles(self.portal, TEST_USER_ID, ['Manager'])
        # Each test starts from the same storage, so catalog counters and paths repeat.
        global_cache.invalidateAll()

    def make_translations(self, languages=('es', 'ca'), publish=True):
        doc = createContentInContainer(
            self.portal['en'], 'Document', title=u'About us',
        )
        docs = {'en': doc}
        for lang in languages:
            docs[lang] = pam_api.translate(doc, lang)
        if publish:
            wf = self.portal.portal_workflow
            for item in docs.values():
                wf.doActionFor(item, 'publish')
        return docs

    def viewlet(self, context, view=None):
        """Render as a new visit: Plone memoizes plone_portal_state (portal URL, anonymous)
        per request, and every real visit is its own request."""
        IAnnotations(self.request).clear()
        viewlet = AlternateLanguagesViewlet(context, self.request, view, None)
        viewlet.update()
        return viewlet

    def detail_visit(self, context, iface, suffix):
        """A visit to an MLS item traversed from ``context``, as the traversers publish it:
        a view providing ``iface``, at the context's URL plus ``suffix``."""
        view = DummyView()
        alsoProvides(view, iface)
        self.request['ACTUAL_URL'] = context.absolute_url() + suffix
        return self.viewlet(context, view)

    def urls(self, viewlet):
        return dict((i['lang'], i['url']) for i in viewlet.alternates)

    def visit_from(self, protocol, hostname, port):
        self.request.setServerURL(protocol=protocol, hostname=hostname, port=port)

    def test_override_is_registered(self):
        docs = self.make_translations()
        view = getMultiAdapter((docs['en'], self.request), name=u'view')
        manager = getMultiAdapter(
            (docs['en'], self.request, view), IViewletManager,
            name=u'plone.htmlhead',
        )
        manager.update()
        found = [v for v in manager.viewlets if v.__name__ == VIEWLET]
        self.assertEqual(len(found), 1)
        self.assertIsInstance(found[0], AlternateLanguagesViewlet)
        self.assertEqual(manager.render().count('rel="alternate"'), 4)

    def test_links_follow_the_current_host_after_caching(self):
        docs = self.make_translations()
        first = self.urls(self.viewlet(docs['en']))
        self.assertTrue(first['es'].startswith('http://nohost/plone/es/'))
        # Cached now; a request for another host must still get its own host.
        self.visit_from('https', 'mls-ecuador.com', '443')
        second = self.urls(self.viewlet(docs['en']))
        self.assertEqual(
            second['es'], first['es'].replace('http://nohost', 'https://mls-ecuador.com'),
        )
        for url in second.values():
            self.assertTrue(url.startswith('https://mls-ecuador.com/'), url)

    def test_private_translation_hidden_from_anonymous_even_if_cached(self):
        docs = self.make_translations()
        self.portal.portal_workflow.doActionFor(docs['ca'], 'retract')
        # An editor sees the page first and fills the cache.
        self.assertIn('ca', self.urls(self.viewlet(docs['en'])))
        logout()
        self.assertNotIn('ca', self.urls(self.viewlet(docs['en'])))

    def test_default_page_points_at_its_folder(self):
        folders = {'en': createContentInContainer(
            self.portal['en'], 'Folder', title=u'About')}
        for lang in ('es', 'ca'):
            folders[lang] = pam_api.translate(folders['en'], lang)
        pages = {}
        for lang, folder in folders.items():
            pages[lang] = createContentInContainer(
                folder, 'Document', title=u'About page ' + lang,
            )
            folder.setDefaultPage(pages[lang].getId())
        tm = pam_api.get_translation_manager(pages['en'])
        for lang in ('es', 'ca'):
            tm.register_translation(lang, pages[lang])
        urls = self.urls(self.viewlet(pages['en']))
        for lang in ('en', 'es', 'ca'):
            self.assertEqual(urls[lang], folders[lang].absolute_url())

    def test_x_default_is_the_default_language(self):
        docs = self.make_translations()
        urls = self.urls(self.viewlet(docs['es']))
        self.assertEqual(urls['x-default'], urls['en'])
        self.assertEqual(urls['x-default'], docs['en'].absolute_url())

    def test_untranslated_page_has_no_alternates(self):
        doc = createContentInContainer(
            self.portal['en'], 'Document', title=u'Only English',
        )
        viewlet = self.viewlet(doc)
        self.assertEqual(viewlet.alternates, [{'lang': 'en', 'url': doc.absolute_url()}])
        self.assertEqual(viewlet.render(), u'')

    def test_listing_detail_links_the_same_listing(self):
        docs = self.make_translations()
        urls = self.urls(self.detail_visit(docs['en'], IListingDetails, '/rs2600573'))
        for lang in ('en', 'es', 'ca'):
            self.assertEqual(urls[lang], docs[lang].absolute_url() + '/rs2600573')
        self.assertEqual(urls['x-default'], urls['en'])
        # The page's own link is its canonical URL (the address as requested).
        self.assertEqual(urls['en'], self.request['ACTUAL_URL'])

    def test_detail_uses_the_collection_even_when_it_is_a_default_page(self):
        docs = self.make_translations()
        folder = createContentInContainer(
            self.portal['es'], 'Folder', title=u'Bienes raices',
        )
        doc_id = docs['es'].getId()
        folder.manage_pasteObjects(self.portal['es'].manage_cutObjects([doc_id]))
        es_doc = folder[doc_id]
        folder.setDefaultPage(es_doc.getId())
        # The collection page itself is represented by the folder ...
        self.request['ACTUAL_URL'] = docs['en'].absolute_url()
        self.assertEqual(self.urls(self.viewlet(docs['en']))['es'], folder.absolute_url())
        # ... but a listing is only reachable below the collection page.
        urls = self.urls(self.detail_visit(docs['en'], IListingDetails, '/rs2600573'))
        self.assertEqual(urls['es'], es_doc.absolute_url() + '/rs2600573')

    def test_development_pages_link_the_same_item(self):
        docs = self.make_translations()
        dev = '/quito-properties__akana-tumbaco'
        urls = self.urls(self.detail_visit(docs['es'], IDevelopmentDetails, dev))
        self.assertEqual(urls['en'], docs['en'].absolute_url() + dev)
        # A listing inside a development is published as a listing detail view.
        listing = dev + '/rs2600573'
        urls = self.urls(self.detail_visit(docs['es'], IListingDetails, listing))
        self.assertEqual(urls['ca'], docs['ca'].absolute_url() + listing)
        urls = self.urls(
            self.detail_visit(docs['es'], IDevelopmentListings, dev + '/listings'),
        )
        self.assertEqual(urls['en'], docs['en'].absolute_url() + dev + '/listings')

    def test_detail_suffix_follows_the_current_host(self):
        docs = self.make_translations()
        self.detail_visit(docs['en'], IListingDetails, '/rs2600573')
        self.visit_from('https', 'mls-ecuador.com', '443')
        urls = self.urls(self.detail_visit(docs['en'], IListingDetails, '/rs2600573'))
        self.assertEqual(
            urls['es'],
            docs['es'].absolute_url() + '/rs2600573',
        )
        self.assertTrue(urls['es'].startswith('https://mls-ecuador.com/'), urls['es'])

    def test_collection_page_keeps_plain_links_after_a_detail_visit(self):
        docs = self.make_translations()
        self.detail_visit(docs['en'], IListingDetails, '/rs2600573')
        # The cache holds the collections' paths only, never an item.
        self.request['ACTUAL_URL'] = docs['en'].absolute_url()
        urls = self.urls(self.viewlet(docs['en']))
        self.assertEqual(urls['es'], docs['es'].absolute_url())

    def test_other_views_get_no_suffix(self):
        docs = self.make_translations()
        # A normal page reached through a view name keeps plain links.
        self.request['ACTUAL_URL'] = docs['en'].absolute_url() + '/document_view'
        urls = self.urls(self.viewlet(docs['en'], DummyView()))
        self.assertEqual(urls['es'], docs['es'].absolute_url())
        # A detail view whose address is not below its context adds nothing either.
        view = DummyView()
        alsoProvides(view, IListingDetails)
        self.request['ACTUAL_URL'] = 'http://nohost/plone/elsewhere/rs2600573'
        urls = self.urls(self.viewlet(docs['en'], view))
        self.assertEqual(urls['es'], docs['es'].absolute_url())

    def test_upstream_code_unchanged(self):
        digest = hashlib.md5(upstream_source().encode('utf-8')).hexdigest()
        self.assertEqual(
            digest, UPSTREAM_SOURCE_MD5,
            'plone.app.multilingual changed AlternateLanguagesViewlet (md5 {0}). Review '
            'whether ps.plone.mls.browser.multilingual is still needed; see the comment '
            'at UPSTREAM_SOURCE_MD5.'.format(digest),
        )
