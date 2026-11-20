#  This file is part of Lazylibrarian.
#
#  Lazylibrarian is free software, you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Lazylibrarian is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Lazylibrarian.  If not, see <http://www.gnu.org/licenses/>.

# Purpose:
#   Test API key checking in Api.check_params() in api.py.
#   Only check_params() is called; no command is ever executed.

import unittest
from unittest import mock

from lazylibrarian import api

# Made-up 32 character keys, used only by these tests
FULL_KEY = 'f' * 32
RO_KEY = 'r' * 32
WRONG_KEY = 'w' * 32

RO_CMD = 'listNabProviders'  # access level 0, allowed with the read-only key
FULL_CMD = 'clearLogs'       # access level 1, needs the full key


class FakeConfig(dict):
    def get_bool(self, key):
        return bool(self.get(key))

    def get_str(self, key):
        return str(self.get(key, ''))


class ApiKeyCheckTest(unittest.TestCase):

    def _check(self, api_key, api_ro_key, **kwargs):
        cfg = FakeConfig(API_ENABLED=True, API_KEY=api_key, API_RO_KEY=api_ro_key)
        with mock.patch.object(api, 'CONFIG', cfg), \
                mock.patch.object(api, 'TELEMETRY'):
            a = api.Api()
            a.check_params(**kwargs)
        return a.data

    def assertRejected(self, data, code):
        self.assertIsInstance(data, dict, f'expected rejection {code}, got {data!r}')
        self.assertFalse(data['Success'])
        self.assertEqual(data['Error']['Code'], code)

    # Controls: behaviour that is already correct

    def test_full_key_accepted(self):
        self.assertEqual(self._check(FULL_KEY, '', apikey=FULL_KEY, cmd=FULL_CMD), 'OK')

    def test_wrong_key_rejected(self):
        self.assertRejected(self._check(FULL_KEY, '', apikey=WRONG_KEY, cmd=RO_CMD), 401)

    def test_missing_apikey_rejected(self):
        self.assertRejected(self._check(FULL_KEY, '', cmd=RO_CMD), 400)

    def test_empty_key_rejected_when_both_keys_set(self):
        self.assertRejected(self._check(FULL_KEY, RO_KEY, apikey='', cmd=RO_CMD), 401)

    def test_ro_key_limited_to_read_only_commands(self):
        self.assertEqual(self._check(FULL_KEY, RO_KEY, apikey=RO_KEY, cmd=RO_CMD), 'OK')
        self.assertRejected(self._check(FULL_KEY, RO_KEY, apikey=RO_KEY, cmd=FULL_CMD), 405)

    # An empty or unset key must never match

    def test_empty_key_rejected_when_no_ro_key(self):
        # Full key configured, read-only key left empty (its default)
        self.assertRejected(self._check(FULL_KEY, '', apikey='', cmd=RO_CMD), 401)

    def test_empty_key_rejected_for_full_command_when_no_ro_key(self):
        self.assertRejected(self._check(FULL_KEY, '', apikey='', cmd=FULL_CMD), 401)

    def test_empty_key_rejected_when_no_full_key(self):
        # Only a read-only key configured: an empty apikey must not match the empty full key
        self.assertRejected(self._check('', RO_KEY, apikey='', cmd=FULL_CMD), 401)
        self.assertRejected(self._check('', RO_KEY, apikey='', cmd=RO_CMD), 401)

    # Odd apikey values are rejected, not an exception

    def test_repeated_apikey_rejected(self):
        # apikey=a&apikey=b arrives from cherrypy as a list
        self.assertRejected(self._check(FULL_KEY, '', apikey=[FULL_KEY, FULL_KEY], cmd=RO_CMD), 401)

    def test_non_ascii_apikey_rejected(self):
        self.assertRejected(self._check(FULL_KEY, '', apikey='\u00e9' * 32, cmd=RO_CMD), 401)


if __name__ == "__main__":
    unittest.main()
