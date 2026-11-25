# -*- coding: utf-8 -*-
"""Audit: MLS pages whose translations are configured differently.

A listing or development detail page links the same item under each translation of its
collection page (``browser/multilingual.py``). That only works when every translation shows
the same items: the same MLS view switched on, the same filters and the same MLS connection.
A translation with another filter answers 404 for items it doesn't include, and Google then
sees language links to missing pages. Translations should differ only in text, never in what
they list, so every difference reported here is a configuration error to correct.

``@@mls-translation-audit`` on the site root lists, for each translation group:

- an MLS view switched on for some translations but not others;
- filter settings that differ (errors: they change which items exist);
- display settings that differ (warnings: sort order, layout, page size, contact options);
- a different effective MLS connection (MLS URL, agency or API key; local MLS settings).

``?format=json`` returns the same data for scripts.
"""

from plone.app.multilingual.interfaces import ITranslationManager
from plone.mls.core import api as mls_core_api
from plone.mls.listing.browser import listing_collection
from plone.mls.listing.browser import listing_search
from plone.mls.listing.browser import recent_listings
from plone.mls.listing.browser.interfaces import IListingCollection
from plone.mls.listing.browser.interfaces import IListingSearch
from plone.mls.listing.browser.interfaces import IRecentListings
from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from ps.plone.mls import config
from ps.plone.mls.interfaces import IDevelopmentCollection
from zope.annotation.interfaces import IAnnotations

import hashlib
import json


# (label, marker interface, annotation key) of the MLS views that traverse to detail pages.
MLS_VIEWS = (
    (u'Listing Collection', IListingCollection, listing_collection.CONFIGURATION_KEY),
    (u'Listing Search', IListingSearch, listing_search.CONFIGURATION_KEY),
    (u'Recent Listings', IRecentListings, recent_listings.CONFIGURATION_KEY),
    (
        u'Development Collection',
        IDevelopmentCollection,
        config.SETTINGS_DEVELOPMENT_COLLECTION,
    ),
)

# Settings that change how the page looks or behaves, not which items it contains. Every
# other setting is treated as a filter, so a new filter field is checked without changes here.
DISPLAY_SETTINGS = frozenset([
    'auto_search',
    'contact_form_bcc',
    'contact_override',
    'enable_live_chat',
    'grid_layout',
    'hide_form',
    'limit',
    'limit_developments',
    'limit_listings',
    'map_zoom_level',
    'modify_url',
    'reverse',
    'show_banner_image',
    'show_captcha',
    'show_contact_form',
    'show_contact_info',
    'show_contact_link',
    'sort_on',
    'zoomlevel',
])

# The effective MLS connection (plone.mls.core, global or local MLS settings).
CONNECTION_SETTINGS = ('mls_site', 'agency_id', 'mls_key')
SECRET_SETTINGS = frozenset(['mls_key'])

ERROR = 'error'
WARNING = 'warning'


def normalize(value):
    """Make equal settings compare equal: empty values are all None, sequences are sorted,
    text is stripped."""
    if value in (None, '', u'', (), [], set(), frozenset()):
        return None
    if isinstance(value, (list, tuple, set, frozenset)):
        return sorted(normalize(v) for v in value)
    if isinstance(value, basestring):  # noqa: F821 (Python 2)
        return value.strip() or None
    return value


def display(value, secret=False):
    """A short text form of a setting for the report."""
    if value is None:
        return u'(empty)'
    if secret:
        return u'(hidden, fingerprint {0})'.format(
            hashlib.sha1(repr(value)).hexdigest()[:8],
        )
    if isinstance(value, list):
        return u', '.join(display(v) for v in value)
    if isinstance(value, bytes):
        return value.decode('utf-8', 'replace')
    return u'{0}'.format(value)


def differences(settings_by_lang, keys=None):
    """{key: {lang: normalized value}} for every key whose value is not the same in all
    languages. ``settings_by_lang`` maps a language to a settings dict."""
    if keys is None:
        keys = set()
        for settings in settings_by_lang.values():
            keys.update(settings.keys())
    result = {}
    for key in sorted(keys):
        values = dict(
            (lang, normalize(settings.get(key)))
            for lang, settings in settings_by_lang.items()
        )
        if len(set(repr(v) for v in values.values())) > 1:
            result[key] = values
    return result


class MLSTranslationAudit(BrowserView):
    """Lists MLS pages whose translations don't show the same items."""

    template = ViewPageTemplateFile('templates/mls_translation_audit.pt')

    def __call__(self):
        self.problems = self.audit()
        if self.request.get('format') == 'json':
            self.request.response.setHeader('Content-Type', 'application/json')
            return json.dumps(self.problems, indent=2, sort_keys=True)
        return self.template()

    def groups(self):
        """{translation group: {lang: object}} for every MLS page with translations."""
        catalog = getToolByName(self.context, 'portal_catalog')
        brains = catalog.unrestrictedSearchResults(
            object_provides=[iface.__identifier__ for _, iface, _ in MLS_VIEWS],
        )
        groups = {}
        for brain in brains:
            obj = brain._unrestrictedGetObject()
            manager = ITranslationManager(obj, None)
            if manager is None:
                continue
            group = manager.query_canonical()
            if group in groups:
                continue
            translations = manager.get_translations()
            if len(translations) > 1:
                groups[group] = translations
        return groups

    def audit(self):
        problems = []
        for group, translations in sorted(self.groups().items()):
            pages = [
                {
                    'lang': lang,
                    'url': obj.absolute_url(),
                    'path': '/'.join(obj.getPhysicalPath()),
                }
                for lang, obj in sorted(translations.items())
            ]
            for problem in self.audit_group(translations):
                problem['group'] = group
                problem['pages'] = pages
                problems.append(problem)
        problems.sort(key=lambda p: (p['severity'] != ERROR, p['pages'][0]['path']))
        return problems

    def audit_group(self, translations):
        found = []
        any_mls_view = False
        for label, iface, key in MLS_VIEWS:
            active = dict(
                (lang, obj) for lang, obj in translations.items()
                if iface.providedBy(obj)
            )
            if not active:
                continue
            any_mls_view = True
            if len(active) < len(translations):
                found.append({
                    'severity': ERROR,
                    'view': label,
                    'kind': 'view not switched on everywhere',
                    'setting': None,
                    'values': dict(
                        (lang, u'on' if lang in active else u'off')
                        for lang in translations
                    ),
                })
            if len(active) < 2:
                continue
            settings = dict(
                (lang, dict(IAnnotations(obj).get(key, {})))
                for lang, obj in active.items()
            )
            for setting, values in differences(settings).items():
                is_display = setting in DISPLAY_SETTINGS
                found.append({
                    'severity': WARNING if is_display else ERROR,
                    'view': label,
                    'kind': 'display setting differs' if is_display
                    else 'filter differs',
                    'setting': setting,
                    'values': dict(
                        (lang, display(value)) for lang, value in values.items()
                    ),
                })
        if any_mls_view:
            found.extend(self.audit_connection(translations))
        return found

    def audit_connection(self, translations):
        settings = {}
        for lang, obj in translations.items():
            try:
                settings[lang] = mls_core_api.get_settings(context=obj) or {}
            except Exception:  # noqa: B902 - missing registry records in odd setups
                settings[lang] = {}
        found = []
        for setting, values in differences(settings, CONNECTION_SETTINGS).items():
            secret = setting in SECRET_SETTINGS
            found.append({
                'severity': ERROR,
                'view': u'MLS connection',
                'kind': 'MLS connection differs',
                'setting': setting,
                'values': dict(
                    (lang, display(value, secret=secret))
                    for lang, value in values.items()
                ),
            })
        return found

    def count(self, severity):
        return len([p for p in self.problems if p['severity'] == severity])
