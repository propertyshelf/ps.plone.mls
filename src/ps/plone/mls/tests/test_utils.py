# -*- coding: utf-8 -*-
"""Tests for ps.plone.mls.utils."""

from ps.plone.mls import utils
from ps.plone.mls.testing import INTEGRATION_TESTING

import unittest


class TestSiteTitle(unittest.TestCase):
    """The site title used in development inquiry email subjects."""

    layer = INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer['portal']
        self.registry = self.portal.portal_registry

    def test_registry_title_wins_over_the_old_property(self):
        self.registry['plone.site_title'] = u'MLS Ecuador Real Estate'
        self.portal.manage_changeProperties(title='')
        self.assertEqual(utils.site_title(), u'MLS Ecuador Real Estate')

    def test_old_property_is_the_fallback(self):
        self.registry['plone.site_title'] = u''
        self.portal.manage_changeProperties(title='Costa Rica Real Estate')
        self.assertEqual(utils.site_title(), u'Costa Rica Real Estate')
