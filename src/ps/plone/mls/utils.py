# -*- coding: utf-8 -*-
"""Different shared utilities."""

from plone import api
from plone.api.exc import InvalidParameterError
from plone.mls.listing.browser.interfaces import IListingDetails
from ps.plone.mls import _
from ps.plone.mls.interfaces import IDevelopmentDetails
from ps.plone.mls.interfaces import IDevelopmentListings
from zope.interface import Invalid

import re


check_email = re.compile(
    r'[a-zA-Z0-9._%-]+@([a-zA-Z0-9-]+\.)*[a-zA-Z]{2,4}').match

check_for_url = re.compile(
    r'http[s]?://').search

# Views that show one MLS item traversed from a collection page: listing details
# (also under a development), development details and a development's listings.
MLS_DETAIL_VIEWS = (IListingDetails, IDevelopmentDetails, IDevelopmentListings)


def is_mls_detail_view(view):
    """True when ``view`` shows one listing or development, not the collection."""
    return any(iface.providedBy(view) for iface in MLS_DETAIL_VIEWS)


def site_title(portal=None):
    """The site title as unicode, as edited in Site Setup.

    Plone 5 keeps it in the registry (``plone.site_title``). The site object's
    ``title`` property is Plone 4's place for it; on Plone 5 it is no longer
    updated and is often empty on migrated sites, which turned inquiry email
    subjects into ``: <listing title> (<id>)``. It is only the fallback here.
    """
    try:
        title = api.portal.get_registry_record('plone.site_title')
    except InvalidParameterError:
        title = None
    if not title:
        if portal is None:
            portal = api.portal.get()
        title = portal.getProperty('title') or u''
    if isinstance(title, bytes):
        title = title.decode('utf-8')
    return title


def validate_email(value):
    if value:
        if not check_email(value):
            raise Invalid(_(u'Invalid email address.'))
    return True


def contains_nuts(value):
    """Check for traces of nuts, like urls or other spammer fun things"""
    if value:
        if check_for_url(value):
            raise Invalid(_(u'No URLs allowed.'))
    return True


def merge_local_contact_info(settings=None, mapping=None, data=None):
    """Merge values of locally provided contact info."""
    keys_internal = [
        'force',
        'use_custom_info',
    ]

    # Clear any existing data.
    data.clear()

    for key, value in settings.items():
        if key in keys_internal:
            continue
        if value is None:
            continue
        mapped_key = mapping.get(key)
        if mapped_key is None:
            continue
        data[mapped_key] = value


def smart_truncate(content):
    """Truncate a string for some max length, but split at word boundary.

    Settings for `length` and `ellipsis` are taken from the Plone settings.
    In Plone 5 the `portal_properties` tool was removed and all settings
    have been migrated to the registry. Currently the setting for
    `ellipsis` has not yet been migrated. So we have to check for both
    settings individually.
    """
    if content is None:
        return

    try:
        enabled = api.portal.get_registry_record(
            'plone.mls.listing.interfaces.IMLSUISettings.truncate_texts',
        )
    except InvalidParameterError:
        return content

    if not enabled:
        return content

    try:
        length = api.portal.get_registry_record(
            'plone.mls.listing.interfaces.IMLSUISettings.truncate_length',
        )
    except InvalidParameterError:
        length = 320

    try:
        ellipsis = api.portal.get_registry_record('plone.ellipsis')
    except InvalidParameterError:
        try:
            props = api.portal.get_tool(name='portal_properties')
            ellipsis = props.site_properties.ellipsis
        except Exception:
            ellipsis = u'...'

    if len(content) > length:
        content = content[:length].rsplit(' ', 1)[0] + ellipsis
    return content
