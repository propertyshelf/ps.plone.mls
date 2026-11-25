# -*- coding: utf-8 -*-
"""Language alternates (hreflang) that are safe to cache.

Replaces plone.app.multilingual's ``plone.app.multilingual.alternate-languages`` viewlet
(registered in ``overrides.zcml``). The upstream viewlet (checked 5.2.4 through 9.0.2) caches
absolute URLs under a key of the page path and the catalog counter only, although its own
docstring says it caches relative URLs. So after any content change the first visitor fixes the
links everyone gets until the next change:

- the host and protocol of that request: a page viewed through the staging host or over plain
  http pointed Google at ``https://plone5.propertyshelf-hosting.com/...`` or ``http://...``
  (seen on mls-ecuador.com, 2026-11-16);
- that visitor's permissions: an editor's view could list translations that are still private,
  sending anonymous visitors and crawlers to a login page.

This version caches paths inside the site, keyed also on whether the viewer is anonymous, and
builds the full URL from the current request when rendering. It also points each alternate at
the address Plone gives as canonical (a folder rather than its default page, so the links agree
with ``<link rel="canonical">``) and adds ``x-default`` for the site's default language. On a
listing or development detail page it links the same item under each translated collection,
instead of the collections themselves (see ``mls_item_suffix``).

``get_alternate_languages`` and ``update`` replace upstream's; ``get_alternate_paths`` and
``mls_item_suffix`` are new; ``available`` and ``render`` are inherited. tests/test_multilingual.py fails when upstream changes the code replaced here.
"""

from Acquisition import aq_inner
from Acquisition import aq_parent
from plone.app.multilingual.browser import viewlets as pam_viewlets
from plone.app.multilingual.interfaces import ITranslationManager
from plone.memoize import ram
from plone.mls.listing.browser.interfaces import IListingDetails
from plone.registry.interfaces import IRegistry
from Products.CMFCore.utils import getToolByName
from Products.CMFPlone.defaultpage import is_default_page
from ps.plone.mls.interfaces import IDevelopmentDetails
from ps.plone.mls.interfaces import IDevelopmentListings
from zope.component import getMultiAdapter
from zope.component import queryUtility


X_DEFAULT = 'x-default'

# Views that show one MLS item under a collection page (see mls_item_suffix): listing
# details (also under a development), development details and a development's listings.
MLS_DETAIL_VIEWS = (IListingDetails, IDevelopmentDetails, IDevelopmentListings)


def is_mls_detail_view(view):
    return any(iface.providedBy(view) for iface in MLS_DETAIL_VIEWS)


def _alternates_cachekey(fun, self):
    """Like upstream's key, plus whether the viewer is anonymous. The cached value holds
    paths, not URLs, so the host is deliberately not part of the key."""
    catalog = getToolByName(self.context, 'portal_catalog')
    portal_state = getMultiAdapter(
        (self.context, self.request), name=u'plone_portal_state',
    )
    return '{0}:{1}:{2}:{3}'.format(
        fun.__name__,
        catalog.getCounter(),
        '/'.join(self.context.getPhysicalPath()),
        'anon' if portal_state.anonymous() else 'auth',
    )


class AlternateLanguagesViewlet(pam_viewlets.AlternateLanguagesViewlet):
    """Alternate-language links with host-independent caching."""

    @ram.cache(_alternates_cachekey)
    def get_alternate_paths(self):
        """[(language, canonical path, own path)] for every translation the viewer may see.

        Paths are inside the site ("" for the site root). The canonical path is that of the
        object Plone treats as canonical: a translation that is its folder's default page is
        represented by the folder. The own path is the translation itself, which MLS detail
        pages need: an item is traversed from the collection page, not from its folder.
        """
        tm = ITranslationManager(self.context)
        catalog = getToolByName(self.context, 'portal_catalog')
        portal = getMultiAdapter(
            (self.context, self.request), name=u'plone_portal_state',
        ).portal()
        root = len(portal.getPhysicalPath())
        alternates = []
        for brain in catalog(TranslationGroup=tm.query_canonical()):
            obj = brain.getObject()
            own = '/'.join(obj.getPhysicalPath()[root:])
            parent = aq_parent(aq_inner(obj))
            if parent is not None and is_default_page(parent, obj):
                obj = parent
            canonical = '/'.join(obj.getPhysicalPath()[root:])
            alternates.append((brain.Language, canonical, own))
        return alternates

    def get_alternate_languages(self):
        """Upstream's [{'lang': ..., 'url': ...}], with URLs for the current request."""
        portal_url = getMultiAdapter(
            (self.context, self.request), name=u'plone_portal_state',
        ).portal_url().rstrip('/')
        suffix = self.mls_item_suffix()
        alternates = []
        for lang, canonical, own in self.get_alternate_paths():
            path = own if suffix else canonical
            alternates.append({
                'lang': lang,
                'url': portal_url + ('/' + path if path else '') + suffix,
            })
        return alternates

    def mls_item_suffix(self):
        """The MLS item part of the address on a listing or development detail page, else ''.

        Those pages are served by a collection page that traverses to the item
        (``/en/real-estate/recent-listings/rs2600573``), so the viewlet's context is the
        collection and its translations are the other collections. Their canonical URL is
        the address as requested (``ListingCanonicalURL``, ``DevelopmentCanonicalURL``), so
        the same item part is added to every alternate: each language links to the same item
        under its own collection, and the page's own link matches its canonical. The
        collection's own address is used even when it is its folder's default page, because
        the folder does not traverse to items.
        """
        if not is_mls_detail_view(self.view):
            return ''
        context_state = getMultiAdapter(
            (self.context, self.request), name=u'plone_context_state',
        )
        current = context_state.current_base_url().rstrip('/')
        context_url = self.context.absolute_url().rstrip('/')
        if not current.startswith(context_url + '/'):
            return ''
        return current[len(context_url):]

    def update(self):
        super(AlternateLanguagesViewlet, self).update()
        if len(self.alternates) < 2:
            return
        default = self.default_language()
        for item in self.alternates:
            if item['lang'] == default:
                self.alternates = self.alternates + [
                    {'lang': X_DEFAULT, 'url': item['url']},
                ]
                break

    def default_language(self):
        registry = queryUtility(IRegistry)
        if registry is None:
            return None
        return registry.get('plone.default_language')
