# -*- coding: utf-8 -*-
"""Tests for ps.plone.mls.utils and the development contact form."""

from Products.statusmessages.interfaces import IStatusMessage
from ps.plone.mls import utils
from ps.plone.mls.browser.developments.details import ContactForm
from ps.plone.mls.testing import INTEGRATION_TESTING
from z3c.form.interfaces import IFormLayer
from zope.interface import alsoProvides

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


class TestDevelopmentContactHoneypot(unittest.TestCase):
    """The honeypot field on the development contact form."""

    layer = INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer['portal']
        self.request = self.layer['request']
        alsoProvides(self.request, IFormLayer)
        self.sent = []

    def submit(self, **extra):
        values = {
            'form.widgets.name': u'Ana Perez',
            'form.widgets.sender_from_address': u'ana@example.com',
            'form.widgets.message': u'Please send the price list.',
            'form.widgets.homepage': u'',
            'form.buttons.send': u'Send',
        }
        values.update(extra)
        self.request.form.update(values)
        self.request['REQUEST_METHOD'] = 'POST'
        development = DummyDevelopment()
        form = ContactForm(self.portal, self.request, development=development)
        form.send_email = lambda data: self.sent.append(data) or True
        form.update()
        return form

    def test_field_is_on_the_form(self):
        form = self.submit(**{'form.buttons.send': None})
        self.assertIn('homepage', form.widgets)

    def test_people_leave_it_empty_and_the_mail_is_sent(self):
        form = self.submit()
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(form.already_sent)

    def test_filled_in_honeypot_sends_nothing_but_looks_sent(self):
        form = self.submit(**{'form.widgets.homepage': u'http://spam.example'})
        self.assertEqual(self.sent, [])
        self.assertTrue(form.already_sent)
        # The same success message as a real submission.
        messages = IStatusMessage(self.request).show()
        self.assertEqual(
            [m.message for m in messages],
            [u'Your contact request was sent successfully.'],
        )


class Value(object):

    def __init__(self, value):
        self.value = value


class DummyDevelopment(object):
    """The two fields of an MLS development the contact form uses."""

    id = Value('quito-properties__akana-tumbaco')
    title = Value(u'AKANA')
