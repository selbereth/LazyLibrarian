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
#   Where an IRC transfer is saved. A download's name comes from the remote
#   results list, so it must never decide where the file goes.

import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from lazylibrarian import downloadmethods, ircbot
from lazylibrarian.formatter import md5_utf8
from unittests.unittesthelpers import LLTestCase

# DCC SEND from 127.0.0.1:5000, 10 bytes; the bot ignores the offered name
DCC_SEND = SimpleNamespace(arguments=['DCC', 'SEND offered.epub 2130706433 5000 10'],
                           source=SimpleNamespace(nick='sharebot'))


@unittest.skipUnless(ircbot.irc_client, 'irc module not installed')
class IrcBotSavePathTest(LLTestCase):

    def setUp(self):
        super().setUp()
        self.base = tempfile.mkdtemp()
        self.cache = os.path.join(self.base, 'cache', 'IRCCache')
        os.makedirs(self.cache)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)
        super().tearDown()

    def _offer(self, filename):
        bot = ircbot.IrcBot('term', self.cache, '#chan', 'nick', filename, 'irc.invalid', 6667, '!sharebot')
        with mock.patch.object(bot, 'dcc') as dcc:
            bot.on_ctcp(None, DCC_SEND)
        paths = [t['path'] for t in bot.transfers.values()]
        bot._drop_transfers()
        return paths, dcc

    def test_name_inside_cache_folder_is_saved(self):
        for name in ('0123abcd.dl', "Smith, J - O'Brien: A Tale.epub"):
            with self.subTest(name=name):
                paths, dcc = self._offer(name)
                self.assertEqual(paths, [os.path.join(self.cache, f'{name}.part1')])
                dcc.assert_called_once()

    def test_name_outside_cache_folder_is_refused(self):
        for name in ('../../escaped.epub', os.path.join(self.base, 'abs.epub'), 'sub/../../x.epub', '..'):
            with self.subTest(name=name):
                paths, dcc = self._offer(name)
                self.assertEqual(paths, [])
                dcc.assert_not_called()
        self.assertEqual(os.listdir(self.base), ['cache'])


class IrcDownloadNameTest(LLTestCase):
    """irc_dl_method() hands the bot a name of its own and reads the file back from it."""

    def test_download_uses_own_cache_name(self):
        base = tempfile.mkdtemp()
        try:
            cachedir = os.path.join(base, 'cache')
            download = os.path.join(base, 'download')
            os.makedirs(os.path.join(cachedir, 'IRCCache'))
            os.makedirs(download)
            dl_title = '../../evil\\name.epub'
            calls = []

            class FakeThread:
                def __init__(self, target, name, args):
                    calls.append(args)
                    self.args = args

                def start(self):
                    # what the bot does with a finished transfer
                    with open(os.path.join(cachedir, 'IRCCache', self.args[1]), 'wb') as f:
                        f.write(b'book')

                def join(self):
                    pass

            with mock.patch.object(downloadmethods.threading, 'Thread', FakeThread), \
                    mock.patch.object(downloadmethods.CONFIG, 'providers',
                                      return_value=[{'NAME': 'irc1', 'DISPNAME': 'irc1'}]), \
                    mock.patch.object(downloadmethods.DIRS, 'CACHEDIR', cachedir), \
                    mock.patch.object(downloadmethods, 'get_directory', return_value=download), \
                    mock.patch.object(downloadmethods.database, 'DBConnection'), \
                    mock.patch.object(downloadmethods, 'record_usage_data'), \
                    mock.patch('lazylibrarian.filesystem.setperm'), \
                    mock.patch.object(downloadmethods, 'setperm'):
                ok, msg = downloadmethods.irc_dl_method('B1', dl_title, '!sharebot', 'eBook', 'irc1')

            self.assertTrue(ok, msg)
            self.assertEqual(calls[0][1], f'{md5_utf8(dl_title)}.dl')
            self.assertEqual(calls[0][2], dl_title)  # still asked for by its listed name
            saved = [os.path.join(r, n) for r, _, files in os.walk(base) for n in files]
            self.assertEqual(len(saved), 1)
            self.assertEqual(os.path.dirname(os.path.dirname(saved[0])), download)
            self.assertNotIn('\\', os.path.basename(saved[0]))
        finally:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
